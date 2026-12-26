---
id: IF-ISLANDS
use-cases: []
---
# Islands — which islands get a sitting, and what a name resolves to

## Interface — the machine half

| requirement | declared record | proven by |
|---|---|---|
| [INTAKE-ISLANDS-LIST](#intake-islands-list) | `scripts/intake-select.sh --list-islands` | `rule()`-labelled cases that run the script |
| [INTAKE-ISLANDS-RESOLVE](#intake-islands-resolve) | `scripts/intake-select.sh --resolve` | `rule()`-labelled cases that run the script |
| [INTAKE-ISLANDS-CLAIMS](#intake-islands-claims) | `scripts/intake-select.sh --list-islands`, `--resolve` with `--claims` | `rule()`-labelled cases that run the script |

## Requirement index

| Requirement | section | Status |
|---|---|---|
| [INTAKE-ISLANDS-LIST](#intake-islands-list) | the island list | 🚧 WIP — no evidence publisher for this root (`every-listed-island-has-a-facts-file`, `island-without-facts-file-left-out`, `facts-file-without-a-table-row-lists-nothing`, `reads-the-checkout-only` pass locally against `scripts/intake-select.sh`) |
| [INTAKE-ISLANDS-RESOLVE](#intake-islands-resolve) | the island list | 🚧 WIP — no evidence publisher for this root (`platform-island`, `platform-island-without-facts-file`, `unknown-name`, `stack-name-without-claims` pass locally against `scripts/intake-select.sh`) |
| [INTAKE-ISLANDS-CLAIMS](#intake-islands-claims) | the island list | 🚧 WIP — no evidence publisher for this root (`recorded-claims-list`, `recorded-stack-island`, `platform-stack-declares-no-island`, `claimed-islands-after-the-platform's`, `claims-file-not-a-list`, `stack-island`, `org-from-the-environment`, `repo-without-the-field` pass locally against `scripts/intake-select.sh`) |

## The island list

### INTAKE-ISLANDS-LIST

`intake-select.sh --list-islands` prints the islands the scheduled run holds a sitting for, one name per line on stdout, no name twice, the gateway first: each island of the selector's island table that has a facts file `docs/intake/<island>.md` (unverified by a row — that the island also needs a membership row, and that the names after `gateway` keep the table's order). An island of the table whose facts file is absent is left out and named on stderr — `intake-select: '<island>' has no facts file (docs/intake/<island>.md) — not listed` — because a sitting with no facts would improvise. A facts file whose name the table does not hold lists nothing. The list is read from the checkout alone: no GitHub call, no bucket read, no kube read. Exit 0.

**World:** the declared records at the commit under test. A row whose `tree` cell describes a copy states its whole input in that cell.

#### Which islands are listed

| description | tree | printed? | stderr? | tools called? | exit? |
|---|---|---|---|---|---|
| every-listed-island-has-a-facts-file | the checkout | one name per line, none twice, `gateway` first; each name has `docs/intake/<name>.md` | empty | — | 0 |
| island-without-facts-file-left-out | a copy of the selector alone in an empty tree, plus empty files `docs/intake/gateway.md` and `docs/intake/retro.md` | `gateway`, `retro` | every line is a `not listed` line; one of them names `scan` | — | 0 |
| facts-file-without-a-table-row-lists-nothing | the tree of the row above, plus an empty file `docs/intake/commons.md` | `gateway`, `retro` | every line is a `not listed` line; none names `commons` | — | 0 |
| reads-the-checkout-only | the checkout; `gh`, `kubectl` and `s5cmd` first on PATH, each recording its call and refusing it; no `GH_TOKEN` | one name per line, none twice, `gateway` first; each name has `docs/intake/<name>.md` | empty | none | 0 |

Legend: `tree` = the tree the selector runs in, and what else is set. `printed?` = stdout. `stderr?` = stderr; a `not listed` line is the sentence quoted in the prose with an island's name. `tools called?` = which of the three tools recorded a call, `—` = not observed. `exit?` = the exit status.

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "INTAKE-ISLANDS-LIST.md"

</details>

### INTAKE-ISLANDS-RESOLVE

`intake-select.sh --resolve --island <name>` prints one JSON line `{island, kind, repo, facts}` and exits 0. A name with a row in the island table resolves as the platform's: `island` is the name, `kind` is `platform`, `repo` is `teststuffstash/homelab`, `facts` is `docs/intake/<name>.md` (unverified by a row — that no claims file is read). ⚖ The answer does not say whether the facts file exists — that is the facts check's ([INTAKE-FACTS-USABLE](facts.md#intake-facts-usable)). A name with no row and no `/` prints nothing on stdout, `intake-select: island '<name>' resolves to nothing — no row in the island table, and not a <stack>/<repo> name` on stderr, and exits 2. A name with a `/` is a stack island's; without `--claims` it prints nothing on stdout, `intake-select: island '<name>' is a stack island — it needs --claims <file>` on stderr, and exits 2 — never the platform repo.

**World:** the declared records at the commit under test. A row whose `tree` cell describes a copy states its whole input in that cell.

#### What a name resolves to

| description | tree | name | printed? | stderr? | exit? |
|---|---|---|---|---|---|
| platform-island | the checkout | `router-pair` | `{"island":"router-pair","kind":"platform","repo":"teststuffstash/homelab","facts":"docs/intake/router-pair.md"}` | empty | 0 |
| platform-island-without-facts-file ⚖ | a copy of the selector alone in an empty tree, plus an empty file `docs/intake/gateway.md` | `scan` | `{"island":"scan","kind":"platform","repo":"teststuffstash/homelab","facts":"docs/intake/scan.md"}` | empty | 0 |
| unknown-name ⚖ | the checkout | `nosuch` | — | `intake-select: island 'nosuch' resolves to nothing — no row in the island table, and not a <stack>/<repo> name` | 2 |
| stack-name-without-claims ⚖ | the checkout | `alpha/alpha-app` | — | `intake-select: island 'alpha/alpha-app' is a stack island — it needs --claims <file>` | 2 |

Legend: `tree` = the tree the selector runs in. `name` = the `--island` value; no `--claims` in any row. `printed?` = stdout, `—` = nothing. `stderr?` = stderr. `exit?` = the exit status.

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "INTAKE-ISLANDS-RESOLVE.md"

</details>

### INTAKE-ISLANDS-CLAIMS

A stack island is declared by a stack's AgentStack claim, never by a row of the table: a repo entry with `intake.facts: <path>`. Its name is `<stack>/<repo>` (the claim's `metadata.name` and the repo's `name`). `--list-islands --claims <file>` prints what `--list-islands` prints without `--claims` in the same tree ([INTAKE-ISLANDS-LIST](#intake-islands-list)), then one name per declaring repo, one per line, by stack name then repo name, and exits 0; a repo without the field is absent. Where every declaration's stack name, repo name and facts path are plain, it adds nothing to stderr (unverified by a row — that a declaration whose stack name, repo name or facts path is not plain is left out of the names and named on stderr). A claims file that is not a claims list prints what `--list-islands` prints without `--claims`, then `intake-select: --claims <file> is unreadable or not a claims list` on stderr, and exits 2. `--resolve --island <stack>/<repo> --claims <file>` prints one JSON line `{island, kind, repo, facts}` — `island` is the name, `kind` is `stack`, `repo` is `<org>/<repo>` (the org is the environment's `ORG`, or `teststuffstash` when `ORG` is empty; unverified by a row — the same when `ORG` is unset), `facts` is the claim's path — writes nothing to stderr, and exits 0; a name no claim declares prints nothing on stdout, `intake-select: island '<name>' resolves to nothing — no claim declares repos[].intake.facts under that stack/repo name` on stderr, and exits 2.

> **External:** the shape of the cluster's answer to `kubectl get agentstacks.platform.teststuff.net -o json` — a list whose `items[]` each carry `metadata.name` and `spec.repos[]`, a repo its `name` and, where the stack declares one, `intake.facts`. Observed from a sitting's pod on 2026-12-15: world [`claims-2026-12-15`](worlds/README.md#claims-2026-12-15).

**World:** the declared records at the commit under test — the selector runs in the checkout — and, for the claims file, world `claims-2026-12-15` where the `world` cell names it. ⚖ Elsewhere the claims file is the one the `claims` cell states, in the shape of the recorded answer: that answer holds one declaring repo, so it shows no order between two names, no unreadable file and no `ORG` but the default. The alternative keeps to the recorded world alone and leaves the order, the refusal and `ORG` unproven.

#### Islands a claims file declares

| description | world | claims | env | command | printed? | stderr? | exit? |
|---|---|---|---|---|---|---|---|
| recorded-claims-list | `claims-2026-12-15` | the world's answer | — | `--list-islands --claims` | what `--list-islands` prints without `--claims`, then `oracle/oracle-fleet` | empty | 0 |
| recorded-stack-island | `claims-2026-12-15` | the world's answer | `ORG=` | `--resolve --island oracle/oracle-fleet --claims` | `{"island":"oracle/oracle-fleet","kind":"stack","repo":"teststuffstash/oracle-fleet","facts":"docs/intake.md"}` | empty | 0 |
| platform-stack-declares-no-island | `claims-2026-12-15` | the world's answer | — | `--resolve --island platform/homelab --claims` | — | `intake-select: island 'platform/homelab' resolves to nothing — no claim declares repos[].intake.facts under that stack/repo name` | 2 |
| claimed-islands-after-the-platform's | — | `alpha-beta` | — | `--list-islands --claims` | what `--list-islands` prints without `--claims`, then `alpha/alpha-app`, `beta/beta-svc`, `beta/beta-web` | empty | 0 |
| claims-file-not-a-list ⚖ | — | a file holding the one line `not json` | — | `--list-islands --claims` | what `--list-islands` prints without `--claims` | `intake-select: --claims <file> is unreadable or not a claims list` | 2 |
| stack-island | — | `alpha-beta` | `ORG=` | `--resolve --island alpha/alpha-app --claims` | `{"island":"alpha/alpha-app","kind":"stack","repo":"teststuffstash/alpha-app","facts":"docs/intake.md"}` | empty | 0 |
| org-from-the-environment ⚖ | — | `alpha-beta` | `ORG=otherorg` | `--resolve --island beta/beta-svc --claims` | `{"island":"beta/beta-svc","kind":"stack","repo":"otherorg/beta-svc","facts":"docs/intake/facts.md"}` | empty | 0 |
| repo-without-the-field | — | `alpha-beta` | — | `--resolve --island alpha/alpha-iac --claims` | — | `intake-select: island 'alpha/alpha-iac' resolves to nothing — no claim declares repos[].intake.facts under that stack/repo name` | 2 |

Legend: `world` = the recorded claims answer the row's claims file is, `—` = none: the `claims` cell states the file. `claims` = what the claims file holds. `the world's answer` = the `response.body` of the world's file, written whole. `alpha-beta` = a claims list in the shape of that answer — `{"apiVersion":"v1","kind":"List","items":[…]}`, an item `{"metadata":{"name":<stack>},"spec":{"repos":[…]}}`, a repo `{"name":<repo>}` with `"intake":{"facts":<path>}` where it declares — holding, in this order, stack `beta` with the repos `beta-web` (`intake.facts` `docs/intake.md`) and `beta-svc` (`docs/intake/facts.md`), then stack `alpha` with the repos `alpha-iac` (no `intake`) and `alpha-app` (`docs/intake.md`). `env` = an environment variable set for the call: `ORG=` = `ORG` set to the empty string, `—` = none set (no cell of such a row holds the org). `command` = the selector's arguments, run in the checkout, the claims file's path after `--claims`; `<file>` in a `stderr?` cell is that path. `printed?` = stdout, `—` = nothing. `stderr?` = stderr, `empty` = nothing. `exit?` = the exit status.

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "INTAKE-ISLANDS-CLAIMS.md"

</details>
