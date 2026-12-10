from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime
import asyncio
import json
from pathlib import Path

import aiosqlite

from .protocol import MONEY_EVENTS, Reply, allow_ledger_integer_growth, json_text


HISTORY_KEYS = {
    "account_id": "account_id",
    "customer.id": "customer_id",
    "device_id": "device_id",
    "card_id": "card_id",
    "counterparty.account_id": "payee_id",
    "beneficiary.account_id": "beneficiary_id",
}


def event_seconds(event: dict) -> int:
    return int(datetime.fromisoformat(event["ts"]).timestamp())


@dataclass(frozen=True, slots=True)
class Progress:
    last_seq: int
    gap_ms: int
    hold_limit: int


class Database:
    def __init__(self, connection: aiosqlite.Connection):
        self.connection = connection
        self.lock = asyncio.Lock()

    @classmethod
    async def open(cls, path: str | Path) -> "Database":
        allow_ledger_integer_growth()
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        db = await aiosqlite.connect(str(path), isolation_level=None, timeout=0.25)
        try:
            db.row_factory = aiosqlite.Row
            mode = (await db.execute_fetchall("PRAGMA journal_mode=WAL"))[0][0]
            if mode != "wal" and str(path) != ":memory:":
                raise RuntimeError("The configured database could not enable SQLite WAL")
            await db.execute("PRAGMA synchronous=FULL")
            await db.execute("PRAGMA foreign_keys=ON")
            await db.executescript(Path(__file__).with_name("schema.sql").read_text(encoding="utf-8"))
            return cls(db)
        except BaseException:
            await db.close()
            raise

    @asynccontextmanager
    async def session(self, session_id: str, *, write: bool = False, deadline: float | None = None):
        async with asyncio.timeout_at(deadline):
            await self.lock.acquire()
        try:
            store = SessionStore(self.connection, session_id)
            if not write:
                yield store
                return
            try:
                await self.connection.execute("BEGIN IMMEDIATE")
                yield store
                if deadline is not None and asyncio.get_running_loop().time() >= deadline:
                    raise TimeoutError("decision deadline before commit")
                await self.connection.commit()
            except BaseException:
                await self.connection.rollback()
                raise
        finally:
            self.lock.release()

    async def close(self) -> None:
        await self.connection.close()


