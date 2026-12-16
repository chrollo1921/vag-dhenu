#!/usr/bin/env bash
# Start the app and give it a temporary public https://….trycloudflare.com address, for cloud notebooks
# (Colab, Kaggle, Lightning) where you can't open localhost. No account needed.
#
#   bash scripts/serve_public.sh            # prints the URL, keeps both running in the background
#   bash scripts/serve_public.sh stop
#
# Anyone with the URL can use the app while it runs, so don't share it. Logs: /tmp/vagdhenu-*.log
set -euo pipefail
cd "$(dirname "$0")/.."
PORT="${PORT:-8501}"
CF=/tmp/cloudflared

stop() { pkill -f "streamlit run app.py" 2>/dev/null || true; pkill -f "$CF tunnel" 2>/dev/null || true; }
if [[ "${1:-}" == "stop" ]]; then stop; echo "stopped"; exit 0; fi
stop

if [[ -z "${VIRTUAL_ENV:-}" && -f .venv/bin/activate ]]; then
  # shellcheck disable=SC1091
  source .venv/bin/activate
fi

# Streamlit behind a proxy: the tunnel rewrites the origin, so CORS/XSRF checks would block uploads.
nohup python -m streamlit run app.py --server.port "$PORT" --server.headless true \
  --server.enableCORS false --server.enableXsrfProtection false \
  --browser.gatherUsageStats false >/tmp/vagdhenu-streamlit.log 2>&1 &
for _ in $(seq 60); do
  curl -fs "http://localhost:$PORT/_stcore/health" >/dev/null 2>&1 && break
  sleep 1
done
curl -fs "http://localhost:$PORT/_stcore/health" >/dev/null || { echo "✗ app didn't start:"; tail -20 /tmp/vagdhenu-streamlit.log; exit 1; }

if [[ ! -x "$CF" ]]; then
  arch=$(uname -m); [[ "$arch" == "aarch64" ]] && arch=arm64 || arch=amd64
  curl -fsSL -o "$CF" "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-$arch"
  chmod +x "$CF"
fi
nohup "$CF" tunnel --no-autoupdate --url "http://localhost:$PORT" >/tmp/vagdhenu-tunnel.log 2>&1 &
url=""
for _ in $(seq 60); do
  # the log also mentions https://api.trycloudflare.com, which is not the app's address
  url=$(grep -o 'https://[a-z0-9-]*\.trycloudflare\.com' /tmp/vagdhenu-tunnel.log | grep -v '//api\.' | head -1 || true)
  [[ -n "$url" ]] && break
  grep -q "failed to request quick Tunnel" /tmp/vagdhenu-tunnel.log && break
  sleep 1
done
if [[ -z "$url" ]]; then echo "✗ tunnel didn't start:"; tail -20 /tmp/vagdhenu-tunnel.log; exit 1; fi
echo "✓ Vāgdhenu Studio is live at:  $url"
echo "  (it can take ~20 s before the address answers; keep this notebook running while you use it)"
