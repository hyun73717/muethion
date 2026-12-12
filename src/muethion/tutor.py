"""LLM 대화층: Claude에 지침과 도구를 주고, 도구 호출을 계산 검증층으로 넘긴다.

LLM은 장면 이해와 힌트만 맡는다. 숫자는 tools.run_tool 을 거쳐서만 나온다.
"""

from __future__ import annotations

import base64
import mimetypes
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from . import data, tools
from .session import Scene

DEFAULT_MODEL = "claude-opus-5-5"
LEVELS = ("초등", "중등", "고등", "성인")
MAX_TOOL_ROUNDS = 12
FALLBACK_BETA = "server-side-fallback-2026-07-01"
WEB_SEARCH_TOOL = {"type": "web_search_20260318", "name": "web_search", "max_uses": 3}


def build_system_prompt(case: dict | None, level: str) -> str:
    base = (data.prompts_dir() / "tutor_ko.md").read_text(encoding="utf-8")
    parts = [base, f"# 현재 사용자\n\n수준: {level}"]
    if case:
        targets = [t["label"] for t in case.get("targets", []) if level in t.get("levels", LEVELS)]
        refs = "\n".join(
            f"- {r['name']}: 보통 {r['typical']} ({r['rationale']})" for r in case.get("reference_objects", [])
        )
        notes = "\n".join(f"- {n}" for n in case.get("tutor_notes", []))
        names = ", ".join(f"{v['name']}({v['label']})" for v in case.get("variables", []))
        parts.append(
            f"# 오늘의 사례: {case['title']}\n\n"
            f"장면: {case['scene'].strip()}\n\n"
            f"자로 삼을 수 있는 것:\n{refs}\n\n"
            f"이 수준에서 다룰 계산 항목: {', '.join(targets)}\n\n"
            f"풀이 방향(당신만 보는 메모, 사용자에게 그대로 읽어 주지 않는다):\n{notes}\n\n"
            f"권장 변수 이름(화면의 시각화와 슬라이더가 이 이름으로 연결되므로 가능한 한 그대로 쓴다): {names}"
        )
    return "\n\n".join(parts)


def image_block(path: Path) -> dict:
    media_type = mimetypes.guess_type(path.name)[0] or "image/png"
    if media_type not in ("image/png", "image/jpeg", "image/gif", "image/webp"):
        raise ValueError(f"지원하지 않는 이미지 형식입니다: {media_type}")
    return {
        "type": "image",
        "source": {"type": "base64", "media_type": media_type, "data": base64.b64encode(path.read_bytes()).decode()},
    }


@dataclass
class TurnResult:
    text: str
    tool_calls: list[dict] = field(default_factory=list)
    stop_reason: str = ""


class Tutor:
    def __init__(
        self,
        client: Any,
        scene: Scene,
        case: dict | None = None,
        model: str = DEFAULT_MODEL,
        effort: str = "medium",
        web_search: bool = False,
        on_tool: Callable[[str, dict, str, bool], None] | None = None,
    ):
        self.client = client
        self.scene = scene
        self.case = case
        self.model = model
        self.effort = effort
        self.web_search = web_search
        self.on_tool = on_tool
        self.concept_map = data.ConceptMap.load()
        self.system = build_system_prompt(case, scene.level)
        self.messages: list[dict] = []

    def _tools(self) -> list[dict]:
        out = [dict(t) for t in tools.TOOLS]
        if self.web_search:
            out.append(WEB_SEARCH_TOOL)
        return out

    def _request(self) -> Any:
        return self.client.beta.messages.create(
            model=self.model,
            max_tokens=16000,
            system=self.system,
            messages=self.messages,
            tools=self._tools(),
            thinking={"type": "adaptive"},
            output_config={"effort": self.effort},
            cache_control={"type": "ephemeral"},
            betas=[FALLBACK_BETA],
            fallbacks="default",
        )

    def send(self, text: str, images: list[Path | dict] | None = None) -> TurnResult:
        """images: 파일 경로 또는 이미 만든 image 블록(dict)."""
        content: list[dict] = [p if isinstance(p, dict) else image_block(p) for p in images or []]
        content.append({"type": "text", "text": text})
        self.messages.append({"role": "user", "content": content})
        calls: list[dict] = []

        for _ in range(MAX_TOOL_ROUNDS):
            response = self._request()
            self.messages.append({"role": "assistant", "content": response.content})
            stop = response.stop_reason

            if stop == "refusal":
                return TurnResult("(이 요청에는 답할 수 없다는 응답을 받았습니다. 장면을 다르게 설명해 주세요.)", calls, stop)
            if stop == "pause_turn":
                continue
            if stop != "tool_use":
                text_out = "\n".join(b.text for b in response.content if getattr(b, "type", "") == "text").strip()
                if stop == "max_tokens":
                    text_out += "\n(응답이 길어 중간에 끊겼습니다.)"
                return TurnResult(text_out, calls, stop)

            results = []
            for block in response.content:
                if getattr(block, "type", "") != "tool_use":
                    continue
                out, is_error = tools.run_tool(self.scene, block.name, block.input, self.concept_map)
                calls.append({"name": block.name, "input": block.input, "output": out, "is_error": is_error})
                if self.on_tool:
                    self.on_tool(block.name, block.input, out, is_error)
                results.append({"type": "tool_result", "tool_use_id": block.id, "content": out, "is_error": is_error})
            self.messages.append({"role": "user", "content": results})

        return TurnResult("(도구 호출이 너무 길게 이어져 멈췄습니다. 질문을 조금 좁혀 주세요.)", calls, "tool_round_limit")
