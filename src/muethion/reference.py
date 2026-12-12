"""사례의 기준 풀이(예시 추정)를 장면에 채운다.

- 시각화를 바로 미리 보거나, 사용자가 아직 정하지 않은 값만 채울 때 쓴다.
- checks에 적힌 손 계산 값과 계산 도구 결과를 비교한다(1단계 완료 기준: 모든 숫자가 계산 도구 검증 통과).
"""

from __future__ import annotations

from .session import Scene


def apply_reference(scene: Scene, case: dict, overwrite: bool = False) -> dict:
    """기준 풀이의 입력값과 계산 단계를 장면에 넣는다. overwrite=False면 이미 있는 이름은 건드리지 않는다."""
    ref = case.get("reference_solution") or {}
    labels = {v["name"]: v.get("label", "") for v in case.get("variables", [])}
    added: list[str] = []
    for i in ref.get("inputs", []):
        if not overwrite and (i["name"] in scene.inputs or i["name"] in scene.derived):
            continue
        scene.set_input(i["name"], i["value"], i.get("label") or labels.get(i["name"], ""), i.get("rationale", ""), "reference")
        added.append(i["name"])
    for st in ref.get("steps", []):
        name = st["store_as"]
        if name in scene.inputs or (not overwrite and name in scene.derived):
            continue
        scene.calculate(st["expression"], st.get("unit"), name, st.get("label") or labels.get(name, ""))
        added.append(name)
    return {"added": added}


def check_reference(case: dict) -> list[dict]:
    """빈 장면에 기준 풀이를 돌리고 checks와 비교한 결과를 돌려준다."""
    scene = Scene(case_id=case["id"])
    apply_reference(scene, case)
    values = scene.variables()
    out = []
    for c in (case.get("reference_solution") or {}).get("checks", []):
        c = {**c, "value": float(c["value"])}
        got = float(values[c["name"]].to(c["unit"]).magnitude) if c.get("unit") else float(values[c["name"]].magnitude)
        rel = abs(got - c["value"]) / abs(c["value"]) if c["value"] else abs(got)
        out.append({"name": c["name"], "expected": c["value"], "got": got, "unit": c.get("unit", ""), "ok": rel < 1e-3})
    return out
