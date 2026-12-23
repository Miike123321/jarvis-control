# U: local safe recovery

U is not an LLM, generic shell executor, or remote support bot. It runs out-of-process from Control and checks local health every 30 seconds. It can start only the fixed, already-installed and loaded launchd labels for Control, Gateway, Watch, Friday, Watch delivery, Qwen, Freefall login, Desktop Commander. Control, Gateway, Watch, Friday, Watch delivery and Qwen may be restarted only after multiple true health failures and a verified idle state. Live processes with merely unconfirmed connectivity are reported as blocked; U does not bypass login, permissions, budget or network controls. Chrome is on-demand and Dify optional. U never opens duplicate apps, sends model requests, modifies OAuth, or writes external systems.

After three consecutive failed checks, U considers one fixed action per cycle. A second health/launch state check and owner-only task DB inspection must prove no work is being interrupted; unknown or busy state defers repair. Cooldowns: 60, 300, 1200 seconds, maximum 3 attempts until working health is observed. It distinguishes command accepted from verified health. A private file holds the last 50 recovery events and current incident metadata, excluding prompts, credentials, HTTP responses or command output.

Dry-run first:
    python3 recovery_u.py --root ../.jarvis-control --dry-run

For an installed LaunchAgent use label com.jarvis.recovery-u, RunAtLoad and KeepAlive true, absolute python and script paths and --root absolute private state directory. KeepAlive daemon runs its own interval; no StartInterval is needed. Never include credentials in plist. LaunchAgent deployment is owner-controlled. To temporarily disable repair during maintenance, create owner-local recovery-u.pause inside the runtime directory; U observes and logs status but will not launch services. Remove manually only after maintenance. Disable its launch agent to stop all checks.

Read-only application status: recovery_u.read_status(runtime_root). It returns fresh status, bounded incident and action metadata, or unknown if unavailable/stale. UI can distinguish observed, deferred, blocked, repairing, recovered, and healthy.
