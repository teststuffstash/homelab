set -u
f="$(mktemp)"
# two records with a continuation line, then the re-open's replay of both plus one new record
printf '%s\n' '6,10,100,-;EXT4-fs (vdb): mounted filesystem' ' SUBSYSTEM=block' '3,11,200,-;overlayfs: failed to resolve lowerdir' \
              '6,10,100,-;EXT4-fs (vdb): mounted filesystem' '3,11,200,-;overlayfs: failed to resolve lowerdir' '4,12,300,-;I/O error, dev vdb' \
  | guest_kmsg_reader "$f"
echo "file:"; cat "$f"; rm -f "$f"
