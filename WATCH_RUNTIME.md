# JARVIS Watch — local urgent owner alerts

Watch is optional and uses an existing authorized Telethon collector session. Configure a finite approved work-chat allowlist and its canonical hash; never copy a session to the public repository. Use the environment variable `JARVIS_OWNER_NAMES` with comma-separated local aliases (or Telegram's actual mention signal), and `JARVIS_WATCH_EXCLUDE_REGEX` for categories the owner has explicitly excluded. The listener validates the approved ID digest and filters before reading message text. Use the cooperative session lock so the collector and listener cannot concurrently own the same Telegram session.

Strict local detection: direct owner address, urgency or near deadline, and a decision the owner must make. Ambiguous messages remain in the private review queue. Repeated incidents are deduplicated; uncertain delivery is never retried automatically. Configure a separate owner-only delivery worker if desired. Watch itself does not respond to work chats and does not contain bot keys.

Local private databases, hashed allowlist, credentials and session files must stay outside Git. Use the Control Watch panel to pause and inspect status. Requires the host online and the owner's explicit permission to read the selected chats. No paid model API is needed for strict mode.
