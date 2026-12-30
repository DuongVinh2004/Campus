variable "project_id" {
  description = "Google Cloud project that hosts the server."
  type        = string
  default     = "campus-516213"
}

variable "region" {
  description = "Region closest to the users (Singapore)."
  type        = string
  default     = "asia-southeast1"
}

variable "zone" {
  type    = string
  default = "asia-southeast1-b"
}

variable "name" {
  description = "Prefix for every resource name."
  type        = string
  default     = "campus247"
}

variable "machine_type" {
  description = <<-EOT
    VM shape: 4 vCPU / 12 GB (e2-custom-4-12288, plan option G3). Measured on the first deploy (2026-11-30) at 4 vCPU / 8 GB:
    model server 3.4 GB, clamd 1.0 GB, two API workers 0.6 GB each idle, so only 1.0-1.4 GB stayed available at rest,
    against the kit's 1000 MB floor; the 8 GB rehearsal (2026-11-15/16) predates ClamAV. The NLI checker of the RAG upgrade
    plan adds a further 0.3-0.6 GB.
  EOT
  type        = string
  default     = "e2-custom-4-12288"
}

variable "boot_disk_gb" {
  description = "Boot disk size. Code, models (~4.3 GB), index, Postgres, ledgers, 14 local backups and logs."
  type        = number
  default     = 100
}

variable "boot_image" {
  description = <<-EOT
    Image of the boot disk. The default is an empty Ubuntu. To move the server to another project, name an image made of the
    present disk (projects/<old project>/global/images/<name>). Changing it replaces the server.
  EOT
  type        = string
  default     = "ubuntu-os-cloud/ubuntu-2404-lts-amd64"
}

variable "ssh_via_iap_only" {
  description = "Allow SSH (22) only from Google's IAP range; the public internet reaches only 443."
  type        = bool
  default     = true
}

variable "admin_ssh_cidrs" {
  description = "Extra source ranges allowed to SSH directly (empty = none)."
  type        = list(string)
  default     = []
}

variable "snapshot_retention_days" {
  type    = number
  default = 7
}

variable "backup_retention_days" {
  description = "Days a deleted or overwritten object version stays in the backup bucket."
  type        = number
  default     = 30
}

variable "backup_soft_delete_days" {
  description = "Days in which anything deleted from the backup bucket can be restored, whoever deleted it (7 to 90)."
  type        = number
  default     = 30
  validation {
    condition     = var.backup_soft_delete_days >= 7 && var.backup_soft_delete_days <= 90
    error_message = "Google Cloud Storage keeps deleted objects for 7 to 90 days."
  }
}

variable "billing_account_id" {
  description = "Billing account for the budget alert (e.g. 013A90-XXXXXX-XXXXXX). Empty = no budget resource."
  type        = string
  default     = ""
}

variable "budget_amount" {
  description = "Budget amount in whole units of the billing account currency (e.g. 5000000 for VND)."
  type        = number
  default     = 0
}

variable "budget_currency" {
  description = "Currency of the billing account (must match it, e.g. VND or USD)."
  type        = string
  default     = "VND"
}

variable "install_ops_agent" {
  description = "Install the Google Cloud Ops Agent on first boot (logs and memory/disk metrics)."
  type        = bool
  default     = true
}

variable "alert_email" {
  description = "Address that is told when the site cannot be reached from outside. Empty = no check from outside."
  type        = string
  default     = ""
}

variable "domain" {
  description = "Public name of the site (the one in the Caddyfile), checked from outside. Empty = no check from outside."
  type        = string
  default     = ""
}
