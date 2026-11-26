import json
from types import SimpleNamespace

import httpx
from openai import OpenAI

from atlas.config import Settings
from atlas.llm import plan_question
from atlas.models import SchemaInfo


def test_llm_json_plan_and_no_secret_in_prompt(monkeypatch):
    seen = {}

    class FakeCompletions:
        def create(self, **kwargs):
            seen.update(kwargs)
            message = SimpleNamespace(content='{"status":"clarify","plan":null,"message":"¿Qué criterio?"}')
            return SimpleNamespace(choices=[SimpleNamespace(message=message)])

    class FakeOpenAI:
        def __init__(self, **kwargs):
            seen["client"] = kwargs
            self.chat = SimpleNamespace(completions=FakeCompletions())

    monkeypatch.setattr("atlas.llm.OpenAI", FakeOpenAI)
    settings = Settings(llm_api_key="secret-key", llm_model="fake-model")
    result = plan_question("Mejores clientes", SchemaInfo(schema_name="public", tables=[]), settings)
    assert result.status == "clarify"
    assert seen["model"] == "fake-model"
    assert seen["response_format"] == {"type": "json_object"}
    assert "secret-key" not in str(seen["messages"])


def test_openai_compatible_http_request(monkeypatch):
    captured = {}

    def respond(request: httpx.Request):
        captured["path"] = request.url.path
        captured["auth"] = request.headers.get("authorization")
        captured["payload"] = json.loads(request.content)
        return httpx.Response(200, json={
            "id": "test-completion", "object": "chat.completion", "created": 0, "model": "demo/model",
            "choices": [{"index": 0, "finish_reason": "stop", "message": {
                "role": "assistant", "content": '{"status":"clarify","message":"¿Qué criterio?"}',
            }}],
        })

    real_client = OpenAI
    http_client = httpx.Client(transport=httpx.MockTransport(respond))
    monkeypatch.setattr("atlas.llm.OpenAI", lambda **kwargs: real_client(**kwargs, http_client=http_client))
    settings = Settings(llm_api_key="test-token", llm_model="demo/model", llm_base_url="https://example.test/v1")
    result = plan_question("Mejores clientes", SchemaInfo(schema_name="public", tables=[]), settings)
    assert result.status == "clarify"
    assert captured["path"] == "/v1/chat/completions"
    assert captured["auth"] == "Bearer test-token"
    assert captured["payload"]["response_format"] == {"type": "json_object"}
