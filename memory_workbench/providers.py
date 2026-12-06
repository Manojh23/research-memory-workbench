import json
from urllib.parse import urlparse
import httpx
from .models import Answer, LookupArgs, SearchArgs

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "lookup_fact",
            "description": "Resolve one entity/key using admitted temporal memory.",
            "parameters": LookupArgs.model_json_schema(),
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_memory",
            "description": "Search admitted memory using local lexical retrieval.",
            "parameters": SearchArgs.model_json_schema(),
        },
    },
]


class ReferenceProvider:
    mode = "reference"

    def step(self, messages, request):
        if messages[-1]["role"] != "tool":
            return {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": "lookup-1",
                        "type": "function",
                        "function": {
                            "name": "lookup_fact",
                            "arguments": json.dumps(
                                {"entity": request["entity"], "key": request["key"]}
                            ),
                        },
                    }
                ],
            }, {}
        observation = json.loads(messages[-1]["content"])
        ready = observation.get("status") == "ready"
        answer = Answer(
            status="answer" if ready else "review",
            value=observation.get("value") if ready else None,
            evidence_ids=[r["id"] for r in observation.get("facts", [])][:10]
            if ready
            else [],
        )
        return {"role": "assistant", "content": answer.model_dump_json()}, {}


class LocalProvider:
    mode = "local"

    def __init__(self, base_url, model, client=None):
        parsed = urlparse(base_url)
        if (
            parsed.scheme not in ("http", "https")
            or parsed.hostname not in ("127.0.0.1", "localhost", "::1")
            or parsed.username
            or parsed.password
        ):
            raise ValueError("local provider must use an explicit loopback URL")
        self.url = base_url.rstrip("/") + "/chat/completions"
        self.model = model
        self.client = client or httpx.Client(
            trust_env=False, timeout=20, follow_redirects=False
        )

    def step(self, messages, request):
        response = self.client.post(
            self.url,
            json={
                "model": self.model,
                "messages": messages,
                "tools": TOOLS,
                "tool_choice": "auto",
                "temperature": 0,
                "max_tokens": 400,
            },
        )
        response.raise_for_status()
        data = response.json()
        return data["choices"][0]["message"], data.get("usage", {})
