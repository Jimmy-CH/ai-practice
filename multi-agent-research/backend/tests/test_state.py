import pytest

from app.orchestrator.events import EventBus
from app.orchestrator.state import (
    ACTIVE_STATUSES,
    TERMINAL_STATUSES,
    InvalidTransition,
    RunStatus,
    can_transition,
    ensure_transition,
)


def test_happy_path_transitions():
    path = [
        RunStatus.PENDING, RunStatus.PLANNING, RunStatus.AWAITING_OUTLINE,
        RunStatus.RESEARCHING, RunStatus.ANALYZING, RunStatus.WRITING,
        RunStatus.REVIEWING, RunStatus.DONE,
    ]
    for source, target in zip(path, path[1:]):
        assert can_transition(source, target)


def test_outline_can_be_resaved():
    assert can_transition(RunStatus.AWAITING_OUTLINE, RunStatus.AWAITING_OUTLINE)


def test_active_cannot_jump_to_done():
    assert not can_transition(RunStatus.RESEARCHING, RunStatus.DONE)
    with pytest.raises(InvalidTransition):
        ensure_transition(RunStatus.RESEARCHING, RunStatus.DONE)


def test_terminal_is_final():
    for status in TERMINAL_STATUSES:
        for target in RunStatus:
            assert not can_transition(status, target)


def test_active_and_terminal_sets():
    assert RunStatus.PLANNING in ACTIVE_STATUSES
    assert RunStatus.AWAITING_OUTLINE not in ACTIVE_STATUSES
    assert RunStatus.FAILED in TERMINAL_STATUSES


async def test_event_bus_fanout_and_unsubscribe():
    bus = EventBus()
    first = bus.subscribe("run-1")
    second = bus.subscribe("run-1")
    await bus.publish("run-1", "step", {"id": "s1"})
    assert (await first.get()).name == "step"
    assert (await second.get()).data == {"id": "s1"}
    bus.unsubscribe("run-1", first)
    bus.unsubscribe("run-1", second)
    assert bus.subscriber_count("run-1") == 0


async def test_publish_without_subscriber_is_noop():
    await EventBus().publish("nobody", "run", {"status": "done"})
