# shellcheck shell=bash
# Source me:  source scripts/keepass-env.sh
#
# Exports the TF_VAR_* the main tofu/ root needs, read live from the homelab
# bootstrap KeePass wallet (scripts/keepass-init.sh). Replaces the old
# `cat ~/.claude/homelab-ha/...` lines in the tofu-apply runbook with one source.
#
# Returns non-zero (without killing your shell) if the wallet is missing.

# Resolve the wallet dir: explicit KP_DIR, else jail (~/.claude) or host (~/Projects/.claude-data).
# Same dual-path trick as scripts/garage-s3.sh, so `source`-ing works in both without an override.
_kp_dir=""
for _d in "${KP_DIR:-}" "$HOME/.claude/homelab-keepass" "$HOME/Projects/.claude-data/homelab-keepass"; do
  [ -n "$_d" ] && [ -f "$_d/homelab.kdbx" ] && _kp_dir="$_d" && break
done
_kp_db="$_kp_dir/homelab.kdbx"
_kp_key="$_kp_dir/homelab.keyx"
export DEVBOX_QUIET=1
export NIX_CONFIG="${NIX_CONFIG:-experimental-features = nix-command flakes}"

if [ ! -f "$_kp_db" ]; then
  echo "keepass-env: wallet $_kp_db not found — run: bash scripts/keepass-init.sh" >&2
  return 1 2>/dev/null || exit 1
fi

if command -v keepassxc-cli >/dev/null 2>&1; then
  _kp() { keepassxc-cli "$@"; }
else
  _kp() { devbox run --quiet -- keepassxc-cli "$@"; }
fi

# _kp_get <entry-title>  → prints the Password field (clean stdout)
_kp_get() { _kp show -q --no-password -k "$_kp_key" -a Password "$_kp_db" "$1" 2>/dev/null; }

# FU-001: non-TF_VAR exports for the other roots/playbooks ride along here — one source-me file.
# ${VAR:-…} keeps an explicit caller override; each _kp_get is a keepassxc-cli exec (~1s).
export CLOUDFLARE_API_TOKEN="${CLOUDFLARE_API_TOKEN:-$(_kp_get cloudflare-write-key)}"   # tofu/cloudflare
export ACME_CF_TOKEN="${ACME_CF_TOKEN:-$(_kp_get cloudflare-acme-token)}"               # ansible/opnsense-acme.yml (re)set
# tofu/provisioning (matchbox-scoped token). The MAIN root is unaffected: its broader token comes
# from terraform.tfvars, and tfvars takes precedence over TF_VAR_* env.
export TF_VAR_proxmox_api_token="${TF_VAR_proxmox_api_token:-$(_kp_get pve-api-token-matchbox)}"
# The SECOND hypervisor's token (tofu/providers.tf alias `nx02`, 2026-09-15). Unlike the line
# above this one is for the MAIN root: `nx02_api_token` is a required variable with no default, so
# without it every main-root plan from a fresh checkout dies on "No value for required variable".
# tofu/terraform.tfvars still wins where it exists (the tfvars-over-env rule) — this is what makes
# a checkout that has no tfvars work at all.
export TF_VAR_nx02_api_token="${TF_VAR_nx02_api_token:-$(_kp_get nx-02-api-token-tofu)}"

# _kp_export <VAR> <entry-title> — a failed wallet read is LOUD: the var is still exported (empty, as
# before), but an unread entry no longer passes as a set one until tofu trips over it later.
_kp_export() {
  local _v
  _v="$(_kp_get "$2")" || echo "keepass-env: WARNING — wallet entry '$2' unreadable, $1 exported EMPTY" >&2
  export "$1=$_v"
}
_kp_export TF_VAR_grafana_admin_password grafana-admin-password
_kp_export TF_VAR_ha_prometheus_token ha-prometheus-token
_kp_export TF_VAR_infisical_encryption_key infisical-encryption-key
_kp_export TF_VAR_infisical_auth_secret infisical-auth-secret
_kp_export TF_VAR_infisical_db_password infisical-db-password
_kp_export TF_VAR_argocd_github_pat argocd-github-pat
_kp_export TF_VAR_ghcr_read_packages_token homelab-github-actions-runner-read-packages
_kp_export TF_VAR_infisical_admin_email infisical-admin-email
_kp_export TF_VAR_infisical_admin_password infisical-admin-password
_kp_export TF_VAR_forgejo_runner_token forgejo-runner-token

echo "keepass-env: exported TF_VAR_{grafana_admin_password,ha_prometheus_token,infisical_*,argocd_github_pat,ghcr_read_packages_token,infisical_admin_*,forgejo_runner_token,nx02_api_token} from $_kp_db" >&2
unset -f _kp _kp_get _kp_export
unset _kp_dir _kp_db _kp_key _d
