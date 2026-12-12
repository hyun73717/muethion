"""어떤 LLM으로 튜터를 돌릴지 고른다. 지침과 계산 도구는 공급자와 무관하게 같다.

    MUETHION_LLM=openai   (기본) OPENAI_API_KEY 필요, 모델은 MUETHION_OPENAI_MODEL (기본 gpt-5.5)
    MUETHION_LLM=claude   ant auth login 또는 ANTHROPIC_API_KEY 필요, 모델은 MUETHION_MODEL
"""

from __future__ import annotations

import os
from typing import Any

from .session import Scene

PROVIDERS = ("openai", "claude")
DEFAULT_PROVIDER = "openai"


def provider_from_env() -> str:
    p = os.environ.get("MUETHION_LLM", DEFAULT_PROVIDER).strip().lower()
    if p not in PROVIDERS:
        raise ValueError(f"MUETHION_LLM 은(는) {', '.join(PROVIDERS)} 중 하나여야 합니다: {p}")
    return p


def make_client(provider: str) -> Any:
    if provider == "openai":
        if not os.environ.get("OPENAI_API_KEY"):
            raise RuntimeError("OPENAI_API_KEY 가 설정되어 있지 않습니다")
        import openai

        return openai.OpenAI()
    import anthropic

    return anthropic.Anthropic()


def make_tutor(provider: str, client: Any, scene: Scene, case: dict | None, model: str | None = None, **kw: Any):
    if provider == "openai":
        from .tutor_openai import OpenAITutor

        return OpenAITutor(client, scene, case, model=model, on_tool=kw.get("on_tool"))
    from .tutor import DEFAULT_MODEL, Tutor

    return Tutor(client, scene, case, model=model or os.environ.get("MUETHION_MODEL", DEFAULT_MODEL), **kw)


def credential_help(provider: str) -> str:
    if provider == "openai":
        return "OPENAI_API_KEY 환경 변수를 설정하세요 (README의 실행 방법 참고)."
    return "`ant auth login` 으로 로그인하거나 ANTHROPIC_API_KEY 를 설정하세요."
