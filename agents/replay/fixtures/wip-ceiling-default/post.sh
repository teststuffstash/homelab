# ── observation point ── not scan code. Print the ceiling the defaults block set, and the verdict
# of the scan's own comparison (`[ "$live" -ge "$REPO_MAX_WIP" ]`) at three and at ten live workers.
echo "REPO_MAX_WIP ${REPO_MAX_WIP}"
for live in 3 10; do
  if [ "$live" -ge "$REPO_MAX_WIP" ]; then echo "live=${live} held (at the ceiling)"; else echo "live=${live} under the ceiling"; fi
done
