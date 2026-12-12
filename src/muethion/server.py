"""계산 검증 서버: 웹 화면과 LLM 대화층·계산 검증층을 잇는 HTTP API.

    uvicorn muethion.server:app --reload       # 또는 muethion-server

LLM은 MUETHION_LLM 으로 고른다(기본 openai, 또는 claude). 화면은 이 서버가 돌려주는 숫자(values)만 그린다. 슬라이더도 /inputs 로 값을 보내
계산 검증층에서 다시 계산한 결과를 받아 재생한다.
"""

from __future__ import annotations

import base64
import binascii
import os
import threading
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import calc, data
from .reference import apply_reference
from .session import Scene
from .llm import credential_help, make_client, make_tutor, provider_from_env
from .tutor import LEVELS

WEB_DIST = data.REPO_ROOT / "web" / "dist"
PUBLIC_CASE_KEYS = ("id", "title", "source", "difficulty", "domains", "concepts", "scene",
                    "reference_objects", "targets", "variables", "visual", "sliders")
MAX_IMAGE_BYTES = 5 * 1024 * 1024


class NewSession(BaseModel):
    case_id: str | None = None
    level: str = "고등"


class Message(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    image_base64: str | None = None
    media_type: str | None = None


class InputChange(BaseModel):
    name: str
    value: str


@dataclass
class Session:
    id: str
    scene: Scene
    case: dict | None
    tutor: Any = None
    lock: threading.Lock = field(default_factory=threading.Lock)


def public_case(case: dict) -> dict:
    """화면에 보내는 사례 정보. 튜터 메모와 기준 풀이 숫자는 보내지 않는다."""
    return {k: case[k] for k in PUBLIC_CASE_KEYS if k in case}


def scene_payload(scene: Scene, case: dict | None = None) -> dict:
    try:
        values = scene.values_si()
        variables = scene.variables()
    except calc.CalcError:
        values, variables = {}, {}
    sliders = {}
    for sl in (case or {}).get("sliders", []):
        q = variables.get(sl["name"])
        if q is None or sl["name"] not in scene.inputs:
            continue
        try:
            sliders[sl["name"]] = float(q.to(sl["unit"]).magnitude) if sl.get("unit") else float(q.magnitude)
        except Exception:
            continue  # 단위가 맞지 않으면 슬라이더를 비활성으로 둔다
    return {**scene.summary(), "values": values, "sliders": sliders, "level": scene.level, "case_id": scene.case_id}


def create_app(
    client_factory: Callable[[], Any] | None = None,
    provider: str | None = None,
    model: str | None = None,
) -> FastAPI:
    """provider: "openai"(기본) 또는 "claude". client_factory를 주면 그 클라이언트를 쓴다(테스트·가짜 LLM)."""
    app = FastAPI(title="muethion", version="0.1.0")
    sessions: dict[str, Session] = {}
    provider = provider or provider_from_env()
    factory = client_factory or (lambda: make_client(provider))
    extra = {"web_search": os.environ.get("MUETHION_WEB_SEARCH") == "1"} if provider == "claude" else {}

    def get(sid: str) -> Session:
        if sid not in sessions:
            raise HTTPException(404, "세션이 없습니다. 새로 시작해 주세요.")
        return sessions[sid]

    @app.get("/api/health")
    def health() -> dict:
        return {"ok": True, "provider": provider}

    @app.get("/api/cases")
    def cases() -> list[dict]:
        return [public_case(data.load_case(c["id"])) for c in data.list_cases()]

    @app.get("/api/cases/{case_id}")
    def case(case_id: str) -> dict:
        try:
            return public_case(data.load_case(case_id))
        except KeyError as exc:
            raise HTTPException(404, exc.args[0]) from exc

    @app.get("/api/concepts")
    def concepts() -> dict:
        cmap = data.ConceptMap.load()
        return {"concepts": [
            {"id": c.id, "name": c.name, "prereqs": list(c.prereqs), "curriculum": c.curriculum, "foundational": c.foundational}
            for c in cmap.by_id.values()
        ]}

    @app.post("/api/sessions")
    def new_session(body: NewSession) -> dict:
        if body.level not in LEVELS:
            raise HTTPException(400, f"수준은 {', '.join(LEVELS)} 중 하나입니다.")
        case_data = None
        if body.case_id:
            try:
                case_data = data.load_case(body.case_id)
            except KeyError as exc:
                raise HTTPException(404, exc.args[0]) from exc
        sid = uuid.uuid4().hex[:12]
        sessions[sid] = Session(sid, Scene(case_id=body.case_id, level=body.level), case_data)
        return {"id": sid, "scene": scene_payload(sessions[sid].scene, case_data)}

    @app.get("/api/sessions/{sid}")
    def session_state(sid: str) -> dict:
        return {"id": sid, "scene": scene_payload(get(sid).scene, get(sid).case)}

    @app.post("/api/sessions/{sid}/messages")
    def message(sid: str, body: Message) -> dict:
        s = get(sid)
        images: list[dict] = []
        if body.image_base64:
            if body.media_type not in ("image/png", "image/jpeg", "image/gif", "image/webp"):
                raise HTTPException(400, "PNG, JPEG, GIF, WebP 이미지만 올릴 수 있습니다.")
            try:
                raw = base64.b64decode(body.image_base64, validate=True)
            except binascii.Error as exc:
                raise HTTPException(400, "이미지 데이터가 올바르지 않습니다.") from exc
            if len(raw) > MAX_IMAGE_BYTES:
                raise HTTPException(413, "이미지는 5 MB 이하로 올려 주세요.")
            images.append({"type": "image", "source": {"type": "base64", "media_type": body.media_type, "data": body.image_base64}})
        with s.lock:
            if s.tutor is None:
                try:
                    client = factory()
                except Exception as exc:  # 자격 증명이 없을 때 등
                    raise HTTPException(503, f"{provider} 에 연결할 수 없습니다: {exc}. {credential_help(provider)}") from exc
                s.tutor = make_tutor(provider, client, s.scene, s.case, model=model, **extra)
            before = len(s.tutor.messages)
            try:
                result = s.tutor.send(body.text, images)
            except Exception as exc:
                del s.tutor.messages[before:]  # 실패한 턴은 대화 기록에서 뺀다
                status = getattr(exc, "status_code", None)
                raise HTTPException(status if isinstance(status, int) else 502, f"LLM 요청 실패: {exc}") from exc
        return {
            "text": result.text,
            "stop_reason": result.stop_reason,
            "tool_calls": [{"name": c["name"], "input": c["input"], "output": c["output"], "is_error": c["is_error"]} for c in result.tool_calls],
            "scene": scene_payload(s.scene, s.case),
        }

    @app.post("/api/sessions/{sid}/inputs")
    def change_input(sid: str, body: InputChange) -> dict:
        s = get(sid)
        with s.lock:
            old = s.scene.inputs.get(body.name)
            try:
                res = s.scene.set_input(
                    body.name, body.value,
                    source="user",
                    label=old.label if old else "",
                    rationale=old.rationale if old else "",
                )
            except calc.CalcError as exc:
                raise HTTPException(400, str(exc)) from exc
        return {**res, "scene": scene_payload(s.scene, s.case)}

    @app.post("/api/sessions/{sid}/reference")
    def load_reference(sid: str) -> dict:
        s = get(sid)
        if not s.case:
            raise HTTPException(400, "사례가 없는 세션입니다.")
        with s.lock:
            res = apply_reference(s.scene, s.case)
        return {**res, "scene": scene_payload(s.scene, s.case)}

    @app.get("/api/sessions/{sid}/concepts/{concept_id}")
    def concept_path(sid: str, concept_id: str) -> dict:
        s = get(sid)
        try:
            return {"path": data.ConceptMap.load().path_to(concept_id, s.scene.known_concepts)}
        except KeyError as exc:
            raise HTTPException(404, exc.args[0]) from exc

    @app.post("/api/sessions/{sid}/save")
    def save(sid: str) -> dict:
        s = get(sid)
        path = s.scene.save(Path("sessions") / f"{s.scene.case_id or 'free'}-{sid}.json")
        return {"path": str(path)}

    if WEB_DIST.exists():
        app.mount("/assets", StaticFiles(directory=WEB_DIST / "assets"), name="assets")

        @app.get("/{path:path}")
        def spa(path: str) -> FileResponse:
            target = (WEB_DIST / path).resolve()
            if path and target.is_file() and WEB_DIST.resolve() in target.parents:
                return FileResponse(target)
            return FileResponse(WEB_DIST / "index.html")

    return app


def _make_default_app() -> FastAPI:
    if os.environ.get("MUETHION_FAKE_LLM") == "1":
        from .devtools import ScriptedClient

        return create_app(ScriptedClient, provider="claude")  # 가짜 LLM은 Claude 응답 모양을 흉내 낸다
    return create_app()


app = _make_default_app()


def main() -> None:
    import uvicorn

    uvicorn.run("muethion.server:app", host=os.environ.get("HOST", "127.0.0.1"), port=int(os.environ.get("PORT", "8000")))
