import pytest

from muethion import calc


def v(**kw):
    return {k: calc.parse_quantity(x) for k, x in kw.items()}


def test_units_flow_through_expression():
    r = calc.evaluate("pi * a^2", v(a="250 m"), "m^2")
    assert r.magnitude_in("m^2") == pytest.approx(196349.54, rel=1e-6)


def test_density_times_volume_gives_mass():
    r = calc.evaluate("rho * V", v(rho="1.8 t/m^3", V="1000 m^3"), "kg")
    assert r.magnitude_in("kg") == pytest.approx(1.8e6)


def test_constant_g_and_tnt_unit():
    r = calc.evaluate("m * g * h", v(m="1000 kg", h="10 m"), "J")
    assert r.magnitude_in("J") == pytest.approx(98066.5)
    assert calc.evaluate("E", v(E="4.184e12 J"), "ktTNT").magnitude_in("ktTNT") == pytest.approx(1.0)


def test_dimension_mismatch_is_reported():
    with pytest.raises(calc.CalcError, match="단위"):
        calc.evaluate("a + m", v(a="1 m", m="1 kg"))
    with pytest.raises(calc.CalcError, match="차원"):
        calc.evaluate("a * 2", v(a="1 m"), "kg")


def test_missing_variable_is_named():
    with pytest.raises(calc.CalcError, match="h"):
        calc.evaluate("a * h", v(a="1 m"))


@pytest.mark.parametrize("bad", ["__import__('os')", "a; b", "open('x')", "lambda: 1", ""])
def test_unsafe_or_empty_expressions_rejected(bad):
    with pytest.raises(calc.CalcError):
        calc.evaluate(bad, {})


def test_compare_hides_expected_and_spots_radius_slip():
    exp = calc.parse_quantity("196350 m^2")
    assert calc.compare(calc.parse_quantity("196000 m^2"), exp, 5)["verdict"] == "correct"
    res = calc.compare(calc.parse_quantity("785398 m^2"), exp, 5)  # 지름을 제곱함
    assert res["verdict"] == "too_high"
    assert "지름" in res["pattern_hint"]
    assert "196350" not in str(res)


def test_compare_unit_slip_and_wrong_dimension():
    exp = calc.parse_quantity("500 m")
    assert "단위" in calc.compare(calc.parse_quantity("0.5 m"), exp, 5)["pattern_hint"]
    assert calc.compare(calc.parse_quantity("500 kg"), exp, 5)["verdict"] == "wrong_dimension"
