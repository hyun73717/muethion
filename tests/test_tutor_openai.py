"""OpenAI(GPT) 튜터 루프를 API 없이 점검한다."""

import json
from types import SimpleNamespace as NS

import pytest
from fastapi.testclient import TestClient

from muethion import data
from muethion.server import create_app
from muethion.session import Scene
from muethion.tutor_openai import OpenAITutor


def call(id_, fn_name, **args):
    return NS(id=id_, type="function", function=NS(name=fn_name, arguments=json.dumps(args, ensure_ascii=False)))


def resp(content=None, tool_calls=None, finish="stop", refusal=None):
    msg = NS(content=content, tool_calls=tool_calls, refusal=refusal)
    return NS(choices=[NS(message=msg, finish_reason=finish)])


class FakeOpenAI:
    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []
        self.chat = NS(completions=NS(create=self._create))

    def _create(self, **params):
        self.requests.append({**params, "messages": list(params["messages"])})
        return self.responses.pop(0)


def test_tool_calls_go_through_calculator():
    client = FakeOpenAI([
        resp(tool_calls=[
            call("c1", "record_value", name="v0", value="100 m/s", label="포구 속력", rationale="옛 대포", source="estimate"),
            call("c2", "record_value", name="theta", value="30 deg", label="각도", rationale="처음", source="estimate"),
        ], finish="tool_calls"),
        resp(tool_calls=[call("c3", "check_answer", user_value="883 m", expression="v0^2*sin(2*theta)/g", tolerance_pct=2)], finish="tool_calls"),
        resp(content="맞았어요! 이번엔 최고 높이를 구해 볼까요?"),
    ])
    scene = Scene(level="고등")
    t = OpenAITutor(client, scene, data.load_case("cannon"), model="test-model")
    r = t.send("사거리 883 m 나왔어요")
    assert r.text.startswith("맞았어요")
    assert [c["name"] for c in r.tool_calls] == ["record_value", "record_value", "check_answer"]
    assert '"correct"' in r.tool_calls[2]["output"]
    req = client.requests[1]
    assert req["model"] == "test-model"
    assert req["messages"][0]["role"] == "system" and "대포" in req["messages"][0]["content"]
    assert [m["role"] for m in req["messages"][-3:]] == ["assistant", "tool", "tool"]
    assert req["tools"][0]["type"] == "function" and req["tools"][0]["function"]["name"] == "record_value"


def test_bad_json_arguments_become_tool_error_and_refusal_is_handled():
    bad = NS(id="x", type="function", function=NS(name="calculate", arguments="{not json"))
    client = FakeOpenAI([resp(tool_calls=[bad], finish="tool_calls"), resp(content="다시 해 볼게요")])
    r = OpenAITutor(client, Scene()).send("hi")
    assert r.tool_calls[0]["is_error"]
    assert client.requests[1]["messages"][-1]["role"] == "tool"

    r2 = OpenAITutor(FakeOpenAI([resp(refusal="no")]), Scene()).send("hi")
    assert r2.stop_reason == "refusal"


def test_image_is_sent_as_data_url():
    client = FakeOpenAI([resp(content="사진 봤어요")])
    block = {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "AAAA"}}
    OpenAITutor(client, Scene()).send("이 장면", [block])
    parts = client.requests[0]["messages"][-1]["content"]
    assert parts[0] == {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}}


def test_server_uses_openai_by_default(monkeypatch):
    monkeypatch.delenv("MUETHION_LLM", raising=False)
    holder = {"client": FakeOpenAI([resp(content="안녕하세요")])}
    c = TestClient(create_app(lambda: holder["client"]))
    assert c.get("/api/health").json()["provider"] == "openai"
    sid = c.post("/api/sessions", json={"case_id": "cannon"}).json()["id"]
    assert c.post(f"/api/sessions/{sid}/messages", json={"text": "hi"}).json()["text"] == "안녕하세요"


def test_missing_openai_key_gives_clear_503(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    c = TestClient(create_app(provider="openai"))
    sid = c.post("/api/sessions", json={}).json()["id"]
    r = c.post(f"/api/sessions/{sid}/messages", json={"text": "hi"})
    assert r.status_code == 503 and "OPENAI_API_KEY" in r.json()["detail"]


def test_unknown_provider_rejected(monkeypatch):
    monkeypatch.setenv("MUETHION_LLM", "gemini")
    with pytest.raises(ValueError):
        create_app()
