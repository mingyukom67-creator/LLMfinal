# The Clue: AI 동네 미스터리 (Expo 앱 UI)

개발 명세의 화면 10개를 구현한 Expo(React Native) 앱입니다. 서버(FastAPI)가 아직 없어서, 명세의 API 응답 형태를 그대로 따르는 **목(mock) API**로 처음부터 끝까지 플레이할 수 있습니다.

- Expo SDK 58, Expo Router, TypeScript
- 한국어 UI, 다크 톤(탐정 수첩 컨셉)

## 실행

```bash
npm install
npx expo start          # Expo Go 앱으로 QR 스캔, 또는 i / a
npx expo start --web    # 브라우저에서 확인
```

먼저 Node.js(LTS)를 설치해야 합니다. 로그인 토큰 보관용 `expo-secure-store`가 package.json에 추가돼 있어서, Node 설치 후 `npm install`을 한 번 실행하면 함께 설치됩니다.

## 로그인(지금은 관리자만)

앱을 열면 로그인 화면이 먼저 나오고, 관리자 계정으로 로그인해야 게임 화면에 들어갈 수 있습니다. 토큰은 앱에서는 기기 보안 저장소(SecureStore), 웹에서는 sessionStorage에 보관합니다(웹은 탭을 닫으면 로그아웃).

- 목 API 모드(서버 없이): 개발용 관리자 `admin` / `theclue-dev`. `.env.local`의 `EXPO_PUBLIC_MOCK_ADMIN_ID`, `EXPO_PUBLIC_MOCK_ADMIN_PASSWORD`로 바꿀 수 있습니다(실서버에서는 쓰이지 않음).
- 실서버: `server`에서 `python -m api.set_admin`으로 관리자 계정을 만들고 `uvicorn api.main:app --port 8000`으로 켠 뒤, `.env.local`에 `EXPO_PUBLIC_API_URL=http://localhost:8000`을 넣고 앱을 다시 시작합니다. 자세한 내용은 `server/README.md`.

## 관리자 테스트 배포(Cloudflare Pages + Tunnel)

웹 화면은 Cloudflare Pages(클라우드, 이 PC와 무관)에, API 서버는 **이 PC**에서 켜고 Cloudflare Tunnel 로 `https://api.<도메인>` 에 연결합니다. 이 PC가 꺼지면 웹은 열려도 로그인·사건 생성이 안 됩니다. 계정 가입·도메인 구입·`cloudflared` 로그인은 직접 하세요.

1. **도메인을 Cloudflare 에 연결**: Cloudflare 가입 → 도메인 추가 → 도메인 업체(가비아 등)에서 네임서버를 Cloudflare 가 알려 준 값으로 바꾸기.
2. **cloudflared 설치·로그인**(PowerShell)
   ```powershell
   winget install --id Cloudflare.cloudflared
   cloudflared tunnel login                     # 브라우저에서 도메인 선택
   cloudflared tunnel create the-clue-api       # 터널 ID 와 자격 증명 파일 경로가 나옴
   cloudflared tunnel route dns the-clue-api api.<도메인>
   ```
3. **터널 설정**: `deploy/cloudflared-config.example.yml` 을 `%USERPROFILE%\.cloudflared\config.yml` 로 복사하고 `<TUNNEL_ID>`, 자격 증명 파일 경로, `api.<도메인>` 을 채움.
4. **API 서버 준비**: `server` 에서 `python -m api.set_admin`(관리자 계정), `.env.local` 에 `CORS_ORIGINS=https://the-clue.pages.dev`(Pages 주소, 내 도메인을 쓰면 그것도 쉼표로 추가).
5. **서버와 터널 켜기**(창 두 개)
   ```powershell
   powershell -ExecutionPolicy Bypass -File server\start_server.ps1   # Ollama 확인 후 127.0.0.1:8000 에서 API 실행
   cloudflared tunnel run the-clue-api                                 # https://api.<도메인> → 이 PC
   ```
   `https://api.<도메인>/health` 가 `{"ok":true}` 이면 연결 성공.
