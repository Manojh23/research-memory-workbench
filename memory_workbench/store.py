from contextlib import contextmanager
import hashlib
import json
import re
import sqlite3
from pathlib import Path
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from .models import SourceInput

SCHEMA = """
pragma journal_mode=WAL;
create table if not exists source_policy(workspace text,source_id text,approved integer not null,primary key(workspace,source_id));
create table if not exists versions(id text primary key,workspace text,source_id text,version integer,observed_at text,body text,digest text,unique(workspace,source_id,version));
create table if not exists facts(id text primary key,version_id text,entity text,key text,value text,quote text,valid_from text,valid_to text);
create index if not exists version_lookup on versions(workspace,source_id,observed_at);
create index if not exists fact_lookup on facts(entity,key,version_id);
create virtual table if not exists fact_search using fts5(id unindexed,text);
create table if not exists runs(workspace text,run_id text,input_hash text,result text,primary key(workspace,run_id));
"""


class Store:
    def __init__(self, path: str):
        self.path = path
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.executescript(SCHEMA)

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=15)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def ingest(self, workspace: str, source: SourceInput):
        content = source.model_dump_json()
        digest = hashlib.sha256(content.encode()).hexdigest()
        version_id = hashlib.sha256(
            f"{workspace}:{source.source_id}:{source.version}".encode()
        ).hexdigest()[:24]
        with self.connect() as db:
            old = db.execute(
                "select digest from versions where id=?", (version_id,)
            ).fetchone()
            if old:
                if old["digest"] != digest:
                    raise ValueError("version already exists with different content")
                return {"version_id": version_id, "replayed": True}
            # Existing source permission survives a new content version.
            db.execute(
                "insert or ignore into source_policy values(?,?,?)",
                (workspace, source.source_id, int(source.approved)),
            )
            db.execute(
                "insert into versions values(?,?,?,?,?,?,?)",
                (
                    version_id,
                    workspace,
                    source.source_id,
                    source.version,
                    source.observed_at,
                    source.body,
                    digest,
                ),
            )
            for index, fact in enumerate(source.facts):
                fact_id = hashlib.sha256(f"{version_id}:{index}".encode()).hexdigest()[
                    :24
                ]
                db.execute(
                    "insert into facts values(?,?,?,?,?,?,?,?)",
                    (
                        fact_id,
                        version_id,
                        fact.entity,
                        fact.key,
                        fact.value,
                        fact.quote,
                        fact.valid_from,
                        fact.valid_to,
                    ),
                )
                db.execute(
                    "insert into fact_search values(?,?)",
                    (fact_id, f"{fact.entity} {fact.key} {fact.value} {fact.quote}"),
                )
        return {"version_id": version_id, "replayed": False}

    def revoke(self, workspace: str, source_id: str):
        with self.connect() as db:
            changed = db.execute(
                "update source_policy set approved=0 where workspace=? and source_id=?",
                (workspace, source_id),
            ).rowcount
            if not changed:
                raise KeyError("source not found")

    def fingerprint(self, workspace: str):
        with self.connect() as db:
            rows = [
                tuple(r)
                for r in db.execute(
                    "select v.id,v.digest,p.approved from versions v join source_policy p on p.workspace=v.workspace and p.source_id=v.source_id where v.workspace=? order by v.id",
                    (workspace,),
                )
            ]
        return hashlib.sha256(json.dumps(rows).encode()).hexdigest()

    def visible(self, workspace: str, known_at: str, effective_at: str):
        with self.connect() as db:
            rows = db.execute(
                """with snapshots as (
              select v.*,row_number() over(partition by v.source_id order by v.observed_at desc,v.version desc) as rank
              from versions v join source_policy p on p.workspace=v.workspace and p.source_id=v.source_id
              where v.workspace=? and p.approved=1 and v.observed_at<=?)
              select f.*,s.source_id,s.version,s.observed_at from facts f join snapshots s on f.version_id=s.id
              where s.rank=1 and f.valid_from<=? and (f.valid_to is null or f.valid_to>?)
              order by f.id""",
                (workspace, known_at, effective_at, effective_at),
            ).fetchall()
        return [dict(r) for r in rows]

    def lookup(self, workspace, entity, key, known_at, effective_at):
        facts = [
            r
            for r in self.visible(workspace, known_at, effective_at)
            if r["entity"].casefold() == entity.casefold()
            and r["key"].casefold() == key.casefold()
        ]
        values = sorted({r["value"] for r in facts})
        status = "ready" if len(values) == 1 else "conflict" if values else "missing"
        return {
            "status": status,
            "value": values[0] if status == "ready" else None,
            "facts": facts,
        }

    def search(self, workspace, query, known_at, effective_at):
        rows = self.visible(workspace, known_at, effective_at)
        if not rows:
            return []
        terms = re.findall(r"[A-Za-z0-9_]+", query)[:12]
        with self.connect() as db:
            hits = db.execute(
                "select id from fact_search where fact_search match ? and id in (select f.id from facts f join versions v on f.version_id=v.id where v.workspace=?) order by rank limit 100",
                (
                    " OR ".join('"' + t + '"' for t in terms) or '"emptyquery"',
                    workspace,
                ),
            ).fetchall()
        rank = {r["id"]: i + 1 for i, r in enumerate(hits)}
        # Workspace/temporal admission occurs BEFORE reranking; FTS hits outside the admitted set cannot be returned.
        text = [f"{r['entity']} {r['key']} {r['value']} {r['quote']}" for r in rows]
        vectors = TfidfVectorizer(ngram_range=(1, 2)).fit_transform(text + [query])
        cosine = cosine_similarity(vectors[-1], vectors[:-1]).ravel()
        scored = [
            {
                **r,
                "score": float(cosine[i]) * 0.7
                + (0.3 / rank[r["id"]] if r["id"] in rank else 0),
            }
            for i, r in enumerate(rows)
        ]
        return sorted(
            (r for r in scored if r["score"] > 0), key=lambda r: (-r["score"], r["id"])
        )[:5]

    def history(self, workspace, entity):
        with self.connect() as db:
            rows = db.execute(
                """select f.*,v.source_id,v.version,v.observed_at from facts f join versions v on f.version_id=v.id
              join source_policy p on p.workspace=v.workspace and p.source_id=v.source_id
              where v.workspace=? and p.approved=1 and f.entity=? order by v.observed_at,v.version""",
                (workspace, entity),
            ).fetchall()
        return [dict(r) for r in rows]

    def baseline(self, workspace, entity, key):
        # Deliberately simple latest-record baseline: ignores requested dates and disagreements.
        with self.connect() as db:
            row = db.execute(
                """select f.* from facts f join versions v on f.version_id=v.id join source_policy p on p.workspace=v.workspace and p.source_id=v.source_id
              where v.workspace=? and p.approved=1 and lower(f.entity)=lower(?) and lower(f.key)=lower(?) order by v.observed_at desc,v.version desc,f.id desc limit 1""",
                (workspace, entity, key),
            ).fetchone()
        return (
            {"status": "answer", "value": row["value"], "evidence_ids": [row["id"]]}
            if row
            else {"status": "review", "value": None, "evidence_ids": []}
        )

    def cached(self, workspace, run_id, input_hash):
        with self.connect() as db:
            row = db.execute(
                "select * from runs where workspace=? and run_id=?", (workspace, run_id)
            ).fetchone()
        if row and row["input_hash"] != input_hash:
            raise ValueError(
                "run ID already used for different inputs or changed memory"
            )
        return json.loads(row["result"]) if row else None

    def save_run(self, workspace, run_id, input_hash, result):
        with self.connect() as db:
            db.execute(
                "insert into runs values(?,?,?,?)",
                (workspace, run_id, input_hash, json.dumps(result)),
            )

    def get_run(self, workspace, run_id):
        with self.connect() as db:
            row = db.execute(
                "select result from runs where workspace=? and run_id=?",
                (workspace, run_id),
            ).fetchone()
        if not row:
            raise KeyError("run not found")
        result = json.loads(row["result"])
        if result.get("memory_fingerprint") != self.fingerprint(workspace):
            raise ValueError("memory changed; rerun before reading stored evidence")
        return result
