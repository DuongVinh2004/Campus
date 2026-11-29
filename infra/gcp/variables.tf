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
    VM shape. The locked cloud size is 4 vCPU / 8 GB (e2-custom-4-8192). The cloud profile already budgets about 7.4 GB
    (two API workers, models, Postgres, ClamAV, frontend, gateway, worker, reserve); the NLI checker of the RAG upgrade
    plan adds 0.3-0.6 GB, so running that plan on the same VM needs e2-custom-4-12288 (owner decision G3).
  EOT
  type        = string
  default     = "e2-custom-4-8192"
}

variable "boot_disk_gb" {
  description = "Boot disk size. Code, models (~4.3 GB), index, Postgres, ledgers, 14 local backups and logs."
  type        = number
  default     = 100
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
