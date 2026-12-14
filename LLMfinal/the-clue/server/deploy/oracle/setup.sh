#!/usr/bin/env bash
# Oracle Cloud(Ubuntu 24.04, Ampere A1) 서버 설정: The Clue API 를 상시 서비스로 실행하고 Caddy 로 HTTPS 를 붙입니다.
#   사용: sudo bash setup.sh <도메인>     예) sudo bash setup.sh 152-67-1-2.sslip.io
# 전제: /opt/theclue/server 에 서버 코드, /opt/theclue/.env.local 에 서버 설정(push.ps1 이 올림)
set -euo pipefail
DOMAIN="${1:?도메인(예: 1-2-3-4.sslip.io)을 인자로 주세요}"
APP=/opt/theclue
RUN_USER="${SUDO_USER:-ubuntu}"

echo "== 패키지 설치"
export DEBIAN_FRONTEND=noninteractive
apt-get update -y
apt-get install -y python3-venv python3-pip caddy iptables-persistent

echo "== 파이썬 가상환경"
python3 -m venv "$APP/venv"
"$APP/venv/bin/pip" install --upgrade pip
"$APP/venv/bin/pip" install -r "$APP/server/requirements.txt"
mkdir -p "$APP/server/data"
chown -R "$RUN_USER:$RUN_USER" "$APP"
chmod 600 "$APP/.env.local"

echo "== API 서비스(systemd): 127.0.0.1:8000 에서만, 재부팅해도 자동 시작"
cat > /etc/systemd/system/theclue-api.service <<EOF
[Unit]
Description=The Clue API
After=network-online.target
Wants=network-online.target

[Service]
User=$RUN_USER
WorkingDirectory=$APP/server
ExecStart=$APP/venv/bin/uvicorn api.main:app --host 127.0.0.1 --port 8000 --proxy-headers --forwarded-allow-ips=127.0.0.1
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable --now theclue-api
systemctl restart theclue-api

echo "== HTTPS(Caddy): https://$DOMAIN → API"
cat > /etc/caddy/Caddyfile <<EOF
$DOMAIN {
    encode gzip
    reverse_proxy 127.0.0.1:8000
}
EOF
systemctl enable --now caddy
systemctl reload caddy || systemctl restart caddy

echo "== 방화벽: 80/443 열기(오라클 우분투 이미지는 기본으로 막혀 있음)"
for p in 80 443; do
  iptables -C INPUT -p tcp --dport $p -m state --state NEW -j ACCEPT 2>/dev/null || iptables -I INPUT 6 -p tcp --dport $p -m state --state NEW -j ACCEPT
done
netfilter-persistent save

echo "== 확인"
sleep 3
curl -fsS http://127.0.0.1:8000/health && echo
echo "완료: https://$DOMAIN/health (인증서 발급에 1~2분 걸릴 수 있음)"