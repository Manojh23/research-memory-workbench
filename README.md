# Research Memory Workbench

An applied-AI project for inspecting **what an agent remembers, which version it should use, and when it should abstain**. It combines a Python/LangGraph harness, temporal SQLite memory, local retrieval, a loopback LLM adapter, a React/TypeScript interface, and a reproducible benchmark.

This is an independent student project with fictional research experiments. No Julia AI data or proprietary implementation is used.

## What the workflow does

A researcher asks for a specific attribute of an experiment, such as its encoder or budget. Two dates matter: **what had been observed by the research cutoff**, and **when the fact was effective**. The workbench selects the latest admitted source snapshot known by that cutoff, filters valid intervals, and keeps exact quotations and source versions attached.

If two approved sources disagree, the answer is withheld for review. Expired facts and records from another workspace cannot become answer evidence. Revoking a source removes its facts from subsequent lookups, searches, and history. Stored run responses are also withheld after memory changes until a fresh query is run.

The fixture walkthrough is intentionally easy to inspect:

- Aurora's encoder changes from `TinyEncoder-A` to `TinyEncoder-B`. A January query and a March query resolve different versions.
- Two current budget sources disagree; the harness requests review rather than picking the latest sentence.
- A temporary endpoint expires. A latest-record baseline still returns it, while temporal retrieval excludes it.
- An unapproved page contains an instruction-like passage; it is not admitted as evidence. Tools have no write, shell, arbitrary URL, or external-action capability.

## Architecture

| Component | Implementation |
| --- | --- |
| Memory store | Immutable source snapshots and fact rows, observation/validity timestamps, permissions, exact-quote admission, replay-safe version ingestion |
| Retrieval | SQLite FTS5 and scikit-learn TF-IDF cosine reranking, workspace/date admission, explicit missing/conflicting/ready states |
| Agent harness | LangGraph plan → read-only tools → plan → verification, maximum four provider turns and six tool calls |
| Persistence | SQLite LangGraph checkpoints, workspace-scoped run records, input/memory fingerprints, restart replay and pending-node resume |
| Tools | Pydantic-validated `lookup_fact` and `search_memory`; workspace identity comes from the session, never tool arguments |
| Local LLM boundary | Loopback-only OpenAI-compatible `/v1/chat/completions`, function-call schemas, tool observations, usage parsing, timeout and schema-error abstention |
| UI/API | React/TypeScript, FastAPI, bearer sessions, historical source inspection, evidence cards, tool traces |
| Evaluation | Synthetic temporal/conflict cases, latest-record comparison, exact-match and abstention metrics, paired bootstrap interval, CSV/JSON/HTML reports |

Retrieval is **lexical**: TF-IDF vectors are not neural embeddings. Answer verification requires a canonical field value and valid evidence IDs actually exposed by tools. This makes the prototype inspectable, but does not prove that an approved source is true or solve arbitrary free-form research reasoning.

## Run

Python 3.11+ and Node.js 22+.

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -e '.[test]'
cd web
npm ci
npm run build
cd ..
python -m memory_workbench.cli serve
```

Open http://127.0.0.1:8767. The server seeds only fictional records. Use `demo-alpha` for the Aurora research workspace. Run `encoder`, then set both dates to January 15. Try `budget` and `endpoint` to see conflict and expiry behavior. `demo-beta` can read only the separate Borealis workspace.

The public demo credentials are for local evaluation, not production authentication. For private experiments, set `MEMORY_TOKENS_JSON` to random server-side bearer tokens with explicit workspace/role assignments. Keep data/checkpoints under a private `.data/` directory. This prototype is not an identity provider, and the server defaults to loopback binding.

## Local model integration

Start a compatible local inference server separately using a model you have permission to run. For llama.cpp, configure its supported function-calling chat template/`--jinja` as described in the official server documentation. Then set:

```bash
export MEMORY_LOCAL_URL=http://127.0.0.1:8080/v1
export MEMORY_LOCAL_MODEL=YOUR_CONFIGURED_LOCAL_MODEL
python -m memory_workbench.cli serve
```

Select **Configured local LLM** in the UI. Only explicit loopback URLs are accepted; redirects are not followed. The harness supplies two tool schemas and returns observations as tool messages. Unsupported tool names, workspace overrides, malformed outputs, unknown evidence IDs, exceeded quotas, or an answer inconsistent with the canonical field produce review rather than an unsupported answer.

**No model weights are bundled or automatically downloaded.** The default `reference` provider is deterministic orchestration, not LLM inference. Local-provider behavior is verified with simulated API responses; there is no claimed live LLM accuracy, model speedup, or token-cost reduction. The `model_calls` field counts provider planning turns even in reference mode; token usage is included only when returned by the configured local API.

## Benchmark and validation

```bash
pytest -q
python -m memory_workbench.cli benchmark
python scripts/http_smoke.py
# open reports/demo/report.html
```

The benchmark uses ten hand-authored cases covering changed facts, historical observations, conflicting sources, expired facts, missing attributes, and another workspace. It compares the provenance/time-aware **reference workflow** against a deliberately simple latest-record rule. Exact-match correctness includes the answer/review decision. A seeded 2,000-resample paired bootstrap describes differences on these constructed cases; it is not a population-level performance guarantee.

Dataset hashes, per-case CSV rows, abstention precision/recall, and an HTML report make outcomes reproducible. The tiny fixture suite demonstrates the harness and failure taxonomy, not general agent intelligence. Change the benchmark to a reviewed, held-out research dataset before using aggregate scores to select a model.

Checks cover temporal admission, permission changes, FTS/TF-IDF scoping, run persistence, REST access restrictions, local API tool-call contracts, fabricated evidence, and call-budget exhaustion. GitHub Actions and a non-root Dockerfile are included. Docker runtime and hosted deployment are separate from direct local verification.

## Boundaries

The service serializes harness execution in one process, while SQLite stores local state. Long histories increase TF-IDF fitting cost, and the reference system is not a distributed vector database. Run IDs are immutable: reuse after an input or memory change returns a conflict, so start a new run. A checkpoint created before a crash can resume pending nodes, or reuse a completed graph result before the run-record write; an interrupted external model request may still need to be repeated.

Source revocation controls subsequent application reads; it does not erase existing local database/checkpoint bytes. Apply an appropriate retention/deletion process before using sensitive material. Read-only tools and evidence checks reduce specific failure paths; they are not a complete prompt-injection defense. Final outputs contain source excerpts and require the same care as the admitted notes.

## References

- [LangGraph graph API](https://docs.langchain.com/oss/python/langgraph/graph-api)
- [SQLite checkpointer](https://reference.langchain.com/python/langgraph.checkpoint.sqlite)
- [llama.cpp server and function calling](https://github.com/ggml-org/llama.cpp/tree/master/tools/server)
- [TF-IDF vectorization](https://scikit-learn.org/stable/modules/generated/sklearn.feature_extraction.text.TfidfVectorizer.html)
