#!/bin/sh
# Starts the service named by $APP on $PORT (Cloud Run sets PORT).
set -e
echo "lsk-ops-ai: starting APP=${APP} on PORT=${PORT:-8080}"
case "$APP" in
  validator|forecast|assistant|governance)
    exec uvicorn "lsk_ops.${APP}.app:app" --host 0.0.0.0 --port "${PORT:-8080}" --workers 1
    ;;
  ui)
    exec streamlit run ui/streamlit_app.py --server.port "${PORT:-8080}" \
      --server.address 0.0.0.0 --server.headless true --browser.gatherUsageStats false
    ;;
  *)
    echo "Unknown APP '$APP' (use validator|forecast|assistant|governance|ui)" >&2
    exit 1
    ;;
esac
