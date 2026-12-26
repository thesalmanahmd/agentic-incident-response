"""Knowledge Studio: a local web page for documents, questions, logs and reports."""

import os
import threading
from importlib import resources

from fastapi import Depends, FastAPI, Header, HTTPException, UploadFile
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import assistant, report
from .agent import Agent, Denied
from .cli import default_state
from .knowledge import BadFile, Knowledge

LIMIT = 25 * 1024 * 1024
DATA = resources.files(__package__).joinpath("data")


def from_the_page(x_studio: str = Header(default="")) -> None:
    """Browsers do not let other websites send this header, so they cannot use the API."""
    if x_studio != "1":
        raise HTTPException(403, "missing X-Studio header")


async def content(file: UploadFile) -> bytes:
    data = await file.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise HTTPException(413, f"{file.filename}: larger than 25 MB")
    return data


class Question(BaseModel):
    question: str = Field(min_length=3, max_length=500)


class Target(BaseModel):
    service: str


def create_app(knowledge: Knowledge | None = None, model=assistant.ask_model) -> FastAPI:
    app = FastAPI(title="Knowledge Studio", dependencies=[], docs_url=None, redoc_url=None)
    hosts = os.environ.get("STUDIO_HOSTS", "127.0.0.1,localhost,testserver").split(",")
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts)
    lock = threading.Lock()
    store = {"knowledge": knowledge}
    guard = [Depends(from_the_page)]

    def base() -> Knowledge:
        with lock:
            if store["knowledge"] is None:
                store["knowledge"] = Knowledge()
            return store["knowledge"]

    def analyse(name: str, data: bytes) -> dict:
        try:
            return report.build(name, data.decode("utf-8", errors="replace"), base(), model)
        except ValueError as error:
            raise HTTPException(422, f"{name}: {error}") from error

    def load(files: list[tuple[str, bytes]]) -> dict:
        added, failed = {}, []
        for name, data in files:
            try:
                added[name] = base().add(name, data)
            except BadFile as error:
                failed.append(str(error))
        return {"added": added, "failed": failed, "files": base().files()}

    @app.get("/", response_class=HTMLResponse)
    def page() -> str:
        return DATA.joinpath("studio.html").read_text(encoding="utf-8")

    @app.get("/api/files", dependencies=guard)
    def files() -> dict:
        return base().files()

    @app.post("/api/files", dependencies=guard)
    async def upload(files: list[UploadFile]) -> dict:
        from starlette.concurrency import run_in_threadpool

        return await run_in_threadpool(
            load, [(file.filename or "file", await content(file)) for file in files]
        )

    @app.delete("/api/files/{name}", dependencies=guard)
    def delete(name: str) -> dict:
        base().remove(name)
        return base().files()

    @app.post("/api/samples", dependencies=guard)
    def samples() -> dict:
        folder = DATA.joinpath("samples")
        books = [*DATA.joinpath("runbooks").iterdir(), folder.joinpath("postgres-memory-guide.pdf")]
        return load([(book.name, book.read_bytes()) for book in books])

    @app.post("/api/ask", dependencies=guard)
    def ask(body: Question) -> dict:
        try:
            return assistant.answer(body.question, base(), model)
        except assistant.Offline as error:
            raise HTTPException(503, str(error)) from error

    @app.post("/api/logs", dependencies=guard)
    async def logs(file: UploadFile) -> dict:
        from starlette.concurrency import run_in_threadpool

        return await run_in_threadpool(analyse, file.filename or "log", await content(file))

    @app.post("/api/logs/sample", dependencies=guard)
    def sample_log() -> dict:
        return analyse("sample-outage.log", DATA.joinpath("samples/sample-outage.log").read_bytes())

    @app.post("/api/respond", dependencies=guard)
    def respond(body: Target) -> dict:
        """The agent on the simulated cluster: it fixes staging and prepares production."""
        try:
            return Agent(default_state()).respond(body.service)
        except Denied as error:
            raise HTTPException(400, str(error)) from error

    return app


def serve() -> None:
    import uvicorn

    host = os.environ.get("STUDIO_BIND", "127.0.0.1")
    print("Knowledge Studio: http://127.0.0.1:8321")
    uvicorn.run(create_app(), host=host, port=8321, log_level="warning")
