from contextlib import asynccontextmanager
from time import perf_counter
from typing import Literal

import httpx
from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

from .reactions import LanguageModel, TokenLimitReached, World


class ReactionInput(BaseModel):
    scene_id: str = Field(min_length=1, max_length=48)
    # Each scene currently has mutually exclusive alternatives.
    history: list[str] = Field(default_factory=list, max_length=1)
    mode: Literal["prompt", "rag"] = "rag"
    seed: int = Field(default=123, ge=0, le=2**31 - 1)


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.world = World()
    async with httpx.AsyncClient(timeout=45, trust_env=False) as client:
        app.state.model = LanguageModel(client)
        yield


app = FastAPI(title="Северный архив", lifespan=lifespan)


@app.get("/health")
def health(request: Request):
    return {"status": "ok", "model": request.app.state.model.model}


@app.get("/v1/scenes/{scene_id}")
def scene_options(scene_id: str, request: Request):
    scene = request.app.state.world.scenes.get(scene_id)
    if scene is None:
        raise HTTPException(404, "Сцена отсутствует")
    return {key: scene[key] for key in ("id", "character", "setting", "action", "events")}


@app.post("/v1/reactions")
async def react(body: ReactionInput, request: Request):
    started = perf_counter()
    world = request.app.state.world
    try:
        messages, sources = world.messages(body.scene_id, body.history, body.mode == "rag")
    except KeyError as error:
        raise HTTPException(422, "Неизвестная сцена или событие") from error
    context_ms = (perf_counter() - started) * 1000
    try:
        result = await request.app.state.model.generate(messages, body.seed)
    except httpx.TimeoutException as error:
        raise HTTPException(504, "Модель не успела ответить") from error
    except TokenLimitReached as error:
        raise HTTPException(502, "Достигнут лимит токенов ответа") from error
    except httpx.HTTPStatusError as error:
        raise HTTPException(502, f"Сервер модели вернул HTTP {error.response.status_code}") from error
    except (httpx.HTTPError, ValueError) as error:
        raise HTTPException(502, "Сервер модели недоступен или вернул ошибку") from error
    return {
        **result, "mode": body.mode, "source_ids": sources,
        "context_ms": round(context_ms, 2),
        "total_ms": round((perf_counter() - started) * 1000, 2),
    }
