"""LLM이 호출하는 도구 정의와 실행기.

도구 이름과 입력 형식은 LLM 공급자와 무관하게 유지한다. 다른 LLM을 붙일 때도
TOOLS의 input_schema를 그대로 옮기고 run_tool만 호출하면 된다.
"""

from __future__ import annotations

import json
from typing import Any

from . import calc, data
from .session import Scene

TOOLS: list[dict[str, Any]] = [
    {
        "name": "record_value",
        "description": (
            "장면에 쓸 입력값을 기록한다. 근거를 든 추정값, 사용자가 정한 값, 웹이나 자료에서 찾은 값에 쓴다. "
            "같은 이름으로 다시 기록하면 값이 바뀌고, 그 값에 기대는 계산 결과가 모두 다시 계산된다. "
            "value에는 반드시 단위를 붙인다(예: '10 m', '1.8 t/m^3'). 단위가 없는 수는 '50' 처럼 쓴다."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "영문 변수 이름. 예: H_bldg, rho"},
                "value": {"type": "string", "description": "단위를 포함한 값. 예: '10 m'"},
                "label": {"type": "string", "description": "사용자에게 보여 줄 한국어 이름. 예: 남은 건물 높이"},
                "rationale": {"type": "string", "description": "이 값을 고른 근거"},
                "source": {"type": "string", "enum": ["estimate", "user", "reference", "web"]},
            },
            "required": ["name", "value", "label", "rationale", "source"],
        },
    },
    {
        "name": "calculate",
        "description": (
            "장면에 기록된 값으로 수식을 계산한다. 사용자에게 보여 주는 모든 숫자는 이 도구나 check_answer에서 나와야 한다. "
            "수식에는 기록된 변수 이름, 숫자, + - * / ^ ( ), sqrt sin cos tan log exp pi, 중력가속도 g 를 쓸 수 있다. "
            "unit으로 결과 단위를 정한다(예: 'm^3', 'kg', 'J', 'tTNT', 'ktTNT'). store_as를 주면 결과를 그 이름으로 저장해 다음 계산에 쓸 수 있다."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "expression": {"type": "string"},
                "unit": {"type": "string", "description": "결과 단위. 없으면 빈 문자열"},
                "store_as": {"type": "string", "description": "저장할 영문 이름. 저장하지 않으면 빈 문자열"},
                "label": {"type": "string", "description": "저장할 때 붙일 한국어 이름"},
            },
            "required": ["expression", "unit", "store_as", "label"],
        },
    },
    {
        "name": "check_answer",
        "description": (
            "사용자가 직접 계산한 값이 맞는지 검증한다. 기대값은 돌려주지 않고 맞음/큼/작음, 상대 오차, 흔한 실수 패턴만 알려 준다. "
            "사용자가 숫자를 말하면 칭찬하거나 고치기 전에 반드시 이 도구로 확인한다."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "user_value": {"type": "string", "description": "사용자가 말한 값과 단위. 예: '196000 m^2'"},
                "expression": {"type": "string", "description": "기대값을 계산하는 수식(기록된 변수 사용)"},
                "tolerance_pct": {"type": "number", "description": "허용 오차(%). 어림셈이면 5~10"},
            },
            "required": ["user_value", "expression", "tolerance_pct"],
        },
    },
    {
        "name": "lookup_formula",
        "description": "공식 라이브러리에서 공식을 찾는다. 검색어는 공식 id, 한국어 이름 일부, 개념 id 중 하나. 맞는 것이 없으면 전체 목록을 준다.",
        "input_schema": {
            "type": "object",
            "properties": {"query": {"type": "string"}},
            "required": ["query"],
        },
    },
    {
        "name": "concept_path",
        "description": (
            "개념 지도에서 어떤 개념을 이해하는 데 필요한 하위 개념 경로를 먼저 배울 것부터 돌려준다. "
            "사용자가 이미 아는 개념은 known=true 로 표시되고 그 아래로는 내려가지 않는다. 사용자가 막혔을 때 쓴다."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"concept_id": {"type": "string"}},
            "required": ["concept_id"],
        },
    },
    {
        "name": "mark_concept",
        "description": "사용자가 어떤 개념을 이해했다(known=true) 또는 아직 모른다(known=false)고 기록한다.",
        "input_schema": {
            "type": "object",
            "properties": {"concept_id": {"type": "string"}, "known": {"type": "boolean"}},
            "required": ["concept_id", "known"],
        },
    },
    {
        "name": "scene_state",
        "description": "지금까지 기록된 입력값과 계산 결과, 사용자가 아는 개념 목록을 본다.",
        "input_schema": {"type": "object", "properties": {}, "required": []},
    },
]

