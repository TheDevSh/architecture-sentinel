---
name: stop-app
description: Gracefully stops the local Arch Sentinel FastAPI server and checks that it is no longer listening. Use when the user invokes /stop-app or explicitly asks to stop Arch Sentinel locally.
disable-model-invocation: true
---

# Stop Arch Sentinel

1. From the repository root, run `./stop.sh`. If `/start-app` used a nondefault port or the user specifies one, pass it explicitly, for example `./stop.sh 8001`.
2. Wait for the script to finish. It verifies the listening Uvicorn process belongs to this checkout, signals it to shut down, and waits for it to stop. If another process owns the port, leave it alone.
3. Report whether Arch Sentinel stopped, was already stopped on that port, or could not be stopped.
