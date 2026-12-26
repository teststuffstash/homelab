# Remote state — homelab Garage S3 (docs/tofu-state.md). Same shape as the block
# scripts/tofu-state-migrate.sh generates; written by hand because this root was BORN remote (no
# local state ever existed to migrate). Commit it, it is part of the root's definition.
#
# There is deliberately NO credential here: the access key, the endpoint and the state-encryption
# passphrase all come from the environment via scripts/tofu-state-env.sh (sourced by
# scripts/forgejo-tf.sh), which is what makes this block safe to commit to a public repo.
terraform {
  backend "s3" {
    bucket = "homelab-tofu-state"
    key    = "forgejo/terraform.tfstate"
    region = "garage"

    # Garage speaks S3 and nothing else AWS: no STS, no IMDS, no account id, path-style only.
    endpoints                   = { s3 = "https://s3.teststuff.net" }
    use_path_style              = true
    skip_credentials_validation = true
    skip_region_validation      = true
    skip_requesting_account_id  = true
    skip_metadata_api_check     = true

    # false, DELIBERATELY: this Garage does not enforce conditional writes (docs/tofu-state.md §The
    # locking ruling). Safe only while this root has ONE writer at a time — a human-started session
    # running scripts/forgejo-tf.sh. No automated applier against this root.
    use_lockfile = false
  }
}
