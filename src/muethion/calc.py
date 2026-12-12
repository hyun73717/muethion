"""계산 검증층의 핵심: 단위가 붙은 수식을 안전하게 계산한다.

LLM은 숫자를 만들지 않는다. 모든 숫자는 이 모듈을 거쳐 나온다.
수식은 SymPy로 파싱하고, 값은 Pint 단위가 붙은 채로 NumPy로 계산한다.
그래서 "m * m" 은 m², "kg * m/s**2 * m" 은 J 로 차원이 자동으로 맞춰진다.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Mapping

import numpy as np
import pint
import sympy
from sympy.parsing.sympy_parser import (
    convert_xor,
    implicit_multiplication_application,
    parse_expr,
    standard_transformations,
)

ureg = pint.UnitRegistry()
ureg.define("ton_TNT = 4.184e9 joule = tTNT")
Q_ = ureg.Quantity

# 수식에서 쓸 수 있는 함수 이름. 이 밖의 이름은 모두 변수로 취급한다.
ALLOWED_FUNCTIONS: dict[str, object] = {
    "sqrt": sympy.sqrt,
    "cbrt": sympy.cbrt,
    "sin": sympy.sin,
    "cos": sympy.cos,
    "tan": sympy.tan,
    "asin": sympy.asin,
    "acos": sympy.acos,
    "atan": sympy.atan,
    "exp": sympy.exp,
    "log": sympy.log,
    "log10": lambda x: sympy.log(x, 10),
    "abs": sympy.Abs,
    "pi": sympy.pi,
}

_SAFE_EXPR = re.compile(r"^[A-Za-z0-9_\s+\-*/^().,]+$")
_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_TRANSFORMS = standard_transformations + (convert_xor, implicit_multiplication_application)

# 물리 상수는 이름만 쓰면 단위까지 붙어서 들어간다.
CONSTANTS: dict[str, pint.Quantity] = {
    "g": Q_(9.80665, "m/s**2"),
}


class CalcError(ValueError):
    """사용자나 LLM에게 그대로 돌려줄 수 있는 계산 오류."""


def parse_quantity(text: str | float | int) -> pint.Quantity:
    """'10 m', '1.8 t/m^3', '3' 같은 문자열을 단위가 붙은 값으로 바꾼다."""
    if isinstance(text, (int, float)):
        return Q_(float(text), "dimensionless")
    raw = str(text).strip().replace("^", "**")
    if not raw:
        raise CalcError("값이 비어 있습니다.")
    try:
        q = ureg.parse_expression(raw)
    except Exception as exc:  # pint는 여러 종류의 예외를 던진다
        raise CalcError(f"값 '{text}' 을(를) 해석할 수 없습니다: {exc}") from exc
    if not isinstance(q, pint.Quantity):
        q = Q_(float(q), "dimensionless")
    return q


def parse_unit(unit: str | None) -> pint.Unit | None:
    if unit is None or str(unit).strip() == "":
        return None
    try:
        return ureg.parse_units(str(unit).strip().replace("^", "**"))
    except Exception as exc:
        raise CalcError(f"단위 '{unit}' 을(를) 해석할 수 없습니다: {exc}") from exc


def parse_formula(expression: str) -> sympy.Expr:
    """수식 문자열을 SymPy 식으로 바꾼다. 허용된 문자와 함수만 쓸 수 있다."""
    if not expression or not _SAFE_EXPR.match(expression):
        raise CalcError(
            "수식에는 영문 변수 이름, 숫자, + - * / ^ ( ) 와 sqrt, sin 같은 함수만 쓸 수 있습니다."
        )
    if "__" in expression:
        raise CalcError("밑줄 두 개(__)는 쓸 수 없습니다.")
    local = dict(ALLOWED_FUNCTIONS)
    for name in _IDENT.findall(expression):
        if name not in local:
            local[name] = sympy.Symbol(name)
    try:
        expr = parse_expr(expression, local_dict=local, global_dict={"Integer": sympy.Integer, "Float": sympy.Float, "Rational": sympy.Rational, "Symbol": sympy.Symbol}, transformations=_TRANSFORMS)
    except Exception as exc:
        raise CalcError(f"수식 '{expression}' 을(를) 해석할 수 없습니다: {exc}") from exc
    if not isinstance(expr, sympy.Expr):
        raise CalcError(f"'{expression}' 은(는) 계산할 수 있는 식이 아닙니다.")
    return expr


@dataclass
class CalcResult:
    expression: str
    value: pint.Quantity

    def magnitude_in(self, unit: str | None) -> float:
        return float(self.value.to(unit).magnitude) if unit else float(self.value.magnitude)

    def to_dict(self, unit: str | None = None) -> dict:
        shown = self.value.to(unit) if unit else self.value.to_compact() if not self.value.dimensionless else self.value
        si = self.value.to_base_units()
        return {
            "expression": self.expression,
            "value": float(shown.magnitude),
            "unit": f"{shown.units:~P}" if (unit or not shown.dimensionless) else "",
            "display": format_quantity(shown, show_unit=bool(unit)),
            "si_value": float(si.magnitude),
            "si_unit": f"{si.units:~P}" if not si.dimensionless else "",
        }


def format_quantity(q: pint.Quantity, sig: int = 4, show_unit: bool = False) -> str:
    mag = float(q.magnitude)
    if mag == 0 or (1e-3 <= abs(mag) < 1e6):
        num = f"{mag:.{sig}g}"
    else:
        num = f"{mag:.{sig - 1}e}"
    has_unit = show_unit or not q.dimensionless
    unit = f" {q.units:~P}" if has_unit and str(q.units) != "dimensionless" else ""
    return num + unit


def evaluate(expression: str, variables: Mapping[str, pint.Quantity], unit: str | None = None) -> CalcResult:
    """단위가 붙은 변수들로 수식을 계산한다.

    variables에 없는 이름은 CONSTANTS(예: g)에서 찾는다. 그래도 없으면 오류를 낸다.
    unit을 주면 그 단위로 바꿀 수 있는지(차원이 맞는지) 검사한다.
    """
    expr = parse_formula(expression)
    symbols = sorted(expr.free_symbols, key=lambda s: s.name)
    args = []
    missing = []
    for sym in symbols:
        if sym.name in variables:
            args.append(variables[sym.name])
        elif sym.name in CONSTANTS:
            args.append(CONSTANTS[sym.name])
        else:
            missing.append(sym.name)
    if missing:
        raise CalcError(
            "아직 값이 정해지지 않은 변수가 있습니다: "
            + ", ".join(missing)
            + ". 먼저 추정값을 기록하거나 계산해서 저장하세요."
        )
    fn = sympy.lambdify(symbols, expr, modules=["numpy"])
    try:
        with np.errstate(all="raise"):
            value = fn(*args)
    except pint.DimensionalityError as exc:
        raise CalcError(f"단위(차원)가 맞지 않습니다: {exc}") from exc
    except (FloatingPointError, ZeroDivisionError) as exc:
        raise CalcError(f"계산할 수 없습니다(0으로 나누기 등): {exc}") from exc
    if not isinstance(value, pint.Quantity):
        value = Q_(float(value), "dimensionless")
    mag = float(np.asarray(value.magnitude))
    if not math.isfinite(mag):
        raise CalcError("결과가 유한한 수가 아닙니다.")
    value = Q_(mag, value.units)
    target = parse_unit(unit)
    if target is not None:
        try:
            value.to(target)
        except pint.DimensionalityError as exc:
            raise CalcError(
                f"결과의 차원({value.dimensionality})이 요청한 단위 '{unit}' 와 맞지 않습니다."
            ) from exc
    return CalcResult(expression=expression, value=value)


def compare(user: pint.Quantity, expected: pint.Quantity, tolerance_pct: float) -> dict:
    """사용자 값과 기대값을 비교한다. 기대값 자체는 돌려주지 않는다(정답을 흘리지 않기 위해)."""
    try:
        user_in = user.to(expected.units)
    except pint.DimensionalityError:
        return {
            "verdict": "wrong_dimension",
            "note": f"단위의 종류가 다릅니다. 사용자 값은 {user.dimensionality}, 기대하는 것은 {expected.dimensionality} 입니다.",
        }
    exp_mag = float(expected.magnitude)
    usr_mag = float(user_in.magnitude)
    if exp_mag == 0:
        rel = abs(usr_mag)
    else:
        rel = (usr_mag - exp_mag) / abs(exp_mag)
    verdict = "correct" if abs(rel) * 100 <= tolerance_pct else ("too_high" if rel > 0 else "too_low")
    ratio = usr_mag / exp_mag if exp_mag else None
    hint = None
    if ratio is not None and ratio > 0 and verdict != "correct":
        hint = _pattern_hint(ratio)
    return {
        "verdict": verdict,
        "relative_error_pct": round(rel * 100, 2),
        "tolerance_pct": tolerance_pct,
        "pattern_hint": hint,
    }


# 흔한 실수가 남기는 배율. (배율, 설명)
_KNOWN_SLIPS: list[tuple[float, str]] = [
    (2.0, "정확히 2배(또는 절반) 차이입니다. 지름과 반지름을 바꿔 쓰지 않았는지 확인해 보세요."),
    (4.0, "정확히 4배(또는 1/4) 차이입니다. 넓이를 구할 때 반지름 대신 지름을 제곱하지 않았는지 확인해 보세요."),
    (8.0, "정확히 8배(또는 1/8) 차이입니다. 부피에서 지름과 반지름을 바꿔 쓰지 않았는지 확인해 보세요."),
    (math.pi, "π 배만큼 차이납니다. π를 빠뜨리거나 두 번 곱하지 않았는지 확인해 보세요."),
]


def _pattern_hint(ratio: float) -> str | None:
    k = math.log10(ratio)
    if round(k) != 0 and abs(k - round(k)) < 0.02:
        return f"10^{round(k)} 배만큼 어긋납니다. 단위 환산(예: km와 m, t과 kg)을 확인해 보세요."
    for factor, text in _KNOWN_SLIPS:
        for r in (factor, 1 / factor):
            if abs(ratio / r - 1) < 0.02:
                return text
    return None
