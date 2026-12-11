# Auth = FORGEJO_HOST + FORGEJO_API_TOKEN from the environment, set by scripts/forgejo-tf.sh
# (`devbox run forgejo-tofu plan`): a per-run token minted for the owner identity and revoked on
# exit. Never a token in tfvars or git.
provider "forgejo" {}

# The instance-admin identity — ONLY for what needs it (users.tf: creating a user; keys.tf: the
# provider registers a named user's SSH key through the admin API). The token is a
# per-run one scripts/forgejo-tf.sh mints for the chart admin `forgejo_admin` (password from the k8s
# Secret forgejo/forgejo-admin-creds) and revokes on exit; it arrives as TF_VAR_forgejo_admin_token.
provider "forgejo" {
  alias     = "admin"
  api_token = var.forgejo_admin_token
}

variable "forgejo_admin_token" {
  description = "Per-run instance-admin token (set by scripts/forgejo-tf.sh). Never in tfvars or git."
  type        = string
  sensitive   = true
  # ephemeral: a provider-config-only value — never written to a saved plan or the state, so a plan
  # file made with one run's token applies under the next run's (OpenTofu ≥ 1.11).
  ephemeral = true
}
