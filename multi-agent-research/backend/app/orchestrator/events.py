import asyncio
from collections import defaultdict
from dataclasses import dataclass


@dataclass(frozen=True)
class Event:
    name: str
    data: dict


class EventBus:
    def __init__(self):
        self._subscribers: dict[str, set[asyncio.Queue[Event]]] = defaultdict(set)

    def subscribe(self, run_id: str) -> asyncio.Queue[Event]:
        queue: asyncio.Queue[Event] = asyncio.Queue()
        self._subscribers[run_id].add(queue)
        return queue

    def unsubscribe(self, run_id: str, queue: asyncio.Queue[Event]) -> None:
        self._subscribers[run_id].discard(queue)
        if not self._subscribers[run_id]:
            self._subscribers.pop(run_id, None)

    async def publish(self, run_id: str, name: str, data: dict) -> None:
        event = Event(name=name, data=data)
        for queue in list(self._subscribers.get(run_id, ())):
            queue.put_nowait(event)

    def subscriber_count(self, run_id: str) -> int:
        return len(self._subscribers.get(run_id, ()))
