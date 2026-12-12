"""터미널에서 튜터와 대화하는 0단계 실험용 CLI.

    muethion --case shinra-tensei --level 고등
    muethion --reference shinra-tensei      # API 없이 기준 풀이를 계산 도구로만 돌려 본다
"""

from __future__ import annotations

import argparse
import shlex
import sys
from datetime import datetime
from pathlib import Path

from . import calc, data
from .reference import apply_reference, check_reference
from .session import Scene
from .llm import PROVIDERS, credential_help, make_client, make_tutor, provider_from_env
from .tutor import LEVELS

HELP = """명령어
  /값            지금까지의 추정값과 계산 결과 보기
  /바꾸기 이름 값  추정값 바꾸기 (예: /바꾸기 h 40 m) → 이어진 결과가 모두 다시 계산됨
  /사진 경로 [설명] 장면 사진을 올려 함께 보내기
  /저장          세션을 sessions/ 폴더에 저장
  /도움          이 도움말
  /끝            종료"""


def print_scene(scene: Scene) -> None:
    s = scene.summary()
    if not s["inputs"] and not s["derived"]:
        print("  (아직 기록된 값이 없습니다)")
        return
    print("  [입력값]")
    for i in s["inputs"]:
        print(f"   {i['name']:<10} {i['value']:<14} {i['label']}  ({i['source']}: {i['rationale']})")
    print("  [계산 결과]")
    for d in s["derived"]:
        print(f"   {d['name']:<10} {d['value']:<14} {d['label']}  = {d['expression']}")


def run_reference(case_id: str) -> int:
    """사례의 기준 풀이를 계산 검증층만으로 실행한다. LLM 없이 숫자 경로를 점검하는 용도."""
    case = data.load_case(case_id)
    ref = case["reference_solution"]
    scene = Scene(case_id=case_id)
    apply_reference(scene, case)
    print(f"# {case['title']} — 기준 풀이 ({ref.get('note', '')})\n")
    for i in scene.inputs.values():
        print(f"  가정  {i.name} = {i.value}   ({i.rationale})")
    for d in scene.derived.values():
        print(f"  계산  {d.name} = {d.expression}  →  {d.display}")
    checks = check_reference(case)
    bad = [c for c in checks if not c["ok"]]
    print(f"\n  손 계산 검증: {len(checks) - len(bad)}/{len(checks)} 통과")
    for c in bad:
        print(f"   ! {c['name']}: 기대 {c['expected']} {c['unit']}, 계산 {c['got']:.6g}")
    return 1 if bad else 0


def save_scene(scene: Scene) -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    return scene.save(Path("sessions") / f"{scene.case_id or 'free'}-{stamp}.json")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="muethion", description="궁금증을 수학으로 — 터미널 튜터")
    p.add_argument("--case", help="예시 사례 id (예: shinra-tensei). 없으면 자유 질문으로 시작")
    p.add_argument("--level", default="고등", choices=LEVELS)
    p.add_argument("--provider", choices=PROVIDERS, default=None, help="LLM 공급자 (기본: MUETHION_LLM 환경 변수, 없으면 openai)")
    p.add_argument("--model", default=None, help="모델 이름 (기본: openai는 gpt-5.5, claude는 claude-opus-5-5)")
    p.add_argument("--effort", default="medium", choices=["low", "medium", "high", "xhigh", "max"], help="claude 전용")
    p.add_argument("--web", action="store_true", help="claude 전용: 웹 검색으로 배경 정보를 채우게 한다")
    p.add_argument("--resume", type=Path, help="저장한 세션 JSON에서 이어 하기(값만 복원)")
    p.add_argument("--reference", metavar="CASE", help="API 없이 사례의 기준 풀이만 계산해 출력")
    p.add_argument("--list", action="store_true", help="예시 사례 목록")
    args = p.parse_args(argv)

    if args.list:
        for c in data.list_cases():
            print(f"{c['id']:<20} {c['difficulty']:<4} {c['title']}")
        return 0
    if args.reference:
        return run_reference(args.reference)

    provider = args.provider or provider_from_env()
    try:
        client = make_client(provider)
    except Exception as exc:
        print(f"  ! {provider} 에 연결할 수 없습니다: {exc}. {credential_help(provider)}")
        return 1

    case = data.load_case(args.case) if args.case else None
    scene = Scene.from_json(args.resume.read_text(encoding="utf-8")) if args.resume else Scene()
    scene.case_id = args.case or scene.case_id
    scene.level = args.level

    def on_tool(name: str, inp: dict, out: str, is_error: bool) -> None:
        mark = "!" if is_error else "·"
        if name in ("calculate", "record_value", "check_answer"):
            print(f"  {mark} [{name}] {inp.get('expression') or inp.get('name') or ''} → {out[:160]}")

    extra = {"effort": args.effort, "web_search": args.web} if provider == "claude" else {}
    tutor = make_tutor(provider, client, scene, case, model=args.model, on_tool=on_tool, **extra)
    print(f"궁금증을 수학으로 — {case['title'] if case else '자유 질문'} / 수준: {args.level}")
    print("'/도움' 으로 명령어를 볼 수 있습니다.\n")

    opening = "이 장면으로 시작할게요." if case else None
    while True:
        if opening:
            line, opening = opening, None
            print(f"나> {line}")
        else:
            try:
                line = input("나> ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                break
        if not line:
            continue
        images: list[Path] = []
        if line.startswith("/"):
            cmd, *rest = shlex.split(line)
            if cmd in ("/끝", "/quit", "/exit"):
                break
            if cmd in ("/도움", "/help"):
                print(HELP)
                continue
            if cmd in ("/값", "/vars"):
                print_scene(scene)
                continue
            if cmd in ("/저장", "/save"):
                print(f"  저장했습니다: {save_scene(scene)}")
                continue
            if cmd in ("/바꾸기", "/set") and len(rest) >= 2:
                try:
                    res = scene.set_input(rest[0], " ".join(rest[1:]), source="user")
                except calc.CalcError as exc:
                    print(f"  ! {exc}")
                    continue
                for ch in res["recomputed"]:
                    print(f"  {ch['name']}: {ch.get('before')} → {ch.get('after', ch.get('error'))}")
                line = f"(제가 {rest[0]} 값을 {' '.join(rest[1:])} 로 바꿨어요. 결과가 어떻게 달라졌는지 함께 봐 주세요.)"
            elif cmd in ("/사진", "/photo") and rest:
                images = [Path(rest[0]).expanduser()]
                line = " ".join(rest[1:]) or "이 사진 속 장면을 수학으로 계산해 보고 싶어요."
            else:
                print("  알 수 없는 명령입니다. /도움 을 입력해 보세요.")
                continue
        before = len(tutor.messages)
        try:
            result = tutor.send(line, images)
        except Exception as exc:  # 공급자마다 예외 종류가 달라 메시지로 알려 준다
            status = getattr(exc, "status_code", None)
            if status == 401:
                print(f"  ! API 인증에 실패했습니다. {credential_help(provider)}")
                return 1
            print(f"  ! LLM 요청 실패{f'({status})' if status else ''}: {exc}")
            del tutor.messages[before:]  # 실패한 턴은 기록에서 뺀다
            continue
        print(f"\n튜터> {result.text}\n")

    print(f"세션을 저장했습니다: {save_scene(scene)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
