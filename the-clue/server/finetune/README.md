# MuSR로 Llama 파인튜닝

무료 모델이 쓰는 Llama를 MuSR 살인 미스터리 데이터로 LoRA 파인튜닝합니다.

## 학습 데이터

`python -m finetune.build_dataset --musr murder_mystery.json --out data/finetune`

MuSR 이야기 246개마다 정답이 분명한 과제 3개를 만듭니다. 정답은 사람이 아니라 MuSR의 추리 트리와 원문에서 그대로 가져옵니다.

| 과제 | 입력 → 출력 | 게임에서 맡는 일 |
|---|---|---|
| write | 용의자별 수단·동기·기회·헛다리 사실 → 그 사실을 모두 녹인 이야기 | 3단계 사건 각색(구조를 지키며 쓰기) |
| solve | 이야기 + 용의자 → `{"culprit", "reasoning"}` | 5단계 Solver(3요소를 모두 가진 사람 찾기) |
| parse | 이야기 → 용의자별 3요소 사실 JSON | 생성한 사건이 의도한 구조인지 스스로 점검 |

- 학습 666개, 검증 72개(이야기 24개). 같은 이야기가 양쪽에 섞이지 않습니다.
- 이미 만든 결과가 `data/finetune/`에 들어 있습니다. 평균 약 2,000토큰, 가장 긴 예시 약 2,500토큰.
- MuSR 원문은 영어입니다. 한국어 각색 능력은 기반 모델에 기대고, 이 학습은 **추리 구조를 지키고 푸는 능력**을 높이는 것이 목적입니다.

## 학습

| 방법 | 명령 |
|---|---|
| Colab 무료 T4 | `finetune/colab_finetune.ipynb`를 Colab에서 열고 위에서부터 실행 |
| GPU 있는 PC | `pip install -r finetune/requirements.txt` 후 아래 |

```bash
# Llama 3.2 3B, 4bit QLoRA (16GB GPU, 약 30~40분)
python -m finetune.train_lora --base unsloth/Llama-3.2-3B-Instruct --out runs/clue-llama-3b --load-4bit

# Llama 3.1 8B (24GB GPU 권장, 1~2시간)
python -m finetune.train_lora --base unsloth/Meta-Llama-3.1-8B-Instruct --out runs/clue-llama-8b --load-4bit

# 학습 전후 Solver 정답률 비교
python -m finetune.eval_solve --model unsloth/Llama-3.2-3B-Instruct --limit 24
python -m finetune.eval_solve --model runs/clue-llama-3b/merged --limit 24
```

기본 설정: LoRA r=16(모든 attention·MLP 투영), 2에폭, 학습률 2e-4(cosine), 배치 1 × 누적 8, 최대 4,096토큰, 정답 부분에만 손실.

## 게임 서버에 연결

```bash
ollama pull llama3.2:3b
ollama create clue-llama -f finetune/Modelfile    # 어댑터 경로는 Modelfile 안에서 수정
LLAMA_MODEL=clue-llama python -m free_model.generate --places examples/places.json --themes theft
```

## 이 환경에서 확인한 것

GPU가 없고 허깅페이스 접속이 막힌 환경이라 실제 Llama 가중치로는 학습하지 못했습니다. 대신 `make_tiny_model.py`로 만든 아주 작은 무작위 Llama(33만 파라미터)로 데이터 읽기 → 채팅 템플릿 → LoRA 학습 → 어댑터·병합 모델 저장 → 정답률 평가까지 한 번에 돌아가는 것을 확인했습니다.

```bash
python -m finetune.make_tiny_model --out /tmp/tiny-llama
python -m finetune.train_lora --base /tmp/tiny-llama --out /tmp/tiny-run --max-steps 6 --max-length 1024 --grad-accum 1
```
