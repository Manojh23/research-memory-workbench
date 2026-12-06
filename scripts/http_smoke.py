"""Run the built UI/API over loopback with disposable synthetic state."""

from pathlib import Path
import subprocess
import sys
import tempfile
import time
import httpx

with tempfile.TemporaryDirectory() as directory:
    with Path(directory, "server.log").open("w") as log:
        process = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "memory_workbench.cli",
                "serve",
                "--data",
                directory,
                "--port",
                "8769",
            ],
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        try:
            with httpx.Client(
                base_url="http://127.0.0.1:8769", trust_env=False, timeout=5
            ) as client:
                for _ in range(50):
                    if process.poll() is not None:
                        raise RuntimeError(Path(directory, "server.log").read_text())
                    try:
                        if client.get("/api/health").status_code == 200:
                            break
                    except httpx.ConnectError:
                        pass
                    time.sleep(0.1)
                else:
                    raise RuntimeError("server did not start")
                assert client.get("/").status_code == 200
                body = dict(
                    entity="aurora",
                    key="encoder",
                    known_at="2026-03-01T00:00:00Z",
                    effective_at="2026-03-01T00:00:00Z",
                    run_id="http-smoke",
                )
                headers = {"Authorization": "Bearer demo-alpha"}
                answer = client.post("/api/query", json=body, headers=headers)
                assert answer.status_code == 200, answer.text
                assert answer.json()["value"] == "TinyEncoder-B"
                assert client.post("/api/query", json=body, headers=headers).json()[
                    "replayed"
                ]
                assert (
                    client.get(
                        "/api/runs/http-smoke",
                        headers={"Authorization": "Bearer demo-beta"},
                    ).status_code
                    == 404
                )
                assert (
                    client.get("/api/history/aurora", headers=headers).status_code
                    == 200
                )
                print(
                    "HTTP smoke passed: UI, temporal query, run replay, history, and workspace isolation."
                )
        finally:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
