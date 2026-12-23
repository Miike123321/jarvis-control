# Friday Offline Mode (Apple Silicon)

The chat in Project Cockpit offers Auto, JARVIS Online and Friday Offline. With the host computer physically available, Friday uses a local Qwen model and cached project context without Internet. Telegram itself needs a network connection. Offline drafts stay private on the Mac, are labelled unreviewed, and can be edited and queued for review. No automatic external writes or paid API calls occur.

## Install the optional local model

The private runtime root is the repository's parent directory plus `.jarvis-control`. From the repository directory:
```bash
R="$(cd .. && pwd)/.jarvis-control/local-llm"
mkdir -p "$R"
chmod 700 "$R"
uv venv --python 3.12 "$R/.venv"
uv pip install --python "$R/.venv/bin/python" mlx-lm
HF_HOME="$R/hf-cache" "$R/.venv/bin/python" - "$R" <<'PY'
from huggingface_hub import snapshot_download
from pathlib import Path
import sys
root=Path(sys.argv[1])
snapshot_download(
    "mlx-community/Qwen3-4B-Instruct-2507-4bit",
    local_dir=root/"model",
    token=False,
    allow_patterns=["*.json","*.safetensors","*.txt","*.model","*.jinja","README.md","LICENSE"],
)
PY
```

Model weights are downloaded once; do not commit them, private snapshots, or conversation databases. Runtime uses local weights and macOS `sandbox-exec` network isolation. Without the model or the isolation runtime, Friday reports that it cannot answer; it does not fall back to a paid model.

Pre-flight check: open a project and verify the cached source date, select Friday Offline, save a draft, reopen the workspace, and check that the draft persists. A local cache is not proof of a live external state. Review and refresh before making externally visible changes.

## Optional private Telegram adapter

`friday_bot.py` offers an owner-only private text interface to the same local model. `friday_watch.py` can deliver strict Watch alerts to that owner. Telegram transport requires Internet; inference is local. Provision a personal bot using the official BotFather and disable joining groups. Obtain your verified own Telegram account ID, then configure a private `~/.jarvis-friday/bot.json` (mode 0600) with `token`, `owner_id` (integer), `username`, `bot_id` (integer returned by getMe) and `enabled` (boolean). Do not commit or print the file. The worker checks bot identity and accepts messages only from the configured owner in a private chat. Do not add this bot to work groups. Use the same already approved Collector scope for optional /work queries; no replies to colleagues.

Run the chat worker with the installed local model's Python environment, then configure the Watch delivery mode only after verifying a private test. Separate host service configuration is operator-controlled. No credentials or owner identifiers are provided in the repository.

## Model cooperation
Friday can use same-project previously completed online results locally. AUTO context transfers previous AUTO-local answers only; explicit Offline texts are never uploaded unless an owner selects a particular draft revision and clicks Send Codex + Gemini. Qwen is a single local model with optional BA/PO/PM/QA/Architect perspectives, not a team of independent agents. The selected revision gets a stable review request, Codex authors, Gemini independently reviews, and status is linked to the exact draft digest. New revisions need fresh review; no external project changes by this action.
