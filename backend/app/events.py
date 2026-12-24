"""Live updates over Server-Sent Events.

When a user's watchlist changes (from the website or from an AI assistant
using a token), every open tab of that user gets an event and refreshes.
The broker lives in memory, so it covers one server process; with several
processes it would move to Postgres LISTEN/NOTIFY or Redis.
"""
import asyncio
import json
from collections import defaultdict


class Broker:
    def __init__(self) -> None:
        self.loop: asyncio.AbstractEventLoop | None = None
        self._queues: dict[str, set[asyncio.Queue]] = defaultdict(set)

    def start(self) -> None:
        self.loop = asyncio.get_running_loop()

    def subscribe(self, user_id) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=100)
        self._queues[str(user_id)].add(q)
        return q

    def unsubscribe(self, user_id, q: asyncio.Queue) -> None:
        subs = self._queues.get(str(user_id))
        if subs:
            subs.discard(q)
            if not subs:
                self._queues.pop(str(user_id), None)

    def subscriber_count(self, user_id) -> int:
        return len(self._queues.get(str(user_id), ()))

    def publish(self, user_id, event: dict) -> None:
        """Safe to call from request threads (sync endpoints)."""
        if self.loop is None:
            return
        for q in list(self._queues.get(str(user_id), ())):
            self.loop.call_soon_threadsafe(_put, q, event)


def _put(q: asyncio.Queue, event: dict) -> None:
    try:
        q.put_nowait(event)
    except asyncio.QueueFull:
        pass  # a stuck tab misses an event; its next refresh catches up


def sse(event: dict) -> str:
    return f"event: {event['type']}\ndata: {json.dumps(event)}\n\n"


broker = Broker()
