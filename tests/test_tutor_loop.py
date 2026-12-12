"""API 없이 대화 루프를 점검한다. 가짜 클라이언트가 정해진 응답을 차례로 돌려준다."""

from types import SimpleNamespace as NS

from muethion import data
from muethion.session import Scene
from muethion.tutor import Tutor, build_system_prompt


def tool_use(id_, tool_name, **inp):
    return NS(type="tool_use", id=id_, name=tool_name, input=inp)


def text(t):
    return NS(type="text", text=t)


class FakeClient:
    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []
        self.beta = NS(messages=NS(create=self._create))

    def _create(self, **params):
        self.requests.append({**params, "messages": list(params["messages"])})
        return self.responses.pop(0)


def test_tool_calls_are_routed_to_calculator_and_results_returned():
    client = FakeClient([
        NS(stop_reason="tool_use", content=[
            tool_use("t1", "record_value", name="D", value="500 m", label="지름", rationale="건물 50개", source="estimate"),
            tool_use("t2", "check_answer", user_value="196000 m^2", expression="pi * (D/2)^2", tolerance_pct=5),
        ]),
        NS(stop_reason="end_turn", content=[text("맞았어요! 다음은 깊이를 재 볼까요?")]),
    ])
    scene = Scene(level="중등")
    tutor = Tutor(client, scene, data.load_case("shinra-tensei"))
    result = tutor.send("넓이는 196000 m² 나왔어요")

    assert result.text.startswith("맞았어요")
    assert [c["name"] for c in result.tool_calls] == ["record_value", "check_answer"]
    assert '"correct"' in result.tool_calls[1]["output"]
    # 두 번째 요청에 두 도구 결과가 한 메시지로 함께 들어간다
    last_user = client.requests[1]["messages"][-1]
    assert last_user["role"] == "user" and [b["tool_use_id"] for b in last_user["content"]] == ["t1", "t2"]
    req = client.requests[0]
    assert req["model"] == "claude-opus-5-5" and req["thinking"] == {"type": "adaptive"}
    assert req["fallbacks"] == "default" and "web_search" not in [t["name"] for t in req["tools"]]


def test_refusal_and_round_limit_are_handled():
    client = FakeClient([NS(stop_reason="refusal", content=[])])
    assert Tutor(client, Scene()).send("...").stop_reason == "refusal"

    looping = FakeClient([NS(stop_reason="tool_use", content=[tool_use(f"t{i}", "scene_state")]) for i in range(20)])
    assert Tutor(looping, Scene()).send("...").stop_reason == "tool_round_limit"


def test_system_prompt_hides_reference_numbers_and_filters_targets_by_level():
    case = data.load_case("shinra-tensei")
    elem = build_system_prompt(case, "초등")
    assert "구덩이 지름" in elem and "날려 보내는 데 필요한 에너지" not in elem
    assert "R_throw(" in elem  # 권장 변수 이름은 주되
    assert "1.8 t/m^3" not in elem and "500 m" not in elem  # 기준 풀이 숫자는 주지 않는다
    assert "날려 보내는 데 필요한 에너지" in build_system_prompt(case, "고등")
