"""LLM 대화층(OpenAI GPT 버전). tutor.Tutor 와 같은 모양(send, messages)으로 쓴다.

지침(prompts/tutor_ko.md)과 도구(tools.TOOLS)는 Claude 버전과 똑같이 쓴다.
숫자는 여전히 tools.run_tool(계산 검증층)을 거쳐서만 나온다.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Callable

from . import data, tools
from .session import Scene
from .tutor import MAX_TOOL_ROUNDS, TurnResult, build_system_prompt, image_block

DEFAULT_OPENAI_MODEL = os.environ.get("MUETHION_OPENAI_MODEL", "gpt-5.5")


def openai_tools() -> list[dict]:
    return [
        {"type": "function", "function": {"name": t["name"], "description": t["description"], "parameters": t["input_schema"]}}
        for t in tools.TOOLS
    ]


def _image_part(block: dict) -> dict:
    src = block["source"]
    return {"type": "image_url", "image_url": {"url": f"data:{src['media_type']};base64,{src['data']}"}}


class OpenAITutor:
    def __init__(
        self,
        client: Any,
        scene: Scene,
        case: dict | None = None,
        model: str | None = None,
        on_tool: Callable[[str, dict, str, bool], None] | None = None,
    ):
        self.client = client
        self.scene = scene
        self.case = case
        self.model = model or DEFAULT_OPENAI_MODEL
        self.on_tool = on_tool
        self.concept_map = data.ConceptMap.load()
        self.messages: list[dict] = [{"role": "system", "content": build_system_prompt(case, scene.level)}]

    def send(self, text: str, images: list[Path | dict] | None = None) -> TurnResult:
        parts: list[dict] = [_image_part(p if isinstance(p, dict) else image_block(p)) for p in images or []]
        parts.append({"type": "text", "text": text})
        self.messages.append({"role": "user", "content": parts})
        calls: list[dict] = []

        for _ in range(MAX_TOOL_ROUNDS):
            response = self.client.chat.completions.create(model=self.model, messages=self.messages, tools=openai_tools())
            choice = response.choices[0]
            msg = choice.message
            tool_calls = list(msg.tool_calls or [])
            assistant: dict = {"role": "assistant", "content": msg.content or ""}
            if tool_calls:
                assistant["tool_calls"] = [
                    {"id": c.id, "type": "function", "function": {"name": c.function.name, "arguments": c.function.arguments}}
                    for c in tool_calls
                ]
            self.messages.append(assistant)

            if getattr(msg, "refusal", None):
                return TurnResult(f"(답할 수 없다는 응답을 받았습니다: {msg.refusal})", calls, "refusal")
            if not tool_calls:
                text_out = (msg.content or "").strip()
                if choice.finish_reason == "length":
                    text_out += "\n(응답이 길어 중간에 끊겼습니다.)"
                return TurnResult(text_out, calls, choice.finish_reason or "stop")

            for c in tool_calls:
                try:
                    args = json.loads(c.function.arguments or "{}")
                except json.JSONDecodeError:
                    args = None
                if isinstance(args, dict):
                    out, is_error = tools.run_tool(self.scene, c.function.name, args, self.concept_map)
                else:
                    out, is_error = json.dumps({"error": "도구 입력이 올바른 JSON 객체가 아닙니다."}, ensure_ascii=False), True
                    args = {}
                calls.append({"name": c.function.name, "input": args, "output": out, "is_error": is_error})
                if self.on_tool:
                    self.on_tool(c.function.name, args, out, is_error)
                self.messages.append({"role": "tool", "tool_call_id": c.id, "content": out})

        return TurnResult("(도구 호출이 너무 길게 이어져 멈췄습니다. 질문을 조금 좁혀 주세요.)", calls, "tool_round_limit")
