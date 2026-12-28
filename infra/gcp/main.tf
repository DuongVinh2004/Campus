locals {
  apis = [
    "compute.googleapis.com",
    "secretmanager.googleapis.com",
    "iap.googleapis.com",
    "logging.googleapis.com",
    "monitoring.googleapis.com",
    "storage.googleapis.com",
    "billingbudgets.googleapis.com",
    "cloudresourcemanager.googleapis.com", # Terraform reads the project through it (plan fails with 403 without it)
    "iam.googleapis.com",                  # the VM's service account (apply fails with 403 SERVICE_DISABLED without it)
  ]
  labels = { app = "campus247", phase = "2" }
}

resource "google_project_service" "apis" {
  for_each           = toset(local.apis)
  service            = each.value
  disable_on_destroy = false
}

# ---------------------------------------------------------------- network
resource "google_compute_network" "vpc" {
  name                    = "${var.name}-vpc"
  auto_create_subnetworks = false
  depends_on              = [google_project_service.apis]
}

resource "google_compute_subnetwork" "subnet" {
  name                     = "${var.name}-subnet"
  network                  = google_compute_network.vpc.id
  region                   = var.region
  ip_cidr_range            = "10.20.0.0/24"
  private_ip_google_access = true
}

# HTTPS is the only port the public reaches (Caddy obtains the certificate with the TLS-ALPN challenge on 443).
resource "google_compute_firewall" "https" {
  name          = "${var.name}-allow-https"
  network       = google_compute_network.vpc.id
  direction     = "INGRESS"
  source_ranges = ["0.0.0.0/0"]
  target_tags   = ["${var.name}-web"]
  allow {
    protocol = "tcp"
    ports    = ["443"]
  }
}

resource "google_compute_firewall" "ssh" {
  name          = "${var.name}-allow-ssh"
  network       = google_compute_network.vpc.id
  direction     = "INGRESS"
  source_ranges = concat(var.ssh_via_iap_only ? ["35.235.240.0/20"] : [], var.admin_ssh_cidrs)
  target_tags   = ["${var.name}-web"]
  allow {
    protocol = "tcp"
    ports    = ["22"]
  }
}

resource "google_compute_address" "ip" {
  name       = "${var.name}-ip"
  region     = var.region
  depends_on = [google_project_service.apis]
}

# ---------------------------------------------------------------- identity and secrets
resource "google_service_account" "vm" {
  account_id   = "${var.name}-vm"
  display_name = "Campus 24/7 server"
  depends_on   = [google_project_service.apis]
}

resource "google_project_iam_member" "vm_logs" {
  project = var.project_id
  role    = "roles/logging.logWriter"
  member  = "serviceAccount:${google_service_account.vm.email}"
}

resource "google_project_iam_member" "vm_metrics" {
  project = var.project_id
  role    = "roles/monitoring.metricWriter"
  member  = "serviceAccount:${google_service_account.vm.email}"
}

# Containers only. The owner adds the values: gcloud secrets versions add <name> --data-file=-   (see README).
resource "google_secret_manager_secret" "secrets" {
  for_each  = toset(["deepseek-api-key", "restic-password"])
  secret_id = "${var.name}-${each.value}"
  labels    = local.labels
  replication {
    auto {}
  }
  depends_on = [google_project_service.apis]
}

resource "google_secret_manager_secret_iam_member" "vm_reads" {
  for_each  = google_secret_manager_secret.secrets
  secret_id = each.value.id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.vm.email}"
}

# ---------------------------------------------------------------- off-site backups (restic, encrypted before upload)
resource "google_storage_bucket" "backups" {
  name                        = "${var.project_id}-${var.name}-backups"
  location                    = var.region
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  force_destroy               = false
  labels                      = local.labels
  versioning {
    enabled = true
  }
  # The server may delete objects (restic removes its own old snapshots and locks), so somebody who took it over could empty this bucket,
  # old versions included. What is deleted stays restorable for this long, and only a project owner can shorten it: the server's
  # account has no right on the bucket itself.
  soft_delete_policy {
    retention_duration_seconds = var.backup_soft_delete_days * 86400
  }
  lifecycle_rule {
    condition {
      days_since_noncurrent_time = var.backup_retention_days
    }
    action {
      type = "Delete"
    }
  }
  depends_on = [google_project_service.apis]
}

resource "google_storage_bucket_iam_member" "vm_backups" {
  bucket = google_storage_bucket.backups.name
  role   = "roles/storage.objectAdmin"
  member = "serviceAccount:${google_service_account.vm.email}"
}

# ---------------------------------------------------------------- server
resource "google_compute_resource_policy" "daily_snapshot" {
  name       = "${var.name}-daily-snapshot"
  region     = var.region
  depends_on = [google_project_service.apis]
  snapshot_schedule_policy {
    schedule {
      daily_schedule {
        days_in_cycle = 1
        start_time    = "19:00" # UTC = 02:00 ICT, before the 03:10 application backup
      }
    }
    retention_policy {
      max_retention_days    = var.snapshot_retention_days
      on_source_disk_delete = "KEEP_AUTO_SNAPSHOTS"
    }
    snapshot_properties {
      labels            = local.labels
      storage_locations = [var.region]
    }
  }
}