class SessionStore:
    def __init__(self, connection: aiosqlite.Connection, session_id: str):
        self.db = connection
        self.id = session_id

    async def _one(self, sql: str, *params) -> aiosqlite.Row | None:
        rows = await self.db.execute_fetchall(sql, (self.id, *params))
        return rows[0] if rows else None

    async def inspect(self, event: dict, canonical_payload: str) -> Progress | Reply:
        # The CTE lets every subordinate query bind the session first.
        row = await self._one(
            """WITH current AS (SELECT * FROM sessions WHERE session_id = ?)
               SELECT current.last_seq, current.last_ts, current.ended, current.config_json,
                      events.payload, events.http_status, events.response
               FROM current LEFT JOIN events ON events.session_id = current.session_id AND events.seq = ?""",
            str(event["seq"]),
        )
        if row is None:
            if event["type"] != "SESSION_START":
                return Reply.error(400, "UNKNOWN_SESSION")
            config = event["config"]
            return Progress(0, config["gap_timeout_ms"], config["hold_capacity_per_hour"])
        if row["payload"] is not None:
            if canonical_payload == row["payload"]:
                return Reply(row["http_status"], row["response"])
            return Reply.error(409, "PAYLOAD_MISMATCH")
        last_seq = int(row["last_seq"])
        if event["seq"] <= last_seq or row["ended"]:
            return Reply.error(409, "STALE_SEQ")
        if row["last_ts"] is not None and event_seconds(event) <= row["last_ts"]:
            return Reply.error(400, "INVALID_FIELD")
        if event["type"] in MONEY_EVENTS:
            error = await self._validate_accounts(event)
            if error is not None:
                return error
        config = json.loads(row["config_json"])
        return Progress(last_seq, config["gap_timeout_ms"], config["hold_capacity_per_hour"])

    async def _validate_accounts(self, event: dict) -> Reply | None:
        sender = event["account_id"]
        account = await self.account(sender)
        if account is None:
            return Reply.error(400, "UNKNOWN_ACCOUNT")
        if event.get("rail") == "INTERNAL":
            receiver = event["counterparty"]["account_id"]
            if sender == receiver:
                return Reply.error(400, "INVALID_FIELD")
            if await self.account(receiver) is None:
                return Reply.error(400, "UNKNOWN_ACCOUNT")
        if account["customer_id"] != event["customer"]["id"]:
            return Reply.error(400, "INVALID_FIELD")
        return None

    async def start(self, config: dict) -> None:
        parameters = {
            key: config[key] for key in ("night_start", "night_end", "gap_timeout_ms", "hold_capacity_per_hour")
        }
        await self.db.execute(
            "INSERT INTO sessions (session_id, config_json) VALUES (?, ?)", (self.id, json_text(parameters))
        )
        await self.db.executemany(
            "INSERT INTO accounts (session_id, account_id, customer_id, balance) VALUES (?, ?, ?, ?)",
            [(self.id, row["account_id"], row["customer_id"], str(row["balance"])) for row in config["accounts"]],
        )

    async def install_rules(self, seq: int, compiled: dict) -> None:
        await self.db.execute(
            "INSERT INTO rulesets (session_id, installed_seq, compiled_json) VALUES (?, ?, ?)",
            (self.id, str(seq), json_text(compiled)),
        )
        await self.db.execute("UPDATE sessions SET rules_seq = ? WHERE session_id = ?", (str(seq), self.id))

    async def live_rules(self) -> dict:
        row = await self._one(
            """SELECT compiled_json FROM sessions JOIN rulesets
               ON (sessions.session_id, sessions.rules_seq) = (rulesets.session_id, rulesets.installed_seq)
               WHERE sessions.session_id = ?"""
        )
        if row is None:
            raise RuntimeError("A started night is missing its live ruleset")
        return json.loads(row["compiled_json"])

    async def account(self, account_id: str) -> aiosqlite.Row | None:
        return await self._one(
            "SELECT balance, frozen, customer_id FROM accounts WHERE session_id = ? AND account_id = ?",
            account_id,
        )

    async def set_balance(self, account_id: str, balance: int) -> None:
        await self.db.execute(
            "UPDATE accounts SET balance = ? WHERE session_id = ? AND account_id = ?",
            (str(balance), self.id, account_id),
        )

    async def credit(self, account_id: str, amount: int) -> None:
        account = await self.account(account_id)
        if account is None:
            raise RuntimeError("A ledger credit references a missing account")
        await self.set_balance(account_id, int(account["balance"]) + amount)

    async def freeze(self, account_id: str) -> None:
        await self.db.execute(
            "UPDATE accounts SET frozen = 1 WHERE session_id = ? AND account_id = ?", (self.id, account_id)
        )

    async def used_capacity(self, local_hour: str) -> int:
        row = await self._one("SELECT used FROM hold_usage WHERE session_id = ? AND local_hour = ?", local_hour)
        return row["used"] if row else 0

    async def open_hold(self, seq: int, sender: str, receiver: str | None, amount: int, local_hour: str) -> None:
        await self.db.execute(
            "INSERT INTO holds (session_id, ref_seq, sender, receiver, amount) VALUES (?, ?, ?, ?, ?)",
            (self.id, str(seq), sender, receiver, str(amount)),
        )
        await self.db.execute(
            """INSERT INTO hold_usage (session_id, local_hour, used) VALUES (?, ?, 1)
               ON CONFLICT(session_id, local_hour) DO UPDATE SET used = used + 1""",
            (self.id, local_hour),
        )

    async def hold(self, seq: int) -> aiosqlite.Row | None:
        return await self._one(
            "SELECT sender, receiver, amount FROM holds WHERE session_id = ? AND ref_seq = ? AND resolution IS NULL",
            str(seq),
        )

    async def resolve_hold(self, seq: int, verdict: str) -> None:
        await self.db.execute(
            "UPDATE holds SET resolution = ? WHERE session_id = ? AND ref_seq = ?", (verdict, self.id, str(seq))
        )

    async def transfer_payee(self, seq: int) -> str | None:
        row = await self._one(
            "SELECT payee_id FROM events WHERE session_id = ? AND seq = ? AND event_type = 'TRANSFER'",
            str(seq),
        )
        return row["payee_id"] if row else None

    async def confirm_fraud(self, payee: str) -> None:
        await self.db.execute(
            """INSERT INTO confirmed_fraud (session_id, payee_id) VALUES (?, ?)
               ON CONFLICT(session_id, payee_id) DO NOTHING""",
            (self.id, payee),
        )

    async def is_confirmed_fraud(self, payee: str) -> bool:
        return (
            await self._one("SELECT 1 FROM confirmed_fraud WHERE session_id = ? AND payee_id = ?", payee)
            is not None
        )

    async def prior(
        self,
        key: str,
        value: str,
        event_types: tuple[str, ...],
        start_ts: int | None = None,
        *,
        latest_only: bool = False,
    ) -> list[dict]:
        # The column and the number of placeholders come from the fixed feature registry.
        column = HISTORY_KEYS[key]
        placeholders = ", ".join("?" for _ in event_types)
        query = (
            f"SELECT payload FROM events WHERE session_id = ? AND {column} = ? AND event_type IN ({placeholders})"
        )
        params = [self.id, value, *event_types]
        if start_ts is not None:
            query += " AND happened_at >= ?"
            params.append(start_ts)
        query += " ORDER BY happened_at DESC"
        if latest_only:
            query += " LIMIT 1"
        rows = await self.db.execute_fetchall(query, params)
        return [json.loads(row["payload"]) for row in rows]

    async def record(self, event: dict, payload: str, reply: Reply, previous_seq: int) -> None:
        seq = event["seq"]
        if seq > previous_seq + 1:
            await self.db.execute(
                "INSERT INTO skipped_ranges (session_id, first_seq, last_seq) VALUES (?, ?, ?)",
                (self.id, str(previous_seq + 1), str(seq - 1)),
            )
        timestamp = event_seconds(event)
        await self.db.execute(
            """INSERT INTO events (session_id, seq, happened_at, event_type, account_id, customer_id,
                                   device_id, card_id, payee_id, beneficiary_id, payload, http_status, response)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                self.id,
                str(seq),
                timestamp,
                event["type"],
                event.get("account_id"),
                event.get("customer", {}).get("id"),
                event.get("device_id"),
                event.get("card_id"),
                event.get("counterparty", {}).get("account_id"),
                event.get("beneficiary", {}).get("account_id"),
                payload,
                reply.status,
                reply.body,
            ),
        )
        await self.db.execute(
            "UPDATE sessions SET last_seq = ?, last_ts = ?, ended = ? WHERE session_id = ?",
            (str(seq), timestamp, int(event["type"] == "SESSION_END"), self.id),
        )
