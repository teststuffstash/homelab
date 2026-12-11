# The operator identity's public keys on Forgejo: the SSH key git pushes with and the GPG key
# commits to Forgejo remotes are signed with. Public halves are config and live in git (keys/);
# the private halves are the wallet's `forgejo-keys` attachments, written to
# ~/.claude/homelab-forgejo/ by scripts/wallet-files.sh (docs/secrets.md §Forgejo access).
#
# The same SSH key is the management box's operator login
# (mgmt/nixos/hosts/mgmt/keys/operator.pub) and the ci-runner VMs' authorized key
# (ci_runner_ssh_authorized_key, tofu/ci-runner.tf) — a rotation changes all three.
#
# svalabs/forgejo 1.7.0 cannot import either resource ("Resource Import Not Implemented",
# 2026-12-11), and Forgejo refuses a key that is already registered. The two keys that were
# registered by hand (2026-06-18, 2026-10-17) were therefore deleted and re-created by this root on
# 2026-12-11. Every attribute forces replacement, and a replacement destroys first: rotate by
# ADDING a second resource and removing the old one in a later apply, never by editing a key file
# in place (README §The operator's keys).
#
# Providers: the GPG key is registered by the owner itself (default provider). It lands on
# whichever account owns the run token, so creating or deleting it needs
# `FORGEJO_TF_WRITE_USER=1`, which scripts/forgejo-tf.sh grants to the owner `rasmus` only; every
# other run reads it with `read:user`. The SSH key resource names its user and the provider serves that
# through the admin API only ("required scope write:admin", 2026-12-11), so it rides the
# `forgejo.admin` alias like users.tf.

resource "forgejo_ssh_key" "rasmus" {
  provider = forgejo.admin

  user  = "rasmus"
  title = "jail-rasmus"
  key   = trimspace(file("${path.module}/keys/rasmus.ssh.pub"))
}

# Commits verify by the key's e-mail matching the account's verified address. Forgejo's own
# "verified" mark on the key (a signed challenge through the web UI or
# POST /user/gpg_key_verify) is a separate proof of possession; commit verification does not use it.
resource "forgejo_gpg_key" "rasmus" {
  armored_public_key = trimspace(file("${path.module}/keys/rasmus.gpg.asc"))
}
