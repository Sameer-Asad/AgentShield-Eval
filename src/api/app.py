"""FastAPI server entry point."""
from contextlib import asynccontextmanager

from fastapi import FastAPI

from src.api.routes import eval as eval_routes
from src.api.routes import metrics as metrics_routes
from src.db.database import dispose, init_db
from src.utils.config import get_settings


@asynccontextmanager
async def lifespan(_: FastAPI):
    if get_settings().database_url:
        await init_db()
    yield
    await dispose()


app = FastAPI(title="AgentShield-Eval", version="0.1.0", lifespan=lifespan)
app.include_router(eval_routes.router)
app.include_router(metrics_routes.router)


@app.get("/health")
async def health() -> dict:
    return {"status": "ok"}