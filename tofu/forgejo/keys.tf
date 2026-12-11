# The operator identity's public keys on Forgejo: the SSH key git pushes with and the GPG key
# commits to Forgejo remotes are signed with. Public halves are config and live in git (keys/);
# the private halves are the wallet's `forgejo-keys` attachments, written to
# ~/.claude/homelab-forgejo/ by scripts/wallet-files.sh (docs/secrets.md §Forgejo access).
#
# The same SSH key is the management box's operator login
# (mgmt/nixos/hosts/mgmt/keys/operator.pub) — rotating it is a change in both places.
#
# svalabs/forgejo 1.7.0 cannot import either resource ("Resource Import Not Implemented",
# 2026-12-11), and Forgejo refuses a key that is already registered. The two keys that were
# registered by hand (2026-06-18, 2026-10-17) were therefore deleted and re-created by this root in
# one step on 2026-12-11. Both attributes force replacement: a changed key file plans as
# destroy + create, which is the rotation.
#
# Providers: the GPG key is registered by the owner itself (default provider; the per-run token
# carries `write:user` for it). The SSH key resource names its user and the provider serves that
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
