"""장면 상태: 추정값(입력)과 계산 결과(파생값)를 담는다.

파생값은 수식을 함께 저장하므로, 추정값 하나를 바꾸면 이어진 결과가 모두 다시 계산된다.
2단계에서 슬라이더를 붙일 때도 이 구조를 그대로 쓴다(슬라이더 = set_input).
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from . import calc

_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
SOURCES = ("estimate", "user", "reference", "web")


@dataclass
class Input:
    name: str
    value: str  # "10 m" 처럼 단위를 포함한 원문
    label: str = ""
    rationale: str = ""
    source: str = "estimate"

    def quantity(self):
        return calc.parse_quantity(self.value)


@dataclass
class Derived:
    name: str
    expression: str
    unit: str = ""
    label: str = ""
    # 마지막으로 계산된 값(표시용 캐시). 진실의 원천은 expression이다.
    display: str = ""


@dataclass
class Scene:
    case_id: str | None = None
    level: str = "고등"
    inputs: dict[str, Input] = field(default_factory=dict)
    derived: dict[str, Derived] = field(default_factory=dict)
    known_concepts: set[str] = field(default_factory=set)
    log: list[dict] = field(default_factory=list)

    # ---- 값 다루기 -------------------------------------------------------
    def _check_name(self, name: str) -> None:
        if not _NAME.match(name or ""):
            raise calc.CalcError(f"변수 이름 '{name}' 은(는) 영문자로 시작하는 영문·숫자·밑줄이어야 합니다.")
        if name in calc.CONSTANTS:
            raise calc.CalcError(f"'{name}' 은(는) 상수 이름이라 쓸 수 없습니다.")

    def set_input(self, name: str, value: str, label: str = "", rationale: str = "", source: str = "estimate") -> dict:
        self._check_name(name)
        if name in self.derived:
            raise calc.CalcError(f"'{name}' 은(는) 계산 결과입니다. 입력값으로 바꾸려면 다른 이름을 쓰세요.")
        if source not in SOURCES:
            source = "estimate"
        q = calc.parse_quantity(value)  # 미리 검증
        old = self.inputs.get(name)
        self.inputs[name] = Input(
            name=name,
            value=value,
            label=label or (old.label if old else ""),
            rationale=rationale or (old.rationale if old else ""),
            source=source,
        )
        changes = self.recompute()
        self._log("set_input", name=name, value=value, source=source)
        return {"name": name, "value": calc.format_quantity(q, show_unit=True), "recomputed": changes}

    def variables(self) -> dict:
        out = {n: i.quantity() for n, i in self.inputs.items()}
        for d in self.derived.values():
            out[d.name] = calc.evaluate(d.expression, out, d.unit or None).value
        return out

    def calculate(self, expression: str, unit: str | None = None, store_as: str | None = None, label: str = "") -> dict:
        result = calc.evaluate(expression, self.variables(), unit)
        data = result.to_dict(unit)
        if store_as:
            self._check_name(store_as)
            if store_as in self.inputs:
                raise calc.CalcError(f"'{store_as}' 은(는) 이미 입력값 이름입니다.")
            names = {s.name for s in calc.parse_formula(expression).free_symbols}
            if store_as in names or self._depends_on(names, store_as):
                raise calc.CalcError("자기 자신을 참조하는 계산은 저장할 수 없습니다.")
            self.derived[store_as] = Derived(store_as, expression, unit or "", label, data["display"])
            data["stored_as"] = store_as
        self._log("calculate", expression=expression, unit=unit, store_as=store_as, display=data["display"])
        return data

    def _depends_on(self, names: set[str], target: str) -> bool:
        seen = set()
        stack = list(names)
        while stack:
            n = stack.pop()
            if n in seen:
                continue
            seen.add(n)
            if n == target:
                return True
            if n in self.derived:
                stack.extend(s.name for s in calc.parse_formula(self.derived[n].expression).free_symbols)
        return False

    def recompute(self) -> list[dict]:
        """입력값이 바뀐 뒤 모든 파생값을 저장된 순서대로 다시 계산한다."""
        values = {n: i.quantity() for n, i in self.inputs.items()}
        changes = []
        for d in self.derived.values():
            try:
                q = calc.evaluate(d.expression, values, d.unit or None).value
            except calc.CalcError as exc:
                changes.append({"name": d.name, "error": str(exc)})
                continue
            values[d.name] = q
            shown = q.to(d.unit) if d.unit else q
            display = calc.format_quantity(shown, show_unit=bool(d.unit))
            if display != d.display:
                changes.append({"name": d.name, "before": d.display, "after": display})
            d.display = display
        return changes

    def values_si(self) -> dict:
        """화면(시각화·시뮬레이션)용: 모든 값을 SI 단위 숫자로. 화면은 이 숫자만 따른다."""
        out = {}
        for name, q in self.variables().items():
            si = q.to_base_units()
            out[name] = {"si": float(si.magnitude), "unit": "" if si.dimensionless else f"{si.units:~P}"}
        return out

    def summary(self) -> dict:
        return {
            "inputs": [
                {"name": i.name, "label": i.label, "value": i.value, "source": i.source, "rationale": i.rationale}
                for i in self.inputs.values()
            ],
            "derived": [
                {"name": d.name, "label": d.label, "expression": d.expression, "value": d.display}
                for d in self.derived.values()
            ],
            "known_concepts": sorted(self.known_concepts),
        }

    # ---- 저장 ------------------------------------------------------------
    def _log(self, kind: str, **data) -> None:
        self.log.append({"t": datetime.now(timezone.utc).isoformat(timespec="seconds"), "kind": kind, **data})

    def to_json(self) -> str:
        data = {
            "case_id": self.case_id,
            "level": self.level,
            "inputs": [asdict(i) for i in self.inputs.values()],
            "derived": [asdict(d) for d in self.derived.values()],
            "known_concepts": sorted(self.known_concepts),
            "log": self.log,
        }
        return json.dumps(data, ensure_ascii=False, indent=2)

    @classmethod
    def from_json(cls, text: str) -> "Scene":
        data = json.loads(text)
        s = cls(case_id=data.get("case_id"), level=data.get("level", "고등"))
        for i in data.get("inputs", []):
            s.inputs[i["name"]] = Input(**i)
        for d in data.get("derived", []):
            s.derived[d["name"]] = Derived(**d)
        s.known_concepts = set(data.get("known_concepts", []))
        s.log = data.get("log", [])
        return s

    def save(self, path: Path) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.to_json(), encoding="utf-8")
        return path
