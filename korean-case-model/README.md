# 사건 공방 — 무료 한국어 추리 사건 모델

한국어 모델 **Kakao Kanana 1.5 2.1B**에 사건 도입부 형식을 LoRA로 추가 학습한 로컬 생성기입니다. 도난, 실종, 사기, 협박편지, 훼손, 살인 사건을 생성합니다. 유료 API나 API 키가 필요하지 않습니다.

이 PC에서는 **`START.cmd`를 더블클릭**하면 됩니다. 설치된 `the-clue-finetune/.venv`와 이미 내려받은 기본 모델을 활용합니다. 기존 The Clue 앱의 코드나 서버 설정은 수정하지 않았습니다.

## 사용하는 방법

1. `START.cmd` 실행.
2. 사건 유형, 가상 장소, 용의자 3~5명, 진행 난이도, 문체, 사건 번호를 선택.
3. **새 사건 생성** 클릭. 첫 실행은 모델을 메모리에 올리는 시간이 추가됩니다.
4. 화면에서 사건을 읽고 **저장 폴더 열기**로 결과 확인.
5. 정답은 **진행자 정답 보기**에서 따로 확인.

출력은 `output/생성시각-유형/`에 저장됩니다.

| 파일 | 내용 |
|---|---|
| `player.md`, `player.json` | 제목, 도입부, 의뢰, 용의자, 진술, 시간표, 단서, 질문 |
| `gm.md` | 진행자용 정답, 해설, 동기, 결말, 힌트 |
| `gm.json` | 정답과 모델 실행 정보까지 포함한 전체 데이터 |

플레이어에게는 `player` 파일만 배포하세요. 진행자용 파일을 게임 클라이언트에 함께 보내면 정답이 노출됩니다. 플레이어 문서에도 모든 단서 카드가 수록되므로, 단계별 진행에서는 진행자가 `requires` 순서에 맞춰 공개해야 합니다.

## 무엇을 학습했는가

- 기본 모델: `kakaocorp/kanana-1.5-2.1b-instruct-2505`.
- 고정 리비전: `7df4bc35ccd610e451809d7106e1c3cf82bfd44c`.
- 학습 가중치: `models/case-lora/adapter_model.safetensors` (약 15.8 MB).
- 직접 작성한 합성 학습 예제 144개, 검증 예제 18개. 사건 유형별 세 번째 소재는 학습에서 제외했습니다.
- LoRA rank 8, attention의 Q/K/V/O 투영 학습, 60 optimizer steps, assistant 응답 토큰에만 손실 적용.
- 처음부터 사전학습한 모델이 아닙니다. 작은 데이터로 사건 도입부의 JSON 형식과 문체에 적응시킨 버전입니다.

사건의 정답·알리바이·단서 의존 관계는 Python 설계기가 만듭니다. 모델은 정답을 받지 않고 제목·도입부·조사 의뢰를 씁니다. 발견 시각 문장은 설계기의 확인된 문장으로 정규화해 발생 시각과 혼동하지 않게 합니다. 출력 형식 검사에 두 번 실패하면 오류를 표시하며, 정적 예시를 모델 출력인 것처럼 대신 반환하지 않습니다.

## 현재 버전의 범위

- 18개 사건 소재, 한국어 이름과 장소 및 범인 배치 변형을 제공합니다.
- 추리 구조는 **외부인·공범·원격 행위가 배제된 조건에서 객관적 알리바이를 대조하는 소거법**입니다. 이러한 조건은 플레이어에게 명시됩니다.
- 쉬움: 시작 힌트 제공. 보통: 기본 카드. 어려움: 자료 목록을 먼저 찾아야 후속 기록을 열람할 수 있습니다. 논리 자체가 고난도 퍼즐로 바뀌는 것은 아닙니다.
- 동기는 정답 후 추가 조사로 밝혀진 정보입니다. 공개 단서만으로 동기까지 맞히도록 요구하지 않습니다.
- 실종은 거짓 안내에 따른 행방 불명과 안전한 발견을 다룹니다. 살인은 비잔혹한 사건 서술을 사용합니다.
- 소규모 합성 데이터라 문구와 구조가 반복될 수 있습니다. 문학성, 완전한 의미 일관성, 추리 게임의 재미를 자동 검사가 보증하지 않습니다.
- 동일 사건 번호는 동일한 사건 구조를 만듭니다. GPU/라이브러리가 달라지면 생성 문장은 달라질 수 있습니다.