resource "google_compute_instance" "server" {
  name         = "${var.name}-server"
  machine_type = var.machine_type
  zone         = var.zone
  tags         = ["${var.name}-web"]
  labels       = local.labels

  boot_disk {
    auto_delete = false # losing the VM must not lose the disk
    initialize_params {
      image = "ubuntu-os-cloud/ubuntu-2404-lts-amd64"
      size  = var.boot_disk_gb
      type  = "pd-balanced"
    }
  }

  network_interface {
    subnetwork = google_compute_subnetwork.subnet.id
    access_config {
      nat_ip = google_compute_address.ip.address
    }
  }

  service_account {
    email  = google_service_account.vm.email
    scopes = ["cloud-platform"] # access is limited by the IAM roles above, not by scopes
  }

  shielded_instance_config {
    enable_secure_boot          = true
    enable_vtpm                 = true
    enable_integrity_monitoring = true
  }

  scheduling {
    provisioning_model  = "STANDARD"
    automatic_restart   = true
    on_host_maintenance = "MIGRATE"
  }

  metadata = {
    enable-oslogin          = "TRUE"
    block-project-ssh-keys  = "TRUE"
    campus247-project       = var.project_id
    campus247-secret-key    = google_secret_manager_secret.secrets["deepseek-api-key"].secret_id
    campus247-secret-restic = google_secret_manager_secret.secrets["restic-password"].secret_id
    campus247-backup-bucket = google_storage_bucket.backups.name
    startup-script = templatefile("${path.module}/startup.sh.tftpl", {
      install_ops_agent = var.install_ops_agent
    })
  }

  allow_stopping_for_update = true
  depends_on                = [google_project_service.apis]
}

resource "google_compute_disk_resource_policy_attachment" "snapshots" {
  name = google_compute_resource_policy.daily_snapshot.name
  disk = google_compute_instance.server.name # the boot disk carries the instance name
  zone = var.zone
}

# ---------------------------------------------------------------- budget alert (e-mail to billing admins at 50/80/100 %)
resource "google_billing_budget" "budget" {
  count           = var.billing_account_id != "" && var.budget_amount > 0 ? 1 : 0
  billing_account = var.billing_account_id
  display_name    = "${var.name} phase 2"
  budget_filter {
    projects = ["projects/${data.google_project.this.number}"]
  }
  amount {
    specified_amount {
      currency_code = var.budget_currency
      units         = tostring(var.budget_amount)
    }
  }
  threshold_rules {
    threshold_percent = 0.5
  }
  threshold_rules {
    threshold_percent = 0.8
  }
  threshold_rules {
    threshold_percent = 1.0
  }
  depends_on = [google_project_service.apis]
}

# ---------------------------------------------------------------- who watches the watchman
# The watchdog runs on the server itself, so it is silent when the server, its disk or its network is gone. This check comes from
# outside, through DNS and HTTPS with a valid certificate, and writes an e-mail.
resource "google_monitoring_uptime_check_config" "ready" {
  count            = var.domain != "" && var.alert_email != "" ? 1 : 0
  display_name     = "${var.name} ready"
  timeout          = "10s"
  period           = "60s"
  selected_regions = ["ASIA_PACIFIC", "EUROPE", "USA_OREGON"]
  http_check {
    path         = "/health/ready"
    port         = 443
    use_ssl      = true
    validate_ssl = true
    accepted_response_status_codes {
      status_class = "STATUS_CLASS_2XX"
    }
  }
  monitored_resource {
    type = "uptime_url"
    labels = {
      project_id = var.project_id
      host       = var.domain
    }
  }
  depends_on = [google_project_service.apis]
}

resource "google_monitoring_notification_channel" "email" {
  count        = var.alert_email != "" ? 1 : 0
  display_name = "${var.name} owner"
  type         = "email"
  labels = {
    email_address = var.alert_email
  }
  depends_on = [google_project_service.apis]
}

resource "google_monitoring_alert_policy" "unreachable" {
  count                 = var.domain != "" && var.alert_email != "" ? 1 : 0
  display_name          = "${var.name}: the site cannot be reached from outside"
  combiner              = "OR"
  notification_channels = [google_monitoring_notification_channel.email[0].name]
  conditions {
    display_name = "refused from more than one region for five minutes"
    condition_threshold {
      filter = join(" AND ", [
        "resource.type = \"uptime_url\"",
        "metric.type = \"monitoring.googleapis.com/uptime_check/check_passed\"",
        "metric.labels.check_id = \"${google_monitoring_uptime_check_config.ready[0].uptime_check_id}\"",
      ])
      comparison      = "COMPARISON_GT"
      threshold_value = 1
      duration        = "300s" # a deploy keeps the port closed for less than a minute
      aggregations {
        alignment_period     = "60s"
        per_series_aligner   = "ALIGN_NEXT_OLDER"
        cross_series_reducer = "REDUCE_COUNT_FALSE"
        group_by_fields      = ["resource.label.host"]
      }
    }
  }
  # The certificate: Caddy renews 30 days before the end, so ten days left means that renewing does not work.
  conditions {
    display_name = "the certificate ends within ten days"
    condition_threshold {
      filter = join(" AND ", [
        "resource.type = \"uptime_url\"",
        "metric.type = \"monitoring.googleapis.com/uptime_check/time_until_ssl_cert_expires\"",
        "metric.labels.check_id = \"${google_monitoring_uptime_check_config.ready[0].uptime_check_id}\"",
      ])
      comparison      = "COMPARISON_LT"
      threshold_value = 10
      duration        = "600s"
      aggregations {
        alignment_period     = "1200s"
        per_series_aligner   = "ALIGN_NEXT_OLDER"
        cross_series_reducer = "REDUCE_MEAN"
        group_by_fields      = ["resource.label.host"]
      }
    }
  }
  documentation {
    content   = "Open infra/cloud/README.md, section 'When something is wrong'. First: is the VM running, does `systemctl status caddy campus247-api` say active?"
    mime_type = "text/markdown"
  }
}

data "google_project" "this" {
  project_id = var.project_id
}
