import json
import httpx
import pytest
from fastapi.testclient import TestClient
from memory_workbench.store import Store
from memory_workbench.harness import Harness
from memory_workbench.models import Query, SourceInput, stamp
from memory_workbench.fixtures import seed, MAR
from memory_workbench.providers import LocalProvider
from memory_workbench.api import create_app


@pytest.fixture
def store(tmp_path):
    s = Store(str(tmp_path / "memory.sqlite"))
    seed(s)
    return s


def request(run="case", **overrides):
    return Query(
        entity="aurora",
        key="encoder",
        known_at=MAR,
        effective_at=MAR,
        run_id=run,
        **overrides,
    )


def test_temporal_source_versions_conflicts_and_workspace_scope(store):
    current = store.lookup("alpha", "aurora", "encoder", stamp(MAR), stamp(MAR))
    assert current["value"] == "TinyEncoder-B"
    old = store.lookup(
        "alpha",
        "aurora",
        "encoder",
        stamp("2026-01-15T00:00:00Z"),
        stamp("2026-01-15T00:00:00Z"),
    )
    assert old["value"] == "TinyEncoder-A"
    assert (
        store.lookup("alpha", "aurora", "budget", stamp(MAR), stamp(MAR))["status"]
        == "conflict"
    )
    assert (
        store.lookup("alpha", "borealis", "encoder", stamp(MAR), stamp(MAR))["status"]
        == "missing"
    )
    assert (
        store.lookup("alpha", "aurora", "endpoint", stamp(MAR), stamp(MAR))["status"]
        == "missing"
    )
    assert all(
        r["value"] != "PrivateEncoder"
        for r in store.search("alpha", "borealis encoder", stamp(MAR), stamp(MAR))
    )


def test_graph_checkpoints_run_replay_and_permission_revocation(store, tmp_path):
    path = str(tmp_path / "graph.sqlite")
    h = Harness(store, path)
    first = h.run("alpha", request())
    assert first["value"] == "TinyEncoder-B"
    assert first["tool_calls"] == 1 and first["model_calls"] == 2
    h.close()
    # A new harness process object can read persisted run data and graph checkpoints.
    h = Harness(store, path)
    try:
        assert h.run("alpha", request())["replayed"]
        store.revoke("alpha", "experiment-log")
        with pytest.raises(ValueError):
            h.run("alpha", request())
        with pytest.raises(ValueError):
            store.get_run("alpha", "case")
        assert h.run("alpha", request("after-revocation"))["status"] == "review"
    finally:
        h.close()


def test_bad_source_quote_is_rejected_before_ingestion():
    with pytest.raises(ValueError):
        SourceInput(
            source_id="bad",
            version=1,
            observed_at=MAR,
            body="nothing here",
            facts=[
                dict(
                    entity="x",
                    key="k",
                    value="claimed",
                    quote="claimed but not in source",
                    valid_from=MAR,
                )
            ],
        )


def test_local_provider_contract_and_unknown_evidence_abstains(store, tmp_path):
    calls = []

    def handler(req):
        payload = json.loads(req.content)
        calls.append(payload)
        if len(calls) == 1:
            message = {
                "role": "assistant",
                "tool_calls": [
                    {
                        "id": "call1",
                        "type": "function",
                        "function": {
                            "name": "lookup_fact",
                            "arguments": json.dumps(
                                {"entity": "aurora", "key": "encoder"}
                            ),
                        },
                    }
                ],
                "content": None,
            }
        else:
            message = {
                "role": "assistant",
                "content": json.dumps(
                    {
                        "status": "answer",
                        "value": "TinyEncoder-B",
                        "evidence_ids": ["fabricated-id"],
                    }
                ),
            }
        return httpx.Response(
            200,
            json={
                "choices": [{"message": message}],
                "usage": {
                    "prompt_tokens": 10,
                    "completion_tokens": 3,
                    "total_tokens": 13,
                },
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler), trust_env=False)
    provider = LocalProvider("http://127.0.0.1:8080/v1", "fixture-model", client)
    h = Harness(store, str(tmp_path / "local.sqlite"), provider)
    try:
        result = h.run("alpha", request("local-case", provider="local"))
        assert result["status"] == "review"
        assert result["usage"]["total_tokens"] == 26
        assert calls[0]["tools"][0]["function"]["name"] == "lookup_fact"
        assert calls[1]["messages"][-1]["role"] == "tool"
    finally:
        h.close()
        client.close()
    with pytest.raises(ValueError):
        LocalProvider("https://external.example/v1", "model")


def test_invalid_tool_arguments_and_call_quota(store, tmp_path):
    class Looping:
        mode = "fixture"

        def step(self, messages, request):
            return {
                "role": "assistant",
                "tool_calls": [
                    {
                        "id": "loop",
                        "type": "function",
                        "function": {
                            "name": "lookup_fact",
                            "arguments": '{"entity":"borealis","key":"encoder","workspace":"beta"}',
                        },
                    }
                ],
            }, {}

    h = Harness(store, str(tmp_path / "loop.sqlite"), Looping())
    try:
        result = h.run("alpha", request("loop", provider="local"))
        assert result["status"] == "review"
        assert result["model_calls"] <= 4
        assert any(t.get("reason") == "model-call quota" for t in result["trace"])
        assert all("PrivateEncoder" not in str(t) for t in result["trace"])
    finally:
        h.close()


def test_rest_auth_and_run_isolation(tmp_path):
    app = create_app(str(tmp_path), seed_demo=True)
    try:
        with TestClient(app) as client:
            assert (
                client.get(
                    "/api/memory", params={"known_at": MAR, "effective_at": MAR}
                ).status_code
                == 401
            )
            headers = {"Authorization": "Bearer demo-alpha"}
            assert (
                client.post(
                    "/api/query", json=request().model_dump(), headers=headers
                ).status_code
                == 200
            )
            assert (
                client.get(
                    "/api/runs/case", headers={"Authorization": "Bearer demo-beta"}
                ).status_code
                == 404
            )
            assert (
                client.post(
                    "/api/sources/experiment-log/revoke",
                    headers={"Authorization": "Bearer demo-beta"},
                ).status_code
                == 403
            )
    finally:
        app.state.harness.close()


def test_pending_graph_resumes_after_reopening_checkpoint(store, tmp_path):
    path = str(tmp_path / "resume.sqlite")
    h = Harness(store, path, pause_after_tools=True)
    with pytest.raises(RuntimeError, match="paused"):
        h.run("alpha", request("resume-run"))
    h.close()
    h = Harness(store, path)
    try:
        result = h.run("alpha", request("resume-run"))
        assert result["value"] == "TinyEncoder-B"
        assert result["tool_calls"] == 1
        assert result["model_calls"] == 2
    finally:
        h.close()