TOOL_NAMES = {t["name"] for t in TOOLS}


class ToolInputError(ValueError):
    pass


def _validate(name: str, args: dict) -> None:
    schema = next(t["input_schema"] for t in TOOLS if t["name"] == name)
    if not isinstance(args, dict):
        raise ToolInputError("입력은 JSON 객체여야 합니다.")
    missing = [k for k in schema.get("required", []) if k not in args]
    if missing:
        raise ToolInputError("빠진 입력: " + ", ".join(missing))
    for key, spec in schema["properties"].items():
        if key not in args:
            continue
        want = spec.get("type")
        val = args[key]
        ok = {
            "string": isinstance(val, str),
            "number": isinstance(val, (int, float)) and not isinstance(val, bool),
            "boolean": isinstance(val, bool),
        }.get(want, True)
        if not ok:
            raise ToolInputError(f"'{key}' 는 {want} 이어야 합니다.")


def run_tool(scene: Scene, name: str, args: dict, concept_map: data.ConceptMap | None = None) -> tuple[str, bool]:
    """도구를 실행하고 (JSON 문자열, 오류 여부)를 돌려준다. 오류는 LLM이 읽고 고칠 수 있게 문장으로 준다."""
    try:
        if name not in TOOL_NAMES:
            raise ToolInputError(f"알 수 없는 도구: {name}")
        _validate(name, args)
        result = _dispatch(scene, name, args, concept_map)
        return json.dumps(result, ensure_ascii=False), False
    except (calc.CalcError, ToolInputError, KeyError) as exc:
        msg = exc.args[0] if isinstance(exc, KeyError) and exc.args else str(exc)
        return json.dumps({"error": msg}, ensure_ascii=False), True


def _dispatch(scene: Scene, name: str, a: dict, concept_map: data.ConceptMap | None) -> Any:
    if name == "record_value":
        return scene.set_input(a["name"], a["value"], a.get("label", ""), a.get("rationale", ""), a.get("source", "estimate"))
    if name == "calculate":
        return scene.calculate(a["expression"], a.get("unit") or None, a.get("store_as") or None, a.get("label", ""))
    if name == "check_answer":
        user = calc.parse_quantity(a["user_value"])
        expected = calc.evaluate(a["expression"], scene.variables()).value
        res = calc.compare(user, expected, float(a.get("tolerance_pct", 5)))
        scene._log("check_answer", user_value=a["user_value"], expression=a["expression"], verdict=res["verdict"])
        return res
    if name == "lookup_formula":
        return data.find_formulas(a["query"])
    if name == "concept_path":
        cmap = concept_map or data.ConceptMap.load()
        return cmap.path_to(a["concept_id"], scene.known_concepts)
    if name == "mark_concept":
        cmap = concept_map or data.ConceptMap.load()
        if a["concept_id"] not in cmap.by_id:
            raise KeyError(f"개념 '{a['concept_id']}' 가 지도에 없습니다.")
        (scene.known_concepts.add if a["known"] else scene.known_concepts.discard)(a["concept_id"])
        return {"known_concepts": sorted(scene.known_concepts)}
    if name == "scene_state":
        return scene.summary()
    raise ToolInputError(f"알 수 없는 도구: {name}")
