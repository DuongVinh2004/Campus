output "external_ip" {
  description = "Point the domain's A record here."
  value       = google_compute_address.ip.address
}

output "ssh" {
  description = "SSH through IAP (no public port 22)."
  value       = "gcloud compute ssh ${google_compute_instance.server.name} --zone ${var.zone} --project ${var.project_id} --tunnel-through-iap"
}

output "secrets" {
  description = "Secret Manager ids; the owner adds their values (README step 3)."
  value       = { for k, s in google_secret_manager_secret.secrets : k => s.secret_id }
}

output "backup_bucket" {
  value = google_storage_bucket.backups.name
}
