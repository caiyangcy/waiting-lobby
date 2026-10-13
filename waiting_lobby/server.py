import asyncio
import os
import secrets

from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from pydantic import BaseModel

import config
from lobby import Lobby

HERE = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(HERE, "static")

app = FastAPI(title="Waiting Lobby")
LOBBY = Lobby()
basic_auth = HTTPBasic()


def admin_only(creds: HTTPBasicCredentials = Depends(basic_auth)):
    # any username; with no LOBBY_ADMIN_PASSWORD set, /admin stays locked
    password = config.ADMIN_PASSWORD.encode()
    if not password or not secrets.compare_digest(creds.password.encode(), password):
        raise HTTPException(401, "wrong password", headers={"WWW-Authenticate": "Basic"})


class JoinRequest(BaseModel):
    pid: str | None = None
    answers: list[int]
    order: list[int] | None = None
    topic_ids: list[int] | None = None
    reasons: dict | None = None
    meta: dict | None = None


@app.on_event("startup")
async def start_matcher():
    async def loop():
        while True:
            try:
                LOBBY.tick()
            except Exception as e:
                print(f"[matcher] {type(e).__name__}: {e}")
            await asyncio.sleep(config.TICK_SECONDS)

    asyncio.create_task(loop())


@app.post("/api/join")
def api_join(req: JoinRequest):
    pid = (req.pid or "").strip()
    n = len(config.TOPICS)
    if len(req.answers) != n:
        raise HTTPException(400, f"expected {n} answers, got {len(req.answers)}")

    # Without one of these we cannot tell which rating belongs to which topic.
    # Assuming the survey's order would silently mis-assign every answer.
    labels = req.topic_ids or req.order
    if not labels:
        raise HTTPException(400, "missing t1..tN (or order): cannot tell which rating is which topic")
    if sorted(labels) != list(range(1, n + 1)):
        raise HTTPException(400, f"t1..tN must be each of 1..{n} exactly once, got {labels}")

    rec = LOBBY.join(pid, req.answers, req.order, req.reasons, req.meta, req.topic_ids)
    return LOBBY.status(rec["id"])


@app.get("/api/status")
def api_status(pid):
    status = LOBBY.status(pid.strip())
    if status is None:
        raise HTTPException(404, "not registered")

    return status


@app.get("/api/config")
def api_config():
    return {
        "topics": config.TOPICS,
        "statements": config.STATEMENTS,
        "threshold": config.START_THRESHOLD,
        "max_wait": config.MAX_WAIT_SECONDS,
        "poll": config.TICK_SECONDS,
        "scale": [config.SCALE_MIN, config.SCALE_MAX],
    }


@app.get("/api/admin", dependencies=[Depends(admin_only)])
def api_admin():
    return LOBBY.overview()


@app.get("/")
def lobby_page():
    return FileResponse(os.path.join(STATIC, "lobby.html"))


@app.get("/admin", dependencies=[Depends(admin_only)])
def admin_page():
    return FileResponse(os.path.join(STATIC, "admin.html"))
