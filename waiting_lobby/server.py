import asyncio
import os

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

import config
from lobby import Lobby

HERE = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(HERE, "static")

app = FastAPI(title="Waiting Lobby")
LOBBY = Lobby()


class JoinRequest(BaseModel):
    pid: str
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
    pid = req.pid.strip()
    if len(req.answers) != len(config.TOPICS):
        raise HTTPException(400, f"expected {len(config.TOPICS)} answers, got {len(req.answers)}")

    LOBBY.join(pid, req.answers, req.order, req.reasons, req.meta, req.topic_ids)
    return LOBBY.status(pid)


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


@app.get("/")
def lobby_page():
    return FileResponse(os.path.join(STATIC, "lobby.html"))
