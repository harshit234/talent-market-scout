"""Local FastAPI interface for the same checkpointed workflow as the CLI."""

import hashlib
import re
import secrets
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Literal

import uvicorn
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import Field, StringConstraints
from starlette.middleware.base import RequestResponseEndpoint
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .graph import Steps, build_graph
from .live import live_steps, settings
from .offline import OfflineSteps, analysis_fixture
from .render import markdown
from .report import MarketBrief
from .sessions import SessionError, Sessions, Turn
from .state import (
    BatchResult,
    FetchResult,
    JobsQuery,
    Market,
    MarketMetrics,
    Posting,
    Preferences,
    Record,
    RunPolicy,
)

ASSETS = Path(__file__).with_name("static")
COOKIE = "scout_workspace"
EXAMPLE = "example"
type ShortText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=320)
]


class Start(Preferences):
    request: ShortText
    country: Market | None = None
    review: bool = True


class Resume(Record):
    interrupt_id: ShortText
    reply: dict[str, ShortText | int] = Field(min_length=1, max_length=3)


class SampleSteps(OfflineSteps):
    """Keep the demo scoped to the two published roles, date window and city."""

    def fetch(
        self, query: JobsQuery, index: int, target: int, existing: tuple[Posting, ...]
    ) -> FetchResult:
        role = " ".join(query.title.split()).title()
        city = " ".join(query.location.lower().replace(",", " ").split())
        if role not in {"Data Analyst", "Data Engineer"} or city not in {
            "austin",
            "austin tx",
            "austin texas",
        }:
            return FetchResult()
        fixture = analysis_fixture(role)
        # Fixture rows are ordered by age from one to ten days before the fixed cutoff.
        rows = fixture.postings[: query.days]
        assert fixture.stats is not None
        stats = fixture.stats.model_copy(update={"raw": len(rows), "stop": "exhausted"})
        return FetchResult(postings=rows, stats=stats)


def configured() -> bool:
    try:
        settings()
    except ValueError:
        return False
    return True


@contextmanager
def adapter(country: Market | None) -> Iterator[Steps]:
    if not country:
        yield SampleSteps()
        return
    if not configured():
        raise HTTPException(409, "Live search needs local Gemini and Adzuna settings.")
    with live_steps(country) as steps:
        yield steps


def workspace(root: Path, request: Request, response: Response | None = None) -> Path:
    """Use a random HTTP-only cookie to keep local browser profiles separate."""
    token = request.cookies.get(COOKIE, "")
    if not re.fullmatch("[0-9a-f]{64}", token):
        if response is None:
            raise HTTPException(403, "Open the workspace first. Enable local cookies.")
        token = secrets.token_hex(32)
        response.set_cookie(
            COOKIE,
            token,
            secure=request.url.scheme == "https",
            httponly=True,
            samesite="strict",
            max_age=2592000,
        )
    filename = hashlib.sha256(token.encode()).hexdigest() + ".sqlite"
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    return root / filename


def history(db: Path, turn: Turn | None = None) -> list[dict[str, object]]:
    """Index only web runs. The LangGraph checkpoint remains authoritative."""
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.row_factory = sqlite3.Row
        conn.execute(
            "CREATE TABLE IF NOT EXISTS web_history (thread_id TEXT PRIMARY KEY, "
            "role TEXT, location TEXT, status TEXT, country TEXT, updated TEXT)"
        )
        if turn:
            conn.execute(
                "INSERT OR REPLACE INTO web_history VALUES (?,?,?,?,?,?)",
                (
                    turn.thread_id,
                    turn.request.role,
                    turn.request.location,
                    turn.status,
                    turn.country,
                    datetime.now(UTC).isoformat(),
                ),
            )
        return [
            dict(row) for row in conn.execute("SELECT * FROM web_history ORDER BY rowid DESC")
        ]


def saved(db: Path, thread_id: str) -> Turn:
    if not db.exists() or not re.fullmatch("[0-9a-f]{32}", thread_id):
        raise HTTPException(404, "Run unavailable in this workspace.")
    try:
        return Sessions(db, SampleSteps()).read(thread_id)
    except SessionError:
        raise HTTPException(404, "Run unavailable in this workspace.") from None


def charts(metrics: MarketMetrics | None, batches: dict[str, BatchResult]) -> dict[str, object]:
    if metrics is None:
        return {}
    ranking = metrics.skills.ranking[:5]
    skills = {s.name.casefold() for s in ranking}
    quotes: dict[str, list[str]] = {}
    for batch in batches.values():
        if not batch.error:
            for match in batch.matches:
                if match.skill.casefold() in skills:
                    quotes.setdefault(match.source_id, []).append(match.quote)
    return {
        "quotes": quotes,
        "employers": len(metrics.demand.employers),
        "named_ids": [pid for group in metrics.demand.employers for pid in group.posting_ids],
        "recent_ids": metrics.demand.recent_ids,
        "dated": len(metrics.demand.dated_ids),
        "skills": [s.model_dump() for s in ranking],
        "pay": metrics.pay.model_dump(exclude={"observations"}),
    }