6. **웹 빌드·배포**: `.env.local` 에 `EXPO_PUBLIC_API_URL=https://api.<도메인>` 을 넣고
   ```powershell
   npx expo export -p web
   npx wrangler pages deploy dist --project-name the-clue   # 처음에 Cloudflare 로그인 창이 뜸
   ```
   주소는 `https://the-clue.pages.dev`. **API 주소 없이 빌드하면 목 모드**(개발용 계정 admin / theclue-dev 로 누구나 로그인 가능)가 되니, 공개 주소에는 꼭 API 주소를 넣고 빌드하세요.
7. **카카오**: 개발자 콘솔 > 플랫폼 > Web 사이트 도메인에 `https://the-clue.pages.dev`(와 내 도메인) 추가.

`public/_redirects`(어느 주소로 들어와도 앱이 열리게)와 `public/robots.txt`(정식 공개 전 검색 노출 막기)는 `expo export` 때 `dist` 에 그대로 복사됩니다(Node 가 없는 PC에서 만들어서 아직 빌드로 확인하지는 못함. 빌드 후 `dist` 안에 두 파일이 있는지 확인하세요). 정식 공개 때 `robots.txt` 의 `Disallow: /` 를 지우세요.

## 카카오 키 설정

`.env.local`(git에 올리지 않는 파일)에 키가 들어 있습니다. 새로 받는 경우 `.env.example`을 `.env.local`로 복사해 채우세요.

| 변수 | 쓰는 곳 |
|---|---|
| `EXPO_PUBLIC_KAKAO_JS_KEY` | 앱 지도(카카오맵 JavaScript SDK)와 현재 위치 주소 표시 |
| `EXPO_PUBLIC_KAKAO_NATIVE_APP_KEY` | 지금은 쓰지 않음. 나중에 카카오 로그인·네이티브 지도 SDK(개발 빌드 필요)에 사용 |
| `KAKAO_REST_API_KEY` | **서버 전용**. 사건 생성 1단계 장소 수집(카카오 로컬 API). 앱 번들에 넣지 않도록 `EXPO_PUBLIC_` 접두사를 붙이지 않았습니다 |

카카오 개발자 콘솔에서 해 둘 것

1. 내 애플리케이션 > 앱 설정 > 플랫폼 > **Web 사이트 도메인**에 `http://localhost`(휴대폰 WebView용)와 `http://localhost:8081`(웹 미리보기용)을 등록합니다.
2. 카카오맵 API **사용 설정**을 켭니다(제품 설정 > 카카오맵).

키가 없거나 SDK를 불러오지 못하면 8초 안에 기존 도식 지도로 자동 전환됩니다.

## 서버 연결

실제 서버에 붙일 때는 `.env.local`에 주소를 넣으면 목 대신 HTTP 클라이언트를 씁니다.

```
EXPO_PUBLIC_API_URL=https://api.example.com
```

`EXPO_PUBLIC_MOCK_FAIL=1`을 넣으면 사건 생성이 4단계에서 실패해 화면 2로 돌아가는 흐름을 볼 수 있습니다.

## 화면과 파일

| # | 화면 | 파일 | 호출 API |
|---|---|---|---|
| 1 | 시작·권한 | `src/app/index.tsx` | POST /users, POST /consents |
| 2 | 새 사건 만들기 | `src/app/new.tsx` | POST /games |
| 3 | 생성 대기 | `src/app/generating.tsx` | GET /games/{id}/status (2초 간격) |
| 4 | 사건 브리핑 | `src/app/briefing.tsx` | GET /games/{id} |
| 5 | 지도 (탭) | `src/app/(tabs)/map.tsx` | GET /games/{id}/map |
| 6 | 현장 인증 | `src/app/verify/[placeId].tsx` | POST /games/{id}/verify |
| 7 | 수첩 (탭) | `src/app/(tabs)/notebook.tsx` | GET /games/{id}/notebook, PUT /games/{id}/memo |
| 8 | 심문 채팅 (용의자 탭) | `src/app/(tabs)/suspects/[sid].tsx` | POST /games/{id}/suspects/{sid}/messages |
| 9 | 범인 지목 (탭) | `src/app/(tabs)/accuse.tsx` | POST /games/{id}/accusation |
| 10 | 결과·해설 | `src/app/result.tsx` | GET /games/{id}/result |

공통 요소

