"""LAUNCH-CARD-FACTS: the rows of "How an entry's registry is asked" and of "The lines of the entries", each
`image_volumes.py` given the island's registry question, each registry a stand-in server at the address its
variable names, as `card_run.registry_question` takes it.

id = the row's description cell; every input cell is read from the page at collection.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import allure
import pytest

from conftest import rule
from launch.card_reads import ACCEPT
from launch.card_run import LAN_REGISTRY_ENV, REGISTRY_ENV, registry_question
from launch.image_volumes import image_volume_log, image_volume_outcomes
from page import table_under
from volume_registry import VolumeRegistry, nothing_listens, serve

CONTEXT = Path(__file__).resolve().parent.parent / "specs" / "context.md"
ASKED = table_under("How an entry's registry is asked", page=CONTEXT)
LINES = table_under("The lines of the entries", page=CONTEXT)
DIGEST = "sha256:d0e86892e2ded179be6588904a20ed0131ce89669e536f4fddcd6fe990bea3f0"
LAN = "registry.teststuff.net/oracle-fleet/ert-corpus@" + DIGEST
REFERENCES = {"lan": LAN, "ghcr": "ghcr.io/teststuffstash/oracle-fleet/other@" + DIGEST}
GHCR_REPO = "teststuffstash/oracle-fleet/other"
REQUESTS = {
    "lan manifest": ("lan", f"HEAD /v2/oracle-fleet/ert-corpus/manifests/{DIGEST}", None, ACCEPT),
    "ghcr token": ("ghcr", f"GET /token?scope=repository:{GHCR_REPO}:pull", None, None),
    "ghcr manifest": ("ghcr", f"HEAD /v2/{GHCR_REPO}/manifests/{DIGEST}", "Bearer stand-in", ACCEPT),
}


def _outcomes(entries: list, registries: dict[str, str]):
    served = registry_question({REGISTRY_ENV: registries["ghcr"], LAN_REGISTRY_ENV: registries["lan"]})
    return image_volume_outcomes({"imageVolumes": entries}, served)


def _case(row):
    return pytest.param(row, marks=rule("LAUNCH-CARD-FACTS"), id=row.id)


@pytest.mark.parametrize("row", [_case(r) for r in ASKED])
def test_how_an_entrys_registry_is_asked(row) -> None:
    allure.dynamic.title(row.id)
    allure.dynamic.parameter("world", row["world"])
    host, reference = row["reference"], REFERENCES[row["reference"]]
    regs = {name: VolumeRegistry() for name in ("lan", "ghcr")}
    reg = regs[host]
    if row["token"] != "—":
        reg.token = [200 if t == "a token" else int(t) for t in row["token"].split(" then ")]
    answer = row["manifest"]
    if answer not in ("—", "no answer"):
        reg.manifest = [int(a.split(",")[0]) for a in answer.split(" then ")]
        reg.digest = None if answer == "200, no digest header" else DIGEST
    servers = [serve(r) for r in regs.values()]
    try:
        urls = {name: r.url for name, r in regs.items()}
        if answer == "no answer":
            urls[host] = nothing_listens()
        with allure.step(f"when the registry of {row['reference']} answers {row['token']} / {answer}"):
            entries = _outcomes([{"name": "corpus", "reference": reference, "mountPath": "/corpus"}], urls)
    finally:
        for server in servers:
            server.shutdown()
            server.server_close()
    with allure.step(f"then the outcome is {row['outcome?']}"):
        assert [outcome for *_, outcome in entries] == [row["outcome?"]]
    with allure.step(f"then the requests are {row['requests?']}"):
        wanted = [] if row["requests?"] == "none" else [REQUESTS[n] for n in row["requests?"].split(", ")]
        for name, r in regs.items():
            assert r.seen == [(request, bearer, accept if accept else r.seen[i][2])
                              for i, (at, request, bearer, accept) in enumerate(w for w in wanted if w[0] == name)]
        assert sum(len(r.seen) for r in regs.values()) == len(wanted)
    with allure.step(f"then the line is the {row['line?']} one"):
        words = {
            "mounting": f"→ image volume corpus: mounting {reference} at /corpus (read-only, ADR-135)",
            "NOT mounted": f"WARN: image volume 'corpus' NOT mounted — {reference} is not anonymously served (HTTP 200) "
                           "by its registry (dangling digest? private package?); cold ride without it "
                           "(ADR-135 probe-then-mount)",
        }
        assert image_volume_log(entries) == [words[row["line?"]]]


@pytest.mark.parametrize("row", [_case(r) for r in LINES])
def test_the_lines_of_the_entries(row) -> None:
    allure.dynamic.title(row.id)
    allure.dynamic.parameter("world", row["world"])
    lan, ghcr = VolumeRegistry(), VolumeRegistry()
    servers = [serve(lan), serve(ghcr)]
    try:
        given = json.loads(row["image_volumes"].replace('"R"', json.dumps(LAN)))
        with allure.step(f"when the claim gives {row['image_volumes']}"):
            entries = _outcomes(given, {"lan": lan.url, "ghcr": ghcr.url})
    finally:
        for server in servers:
            server.shutdown()
            server.server_close()
    with allure.step(f"then the lines are {row['lines?']}"):
        cell = row["lines?"].replace("\\|", "|")  # the table's own escapes
        wanted = [] if cell == "—" else [re.sub(r"(?<= )R(?= )", LAN, line) for line in cell.split(" then ")]
        assert image_volume_log(entries) == wanted


# Below: a case of no row of the page.


def test_two_entries_of_one_reference_are_one_question() -> None:
    lan = VolumeRegistry()
    server = serve(lan)
    try:
        entries = _outcomes([{"name": "a", "reference": LAN, "mountPath": "/data/a"},
                             {"name": "b", "reference": LAN, "mountPath": "/data/b"}],
                            {"lan": lan.url, "ghcr": nothing_listens()})
    finally:
        server.shutdown()
        server.server_close()
    assert [outcome for *_, outcome in entries] == ["mounted", "mounted"]
    assert len(lan.seen) == 1
