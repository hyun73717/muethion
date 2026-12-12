import json

import pytest

from muethion import data, tools
from muethion.session import Scene


def call(scene, tool_name, **args):
    out, err = tools.run_tool(scene, tool_name, args)
    return json.loads(out), err


def test_reference_solution_matches_hand_calculation():
    case = data.load_case("shinra-tensei")
    s = Scene(case_id=case["id"])
    for i in case["reference_solution"]["inputs"]:
        s.set_input(i["name"], i["value"])
    for st in case["reference_solution"]["steps"]:
        s.calculate(st["expression"], st["unit"], st["store_as"])
    vals = s.variables()
    a, h = 250.0, 50.0
    V = 3.141592653589793 * h * (3 * a**2 + h**2) / 6
    M = 1800 * V
    E = M * 9.80665 * h / 2 + M * 9.80665 * 500 / 2
    assert vals["V"].to("m^3").magnitude == pytest.approx(V)
    assert vals["M"].to("kg").magnitude == pytest.approx(M)
    assert vals["E_total"].to("J").magnitude == pytest.approx(E)
    assert vals["E_tnt"].to("ktTNT").magnitude == pytest.approx(E / 4.184e12)


def test_changing_an_estimate_recomputes_chain():
    s = Scene()
    s.set_input("a", "10 m")
    s.calculate("pi * a^2", "m^2", "A")
    res = s.set_input("a", "20 m")
    assert [c["name"] for c in res["recomputed"]] == ["A"]
    assert s.variables()["A"].to("m^2").magnitude == pytest.approx(3.14159265 * 400)


def test_store_as_rejects_self_reference_and_input_names():
    s = Scene()
    s.set_input("a", "1 m")
    s.calculate("a * 2", "m", "b")
    with pytest.raises(Exception):
        s.calculate("b * 2", "m", "a")
    with pytest.raises(Exception):
        s.calculate("b * 2", "m", "b")


def test_tools_round_trip_and_errors_are_structured():
    s = Scene()
    out, err = call(s, "record_value", name="D", value="500 m", label="지름", rationale="건물 50개", source="estimate")
    assert not err
    out, err = call(s, "calculate", expression="D / 2", unit="m", store_as="a", label="반지름")
    assert not err and out["value"] == pytest.approx(250)
    out, err = call(s, "check_answer", user_value="125 m", expression="a", tolerance_pct=5)
    assert out["verdict"] == "too_low" and "pattern_hint" in out
    out, err = call(s, "calculate", expression="D * zz", unit="", store_as="", label="")
    assert err and "zz" in out["error"]
    out, err = call(s, "calculate", expression="D")  # 필수 입력 누락
    assert err
    out, err = call(s, "nope")
    assert err


def test_concept_tools_and_save_load():
    s = Scene()
    out, _ = call(s, "concept_path", concept_id="spherical_cap")
    ids = [c["id"] for c in out]
    assert ids[-1] == "spherical_cap" and "circle_area" in ids
    call(s, "mark_concept", concept_id="solid_volume", known=True)
    out, _ = call(s, "concept_path", concept_id="spherical_cap")
    assert [c["id"] for c in out] == ["solid_volume", "spherical_cap"]
    _, err = call(s, "mark_concept", concept_id="no_such", known=True)
    assert err
    s.set_input("a", "3 m")
    s.calculate("a * 2", "m", "b")
    s2 = Scene.from_json(s.to_json())
    assert s2.known_concepts == {"solid_volume"}
    assert s2.variables()["b"].to("m").magnitude == 6


def test_every_formula_parses_and_concepts_exist():
    from muethion import calc

    cmap = data.ConceptMap.load()
    for f in data.formulas():
        calc.parse_formula(f["expression"])
        assert f["concept"] in cmap.by_id
    for c in data.list_cases():
        for cid in data.load_case(c["id"]).get("concepts", []):
            assert cid in cmap.by_id


@pytest.mark.parametrize("case_id", [c["id"] for c in data.list_cases()])
def test_every_case_reference_passes_hand_checks(case_id):
    """1단계 완료 기준: 사례의 모든 숫자가 계산 도구 검증을 통과한다."""
    from muethion.reference import check_reference

    case = data.load_case(case_id)
    checks = check_reference(case)
    assert checks, "checks가 비어 있습니다"
    assert all(c["ok"] for c in checks), [c for c in checks if not c["ok"]]
    # 시각화·슬라이더가 가리키는 이름은 기준 풀이 안에 있어야 한다
    s = Scene()
    from muethion.reference import apply_reference

    apply_reference(s, case)
    names = set(s.inputs) | set(s.derived)
    assert set(case["visual"]["bind"].values()) <= names
    assert set(case["visual"].get("show", [])) <= names
    assert {sl["name"] for sl in case.get("sliders", [])} <= set(s.inputs)


def test_apply_reference_keeps_user_values():
    from muethion.reference import apply_reference

    s = Scene()
    s.set_input("theta", "45 deg", source="user")
    apply_reference(s, data.load_case("cannon"))
    assert s.inputs["theta"].value == "45 deg"
    assert s.variables()["R"].to("m").magnitude == pytest.approx(10000 / 9.80665)
