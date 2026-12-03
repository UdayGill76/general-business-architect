from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import router


@asynccontextmanager
async def lifespan(_app: FastAPI):
    from app import store
    from app.pii import logmask
    from app.pii.vault import get_vault

    from app import plan_persistence

    logmask.install()
    for request_id in get_vault().purge_expired():
        plan_persistence.delete(request_id)
    store.load_saved_plans()
    yield


app = FastAPI(title="General Business Architect (GBA) API", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(router)


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}
