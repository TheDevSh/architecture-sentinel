import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from langchain_core.globals import set_llm_cache

from app import config
from app.api.routes.health_check import router as health_check_router
from app.api.routes.home import router as home_router
from app.api.routes.review_apis import router as review_router
from app.services.answer_cache import AnswerCache

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)

FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    config.validate_provider_keys()
    # The same input gives the same review, at no extra cost, until a restart.
    # A request can set fresh=true to ask the AI again.
    set_llm_cache(AnswerCache())
    try:
        yield
    finally:
        set_llm_cache(None)


app = FastAPI(title="Arch Sentinel", lifespan=lifespan)
app.include_router(home_router, prefix="/api")
app.include_router(review_router)
app.include_router(health_check_router)
app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")


@app.get("/")
def ui():
    return FileResponse(FRONTEND_DIR / "index.html")
