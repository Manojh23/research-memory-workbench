import json
import os
from pathlib import Path
from fastapi import Depends, FastAPI, HTTPException, Header
from fastapi.staticfiles import StaticFiles
from .store import Store
from .harness import Harness
from .models import Query, SourceInput, stamp
from .providers import LocalProvider


def create_app(data_dir=".data", seed_demo=False):
    path = Path(data_dir)
    path.mkdir(parents=True, exist_ok=True)
    store = Store(str(path / "memory.sqlite"))
    if seed_demo:
        from .fixtures import seed

        seed(store)
    provider = None
    if os.getenv("MEMORY_LOCAL_MODEL"):
        provider = LocalProvider(
            os.getenv("MEMORY_LOCAL_URL", "http://127.0.0.1:8080/v1"),
            os.environ["MEMORY_LOCAL_MODEL"],
        )
    harness = Harness(store, str(path / "checkpoints.sqlite"), provider)
    app = FastAPI(title="Research Memory Workbench")
    app.state.store = store
    app.state.harness = harness
    tokens = json.loads(
        os.getenv(
            "MEMORY_TOKENS_JSON",
            '{"demo-alpha":{"workspace":"alpha","role":"admin"},"demo-beta":{"workspace":"beta","role":"reader"}}',
        )
    )

    def identity(authorization: str | None = Header(default=None)):
        if (
            not authorization
            or not authorization.startswith("Bearer ")
            or authorization[7:] not in tokens
        ):
            raise HTTPException(401, "valid session required")
        return tokens[authorization[7:]]

    @app.get("/api/health")
    def health():
        return {"ok": True}

    @app.get("/api/memory")
    def memory(known_at: str, effective_at: str, user=Depends(identity)):
        try:
            return {
                "workspace": user["workspace"],
                "facts": store.visible(
                    user["workspace"], stamp(known_at), stamp(effective_at)
                ),
            }
        except ValueError:
            raise HTTPException(422, "timezone-aware timestamps required")

    @app.get("/api/history/{entity}")
    def history(entity: str, user=Depends(identity)):
        return store.history(user["workspace"], entity)

    @app.post("/api/query")
    def query(body: Query, user=Depends(identity)):
        try:
            return harness.run(user["workspace"], body)
        except ValueError as error:
            raise HTTPException(409, str(error))

    @app.get("/api/runs/{run_id}")
    def run(run_id: str, user=Depends(identity)):
        try:
            return store.get_run(user["workspace"], run_id)
        except KeyError:
            raise HTTPException(404, "run not found")
        except ValueError:
            raise HTTPException(409, "memory changed; run a new query")

    @app.post("/api/sources")
    def ingest(body: SourceInput, user=Depends(identity)):
        if user["role"] != "admin":
            raise HTTPException(403, "admin role required")
        try:
            return store.ingest(user["workspace"], body)
        except ValueError as error:
            raise HTTPException(409, str(error))

    @app.post("/api/sources/{source_id}/revoke")
    def revoke(source_id: str, user=Depends(identity)):
        if user["role"] != "admin":
            raise HTTPException(403, "admin role required")
        try:
            store.revoke(user["workspace"], source_id)
            return {"revoked": True}
        except KeyError:
            raise HTTPException(404, "source not found")

    build = Path("web/dist")
    if build.exists():
        app.mount("/", StaticFiles(directory=build, html=True), name="web")
    return app
