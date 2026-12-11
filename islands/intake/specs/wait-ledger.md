---
id: IF-WAIT-LEDGER
use-cases: []
---
# Wait ledger — which rule lines the waits point at

The wait ledger ([`scripts/intake-wait-ledger.py`](../scripts/intake-wait-ledger.py)) tallies the wait
records a sitting writes ([`rules/intake-wait.md`](../rules/intake-wait.md)): it files each record
under the rule line it points at and says which lines have been pointed at often enough. The page
describes the script as it runs.

## Interface — the machine half

| requirement | interface | proven by |
|---|---|---|
| [INTAKE-WAIT-LEDGER-KEY](#intake-wait-ledger-key) | `scripts/intake-wait-ledger.py --records <file> --json` | `rule()`-labelled cases that run the script |
| [INTAKE-WAIT-LEDGER-BAR](#intake-wait-ledger-bar) | `scripts/intake-wait-ledger.py --records <file> --json` | `rule()`-labelled cases that run the script |

## Requirement index

| Requirement | section | Status |
|---|---|---|
| [INTAKE-WAIT-LEDGER-KEY](#intake-wait-ledger-key) | the tally | 🚧 WIP — no evidence publisher for this root (`plain-line`, `retyped-without-markdown`, `path-before-the-move`, `mark-separates-keys`, `list-dash-is-a-word` pass locally against `scripts/intake-wait-ledger.py`) |
| [INTAKE-WAIT-LEDGER-BAR](#intake-wait-ledger-bar) | the tally | 🚧 WIP — no evidence publisher for this root (`two-parkings-of-one-item`, `two-items-reach-the-bar`, `bar-of-one`, `other-writer-counted-apart`, `same-wait-id-later-wins`, `unsure-never-toward-the-bar`, `unknown-class-is-invalid` pass locally against `scripts/intake-wait-ledger.py`) |

## The tally

### INTAKE-WAIT-LEDGER-KEY

A wait record names the rule lines its wait points at, each as `{file, mark, words}`: the rules file, `caused` (the line that produced the wait) or `missing` (the line a missing one would follow), and the line's text. The ledger files a record under the key `<file>|<mark>|<words>` of each rule line it names (unverified by a row — a record naming two lines), where `<words>` is the line's first eight words, lower-cased, with markdown marks and punctuation removed. A hyphen, `§`, `/`, `.`, `:`, `=` or `+` inside a word stays (`ADR-164` is the word `adr-164`); a `.`, `:`, `,` or `;` at a word's end is cut; a dash `—` standing alone is dropped and is not one of the eight. ⚖ A list line's leading `-` stays as a word and is one of the eight. Two records that name the same line share a key however the line was re-typed (unverified by a row — that the line's number plays no part: a record carries none). A rules file named by its path before the move, `gateway/intake.md`, reads as `islands/intake/rules/intake.md` (unverified by a row — the other `gateway/intake*.md` names).

No `**World:**` line: each row's cells, read through the Legend, are the whole input — the records file's text.

#### The key of a rule line

| description | file | mark | words | key? |
|---|---|---|---|---|
| plain-line | `islands/intake/rules/intake.md` | `caused` | `3. **Does it need the operator?** (ADR-164) Only for an entry` | `islands/intake/rules/intake.md\|caused\|3 does it need the operator adr-164 only` |
| retyped-without-markdown | `islands/intake/rules/intake.md` | `caused` | `3. Does it need the operator? ADR-164 only for an entry of this closed list` | `islands/intake/rules/intake.md\|caused\|3 does it need the operator adr-164 only` |
| path-before-the-move | `gateway/intake.md` | `caused` | `3. **Does it need the operator?** (ADR-164) Only for an entry` | `islands/intake/rules/intake.md\|caused\|3 does it need the operator adr-164 only` |
| mark-separates-keys | `islands/intake/rules/intake.md` | `missing` | `3. **Does it need the operator?** (ADR-164) Only for an entry` | `islands/intake/rules/intake.md\|missing\|3 does it need the operator adr-164 only` |
| list-dash-is-a-word ⚖ | `islands/intake/rules/intake.md` | `missing` | `- **(a) access or money** — a credential or login the island` | `islands/intake/rules/intake.md\|missing\|- a access or money a credential or` |

Legend: each row is one record: `wait` `teststuffstash/homelab#1@2026-11-01T00:00:00Z/released`, `item` `teststuffstash/homelab#1`, `class` `R`, `writer` `intake`, and `rules` holding the one rule line the `file`, `mark` and `words` cells give. The ledger is run without `--bar`. `key?` = the `key` of the one entry the ledger prints.

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "INTAKE-WAIT-LEDGER-KEY.md"

</details>

### INTAKE-WAIT-LEDGER-BAR

The ledger counts the records intake wrote (`writer` `intake`; unverified by a row — a record that names no writer counts as intake's); a record another writer wrote — a ride's stop, a reviewer — is counted apart and never under a key. ⚖ A record repeated under the same `wait` id counts once, the later one winning. Under each key the ledger lists the items behind its records, and apart from them the items with a record of class `R` or `O` (a wait the rules did not make necessary). A key is at the bar when that second list holds at least `--bar` items (unverified by a row — the default, 2, when `--bar` is not given): two parking comments of one item are one item, and a record of class `H` or `U` adds its item to the key but never toward the bar. ⚖ A record whose class is none of `H`, `R`, `O`, `U` is counted as invalid and nowhere else.

No `**World:**` line: each row's cells, read through the Legend, are the whole input — the records file's text.

#### Which keys reach the bar

| description | records | bar | counted? | other? | invalid? | items? | false_items? | at_bar? |
|---|---|---|---|---|---|---|---|---|
| two-parkings-of-one-item | #1 R; #1 R parked a day later; #2 H | 2 | 3 | 0 | 0 | #1, #2 | #1 | no |
| two-items-reach-the-bar | #1 R; #1 R parked a day later; #2 H; #4 O | 2 | 4 | 0 | 0 | #1, #2, #4 | #1, #4 | yes |
| bar-of-one | #1 R; #1 R parked a day later; #2 H | 1 | 3 | 0 | 0 | #1, #2 | #1 | yes |
| other-writer-counted-apart | #1 R; #3 R written by `lane` | 2 | 1 | 1 | 0 | #1 | #1 | no |
| same-wait-id-later-wins ⚖ | #1 R; then the same `wait` id again as H | 2 | 1 | 0 | 0 | #1 | — | no |
| unsure-never-toward-the-bar | #1 R; #5 U | 2 | 2 | 0 | 0 | #1, #5 | #1 | no |
| unknown-class-is-invalid ⚖ | #1 R; #7 of class `Z` | 2 | 1 | 0 | 1 | #1 | #1 | no |

Legend: `records` = the records given, in order, separated by `;`. `#n C` is a record with `item` `teststuffstash/homelab#n`, `class` `C`, `writer` `intake` unless the cell names another, `wait` `teststuffstash/homelab#n@2026-11-0nT00:00:00Z/released`, and `rules` holding one rule line: file `islands/intake/rules/intake.md`, mark `caused`, words `3. **Does it need the operator?** (ADR-164) Only for an entry`. "Parked a day later" is a second record of the same item whose `wait` carries the next day's date. `bar` = the `--bar` value. `counted?` = intake-written records counted; `other?` = records of other writers; `invalid?` = invalid records; `items?` / `false_items?` = the items listed under the one key, all of them / those with an `R` or `O` record (`—` = none); `at_bar?` = whether that key is at the bar.

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "INTAKE-WAIT-LEDGER-BAR.md"

</details>
