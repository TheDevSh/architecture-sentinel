---
name: start-app
description: Starts the local Arch Sentinel FastAPI server and checks that it is ready. Use when the user invokes /start-app or explicitly asks to run Arch Sentinel locally.
disable-model-invocation: true
---

# Start Arch Sentinel

1. From the repository root, run `./start.sh`. Pass a port only if the user specifies one, for example `./start.sh 8001`.
2. Wait for the script to finish. It checks port ownership, starts Uvicorn in the background if needed, and waits for `/health/`. It leaves an unrelated listener alone. Keep the project's normal configuration; do not inspect or print `.env` or submit a review to check readiness.
3. If the script succeeds, report the UI URL (`http://127.0.0.1:8000` by default) and leave the server running. If it fails, report the error and the startup log path when available.

Use `/stop-app` or `./stop.sh` to shut it down.
