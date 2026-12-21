# reopened-aside-before-floor — the body-edit re-review that posted nothing, on a PR that already
# carries an own standing-aside at the same content commit from BEFORE the body edit (homelab#4703):
# the earlier CHANGES_REQUESTED of 18:00Z and an aside created 18:10Z, both before the row's
# REVIEW_VERDICT_FLOOR (18:30Z). The aside is an earlier session's record, not this one's terminal.
.reviews = [{author: {login: "homelab-reviewer"}, state: "CHANGES_REQUESTED", submittedAt: "2026-08-18T18:00:00Z"}] |
.comments = [{author: {login: "homelab-reviewer"}, createdAt: "2026-08-18T18:10:00Z", body: "STANDING ASIDE: own-verdict-at-head at abc1234d — no verdict; the level-triggered review path re-dispatches when this settles. <!-- standing-aside head=abc1234d pre=own-verdict-at-head -->"}]
