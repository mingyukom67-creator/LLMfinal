# Oracle Cloud(무료)에 API 서버 올리기

이 PC를 끄고 켜는 것과 상관없이 서버가 24시간 돌게 합니다.

```
웹(Cloudflare Pages) → https://<IP>.sslip.io (Oracle 무료 서버: Caddy → API → SQLite)
                                   → 무료 사건: OpenRouter 무료 Qwen / 유료 사건: OpenAI gpt-4.1
                                   → 장소: 카카오 로컬
```

- Oracle 무료 서버에는 GPU 가 없어 qwen 을 직접 돌리지 않고, 무료 사건은 OpenRouter 무료 Qwen API 로 만듭니다.
- 도메인을 사지 않아도 `sslip.io`(IP 를 이름으로 바꿔 주는 무료 서비스) + Caddy 로 HTTPS 인증서가 자동으로 붙습니다.

## 직접 할 일(계정·결제 정보는 본인만)

1. **Oracle Cloud 가입**: https://www.oracle.com/cloud/free/ → 홈 리전은 서울 또는 춘천. 본인 확인용 카드 등록이 필요하지만 Always Free 범위 안에서는 청구되지 않습니다.
   - 참고: Always Free 인스턴스는 오래 거의 안 쓰면(낮은 사용량) 회수될 수 있다고 안내돼 있습니다. 걱정되면 계정을 '종량제(Pay As You Go)'로 올려도 무료 범위 안 사용은 0원입니다(조건은 오라클 안내를 확인).
2. **서버 만들기**: 콘솔 → 컴퓨트 → 인스턴스 → 인스턴스 생성
   - 이미지: Canonical Ubuntu 24.04 (aarch64)
   - 구성(Shape): Ampere `VM.Standard.A1.Flex`, OCPU 2~4, 메모리 12~24GB
     (서울에 자리가 없다고 나오면 잠시 뒤 다시 하거나 춘천 리전)
   - 네트워킹: 기본 VCN, **공용 IPv4 주소 할당** 켜기
   - SSH 키: '공개 키 붙여넣기'에 아래 키 한 줄을 붙여 넣기(이 PC의 `%USERPROFILE%\.ssh\theclue_oracle.pub`)
3. **포트 열기**: 네트워킹 → 가상 클라우드 네트워크 → (VCN) → 서브넷 → 보안 목록 → 수신 규칙 추가
   - 소스 CIDR `0.0.0.0/0`, IP 프로토콜 TCP, 대상 포트 `80` 하나, `443` 하나
4. **공인 IP 알려 주기**: 인스턴스 상세 화면의 '공용 IP 주소'
5. **OpenRouter 키**(무료 사건용): https://openrouter.ai 가입 → Keys → 키 만들기 → `the-clue\.env.local` 에 `OPENROUTER_API_KEY=...` 한 줄 추가

## 배포(이 PC에서, Claude 가 실행해도 됨)

```powershell
powershell -ExecutionPolicy Bypass -File server\deploy\oracle\push.ps1 -Ip <공인 IP>
```

1. 서버 코드 묶기(가상환경·학습 결과·게임 DB 제외)
2. `.env.local` 에서 서버에 필요한 값만 골라 서버 설정 파일 만들기(화면에 출력 안 함, 끝나면 로컬 임시 파일 삭제)
3. SSH 로 올리기 → 4. `setup.sh`: 파이썬·Caddy 설치, API 를 systemd 서비스로(재부팅해도 자동 시작), HTTPS, 방화벽 80/443
5. 웹을 `https://<IP>.sslip.io` 주소로 다시 빌드해 Cloudflare Pages 에 배포

코드를 고친 뒤에도 같은 명령으로 업데이트합니다(게임 DB 는 서버에 그대로 남음).

## 서버에서 확인

```bash
systemctl status theclue-api caddy      # 서비스 상태
journalctl -u theclue-api -f            # API 로그
```
