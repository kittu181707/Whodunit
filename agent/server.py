"""The case board and the endpoints that a connected shop's plugin calls."""

import http.client
import io
import json
import os
import queue
import re
import threading
import zipfile
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from agent import stores
from agent.casebook import attempt_budget, exclusive, execute, writing
from agent.companion import PRIVATE, health, remember
from agent.detective import MAX_ATTEMPTS
from agent.engine import HOME
from agent.gateway import GatewayError
from agent.planner import Planner
from agent.scope import preflight
from agent.sitecheck import inspect_page, target
from agent.snapshots import request_mismatch

ROOT = Path(__file__).parent / "static"
DATA = Path(os.environ.get("WHODUNIT_REVIEW", HOME))
READONLY = "WHODUNIT_REVIEW" in os.environ
ID = re.compile(r"\d{8}T\d{6}Z-[a-f0-9]{4}")
COOKIE = "whodunit_store"
HEADER = "x-whodunit-store"
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=ROOT), name="static")


@app.middleware("http")
async def private(request: Request, call_next):
    response = await call_next(request)
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/")
def board():
    return FileResponse(ROOT / "index.html")


def address(request):
    """This board as the owner's browser and shop see it."""
    host = request.headers.get("host", "")
    local = re.fullmatch(r"(127\.0\.0\.1|localhost)(:\d+)?", host)
    return ("http://" if local else "https://") + host


def owner(request):
    """The connected shop this browser may see, or None."""
    return None if READONLY else stores.find(request.cookies.get(COOKIE))


def allowed(request, token):
    """A connected shop's case is private. Everyone else gets a plain 404."""
    path = DATA / token / "report.json"
    if not ID.fullmatch(token) or not path.is_file():
        raise HTTPException(404)
    workspace = json.loads(path.read_text(encoding="utf-8")).get("workspace")
    if workspace:
        store = owner(request)
        if not store or store["id"] != workspace:
            raise HTTPException(404)
    return workspace


@app.get("/wordpress/whodunit.zip")
def extension(request: Request):
    """The plugin, already paired when this browser holds a connection."""
    file = ROOT.parents[1] / "wordpress" / "whodunit" / "whodunit.php"
    if not file.is_file():
        raise HTTPException(404)
    code = file.read_text(encoding="utf-8")
    if owner(request):
        link = address(request) + "/#connect=" + request.cookies[COOKIE]
        code = code.replace(
            "const WHODUNIT_LINK = '';", f"const WHODUNIT_LINK = '{link}';", 1
        )
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as bundle:
        bundle.writestr("whodunit/whodunit.php", code)
    return Response(
        output.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": "attachment; filename=whodunit.zip"},
    )


@app.get("/api/board")
def board_snapshot(request: Request, include: str | None = None, mine: bool = False):
    store = owner(request)
    if mine and not store:
        mine = False
    board = cases(include=include, workspace=store["id"] if mine else None)
    board["mine"] = mine
    board["connect"] = not READONLY and os.environ.get("WHODUNIT_CONNECT") != "off"
    board["store"] = None
    if store:
        own = board if mine else cases(full=True, workspace=store["id"])
        board["store"] = stores.describe(store, own["cases"], own["health"])
    return board


def cases(*, full=False, include=None, workspace=None):
    """Cases for the demo shop, or only those of one connected shop."""
    timeline = []
    reports = []
    patrol = None
    running = False
    active_writer = not READONLY and writing()
    for path in sorted(DATA.glob("*/report.json"), reverse=True):
        if not ID.fullmatch(path.parent.name) or (path.parent / "invalid.txt").exists():
            continue
        case = json.loads(path.read_text(encoding="utf-8"))
        if case.get("workspace") != workspace:
            continue
        # Re-evaluate old claims for display without rewriting archived evidence.
        if case.get("verdict") == "solved" and (reason := request_mismatch(case)):
            case.update(
                verdict="inconclusive", detail=reason, validated_alternatives=[]
            )
            for card in case["cards"]:
                card["status"] = "unproven"
        receipt = path.with_name("repair.json")
        if receipt.is_file():
            case["repair"] = json.loads(receipt.read_text(encoding="utf-8"))
        if case["stage"] not in ("Complete", "Archive pending", "Interrupted"):
            if active_writer:
                running = True
            else:
                case.update(
                    stage="Interrupted",
                    verdict="inconclusive",
                    detail="The worker stopped before publishing the result. Open a new case to retry.",
                )
                for row in case["runs"]:
                    if row["outcome"] == "running":
                        row["outcome"] = "error"
        if workspace or not case.get("scenario_origin"):
            timeline.append(case)
        if case["source"] == "nightly" and not patrol:
            patrol = case
        if full or (case["opened"] and len(reports) < 50) or case["id"] == include:
            reports.append(case)
    return {
        "health": health(timeline, daily=not workspace),
        "conversation": not READONLY,
        "attempt_budget": attempt_budget(),
        "store_url": store_url(),
        "cases": reports,
        "patrol": patrol,
        "busy": running or active_writer,
        "readonly": READONLY,
    }


