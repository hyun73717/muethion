# 궁금증을 수학으로 (muethion)

궁금한 장면을 넣으면 AI가 힌트를 주고, 사용자가 직접 수학으로 계산해 답에 도달하는 학습 도구입니다.
계산 결과는 영상처럼 재생되고, 슬라이더로 변수를 바꾸면 계산 검증층에서 다시 계산해 바로 다시 재생합니다.

![신라천정 사례 화면](docs/screenshot.png)

## 실행 방법

미리 설치할 것: [Git](https://git-scm.com), [Python 3.10 이상](https://www.python.org/downloads/), [Node.js 20 이상](https://nodejs.org).
아래 명령을 터미널에 **위에서부터 한 줄씩 차례로** 입력하면 됩니다.

### macOS / Linux

```bash
# 1. 코드 받기 (처음 한 번)
git clone https://github.com/hyun73717/muethion.git
cd muethion

# 2. Python 가상 환경 만들고 켜기 (처음 한 번 만들고, 새 터미널을 열 때마다 두 번째 줄만 다시)
python3 -m venv .venv
source .venv/bin/activate

# 3. 프로그램 설치 (처음 한 번, 코드를 새로 받은 뒤에도 한 번)
pip install -e '.[dev]'

# 4. 웹 화면 빌드 (처음 한 번, 코드를 새로 받은 뒤에도 한 번)
cd web
npm install
npm run build
cd ..

# 5. OpenAI API 키 설정 (새 터미널을 열 때마다). 키는 https://platform.openai.com/api-keys 에서 만든다
export OPENAI_API_KEY="sk-...여기에-내-키..."

# 6. 서버 실행 → 브라우저에서 http://127.0.0.1:8000 열기 (끌 때는 Ctrl+C)
muethion-server
```

### Windows (PowerShell)

```powershell
git clone https://github.com/hyun73717/muethion.git
cd muethion
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
cd web
npm install
npm run build
cd ..
$env:OPENAI_API_KEY = "sk-...여기에-내-키..."
muethion-server
```

`Activate.ps1` 실행이 막히면 먼저 `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` 를 한 번 실행하세요.

### 자주 쓰는 설정

| 하고 싶은 것 | 방법 (서버 실행 전에 설정) |
|---|---|
| GPT 모델 바꾸기 | `export MUETHION_OPENAI_MODEL=모델이름` (기본 `gpt-5.5`) |
| Claude로 바꾸기 | `export MUETHION_LLM=claude` 그리고 `ant auth login` 또는 `export ANTHROPIC_API_KEY=...` |
| API 키 없이 화면만 보기 | `export MUETHION_FAKE_LLM=1` (튜터는 고정 답변, 시각화·슬라이더는 그대로 동작) |
| 다른 포트로 띄우기 | `export PORT=8080` |

Windows PowerShell에서는 `export 이름=값` 대신 `$env:이름 = "값"` 으로 씁니다.

### 그 밖의 명령

- 테스트: `pytest` (API 키 불필요)
- 터미널에서만 대화: `muethion --case shinra-tensei --level 고등` (`--provider claude` 로 Claude 사용)
- API 없이 사례의 기준 풀이 확인: `muethion --reference cannon`
- 화면을 고치며 개발: 서버를 띄운 채 다른 터미널에서 `cd web && npm run dev` (http://localhost:5173)
- 시뮬레이션(Rust)을 고친 뒤: [Rust](https://rustup.rs) 설치, `rustup target add wasm32-unknown-unknown` 한 번, 이후 `cd web && npm run build:wasm && npm run build`

## 화면

- **왼쪽 위 시각화**: 대포 궤적, 아이언맨 상승, 신라천정 구덩이와 파편, 에이스의 배 가열. 재생·멈춤·되감기·속도 조절, 마우스로 시점 회전.
- **왼쪽 아래**: 슬라이더(변수 바꿔 보기), 추정값 표(눌러서 직접 수정), 계산 결과 표(수식과 함께).
- **오른쪽**: 튜터와 대화(사진 첨부 가능, 튜터가 쓴 계산 도구 기록을 펼쳐 볼 수 있음), 개념 지도 탭(이 장면의 개념까지 내려가는 경로, 아는 개념 표시).
- 대화로 값을 아직 정하지 않았다면 **예시값으로 채우기**로 먼저 둘러볼 수 있습니다.

## 구조

계획서의 원칙 "숫자는 계산 검증층에서만 나오고, 화면은 그 숫자를 따른다"를 코드 경계로 옮겼습니다.

```
웹 화면 (TypeScript, React)           web/src
  │  채팅·슬라이더 ──HTTP──▶ 서버 (FastAPI)         src/muethion/server.py
  │                           ├─ LLM 대화층 (GPT 또는 Claude + 지침)   llm.py, prompts/tutor_ko.md
  │                           └─ 계산 검증층 (SymPy + Pint)   tools.py, session.py, calc.py
  │  ◀── 검증된 숫자(SI) ──┘
  ├─ 시뮬레이션층 (Rust → WebAssembly)   sim/  → web/public/sim.wasm
  └─ 렌더링층 (Three.js)                 web/src/viz
데이터: 사례·개념 지도·공식 (YAML)        data/
```

| 위치 | 역할 |
|---|---|
| `prompts/tutor_ko.md` | AI 지침. 계획서의 6가지 원칙과 대화 흐름 |
| `src/muethion/calc.py` | 단위가 붙은 수식 계산, 차원 검사, 사용자 답 비교(정답은 숨기고 큼/작음·실수 패턴만 반환) |
| `src/muethion/session.py` | 장면 상태. 추정값과 계산 결과를 수식째 저장해 값 하나를 바꾸면 전체가 다시 계산됨 |
| `src/muethion/tools.py` | LLM이 호출하는 도구 7개(기록·계산·답 확인·공식·개념 경로·개념 표시·상태) |
| `src/muethion/llm.py` | LLM 공급자 선택(`MUETHION_LLM`: openai 기본, claude) |
| `src/muethion/tutor_openai.py` | GPT 도구 호출 루프(Chat Completions 함수 호출) |
| `src/muethion/tutor.py` | Claude 도구 호출 루프. 모델 `claude-opus-5-5`, 거절 시 서버 측 대체 모델 사용 |
| `src/muethion/server.py` | HTTP API: 사례, 세션, 대화, 입력 변경(슬라이더), 예시값, 개념 경로, 저장 |
| `sim/src/sims.rs` | 포물선(공기 저항 선택), 수직 상승(항력), 구덩이 파편. 의존성 없는 Rust, wasm 함수로 내보냄 |
| `web/src/viz/scenes.ts` | 시뮬레이션 프레임을 Three.js 장면으로 옮김 |
| `data/cases/*.yaml` | 사례 4개. 장면, 자로 삼을 것, 수준별 계산 항목, 튜터 메모, 권장 변수 이름, 시각화 연결, 슬라이더, 기준 풀이와 손 계산 checks |
| `data/concepts/concepts.yaml` | 개념 지도(24개). 개념 하나의 그래프 + 나라별 교육과정 꼬리표 |
| `data/formulas.yaml` | 공식 라이브러리 |

### 숫자가 어긋나지 않게 하는 장치

- 사례마다 손으로 따로 계산한 `checks`를 두고, 테스트가 계산 도구 결과와 비교합니다(1단계 완료 기준).
- 시뮬레이션 테스트(Rust, wasm 양쪽)가 같은 기준 풀이 숫자를 씁니다. 예: 대포 v0 = 100 m/s, 30° → 계산층 R = 883.10 m, 시뮬레이션 착지점도 883.1 m.
- 튜터에게는 사례의 권장 변수 이름만 주고 기준 풀이 숫자는 주지 않습니다. 화면에도 튜터 메모와 기준 풀이를 보내지 않습니다.
- Rapier 같은 범용 물리 엔진은 아직 쓰지 않았습니다. "그럴듯하게 꾸미지 않는다"는 원칙대로 프레임은 우리 시뮬레이션이 낸 숫자로만 만듭니다. 파편 충돌처럼 계산층이 다루지 않는 장면이 필요해지면 그때 붙입니다.

### 확장을 위해 정해 둔 것

- **데이터는 YAML, 코드와 분리**: 경제·확률 사례도 같은 사례 형식으로 추가하고, 시각화 종류만 새로 만들면 됩니다.
- **도구 형식은 LLM 공급자와 무관**: `tools.TOOLS`의 JSON 스키마와 `run_tool`만 쓰면 다른 LLM으로 옮길 수 있습니다.
- **시뮬레이션은 순수 Rust**: `sims.rs`는 wasm 경계와 분리돼 있어, 무거운 파괴 시뮬레이션은 같은 코드를 서버에서 네이티브로 돌리도록 옮길 수 있습니다.
- **세션 기록**: 모든 계산·답 확인이 `sessions/*.json`에 남아, 어떤 단계에서 막히는지 분석할 수 있습니다.

## 로드맵 (계획서 기준)

- [x] 0단계: 지침, 계산 검증층, 신라천정 사례, CLI
- [x] 1단계: 웹 채팅 화면 + 계산 검증 서버, 사례 4개, 개념 지도 초안 (사례 4개의 모든 숫자가 계산 도구 검증 통과)
- [x] 2단계: Three.js 시각화(대포·아이언맨·신라천정 단순화·에이스), 슬라이더로 다시 계산·재생
- [ ] 실제 GPT/Claude로 사례를 끝까지 풀어 보며 지침 다듬기 (0단계 완료 기준 확인)
- [ ] 3단계: 수식 키패드 · 4단계: 손글씨 · 이후: 서비스화

## 추가 아이디어 (계획서에 없던 것)

- **추정 범위 계산**: 추정값마다 최소~최대를 받아 결과를 범위로 보여 주기. "답이 몇 배까지 달라질 수 있나"가 그 자체로 좋은 학습 거리입니다.
- **흔한 실수 감지 넓히기**: 지금은 지름/반지름, 단위 10배수, π 누락을 잡습니다. 세션 기록이 쌓이면 실수 패턴을 데이터로 늘립니다.
- **모양 비교 실험**: 같은 구덩이를 구의 일부·포물면·원뿔로 계산해 모델 선택이 결과에 주는 영향 비교.
- **풀이 공유 카드**: 끝까지 푼 풀이를 한 장 요약(가정 → 계산 → 결과)으로 내보내기. 장면 이미지는 저장하지 않아 저작권 부담을 줄입니다.
- **지침 회귀 평가**: 대표 대화를 모아 "답을 바로 말했는가, 도구 없이 숫자를 말했는가"를 자동 채점해 지침을 고칠 때마다 확인.
