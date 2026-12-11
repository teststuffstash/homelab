# Auth = FORGEJO_HOST + FORGEJO_API_TOKEN from the environment, set by scripts/forgejo-tf.sh
# (`devbox run forgejo-tofu plan`): a per-run token minted for the owner identity and revoked on
# exit. Never a token in tfvars or git.
provider "forgejo" {}