## 검증과 예시

`examples/finetuned/`에 실제 학습 모델로 생성한 6개 유형의 사례가 있습니다. `reports/finetuned.json`에는 형식·한국어·장소·추리 구조 검사 결과가, `reports/base.json`에는 기본 모델 비교 실행 결과가 있습니다. 유형당 1건인 작은 점검이며 일반 성능 벤치마크가 아닙니다.

`tests/test_cases.py`는 540개 설정 조합의 구조, 잘못된 정답, 단서 순환, 입력 검증, 정답 파일 분리, 데이터 분할, 발견 시각 정규화를 확인합니다. 학습 손실은 `models/case-lora/training_metrics.json`에 있습니다. 학습/검증 문장 패턴을 공유하므로 낮은 검증 손실을 일반화 능력으로 해석하면 안 됩니다.

## 명령행 실행

이 폴더에서 PowerShell을 열고 실행합니다. 별도 설치했다면 실행 파일을 `.\.venv\Scripts\python.exe`로 바꾸세요.

```powershell
$env:PYTHONUTF8 = '1'
& '..\the-clue-finetune\.venv\Scripts\python.exe' -m case_model.cli --category 도난 --location '달여울 문화회관' --suspects 4 --difficulty 보통 --seed 123 --out output/my-case
& '..\the-clue-finetune\.venv\Scripts\python.exe' -m case_model.cli --category 실종 --plan-only
& '..\the-clue-finetune\.venv\Scripts\python.exe' -m unittest discover -s tests -v
```

기본 모델만 실행하려면 `--base-only`를 추가합니다. Python에서 `Request` → `LocalWriter` → `generate`를 호출해 기존 게임 서버에 연결할 수도 있습니다. `LocalWriter`는 한 번 생성해 재사용하고 동시 GPU 호출은 직렬화하세요. 이번 작업에서는 기존 앱에 자동 연결하지 않았습니다.

## 다른 PC에 설치

Python 3.11 이상과 NVIDIA GPU 환경에서 `SETUP.cmd`를 실행합니다. 검증한 환경은 Windows, RTX 4080 SUPER 16 GB, PyTorch 2.11.0+cu128, Transformers 5.24.1입니다. 첫 실행 시 기본 모델 약 4.6 GB를 내려받습니다. 모델과 캐시 다운로드가 끝나면 로컬 생성에 인터넷이 필요하지 않습니다. CPU 생성도 코드상 지원하지만 속도는 별도로 검증하지 않았습니다.

`CASE_MODEL_PATH` 환경 변수로 기본 모델의 로컬 폴더를 지정할 수 있습니다. 이 PC의 기존 캐시는 읽기만 합니다. 새 다운로드 캐시는 프로젝트 `.cache/huggingface`에 저장합니다.

Transformers 5의 LlamaConfig 검사에는 명시적인 `head_dim`을 갖는 Kanana와 충돌하는 검사가 있어 `case_model/compat.py`에서 공식 Kanana의 정확한 차원 조합만 허용합니다. 설치된 라이브러리 파일이나 기본 모델 가중치는 변경하지 않습니다. [관련 상위 이슈](https://github.com/huggingface/transformers/issues/46082).

## 추가 학습

`TRAIN.cmd`는 현재 `data/train.jsonl`과 `data/validation.jsonl`로 학습하여 `models/case-lora`를 갱신합니다. 기존 어댑터를 보존하려면 명령행의 `--out models/새이름` 옵션을 사용하세요.

소재를 수정한 뒤 합성 데이터를 다시 만들려면 `python -m case_model.dataset`을 실행합니다. 이 명령은 두 데이터 파일을 다시 쓰므로 직접 수집한 데이터는 별도 폴더에 보관하고 `case_model.train --data 경로`로 지정하세요. 다음 개선에는 사람이 검수한 다양한 사건과 독립 평가가 필요합니다.

## 모델 출처

[카카오 공식 모델 카드](https://huggingface.co/kakaocorp/kanana-1.5-2.1b-instruct-2505)는 한국어·영어 지원과 Apache 2.0 라이선스를 명시합니다. 모델 이용료/API 호출료는 없으며 사용자 PC의 전기·저장 공간·연산 자원을 사용합니다. 이 폴더의 학습 데이터는 직접 작성한 가상 소재이며 실제 사건/개인정보를 포함하지 않습니다.
