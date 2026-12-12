from types import SimpleNamespace as NS

import pytest
from fastapi.testclient import TestClient

from muethion.server import create_app


class Fake:
    def __init__(self, responses):
        self.responses = list(responses)
        self.beta = NS(messages=NS(create=lambda **p: self.responses.pop(0)))


def tool_use(id_, tool_name, **inp):
    return NS(type="tool_use", id=id_, name=tool_name, input=inp)


@pytest.fixture
def api():
    holder = {}
    app = create_app(lambda: holder["client"], provider="claude")
    return TestClient(app), holder


def test_cases_hide_tutor_notes_and_reference(api):
    c, _ = api
    cases = c.get("/api/cases").json()
    assert {x["id"] for x in cases} == {"cannon", "iron-man", "ace-fire", "shinra-tensei"}
    for x in cases:
        assert "tutor_notes" not in x and "reference_solution" not in x
        assert x["visual"]["kind"] and x["sliders"]


def test_reference_then_slider_recomputes(api):
    c, _ = api
    sid = c.post("/api/sessions", json={"case_id": "cannon", "level": "고등"}).json()["id"]
    scene = c.post(f"/api/sessions/{sid}/reference").json()["scene"]
    assert scene["values"]["R"]["si"] == pytest.approx(883.10, rel=1e-4)
    res = c.post(f"/api/sessions/{sid}/inputs", json={"name": "theta", "value": "45 deg"}).json()
    assert res["scene"]["values"]["R"]["si"] == pytest.approx(10000 / 9.80665)
    assert any(ch["name"] == "R" for ch in res["recomputed"])
    assert c.post(f"/api/sessions/{sid}/inputs", json={"name": "theta", "value": "abc ???"}).status_code == 400


def test_message_runs_tools_and_returns_scene(api):
    c, holder = api
    holder["client"] = Fake([
        NS(stop_reason="tool_use", content=[tool_use("t1", "record_value", name="v0", value="100 m/s", label="포구 속력", rationale="옛 대포", source="estimate")]),
        NS(stop_reason="end_turn", content=[NS(type="text", text="좋아요. 각도는 몇 도로 해 볼까요?")]),
    ])
    sid = c.post("/api/sessions", json={"case_id": "cannon"}).json()["id"]
    r = c.post(f"/api/sessions/{sid}/messages", json={"text": "시작할게요"}).json()
    assert r["text"].startswith("좋아요")
    assert r["tool_calls"][0]["name"] == "record_value"
    assert r["scene"]["values"]["v0"]["si"] == 100


def test_message_errors_are_reported_and_history_rolled_back(api):
    c, holder = api

    def boom(**p):
        raise RuntimeError("network down")

    holder["client"] = NS(beta=NS(messages=NS(create=boom)))
    sid = c.post("/api/sessions", json={}).json()["id"]
    r = c.post(f"/api/sessions/{sid}/messages", json={"text": "hi"})
    assert r.status_code == 502 and "network down" in r.json()["detail"]
    bad_img = c.post(f"/api/sessions/{sid}/messages", json={"text": "hi", "image_base64": "@@", "media_type": "image/png"})
    assert bad_img.status_code == 400


def test_missing_credentials_is_503():
    def no_creds():
        raise RuntimeError("no key")

    c = TestClient(create_app(no_creds, provider="claude"))
    sid = c.post("/api/sessions", json={}).json()["id"]
    assert c.post(f"/api/sessions/{sid}/messages", json={"text": "hi"}).status_code == 503


def test_concept_path_and_unknown_session(api):
    c, _ = api
    sid = c.post("/api/sessions", json={"case_id": "iron-man", "level": "중등"}).json()["id"]
    path = c.get(f"/api/sessions/{sid}/concepts/air_drag").json()["path"]
    assert path[-1]["id"] == "air_drag"
    assert c.get("/api/sessions/nope").status_code == 404
    assert c.post("/api/sessions", json={"level": "대학"}).status_code == 400
    assert len(c.get("/api/concepts").json()["concepts"]) > 20


def test_slider_values_are_in_slider_units(api):
    c, _ = api
    sid = c.post("/api/sessions", json={"case_id": "shinra-tensei"}).json()["id"]
    scene = c.post(f"/api/sessions/{sid}/reference").json()["scene"]
    assert scene["sliders"]["rho"] == pytest.approx(1.8)  # t/m^3 (SI로는 1800)
    assert scene["values"]["rho"]["si"] == pytest.approx(1800)
