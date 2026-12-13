#!/usr/bin/env bash
# Start Lender Match (port 8000), Risk (8001) and Policy (8002) in the background, then
# the chat app in this terminal. Ctrl+C stops all of them.
# Run `bash install-venvs.sh` first. Each service logs to <folder>/<folder>.log.
# Extra arguments go to streamlit, e.g. `bash start-all.sh --server.port 8600`.
set -u
cd "$(dirname "${BASH_SOURCE[0]}")" || exit 1

venv_python() {  # path from inside the component's folder: Scripts/ on Windows, bin/ elsewhere
    if [ -x "$1/.venv/Scripts/python.exe" ]; then echo .venv/Scripts/python.exe
    else echo .venv/bin/python; fi
}

for component in lender_match risk policy orchestrator; do
    if [ ! -x "$component/$(venv_python "$component")" ]; then
        echo "No venv in $component/. Run: bash install-venvs.sh" >&2
        exit 1
    fi
done

pids=()
stop_services() {
    trap - EXIT
    kill "${pids[@]}" 2>/dev/null
    wait "${pids[@]}" 2>/dev/null
}
trap stop_services EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

for service in lender_match risk policy; do
    python="$(venv_python "$service")"
    (cd "$service" && exec "$python" main.py >"$service.log" 2>&1) &
    pids+=($!)
    echo "Starting $service (log: $service/$service.log)"
done

echo "The services take a few seconds to load; wait for them before starting a session."
python="$(venv_python orchestrator)"
cd orchestrator && "$python" -m streamlit run app/chat_app.py "$@"
