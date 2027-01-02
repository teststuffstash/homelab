# Glossary — the review island's terms

One definition per term; other pages link here. Platform-wide terms keep their homes in
[`docs/glossary.md`](../../../docs/glossary.md). "Merge commit" is
[the scan's definition](../../scan/specs/glossary.md#merge-commit).

## own verdict

A review by the reviewer the check runs for, in state APPROVED or CHANGES_REQUESTED
([REVIEW-OWN-LIVE](own-verdict.md#review-own-live)).

## content commit

A pull request's newest commit that is not a [merge commit](../../scan/specs/glossary.md#merge-commit). Scan's
pages call it the newest non-merge commit, or the newest content commit
([REVIEW-VERDICT-CONTENT](own-verdict.md#review-verdict-content)).

## stand

An [own verdict](#own-verdict) stands when it judged the content the pull request has now: by its time, by the
commit GitHub shows it on, or by an equal patch.
