"""Structural checks on template.yaml that cfn-lint cannot make on its own."""

from pathlib import Path

import pytest
import yaml

TEMPLATE = Path(__file__).resolve().parent.parent / "template.yaml"


class CfnLoader(yaml.SafeLoader):
    pass


def _tag(loader, _suffix, node):
    if isinstance(node, yaml.ScalarNode):
        return loader.construct_scalar(node)
    if isinstance(node, yaml.SequenceNode):
        return loader.construct_sequence(node)
    return loader.construct_mapping(node)


CfnLoader.add_multi_constructor("!", _tag)


@pytest.fixture(scope="module")
def template():
    return yaml.load(TEMPLATE.read_text(), Loader=CfnLoader)


@pytest.fixture(scope="module")
def states(template):
    return template["Resources"]["ResearchStateMachine"]["Properties"]["Definition"]["States"]


def test_every_state_is_reachable_and_every_transition_exists(states) -> None:
    targets = set()
    for state in states.values():
        if "Next" in state:
            targets.add(state["Next"])
        for catcher in state.get("Catch", []):
            targets.add(catcher["Next"])
    assert targets <= set(states)
    assert set(states) - targets == {"CreateRunAndWait"}


def test_waiting_state_uses_the_callback_pattern(states) -> None:
    wait = states["CreateRunAndWait"]
    assert wait["Resource"].endswith("lambda:invoke.waitForTaskToken")
    assert wait["Parameters"]["Payload"]["task_token.$"] == "$$.Task.Token"
    assert wait["Catch"][0]["ErrorEquals"] == ["States.Timeout"]
    assert wait["Catch"][0]["Next"] == "Reconcile"


def test_handlers_exist(template) -> None:
    import importlib

    for resource in template["Resources"].values():
        if resource["Type"] != "AWS::Serverless::Function":
            continue
        module_name, _, function_name = resource["Properties"]["Handler"].rpartition(".")
        assert callable(getattr(importlib.import_module(module_name), function_name))


def test_reconcile_retries_the_error_reconcile_raises(states) -> None:
    from app.workflow import StillRunning

    assert states["Reconcile"]["Retry"][0]["ErrorEquals"] == [StillRunning.__name__]
