import asyncio
from contextlib import asynccontextmanager
from os import environ
from pathlib import Path

from fastapi import FastAPI, Request, Response

from .database import Database
from .protocol import Reply
from .service import DecisionService
from .validation import RequestError, parse_event


MAX_BODY_BYTES = 8 * 1024 * 1024


def create_app(db_path: str | Path | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(application: FastAPI):
        path = db_path if db_path is not None else environ.get("NIGHTWATCH_DB_PATH", "data/nightwatch.db")
        database = await Database.open(path)
        application.state.decisions = DecisionService(database)
        try:
            yield
        finally:
            await application.state.decisions.drain()
            await database.close()

    application = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    @application.get("/health")
    async def health():
        return {"status": "ok"}

    @application.post("/decide")
    async def decide(request: Request) -> Response:
        arrived = asyncio.get_running_loop().time()
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > MAX_BODY_BYTES:
                return _response(Reply.error(400, "INVALID_FIELD"))
            body.extend(chunk)
        try:
            event = parse_event(bytes(body))
        except RequestError as error:
            return _response(Reply.error(400, error.code))
        return _response(await request.app.state.decisions.decide(event, arrived))

    return application


def _response(reply: Reply) -> Response:
    return Response(reply.body, status_code=reply.status, media_type="application/json")


app = create_app()
