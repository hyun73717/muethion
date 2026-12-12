"""개발용 가짜 LLM. API 키 없이 화면을 만들고 확인할 때 쓴다.

    MUETHION_FAKE_LLM=1 muethion-server

실제 튜터처럼 굴지 않는다. 도구 호출 → 답변 흐름이 화면에 어떻게 보이는지만 확인한다.
"""

from __future__ import annotations

import re
from types import SimpleNamespace as NS

_NUM = re.compile(r"(-?\d+(?:\.\d+)?(?:e[+-]?\d+)?)\s*([A-Za-z/^*0-9²³]+)?")


class ScriptedClient:
    def __init__(self) -> None:
        self.beta = NS(messages=NS(create=self._create))
        self._n = 0

    def _create(self, **params):
        last = params["messages"][-1]
        content = last["content"]
        if isinstance(content, list) and content and content[0].get("type") == "tool_result":
            return NS(stop_reason="end_turn", content=[NS(type="text", text=(
                "(오프라인 데모 응답) 지금까지 기록된 값을 확인했어요. "
                "실제 힌트는 GPT(또는 Claude)에 연결하면 나옵니다. 왼쪽 슬라이더로 값을 바꿔 보세요."
            ))])
        self._n += 1
        return NS(stop_reason="tool_use", content=[NS(type="tool_use", id=f"demo{self._n}", name="scene_state", input={})])
