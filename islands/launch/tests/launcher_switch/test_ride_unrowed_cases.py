"""What LAUNCH-SWITCH-RIDE-SHADOW's page lists as having no row — no case here carries a `rule()` label."""

from __future__ import annotations

import json

import pytest
from ride_support import ARGV, GW, RECIPE, Case, agent, kubectl_stub, planned, pod, tools, with_command

from launch.launcher_compare import _words, sides


def _pair(change_old=None, change_new=None):
    old, new = pod(), pod()
    for manifest, change in ((old, change_old), (new, change_new)):
        if change:
            change(manifest)
    return old, new


def _fact(name: str, old: dict, new: dict) -> tuple[bool, bool]:
    """(counted, ruled)"""
    a, b, ruled = sides(old, new, "")[name]
    return a != b, ruled


def _env(name: str, value: str):
    return lambda m: agent(m)["env"].append({"name": name, "value": value})


CONFIG = "/tmp/opencode-session.json"


def test_the_rail_label_is_ruled_on_the_old_side() -> None:
    old, new = _pair(lambda m: m["metadata"]["labels"].update({"homelab.teststuff.net/rail": "opencode-go"}))
    assert _fact("labels", old, new) == (False, True)
    assert _fact("labels", new, old) == (True, False)


def test_the_key_hash_is_ruled_on_the_old_side() -> None:
    old, new = _pair(_env("OPENROUTER_KEY_HASH", "h"))
    assert _fact("env", old, new) == (False, True)
    assert _fact("env", new, old) == (True, False)


def test_the_config_variable_is_ruled_when_the_island_s_command_holds_its_value() -> None:
    old, new = _pair(_env("OPENCODE_CONFIG", CONFIG))
    assert _fact("env", old, new) == (True, False), "the island's command does not hold it"
    new = with_command(new, head=f"OPENCODE_CONFIG={CONFIG} ")
    assert _fact("env", old, new) == (False, True)
    assert _fact("command", old, new) == (False, True)


def test_blanks_at_a_recipe_line_s_end_are_ruled() -> None:
    old, new = pod(), with_command(pod(), recipe=RECIPE.replace("a card line\n", "a card line   \n"))
    assert _fact("files", old, new) == (False, True)


def test_the_order_of_a_list_is_no_difference() -> None:
    old, new = _pair(_env("X", "1"), _env("X", "1"))
    agent(new)["env"].reverse()
    assert _fact("env", old, new) == (False, False)


@pytest.mark.parametrize("one, other", [
    ("x=master", "x='master'"), ("x=goal/1-x", 'x="goal/1-x"'), ("echo ab", "echo a\\b"), ("echo 'a;b'", 'echo "a;b"'),
    ("echo '$x'", "echo \\$x"), ("a \\\nb", "a b"),
])
def test_quoting_that_changes_nothing_is_no_difference(one: str, other: str) -> None:
    assert _words(one) == _words(other)


@pytest.mark.parametrize("one, other", [
    ("echo $x", "echo '$x'"), ('echo "$x"', "echo '$x'"), ('echo "$x"', "echo $x"), ('echo "`id`"', "echo '`id`'"),
    ("echo $ab", "echo $a'b'"), ("a ; b", "a ';' b"), ("a && b", 'a "&&" b'), ("ls *", "ls '*'"), ("ls ~", "ls '~'"),
    ("A=1 x", "'A=1' x"), ("A=1 x", "'A'=1 x"), ("if a", "'if' a"), ("echo 2>f", "echo '2'>f"), ("a # b", "a '#' b"),
    ('echo "$(echo "a  b")"', 'echo "$(echo "a b")"'), ("cat <<E\n$x\nE", "cat <<'E'\n$x\nE"),
])
def test_quoting_that_changes_what_the_shell_does_is_a_difference(one: str, other: str) -> None:
    assert _words(one) != _words(other)


def test_placement_is_counted() -> None:
    old, new = _pair(lambda m: m["spec"].update({"runtimeClassName": "kata"}))
    assert _fact("placement", old, new) == (True, False)
    assert _fact("other", old, new) == (False, False)


def test_another_switch_value_leaves_the_shadow_on_and_a_dispatch_may_have_no_task(tmp_path) -> None:
    case = Case(tmp_path)
    case.preset = dict(GW)
    case.env["LAUNCH_ISLAND_RIDE_SHADOW"] = "1"
    case.plan_records = planned(pod())
    (tmp_path / "old.yaml").write_text(json.dumps(pod()), encoding="utf-8")
    argv = [word for word in ARGV if word not in ("--task", "issue-42")]
    run = case.run("launch_island_ride_shadow", ["pod", str(tmp_path / "old.yaml"), *argv])
    assert run.stderr == "launch-shadow: ride repo=homelab task=none result=match\n"


def test_the_shadow_s_runs_talk_to_the_old_launcher_s_cluster_and_the_caller_keeps_its_own(tmp_path) -> None:
    case = Case(tmp_path)
    case.preset = dict(GW)
    case.plan_records = planned(pod())
    (tmp_path / "old.yaml").write_text(json.dumps(pod()), encoding="utf-8")
    stubs, bin_dir, checkout = tmp_path / "stubs", tools(tmp_path / "tools"), tmp_path / "root"
    case.path = f"{stubs}:{bin_dir}"
    case.kubectl_on_path = False
    case.env.pop("KUBECONFIG", None)
    profile = checkout / ".devbox" / "nix" / "profile" / "default" / "bin"
    profile.mkdir(parents=True)
    kubectl_stub(profile)
    (checkout / "tofu").mkdir()
    (checkout / "tofu" / "kubeconfig").write_text("")
    run = case.run("launch_island_ride_shadow", ["pod", str(tmp_path / "old.yaml"), *ARGV])
    wanted = [str(checkout / "tofu" / "kubeconfig"), f"{case.path}:{profile}"]
    assert run.stderr == "launch-shadow: ride repo=homelab task=issue-42 result=match\n"
    assert run.plan_cluster == wanted
    assert run.kubectl_cluster == wanted
    assert run.same, "the caller's KUBECONFIG and PATH, with the rest of its shell"
