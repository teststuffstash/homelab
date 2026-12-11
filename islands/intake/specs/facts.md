---
id: IF-FACTS
use-cases: []
---
# Facts — when a facts file can carry a sitting

## Interface — the machine half

| requirement | declared record | proven by |
|---|---|---|
| [INTAKE-FACTS-USABLE](#intake-facts-usable) | `scripts/facts-check.sh` | `rule()`-labelled cases that run the script |
| [INTAKE-FACTS-LISTED](#intake-facts-listed) | `scripts/facts-check.sh`, `scripts/intake-select.sh --list-islands`, `docs/intake/<name>.md` | `rule()`-labelled cases that run the scripts |

## Requirement index

| Requirement | section | Status |
|---|---|---|
| [INTAKE-FACTS-USABLE](#intake-facts-usable) | the check | 🚧 WIP — no evidence publisher for this root (the fifteen cases of the table pass locally against `scripts/facts-check.sh`) |
| [INTAKE-FACTS-LISTED](#intake-facts-listed) | the check | 🚧 WIP — no evidence publisher for this root (`every-listed-island-usable` passes locally against `scripts/facts-check.sh` and `scripts/intake-select.sh`) |

## The check

### INTAKE-FACTS-USABLE

A facts file can carry a sitting when it holds three parts: exactly one line that reads `Body shape: spec` or `Body shape: edit`; a `## Sources` section with a table headed `| question | read | note |` and at least one row whose question cell and read cell are filled; a `## What a ride can do` section with at least one non-blank line. [`scripts/facts-check.sh`](../scripts/facts-check.sh) `<file>` prints one line on stdout per part that is missing and exits 1; for a file that holds all three it prints nothing and exits 0. For the sources part and for the ride part it prints only the first of that part's lines that applies. The lines, in the order they are printed:

- **absent** — `the facts file does not exist (or is empty)`. Printed alone: nothing else is checked.
- **shape** — ``no single `Body shape: spec|edit` line``
- **sources-heading** — ``no `## Sources` heading``
- **sources-table** — `` `## Sources` has no `| question | read | note |` table``
- **sources-row** — `` `## Sources` table has no row``
- **ride-heading** — ``no `## What a ride can do` heading``
- **ride-empty** — `` `## What a ride can do` is empty``

Called with no file it prints the **usage** line `facts-check: usage: facts-check.sh [--sections] <facts file>` on stderr, nothing on stdout, and exits 2.

No `**World:**` line: each row's `file` cell is the whole input.

#### What the check prints

| description | file | printed? | stderr? | exit? |
|---|---|---|---|---|
| complete | whole | — | — | 0 |
| missing-file | no file at the path | absent | — | 1 |
| empty-file | a file of zero bytes | absent | — | 1 |
| no-body-shape | whole, without the shape line | shape | — | 1 |
| two-body-shapes | whole, plus a second line `Body shape: edit` | shape | — | 1 |
| body-shape-unknown-value | whole, its shape line reading `Body shape: prose` | shape | — | 1 |
| no-sources-heading | whole, without the sources part | sources-heading | — | 1 |
| sources-without-table | whole, the sources section holding one prose line and no table | sources-table | — | 1 |
| sources-two-column-header | whole, the table's header, separator and row each without their third cell | sources-table | — | 1 |
| sources-table-without-row | whole, the table holding its header and separator only | sources-row | — | 1 |
| sources-row-read-empty | whole, the one row's read cell empty | sources-row | — | 1 |
| no-ride-heading | whole, without the ride part | ride-heading | — | 1 |
| ride-section-empty | whole, the ride heading followed by no line | ride-empty | — | 1 |
| three-parts-missing | the title line only | shape, sources-heading, ride-heading | — | 1 |
| no-file-argument | no argument given | — | usage | 2 |

Legend: `file` = the file the check is given. `whole` is these lines, a blank line between the parts: the title `# Island facts`; the shape line `Body shape: spec`; the sources part — `## Sources`, then `| question | read | note |`, `|---|---|---|`, `| What the page says | the page | — |`; the ride part — `## What a ride can do`, then `- Recipe: the fix recipe.`. Any other cell names the one difference from `whole`. `printed?` = the named lines on stdout in that order, `—` = nothing. `stderr?` = the named line on stderr, `—` = nothing. `exit?` = the exit status.

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "INTAKE-FACTS-USABLE.md"

</details>

### INTAKE-FACTS-LISTED

Every platform island the scheduled run holds a sitting for has a usable facts file: for each name [`scripts/intake-select.sh --list-islands`](../scripts/intake-select.sh) prints (no `--claims`), `docs/intake/<name>.md` holds the three parts of [INTAKE-FACTS-USABLE](#intake-facts-usable). A stack island's facts file lives in the stack's repo and is not this requirement's.

**World:** the declared records at the commit under test.

#### The listed islands

| description | list | file | printed? | exit? |
|---|---|---|---|---|
| every-listed-island-usable | `--list-islands` exits 0 and prints at least one name | `docs/intake/<name>.md`, for each name printed | — | 0 |

Legend: `list` = what the list command answered at the commit under test; `file`, `printed?`, `exit?` = the facts check's, as in INTAKE-FACTS-USABLE.

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "INTAKE-FACTS-LISTED.md"

</details>