- **이동 감지 잠금**: `src/components/MovementLock.tsx`, `src/state/location.tsx`. GPS 속도 1.0m/s 이상이거나 가속도 흔들림이 크면 모든 화면을 덮고, 3초 동안 멈춰 있으면 풀립니다. 15km/h를 넘으면 차량 문구로 바뀝니다.
- **지도**: `src/components/kakao/`. 카카오맵 JavaScript SDK로 반경 원·단서 핀(열림/잠김/인증 완료)·현재 위치·도보 경로를 그립니다. 휴대폰에서는 WebView 안에서(Expo Go 가능), 웹에서는 페이지에 직접 띄웁니다. 실패하면 `src/components/MapCanvas.tsx`의 도식 지도를 씁니다.
- **생성 모델 등급**: 새 사건 만들기에서 테마 아래에 무료/유료를 고르고 `POST /games`에 `tier`(`free`/`paid`)로 보냅니다. 무료는 `server/`의 Llama + MuSR 생성기를 씁니다(자세한 내용은 `server/README.md`). 결제는 아직 연결하지 않았습니다.
- **인원**: 4~7명. 용의자 수 = 인원 수이고, 질문 횟수는 4명 15회에서 1명마다 2회씩 늘어납니다(7명 21회). 심문 화면에 "탐정 N의 차례"를 보여 줘서 질문마다 휴대폰을 넘기게 했습니다(`src/lib/players.ts`).
- **사건 테마**: `src/lib/themes.ts`. 새 사건 만들기에서 도난·실종·사기·협박 편지·훼손·살인 중 여러 개를 고르면 `POST /games`에 `themes` 배열로 보내고, 서버가 그중 하나로 사건을 만들어 `GET /games/{id}`의 `theme`으로 돌려줍니다.
- **API 타입**: `src/api/types.ts` (명세 표 그대로), 클라이언트 `src/api/client.ts`, 목 `src/api/mock.ts`.

## 목 데이터로 플레이하는 법

1. 시작 화면에서 필수 동의 2개를 체크하고 시작합니다.
2. 사건 생성은 약 18초 걸립니다(실서버는 2분 안팎).
3. 지도 오른쪽 위 🛠 버튼(목 모드에서만 보임)으로 **다음 단서 장소 앞으로 이동**하면 50m 안으로 들어가 인증할 수 있습니다. 같은 메뉴에서 걷는 중 잠금도 켜 볼 수 있습니다.
4. 3번째 장소(관리사무소)는 사진 판정이 한 번 실패하도록 해 두어서 **글자로 인증** 흐름을 볼 수 있습니다. 글자 인증은 간판 상호를 입력하면 됩니다.
5. 수첩에서 단서를 **증거로 제시**하면 심문 채팅으로 넘어갑니다. 카페 마감 기록(단서 #2)을 이서연에게 내밀면 진술이 바뀝니다.
6. 정답은 이서연, 근거 단서는 #2와 #3입니다.

## 명세와 다르거나 덧붙인 부분

- `GET /games/{id}/suspects/{sid}/messages`: 심문 기록을 다시 불러오려고 쓰는 조회 API입니다. 명세에 없어서 서버에 추가를 제안합니다.
- `POST /games`에 `themes`(1개 이상), `GET /games/{id}`에 `theme`을 추가했습니다. 명세의 MVP는 도난·실종 1장르였으니 서버 파이프라인은 테마별 프롬프트가 필요합니다. 목 API에는 사건이 1개뿐이라 어떤 테마를 골라도 내용은 자전거 도난입니다.
- `GET /games/{id}/map`에 `?lat=&lng=`를 붙여 현재 위치 기준 도보 경로를 받도록 했습니다.
- 지도 응답의 장소에 `name`, `category`, `verified`, `order`를 선택값으로 두었습니다. 상호는 서버가 카카오 로컬에서 실시간 조회해 붙인다는 전제입니다. 잠긴 장소는 좌표만 내려옵니다.
- 질문 횟수는 용의자 전원이 함께 쓰는 게임 전체 횟수입니다.
- 사용자 토큰은 아직 메모리에만 저장합니다. 앱을 다시 켜면 새 익명 사용자가 됩니다. 실서비스 전에 SecureStore 저장이 필요합니다.
- 공유 카드는 화면 안의 카드와 텍스트 공유로 만들었고, `share_image_url`이 오면 이미지 공유로 바꾸면 됩니다.

## 검사

```bash
npx tsc --noEmit   # 타입 검사
npx expo lint      # 린트
```