class Complaint(BaseModel):
    complaint: str = Field(min_length=3, max_length=240)


@app.post("/api/cases", status_code=202)
def start(request: Request, body: Complaint, mine: bool = False):
    store = owner(request) if mine else None
    if mine and (not store or not store["origin"]):
        raise HTTPException(409, "Connect your shop first.")
    return launch(request, body.complaint.strip(), store=store)


@app.post("/api/backup-and-check", status_code=202)
def backup_and_check(request: Request):
    return launch(request, "Back up and check now", fresh=True)


def authorize(request):
    if READONLY:
        raise HTTPException(403, "Read-only evidence copy")
    if request.headers.get("x-whodunit") != "board" or urlsplit(
        request.headers.get("origin", "")
    ).netloc != request.headers.get("host"):
        raise HTTPException(403, "Use the case board")


def store_url():
    path = HOME.parent / "store-url.txt"
    return os.environ.get(
        "WHODUNIT_STORE_URL", path.read_text().strip() if path.exists() else ""
    )


class Question(BaseModel):
    text: str = Field(min_length=1, max_length=240)


@app.get("/api/discussion/{token}")
def discussion(token: str, request: Request):
    if READONLY:
        raise HTTPException(404)
    allowed(request, token)
    path = DATA / token / "discussion.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else []


@app.post("/api/discussion/{token}")
def ask(token: str, request: Request, body: Question):
    authorize(request)
    workspace = allowed(request, token)
    snapshot = cases(full=True, workspace=workspace)
    by_id = {c["id"]: c for c in [*snapshot["cases"], snapshot["patrol"]] if c}
    if token not in by_id:
        raise HTTPException(404)
    try:
        return remember(
            DATA,
            by_id[token],
            [
                by_id[i]
                for i in sorted(by_id, reverse=True)
                if by_id[i].get("scenario_origin")
                == by_id[token].get("scenario_origin")
            ],
            body.text,
            Planner,
            status=None
            if by_id[token].get("scenario_origin") and not workspace
            else snapshot["health"],
        )
    except ValueError as exc:
        raise HTTPException(
            422, "Remove private data and ask a case question."
        ) from exc


class Website(BaseModel):
    url: str = Field(max_length=512)


@app.post("/api/website")
def website(request: Request, body: Website):
    authorize(request)
    try:
        host, path = target(body.url)
        if store_url() and (host, path) == target(store_url()):
            return launch(request, "Check checkout on the connected store", fresh=True)
        return inspect_page(body.url)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    except (OSError, http.client.HTTPException) as e:
        raise HTTPException(
            502, "Page unavailable from this network. No checkout was attempted."
        ) from e


def launch(request: Request, complaint: str, fresh=False, store=None):
    authorize(request)
    if len(complaint) < 3:
        raise HTTPException(422, "Enter a checkout complaint.")
    if PRIVATE.search(complaint):
        raise HTTPException(
            422, "Remove credentials and customer information before filing a case."
        )
    reason = preflight(complaint) if not fresh else None
    if reason:
        raise HTTPException(422, reason)
    result = queue.Queue()

    def worker():
        try:
            execute(complaint, started=result.put, fresh=fresh, store=store)
        except BlockingIOError:
            result.put(None)
        except Exception:  # noqa: BLE001 - casebook retains the failure without exposing internals
            result.put(False)

    threading.Thread(target=worker, daemon=True).start()
    token = result.get(timeout=5)
    if not token:
        raise HTTPException(
            409,
            "A checkout is already running."
            if token is None
            else "Could not start a case.",
        )
    return {"id": token}


@app.get("/evidence/{token}/{n}/{name}")
def evidence(token: str, n: int, name: str, request: Request):
    if (
        not ID.fullmatch(token)
        or not 1 <= n <= MAX_ATTEMPTS
        or name not in ("checkout.png", "checkout.webm", "php.log")
    ):
        raise HTTPException(404)
    allowed(request, token)
    path = DATA / token / str(n) / name
    if not path.is_file():
        raise HTTPException(404)
    if name == "php.log":
        return FileResponse(path, media_type="text/plain", filename="php.log")
    return FileResponse(
        path, media_type="image/png" if name.endswith("png") else "video/webm"
    )


def keep(response, request, token):
    """The link stays in an HTTP-only cookie, so page scripts never hold it."""
    response.set_cookie(
        COOKIE,
        token,
        max_age=90 * 86400,
        httponly=True,
        samesite="strict",
        secure=address(request).startswith("https"),
    )


class Link(BaseModel):
    token: str = Field(max_length=80)


@app.post("/api/store", status_code=201)
def connect(request: Request, response: Response):
    """Start a pairing, or return to the one this browser already has."""
    authorize(request)
    if os.environ.get("WHODUNIT_CONNECT") == "off":
        raise HTTPException(403, "This board is not accepting other shops.")
    if not owner(request):
        try:
            keep(response, request, stores.create())
        except stores.Refused as exc:
            raise HTTPException(503, str(exc)) from exc
    return {"plugin": "/wordpress/whodunit.zip"}