def result(db: Path, turn: Turn, *, save: bool = True) -> dict[str, object]:
    # Keep full job descriptions, raw provider data and checkpoints off the wire.
    data = turn.model_dump(mode="json", exclude={"metrics", "batches", "listings", "searches"})
    return {
        **data,
        "search_count": len(turn.searches),
        "charts": charts(turn.metrics, turn.batches),
        "history": history(db, turn if save else None),
    }


def create_app(root: Path = Path(".scout/web"), *, public_host: str | None = None) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=[public_host] if public_host else ["localhost", "127.0.0.1"],
    )
    graph = build_graph(SampleSteps(), RunPolicy(brief=True, target=10))
    example = graph.invoke({"raw_request": "Data Analyst, Austin, Texas"})
    sample: MarketBrief = example["brief"]

    @app.middleware("http")
    async def protect(request: Request, call_next: RequestResponseEndpoint) -> Response:
        if request.method == "POST" and (
            request.headers.get("origin", str(request.base_url).rstrip("/"))
            != str(request.base_url).rstrip("/")
            or request.headers.get("x-scout") != "1"
            or request.headers.get("content-type", "").split(";")[0] != "application/json"
        ):
            return JSONResponse({"detail": "Use the local workspace."}, status_code=403)
        try:
            response = await call_next(request)
        except Exception:
            # Don't let provider exceptions with credentials reach the server logs.
            response = JSONResponse(
                {"detail": "Run unavailable. Reopen the saved run before trying again."},
                status_code=503,
            )
        response.headers.update(
            {
                "Cache-Control": "no-store",
                "Referrer-Policy": "no-referrer",
                "X-Content-Type-Options": "nosniff",
                "Content-Security-Policy": (
                    "default-src 'self'; object-src 'none'; frame-ancestors 'none'; "
                    "base-uri 'none'; form-action 'self'"
                ),
            }
        )
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            {"detail": "Check the request and supplied fields."}, status_code=422
        )

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(ASSETS / "index.html")

    @app.get("/api/workspace")
    def home(request: Request, response: Response) -> dict[str, object]:
        return {
            "live": configured(),
            "history": history(workspace(root, request, response)),
            "sample": {
                "thread_id": EXAMPLE,
                "status": example["status"],
                "brief": sample.model_dump(mode="json"),
                "charts": charts(example["metrics"], example["batches"]),
            },
        }

    @app.post("/api/runs")
    def start(request: Request, body: Start) -> dict[str, object]:
        if not body.country and (body.currency or body.work_mode or body.seniority):
            raise HTTPException(422, "Choose Live to set search preferences.")
        db = workspace(root, request)
        with adapter(body.country) as steps:
            policy = RunPolicy(
                target=50 if body.country else 10,
                brief=True,
                review_required=body.review,
                seniority=body.seniority,
                work_mode=body.work_mode,
                currency=body.currency,
            )
            turn = Sessions(db, steps).start(body.request, policy=policy)
        return result(db, turn)

    @app.get("/api/runs/{thread_id}")
    def read(request: Request, thread_id: str) -> dict[str, object]:
        db = workspace(root, request)
        turn = saved(db, thread_id)
        return result(db, turn, save=False)

    @app.post("/api/runs/{thread_id}/resume")
    def resume(request: Request, thread_id: str, body: Resume) -> dict[str, object]:
        db = workspace(root, request)
        prior = saved(db, thread_id)
        if not prior.interrupt_id or prior.interrupt_id != body.interrupt_id:
            raise HTTPException(409, "This step changed. Reopen the saved run.")
        with adapter(prior.country) as steps:
            try:
                turn = Sessions(db, steps).resume(
                    thread_id, body.interrupt_id, dict(body.reply)
                )
            except SessionError:
                raise HTTPException(409, "This step changed. Reopen the saved run.") from None
            except ValueError:
                raise HTTPException(422, "Check your answers or plan settings.") from None
        return result(db, turn)

    @app.get("/api/runs/{thread_id}/brief.{fmt}")
    def download(request: Request, thread_id: str, fmt: Literal["json", "md"]) -> Response:
        db = workspace(root, request)
        brief = sample if thread_id == EXAMPLE else saved(db, thread_id).brief
        if not brief:
            raise HTTPException(409, "This run has no verified brief to export.")
        as_json = fmt == "json"
        return Response(
            content=brief.model_dump_json(indent=2) + "\n" if as_json else markdown(brief),
            media_type="application/json" if as_json else "text/markdown",
            headers={"Content-Disposition": f'attachment; filename="brief.{fmt}"'},
        )

    app.mount("/static", StaticFiles(directory=ASSETS), name="static")
    return app


def main() -> None:
    uvicorn.run(create_app(), host="127.0.0.1", port=8000, access_log=False)


if __name__ == "__main__":
    main()
