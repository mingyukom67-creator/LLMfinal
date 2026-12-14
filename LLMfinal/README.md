# LLMfinal

The Clue(AI 동네 미스터리) 프로젝트의 코드와 데이터 모음입니다.

| 폴더 | 내용 |
|---|---|
| `the-clue/` | Expo(React Native) 앱과 FastAPI 서버. 사건 틀 60개(`server/data/case_templates.json`), MuSR 사건 뼈대, 테스트 사건, 사건 기록 DB |
| `the-clue-finetune/` | MuSR 기반 파인튜닝 코드와 학습 데이터 |
| `korean-case-model/` | 한국어 사건 생성 모델 코드, 데이터, LoRA 어댑터 |

## 올리지 않은 것

- 비밀 키 파일(`.env.local` 등). 설정 방법은 `the-clue/.env.example`과 `the-clue/server/README.md`를 보세요.
- 설치하면 다시 생기는 것: `node_modules`, `.venv`, `dist`
- 학습 결과 모델 파일(`server/runs`, 약 15.7GB): GitHub 파일 크기 제한(100MB)을 넘습니다.
- 외부에서 받은 도구(`the-clue-finetune/tools`의 llama.cpp)

## 데이터 출처

`murder_mystery.json`과 MuSR 사건 뼈대는 MuSR 데이터셋(ICLR 2024, MIT 라이선스)에서 가져왔습니다.
