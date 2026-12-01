#!/bin/sh
# Container entry point. Render (and most PaaS) pass the port to listen on in $PORT.
#   sh scripts/start.sh api        FastAPI + the built React dashboard   (default)
#   sh scripts/start.sh workbench  Streamlit analyst workbench
set -e
PORT="${PORT:-8000}"
case "${1:-api}" in
  api)       exec python -m uvicorn api.main:app --host 0.0.0.0 --port "$PORT" --proxy-headers --forwarded-allow-ips='*' ;;
  workbench) exec python -m streamlit run streamlit_app/app.py --server.port "$PORT" --server.address 0.0.0.0 \
                  --server.headless true --browser.gatherUsageStats false ;;
  *)         echo "usage: start.sh api|workbench" >&2; exit 2 ;;
esac
