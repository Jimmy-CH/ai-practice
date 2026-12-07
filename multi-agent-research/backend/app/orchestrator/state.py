from enum import StrEnum


class RunStatus(StrEnum):
    PENDING = "pending"
    PLANNING = "planning"
    AWAITING_OUTLINE = "awaiting_outline"
    RESEARCHING = "researching"
    ANALYZING = "analyzing"
    WRITING = "writing"
    REVIEWING = "reviewing"
    DONE = "done"
    FAILED = "failed"
    CANCELLED = "cancelled"


ACTIVE_STATUSES = frozenset(
    {
        RunStatus.PLANNING,
        RunStatus.RESEARCHING,
        RunStatus.ANALYZING,
        RunStatus.WRITING,
        RunStatus.REVIEWING,
    }
)

TERMINAL_STATUSES = frozenset({RunStatus.DONE, RunStatus.FAILED, RunStatus.CANCELLED})

_TRANSITIONS: dict[RunStatus, frozenset[RunStatus]] = {
    RunStatus.PENDING: frozenset({RunStatus.PLANNING}),
    RunStatus.PLANNING: frozenset({RunStatus.AWAITING_OUTLINE, RunStatus.FAILED, RunStatus.CANCELLED}),
    RunStatus.AWAITING_OUTLINE: frozenset(
        {RunStatus.AWAITING_OUTLINE, RunStatus.RESEARCHING, RunStatus.CANCELLED}
    ),
    RunStatus.RESEARCHING: frozenset({RunStatus.ANALYZING, RunStatus.FAILED, RunStatus.CANCELLED}),
    RunStatus.ANALYZING: frozenset({RunStatus.WRITING, RunStatus.FAILED, RunStatus.CANCELLED}),
    RunStatus.WRITING: frozenset({RunStatus.REVIEWING, RunStatus.FAILED, RunStatus.CANCELLED}),
    RunStatus.REVIEWING: frozenset({RunStatus.DONE, RunStatus.FAILED, RunStatus.CANCELLED}),
    RunStatus.DONE: frozenset(),
    RunStatus.FAILED: frozenset(),
    RunStatus.CANCELLED: frozenset(),
}


class InvalidTransition(RuntimeError):
    pass


def can_transition(source: RunStatus, target: RunStatus) -> bool:
    return target in _TRANSITIONS.get(source, frozenset())


def ensure_transition(source: RunStatus, target: RunStatus) -> None:
    if not can_transition(source, target):
        raise InvalidTransition(f"不允许的状态转移：{source} -> {target}")
