# Shared local Qwen worker

The macOS dispatcher provides an owner-only Unix socket (`~/.jarvis-qwen/worker.sock`) and one persistent MLX child in a network-denied OS sandbox. It receives bounded, text-only messages supplied explicitly by an adapter. The child does not load chat history, project records, credentials or tools. Model weights are loaded once; Watch tasks have priority over queued chat tasks, but do not interrupt current inference. The queue and timeouts are bounded; requests are not replayed or sent to cloud models if local inference fails.

With the local model and its MLX virtual environment installed below the private Control runtime root (`local-llm/model` and `local-llm/.venv`), start the daemon locally:

    python3 qwen_worker.py --serve /path/to/private-control-runtime

Use an owner-only launch agent or a supervised equivalent for persistent startup. Check readiness with `python3 -c 'from qwen_worker import health; print(health())'`. The health output contains only actual model/sandbox readiness, queue and per-source counts; no prompts or replies. Counts reset when the dispatcher restarts. `infer(mode, messages)` supports `gateway`, `offline`, `telegram` and `watch`, using the same worker. Gateway and project offline adapters are included here; private Telegram and Watch adapters remain deployment-specific and must use the same worker rather than loading additional models. Neither the model weights nor credentials belong in a repository.

The socket enforces owner directory/file permissions. The worker rejects missing network isolation, malformed requests, oversized input, queue overflow and deadlines. The inference child retains the singleton lock until exit, including when its dispatcher dies. Run `python3 -m unittest -v test_qwen_worker test_gateway_friday test_offline_project` for synthetic tests (no real model calls).
