import asyncio
from contextlib import contextmanager
import os
from pathlib import Path
import socket
import subprocess
import sys
import time

import httpx
import pytest

from .support import api, credit, event, ruleset, send, start, transfer


ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def anyio_backend():
    return "asyncio"


def _free_port() -> int:
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


@contextmanager
def _server(db_path: Path, port: int):
    env = os.environ | {"NIGHTWATCH_DB_PATH": str(db_path), "PYTHONUNBUFFERED": "1"}
    path = db_path.parent / f"uvicorn-{time.monotonic_ns()}.log"
    with path.open("w+", encoding="utf-8") as log:
        server = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)],
            env=env,
            cwd=ROOT,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        try:
            timeout = httpx.Timeout(8, connect=0.25)
            with httpx.Client(base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=timeout) as client:
                attempts_end = time.monotonic() + 12
                while time.monotonic() < attempts_end and server.poll() is None:
                    try:
                        response = client.get("/health")
                        if response.status_code == 200 and response.json() == {"status": "ok"}:
                            break
                    except (httpx.ConnectError, httpx.ConnectTimeout):
                        pass
                    time.sleep(0.025)
                else:
                    log.seek(0)
                    pytest.fail(f"Uvicorn did not become ready.\n{log.read()}")
                yield client, server
        finally:
            if server.poll() is None:
                server.kill()
            server.wait(timeout=5)


def test_committed_http_reply_survives_forced_process_kill(tmp_path):
    database = tmp_path / "persistent.db"
    port = _free_port()
    debit = transfer(2, 30, rail="INTERNAL", receiver="A-2")
    with _server(database, port) as (client, first):
        assert client.post("/decide", json=start()).status_code == 200
        response = client.post("/decide", json=debit)
        assert response.status_code == 200
        assert response.json()["balance_after"] == 70
        cached_body = response.content
        first.kill()
        assert first.wait(timeout=5) != 0
    with _server(database, port) as (client, second):
        assert second.pid != first.pid
        replay = client.post("/decide", json=debit)
        assert (replay.status_code, replay.content) == (200, cached_body)
        assert client.post("/decide", json=credit(3, 1)).json()["balance_after"] == 71
        assert client.post("/decide", json=credit(4, 1, account="A-2")).json()["balance_after"] == 38


def test_forced_kill_before_commit_rolls_back_ledger_and_receipt(tmp_path):
    database = tmp_path / "uncommitted.db"
    port = _free_port()
    with _server(database, port) as (client, _):
        assert client.post("/decide", json=start()).status_code == 200

    child_code = """
import asyncio
from pathlib import Path
import sys
from app.database import Database
from app.ledger import apply_event
from app.protocol import json_text
from tests.support import transfer

async def main():
    database = await Database.open(sys.argv[1])
    debit = transfer(2, 30, rail="INTERNAL", receiver="A-2")
    canonical = json_text(debit, canonical=True)
    async with database.session("s", write=True) as store:
        progress = await store.inspect(debit, canonical)
        result = await apply_event(store, debit, progress, None)
        assert result.status == 200
        await store.record(debit, canonical, result, progress.last_seq)
        Path(sys.argv[2]).touch()
        await asyncio.Event().wait()

asyncio.run(main())
"""
    marker = tmp_path / "write-complete"
    process = subprocess.Popen([sys.executable, "-c", child_code, str(database), str(marker)], cwd=ROOT)
    try:
        limit = time.monotonic() + 12
        while not marker.exists() and time.monotonic() < limit and process.poll() is None:
            time.sleep(0.025)
        assert marker.exists(), "child did not reach the uncommitted event receipt"
    finally:
        if process.poll() is None:
            process.kill()
        process.wait(timeout=5)
    with _server(database, port) as (client, _):
        # The same sequence with a different amount proves the uncommitted receipt also rolled back.
        response = client.post("/decide", json=transfer(2, 8, rail="INTERNAL", receiver="A-2"))
        assert response.status_code == 200 and response.json()["balance_after"] == 92
        assert client.post("/decide", json=credit(3, 1, account="A-2")).json()["balance_after"] == 16


@pytest.mark.anyio
async def test_cancelled_waiter_can_commit_once_and_replay(tmp_path):
    async with api(tmp_path / "cancellation.db") as client:
        await send(client, start())
        payment = transfer(3, 25)
        delivery = asyncio.create_task(send(client, payment))
        await asyncio.sleep(0.05)
        assert not delivery.done()
        delivery.cancel()
        with pytest.raises(asyncio.CancelledError):
            await delivery
        usage = await send(client, event(2, "RULES_UPDATE", rules=ruleset(version="v2")))
        assert usage["decision"] == "ACK"
        assert (await send(client, payment))["balance_after"] == 75
        assert (await send(client, credit(4, 1)))["balance_after"] == 76