@app.post("/api/store/open")
def reopen(request: Request, response: Response, body: Link):
    """Open a shop's private view from the link in its WordPress admin."""
    authorize(request)
    if not stores.find(body.token):
        raise HTTPException(404, "This connection no longer exists.")
    keep(response, request, body.token)
    return {"ok": True}


@app.post("/api/store/disconnect")
def disconnect(request: Request, response: Response):
    """Delete the shop's copies, cases and key. Asked for by the board or the plugin."""
    if request.headers.get(HEADER):
        store = shop(request)
    else:
        authorize(request)
        store = owner(request)
    if store:
        try:
            with exclusive():
                stores.remove(store)
        except BlockingIOError as exc:
            raise HTTPException(
                409, "A checkout is running. Try again in a few minutes."
            ) from exc
        except (GatewayError, OSError) as exc:
            raise HTTPException(
                502, "Box did not delete the copies. Nothing was removed. Try again."
            ) from exc
    response.delete_cookie(COOKIE)
    return {"ok": True}


def shop(request):
    """The plugin proves itself with the secret from its own link."""
    store = None if READONLY else stores.find(request.headers.get(HEADER))
    if not store:
        raise HTTPException(401, "This connection no longer exists. Connect again.")
    return store


def shop_cases(store):
    board = cases(full=True, workspace=store["id"])
    return stores.describe(store, board["cases"], board["health"])


@app.get("/api/store/status")
def status(request: Request):
    return shop_cases(shop(request))


@app.post("/api/store/copy")
async def copy(request: Request):
    """One numbered part of a shop's copy. The last one starts the check."""
    store = await run_in_threadpool(shop, request)
    data = b""
    async for chunk in request.stream():
        data += chunk
        if len(data) > stores.PART:
            raise HTTPException(413, "Part too large")
    try:
        part, parts = map(int, request.headers.get("x-whodunit-part", "").split("/"))
        return await run_in_threadpool(
            take,
            store,
            request.headers.get("x-whodunit-upload", ""),
            part,
            parts,
            request.headers.get("x-whodunit-sha256", ""),
            data,
        )
    except (ValueError, TypeError, KeyError, AttributeError) as exc:
        plain = isinstance(exc, ValueError) and str(exc).isprintable()
        raise HTTPException(
            422, str(exc)[:200] if plain else "The copy could not be read."
        ) from exc


def take(store, upload, part, parts, digest, data):
    from agent.onboarding import validate, validate_content

    raw = stores.receive(store, upload, part, parts, digest, data)
    if raw is None:
        return {"received": part}
    if store["queued"] and stores.age(store["queued"]) < 2400:
        raise stores.Refused("A check of this shop is already waiting for the lab.")
    asked, scenario, content = stores.opened(raw)
    origin = validate(scenario)
    if store["origin"] not in (None, origin):
        raise stores.Refused(
            "This link belongs to another shop. Create a new connection."
        )
    validate_content(scenario, content)
    complaint = str(asked.get("complaint") or "").strip()
    reason = asked.get("reason")
    if complaint:
        problem = (
            "Leave customer information, links and passwords out of the complaint."
            if PRIVATE.search(complaint) or len(complaint) > 240
            else preflight(complaint)
        )
        if problem:
            raise stores.Refused(problem)
    elif reason not in stores.REASONS:
        raise stores.Refused("Update the Whodunit plugin and send the copy again.")
    stores.accepted(store, origin, scenario["name"])
    store = {**store, "origin": origin}

    def worker():
        problem = None
        try:
            execute(
                complaint or stores.REASONS[reason],
                fresh=not complaint,
                store=store,
                copy=(scenario, content),
                started=lambda token: stores.update(store["id"], queued=None),
                wait=1800,
            )
        except BlockingIOError:
            problem = "The lab was busy for too long. Send a new copy."
        except Exception:  # noqa: BLE001 - the case keeps the failure without internals
            problem = None
        stores.update(store["id"], queued=None, problem=problem)

    threading.Thread(target=worker, daemon=True).start()
    return {"state": "queued"}


@app.get("/api/store/plugin/{token}")
def earlier(token: str, request: Request):
    """The shop's own earlier plugin files. It checks them against its own fingerprint."""
    store = shop(request)
    if not ID.fullmatch(token):
        raise HTTPException(404)
    board = cases(full=True, workspace=store["id"])
    case = next((c for c in board["cases"] if c["id"] == token), None)
    fix = stores.fix(case)
    if not fix:
        raise HTTPException(404, "No tested earlier version is available.")
    from agent.onboarding import Workspace, earlier_plugin

    try:
        data = earlier_plugin(Workspace(store["id"]), case, fix["slug"])
    except (GatewayError, OSError, ValueError) as exc:
        raise HTTPException(502, "Box did not return the earlier files.") from exc
    return Response(data, media_type="application/zip")
