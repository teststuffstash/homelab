"""LAUNCH-SWITCH-RIDE-SELECT: the rows of "Whose launcher does a ride get?" and "What does the launch run get?" and
"Which cluster does the launch run talk to?" — one case per row."""

from __future__ import annotations

import allure
import pytest
from ride_support import ARGV, Case, rows, tools

from conftest import rule

IMPL = {r.id: r for r in rows("Whose launcher does a ride get?")}
RUN = {r.id: r for r in rows("What does the launch run get?")}
CLUSTER = {r.id: r for r in rows("Which cluster does the launch run talk to?")}


def _no_recipe(argv: list[str]) -> list[str]:
    i = argv.index("--recipe")
    return argv[:i] + argv[i + 2:]


def _command(*words: str) -> list[str]:
    """The argv with `words` in the place of `--task issue-42 --recipe .agents/fix.yaml`."""
    return [ARGV[0], *words]


IN_PLACE = "in the place of --task issue-42 --recipe .agents/fix.yaml"

# a `ride` cell → (the argv, the environment it changes; None = unset)
RIDES = {
    "—": (ARGV, {}),
    "AGENT_GATEWAY is unset": (ARGV, {"AGENT_GATEWAY": None}),
    "--run x in the place of --recipe .agents/fix.yaml": ([*_no_recipe(ARGV), "--run", "x"], {}),
    "no --recipe": (_no_recipe(ARGV), {}),
    "AGENT_GATEWAY_FALLBACK_EXIT=75": (ARGV, {"AGENT_GATEWAY_FALLBACK_EXIT": "75"}),
    "AGENT_GATEWAY_FALLBACK_EXIT=": (ARGV, {"AGENT_GATEWAY_FALLBACK_EXIT": ""}),
    "AGENT_GATEWAY_CALLER_SA=platform-agents/agentstack-loop": (
        ARGV, {"AGENT_GATEWAY_CALLER_SA": "platform-agents/agentstack-loop"}),
    f"--run x {IN_PLACE}": (_command("--run", "x"), {}),
    f"--task drill-x --run x {IN_PLACE}": (_command("--task", "drill-x", "--run", "x"), {}),
    f"--run ' ' {IN_PLACE}": (_command("--run", " "), {}),
    f"--task retro-r12 --run x {IN_PLACE}, and RETRO_GH_SECRET=retro-git": (
        _command("--task", "retro-r12", "--run", "x"), {"RETRO_GH_SECRET": "retro-git"}),
    f"--task canary-m --run x {IN_PLACE}, and AGENT_GATEWAY_CANARY=m@p": (
        _command("--task", "canary-m", "--run", "x"), {"AGENT_GATEWAY_CANARY": "m@p"}),
}
FLAG = {"unset": None, "empty": "", "0": "0", "1": "1", "no": "no"}


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-SWITCH-RIDE-SELECT"), id=i) for i in IMPL])
def test_whose_launcher(case_id: str, tmp_path) -> None:
    row = IMPL[case_id]
    case = Case(tmp_path)
    case.default_line = row["default line"]
    argv, changes = RIDES[row["ride"]]
    if FLAG[row["flag"]] is not None:
        case.env["LAUNCH_ISLAND_RIDE_FALLBACK"] = FLAG[row["flag"]]
    if row["other flags"] == "both 0":
        case.env.update({"LAUNCH_ISLAND_FALLBACK": "0", "LAUNCH_ISLAND_CARD_FALLBACK": "0"})
    else:
        assert row["other flags"] == "unset"
    for name, value in changes.items():
        if value is None:
            case.env.pop(name)
        else:
            case.env[name] = value
    with allure.step(f"when launch_island_ride_impl; flag {row['flag']}, ride {row['ride']}"):
        run = case.run("launch_island_ride_impl", argv)
    with allure.step(f"then it prints {row['impl?']}"):
        assert run.rc == 0 and run.same
        assert run.stdout == row["impl?"] + "\n", run.stderr


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-SWITCH-RIDE-SELECT"), id=i) for i in RUN])
def test_what_the_launch_run_gets(case_id: str, tmp_path) -> None:
    row = RUN[case_id]
    case = Case(tmp_path)
    case.exit = int(row["run"])
    with allure.step("when launch_island_ride, with a command after it"):
        run = case.run("launch_island_ride", ARGV)
    with allure.step(f"then the launch run gets {row['argv?']}"):
        wanted = row["argv?"].replace("<checkout>", str(run.root)).split(" ")
        assert run.launch_args == ["-m", "launch.launch_run", *wanted]
    with allure.step(f"then the shell ends with {row['rc?']} and writes `after`: {row['after?']}"):
        assert run.rc == int(row["rc?"])
        assert ("after" in run.stdout) == (row["after?"] == "yes")


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-SWITCH-RIDE-SELECT"), id=i) for i in CLUSTER])
def test_which_cluster(case_id: str, tmp_path) -> None:
    row = CLUSTER[case_id]
    case = Case(tmp_path)
    # the row's `/usr/bin:/bin` is the stand-ins' directory and one of tools, its `/c` the throwaway checkout
    stubs, bin_dir, checkout = tmp_path / "stubs", tools(tmp_path / "tools"), tmp_path / "root"
    case.path = f"{stubs}:{bin_dir}"
    case.kubectl_on_path = {"yes": True, "no": False}[row["kubectl"]]
    if {"yes": True, "no": False}[row["file"]]:
        (checkout / "tofu").mkdir(parents=True)
        (checkout / "tofu" / "kubeconfig").write_text("")
    case.env.pop("KUBECONFIG", None)
    if row["KUBECONFIG"] != "unset":
        case.env["KUBECONFIG"] = row["KUBECONFIG"]

    def here(cell: str) -> str:
        return cell.replace("/usr/bin:/bin", case.path).replace("/c/", f"{checkout}/")

    with allure.step("when launch_island_ride"):
        run = case.run("launch_island_ride", ARGV)
    with allure.step(f"then the launch run has KUBECONFIG {row['KUBECONFIG?']} and PATH {row['PATH?']}"):
        assert run.launch_cluster == [here(row["KUBECONFIG?"]), here(row["PATH?"])], run.stderr
