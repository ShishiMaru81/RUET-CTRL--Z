import asyncio
from collections import deque
from dataclasses import dataclass, field
import logging
import sqlite3
from weakref import WeakValueDictionary

from .database import Database
from .ledger import apply_event
from .protocol import Reply, json_text
from .rules import CompilationError, compile_ruleset


logger = logging.getLogger(__name__)
OFFICIAL_GAP_MS = 1500
# Leave time for SQLite commit and transport within the grader's eight-second limit.
PROCESSING_BUDGET_SECONDS = 7.5


@dataclass(eq=False, slots=True)
class Waiter:
    deadline: float


@dataclass
class SessionQueue:
    condition: asyncio.Condition = field(default_factory=asyncio.Condition)
    waiting: dict[int, deque[Waiter]] = field(default_factory=dict)
    last_seq: int = 0
    ended: bool = False


class DecisionService:
    def __init__(self, database: Database):
        self.database = database
        self.queues: WeakValueDictionary[str, SessionQueue] = WeakValueDictionary()
        self.active: set[asyncio.Task[Reply]] = set()

    async def decide(self, event: dict, arrived: float) -> Reply:
        task = asyncio.create_task(self._decide(event, arrived))
        self.active.add(task)
        task.add_done_callback(self.active.discard)
        # A caller may disconnect while SQLite is committing this delivery.
        return await asyncio.shield(task)

    async def _decide(self, event: dict, arrived: float) -> Reply:
        try:
            reply = await self._ordered(event, arrived)
        except TimeoutError:
            logger.warning("Event processing deadline exceeded for %s", event["type"])
            reply = Reply.error(503, "TEMPORARY_UNAVAILABLE")
        except sqlite3.Error as error:
            logger.error(
                "SQLite event transaction failed (%s)", getattr(error, "sqlite_errorname", type(error).__name__)
            )
            reply = Reply.error(503, "TEMPORARY_UNAVAILABLE")
        except Exception:
            logger.exception("Event processing failed")
            reply = Reply.error(500, "INTERNAL_ERROR")
        duration = (asyncio.get_running_loop().time() - arrived) * 1000
        logger.debug("processed kind=%s status=%d duration_ms=%.2f", event["type"], reply.status, duration)
        return reply

    async def _ordered(self, event: dict, arrived: float) -> Reply:
        session_id, seq = event["session_id"], event["seq"]
        deadline = arrived + PROCESSING_BUDGET_SECONDS
        canonical = json_text(event, canonical=True)
        queue = self.queues.get(session_id)
        if queue is None:
            queue = self.queues[session_id] = SessionQueue()

        condition = queue.condition
        async with asyncio.timeout_at(deadline):
            await condition.acquire()
        try:
            async with self.database.session(session_id, deadline=deadline) as store:
                progress = await store.inspect(event, canonical)
            if isinstance(progress, Reply):
                return progress
            queue.last_seq = max(queue.last_seq, progress.last_seq)
            gap_deadline = arrived + min(progress.gap_ms, OFFICIAL_GAP_MS) / 1000
            waiter = Waiter(gap_deadline)
            group = queue.waiting.setdefault(seq, deque())
            group.append(waiter)
            try:
                while True:
                    now = asyncio.get_running_loop().time()
                    if now >= deadline:
                        raise TimeoutError("decision deadline while ordering event")
                    if seq <= queue.last_seq or queue.ended:
                        async with self.database.session(session_id, deadline=deadline) as store:
                            replay = await store.inspect(event, canonical)
                            if isinstance(replay, Reply):
                                return replay
                            raise RuntimeError("The session watermark moved backwards")

                    wake_by = deadline
                    if seq == min(queue.waiting) and group[0] is waiter:
                        oldest_gap = min(entries[0].deadline for entries in queue.waiting.values())
                        if seq == queue.last_seq + 1 or now >= oldest_gap:
                            return await self._persist(queue, event, canonical, deadline)
                        wake_by = min(deadline, oldest_gap)
                    try:
                        async with asyncio.timeout_at(wake_by):
                            await condition.wait()
                    except TimeoutError:
                        pass
            finally:
                group.remove(waiter)
                if not group:
                    del queue.waiting[seq]
                condition.notify_all()
        finally:
            condition.release()

    async def _persist(self, queue: SessionQueue, event: dict, canonical: str, deadline: float) -> Reply:
        async with asyncio.timeout_at(deadline):
            publication = await self._compile(event)
        session_id, seq = event["session_id"], event["seq"]
        async with self.database.session(session_id, write=True, deadline=deadline) as store:
            progress = await store.inspect(event, canonical)
            if isinstance(progress, Reply):
                return progress
            reply = await apply_event(store, event, progress, publication)
            await store.record(event, canonical, reply, progress.last_seq)
        queue.last_seq = seq
        queue.ended = event["type"] == "SESSION_END"
        return reply

    async def _compile(self, event: dict) -> dict | None:
        if event["type"] == "SESSION_START":
            raw = event["config"]["rules"]
        elif event["type"] == "RULES_UPDATE":
            raw = event["rules"]
        else:
            return None
        started = asyncio.get_running_loop().time()
        try:
            compiled = await asyncio.to_thread(compile_ruleset, raw)
        except CompilationError:
            logger.warning("English ruleset compilation failed on %s", event["type"])
            return None
        duration = (asyncio.get_running_loop().time() - started) * 1000
        logger.debug(
            "ruleset compiler=deterministic status=ok rules=%d duration_ms=%.2f", len(compiled["rules"]), duration
        )
        return compiled

    async def drain(self) -> None:
        if self.active:
            await asyncio.gather(*tuple(self.active), return_exceptions=True)
