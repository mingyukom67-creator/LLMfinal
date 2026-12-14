# 무료 모델 사건 생성기 (Llama + MuSR)

새 사건 만들기에서 **무료**를 고르면 쓰는 사건 생성기입니다. 명세의 사건 생성 파이프라인 3~6단계를 무료 등급으로 수행합니다.

## 아이디어

[MuSR](https://github.com/Zayne-sprague/MuSR)(Sprague et al., ICLR 2024, MIT 라이선스)의 살인 미스터리 250개는 이야기마다 용의자 2명의 **추리 트리**를 갖고 있습니다.

- 범인: 수단·기회·동기 3기둥, 각 기둥 아래에 명시적 근거와 상식 추론
- 무고한 용의자: 3기둥 중 2개 + 수상한 점(헛다리) 1개

명세의 "범인만 수단·동기·기회 3요소, 무고한 용의자는 2개 + 의심 요소 1개" 규칙과 그대로 맞습니다. 그래서 작은 Llama 모델이 약한 부분인 **추리 구조 설계는 검증된 MuSR 트리에서 코드로 가져오고**, Llama는 그 구조를 한국어 동네 사건으로 **각색만** 합니다.

| 단계 | 하는 일 | 파일 |
|---|---|---|
| 준비 | MuSR JSON → 사건 뼈대 246개(4개는 구조 불충분으로 제외) | `free_model/musr.py` → `data/musr_skeletons.jsonl` |
| 3 설계 | 뼈대 1개 + 다른 이야기의 무고한 용의자 1명으로 3명 구성, 장소별 단서 종류·핵심 단서·의존 순서 결정(코드), Llama가 한국어로 각색(Structured Output) | `free_model/generate.py` `build_plan`, `build_prompt` |
| 4 규칙 검사 | 3요소 개수, 장소·인물 id, 시간순, 이동 시간, 단서 순환, 알리바이 반박, 가게를 범행 장소로 쓰지 않기, 한국어 여부, 정답 누설 | `free_model/rules.py` |
| 5 Solver | 정답을 모르는 Llama가 공개 정보만 보고 3회 풀기, 2회 이상 맞히면 통과, 단서 1개로 풀리면 '너무 쉬움' 표시 | `generate.py` `run_solver` |
| 6 문장 | 프롤로그·지식 카드·해설을 3단계 호출에서 함께 받아 호출 수를 줄임 | 같은 파일 |

범인·수단·동기·기회 값, 단서 id·장소·의존 관계·핵심 단서는 Llama 출력과 상관없이 뼈대 값으로 덮어씁니다. Llama가 구조를 망가뜨릴 수 없습니다. 검사에 걸리면 오류 목록을 붙여 다시 쓰게 하고, 3회를 넘기면 `GenerationFailed`(→ `games.status = failed`)입니다.

## 설치와 실행

```bash
cd server
python -m venv .venv && . .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# 1) MuSR 데이터 내려받아 뼈대 만들기 (data/musr_skeletons.jsonl 은 이미 들어 있음)
curl -LO https://raw.githubusercontent.com/Zayne-sprague/MuSR/main/datasets/murder_mystery.json
python -m free_model.musr --input murder_mystery.json --out data/musr_skeletons.jsonl

# 2) LLM 없이 MuSR 에서 뽑은 추리 구조와 프롬프트만 보기
python -m free_model.generate --places examples/places.json --themes theft,missing --seed 7 --plan-only

# 3) Llama 로 실제 생성 (Ollama 기본)
ollama pull qwen2.5:14b   # 기본 모델(약 9GB, 16GB GPU 권장)
python -m free_model.generate --places examples/places.json --themes theft,missing --out case.json
```

### Llama 서버 고르기

| 방법 | 설정 |
|---|---|
| Ollama(로컬, 무료) | 기본값. `LLAMA_MODEL=qwen2.5:14b`. 더 큰 GPU 면 `llama3.3:70b` 등. 비교 결과: 8B(llama3.1:8b)는 형식 오류·문장 반복이 많고, 파인튜닝 3B(clue-llama)는 한국어 사건 각색·Solver에 맞지 않음 |
| OpenAI 호환 서버(Groq·Together 등) | `LLAMA_PROVIDER=openai`, `LLAMA_BASE_URL=https://api.groq.com/openai/v1`, `LLAMA_MODEL=llama-3.3-70b-versatile`, `LLAMA_API_KEY=...` |

호출마다 토큰 수, 걸린 시간, 쓴 모델을 `usage`에 남깁니다(명세의 게임별 호출 수·토큰 기록).

목적별로 모델을 나눌 수 있습니다. 지정하지 않으면 `LLAMA_MODEL`을 씁니다.

| 변수 | 쓰는 곳 |
|---|---|
| `LLAMA_MODEL_DESIGN` | 사건 각색(`design`) |
| `LLAMA_MODEL_NPC` | 용의자 심문 대답(`npc`). 한국어 특화 모델을 따로 쓸 때(Gemini 가 꺼졌거나 실패했을 때) |
| `NPC_PROVIDER` | 심문 대답 제공자. 기본 `gemini`(`GEMINI_API_KEY` 필요, 오류·한도 초과면 사건 tier 모델로 대신). `tier` 면 사건과 같은 모델 |
| `NPC_MODEL` / `NPC_REASONING_EFFORT` | Gemini 심문 모델(기본 `gemini-3-flash-preview`) / 생각 정도(기본 `none`, 약 1.5초) |
| `LLAMA_MODEL_SOLVER` | 추리 검증(`solver`, `solver_single`) |

### 유료(paid) 사건: OpenAI GPT-4 계열

`generate_case(..., tier="paid")`(CLI는 `--tier paid`)이면 OpenAI로 만듭니다. design·solver 모두 같은 유료 모델을 쓰고, 목적별로 덮어쓸 수 있습니다. 스키마는 OpenAI Structured Output(`response_format: json_schema`, `strict: true`)으로 강제합니다.

| 변수 | 기본값 |
|---|---|
| `PAID_LLAMA_PROVIDER` | `openai` |
| `PAID_BASE_URL` | `https://api.openai.com/v1` |
| `PAID_MODEL` | `gpt-4.1` (`gpt-4o` 등으로 변경 가능) |
| `PAID_MODEL_DESIGN` / `PAID_MODEL_SOLVER` | 비우면 `PAID_MODEL` |
| `OPENAI_API_KEY` | 없음(필수). 없으면 유료 요청만 `GenerationFailed`(stage `config`)로 실패하고 서버는 계속 동작 |

Gemini로 바꾸려면 `PAID_LLAMA_PROVIDER=gemini`, 키는 `GEMINI_API_KEY`(OpenAI 키와 따로). Gemini의 OpenAI 호환 엔드포인트(`https://generativelanguage.googleapis.com/v1beta/openai`)를 같은 클라이언트로 부르고, 기본 모델은 `gemini-flash-latest`(최신 Flash 별칭, `PAID_MODEL=gemini-2.5-pro` 등으로 변경). 제공자가 `json_schema`(strict)를 거부하면 `json_object`로 대체하고 `usage.log`의 `structured`에 남깁니다.

결과의 `tier`, 사건 `meta.tier`, `usage.log`의 호출별 `tier`·`model`·토큰 수로 무료/유료 사용량을 나눠 볼 수 있습니다.

기본은 둘 다 `LLAMA_MODEL`(qwen2.5:14b) 하나를 씁니다(VRAM 에 모델 하나만). 예: 큰 API 모델로 각색만 맡기려면 `LLAMA_MODEL_DESIGN=...`. 생성 결과의 `models`에 실제로 쓴 모델이 남습니다.

## API 서버(로그인·관리자 전용)

지금은 **관리자만** 이용할 수 있습니다. 관리자 계정은 `the-clue\.env.local`의 `ADMIN_USERNAME`, `ADMIN_PASSWORD_HASH`(scrypt 해시, 원문 저장 안 함)로 정합니다.

```powershell
cd server
pip install -r requirements.txt
python -m api.set_admin                 # 아이디·비밀번호를 직접 입력 → .env.local 에 해시와 AUTH_SECRET 저장
uvicorn api.main:app --port 8000        # http://localhost:8000/docs 에서 API 확인
```

| 라우트 | 권한 | 설명 |
|---|---|---|
| `GET /health` | 공개 | 서버 동작 확인 |
| `POST /auth/login` | 공개 | `{username, password}` → `{user_id, token, role, name}`. 틀리면 401, 관리자가 아니면 403, 같은 IP에서 10분에 5번 넘게 실패하면 429 |
| `GET /auth/me` | 관리자 | `Authorization: Bearer <token>` → `{user_id, role, name}` |
| `POST /admin/cases` | 관리자 | `{themes, players, tier, places?}` → 사건 요약·사용량(모델·토큰). `tier` 기본 `paid`(gpt-4.1), `free`는 Ollama qwen2.5:14b. `places`가 없으면 `examples/places.json` |

- 토큰: HMAC-SHA256 서명(`AUTH_SECRET`), 유효 12시간, role 포함. `AUTH_SECRET`이 없으면 로그인은 503(설정 안내).
- CORS: 환경 변수 `CORS_ORIGINS`(쉼표 구분)로 허용할 웹 주소를 정합니다. 기본은 `http://localhost:8081`, `http://localhost:19006`(Expo 웹). 배포 후에는 `CORS_ORIGINS=https://the-clue.pages.dev` 처럼 Pages 주소를 넣으세요.
- 켜기: `powershell -ExecutionPolicy Bypass -File start_server.ps1`(Ollama 가 꺼져 있으면 켜고 `127.0.0.1:8000` 에서 실행. 밖에서는 Cloudflare Tunnel 로만 접근, 자세한 순서는 앱 README '관리자 테스트 배포').
- 유료 키 `OPENAI_API_KEY`가 없으면 유료 요청만 422로 실패하고 서버는 계속 동작합니다.

## 서버에 붙이는 법

Celery 작업에서 1·2단계(카카오 로컬 장소 수집, 동선 계산)가 끝난 뒤 이렇게 부르면 됩니다.

```python
from free_model.generate import generate_case, GenerationFailed
from free_model.schema import Place

if game.tier == "free":
    try:
        out = generate_case(places=[Place(...) for p in route], themes=game.themes,
                            difficulty=game.difficulty, players=game.players,
                            duration_min=game.duration_min, walk_min=walk_matrix)
        game.case_json = out["case"]; game.status = "ready"
    except GenerationFailed:
        game.status = "failed"
```

`walk_min`은 `{(place_id_a, place_id_b): 도보 분}` 행렬이고, 넘기면 이동 시간 검사도 합니다.

## 파인튜닝

MuSR 데이터로 Llama를 LoRA 파인튜닝하는 데이터·스크립트·Colab 노트북은 `finetune/`에 있습니다. 자세한 내용은 `finetune/README.md`를 보세요. 학습한 모델은 Ollama에 `clue-llama`로 등록해 `LLAMA_MODEL=clue-llama`로 씁니다.

### Ollama 등록 (v2 권장 모델)

Windows의 Ollama 0.40은 safetensors(merged 폴더)를 직접 가져오지 못해(MLX 필요) GGUF로 바꿔 등록합니다. `--quantize q4_K_M`도 이 버전에선 지원하지 않아 변환 단계에서 q8_0(약 3.4GB)으로 만듭니다.

```bash
pip install gguf sentencepiece
# llama.cpp 소스(github.com/ggml-org/llama.cpp)의 변환 스크립트로 GGUF 만들기
python <llama.cpp>/convert_hf_to_gguf.py runs/clue-llama-3b-v2/merged --outtype q8_0 --outfile runs/gguf/clue-llama-v2-q8_0.gguf
ollama create clue-llama -f finetune/Modelfile.v2     # 학습 때와 같은 Llama 3.2 채팅 템플릿 포함
python -m finetune.eval_ollama --model clue-llama --limit 24   # 정답률 확인(병합 모델 기준 79.2%)
LLAMA_MODEL=clue-llama python -m free_model.generate --places examples/places.json --themes theft --out case.json
```

## 인원

용의자 수 = 인원 수(4~7명)입니다. 범인과 같은 이야기의 무고한 용의자 1명에 더해, 나머지는 다른 MuSR 이야기의 무고한 용의자(2요소 + 헛다리 구조)로 채웁니다. 단서 장소(4~6곳)가 남으면 추가 용의자의 헛다리 단서를 둡니다.

## 테스트

```bash
python -m pytest -q
```

가짜 LLM으로 파서·계획·조립·규칙 검사·재설계 루프·Solver 실패 처리를 확인합니다(15개). 실제 Llama 호출은 Ollama나 Groq가 있는 환경에서 직접 돌려 봐야 합니다.

## 한계

- MuSR는 영어 살인 사건이라, 도난·실종 같은 테마로 바꾸면 원작 근거 문장이 어색하게 옮겨질 수 있습니다. 8B 모델은 한국어 문장이 단조로울 수 있어 70B 급을 권합니다.
- 유료 등급 생성기는 아직 없습니다. 앱에서 유료를 고르면 `tier: "paid"`가 서버로 갑니다.
