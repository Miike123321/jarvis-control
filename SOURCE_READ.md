# Explicit read-only source authorization

This optional path is distinct from the Drive drive.file export grant. Existing credentials are not touched or reused; there is no ambient ADC fallback. The owner separately chooses one of:
- spreadsheets.readonly: refresh the known project register only.
- documents.readonly: read the exact existing Google Docs passport linked in the project's local register. This allows reading Google Docs, not unrelated Drive files; the local adapter limits requests to that known document. It does not list or search Drive, write files or forward text to models. Grant it only if the owner wants direct passport reading instead of Dot. Other Drive files remain via Dot, no account-wide drive.readonly requested.

The Google consent UI requires explicit browser action. Use a Desktop application OAuth client JSON created in the owner's Google Cloud project, with Google Docs and/or Sheets API enabled as appropriate. No service account or Gemini/model key, no cost-bearing model API. Dependencies: google-auth-oauthlib and google-auth. In an installation where the export OAuth dependencies are in the private runtime folder:

    PYTHONPATH="../.jarvis-control/drive-auth/deps" python3 source_read_oauth.py sheets connect --client "/path/to/client_secret.json"
    PYTHONPATH="../.jarvis-control/drive-auth/deps" python3 source_read_oauth.py docs connect --client "/path/to/client_secret.json"

Only run the relevant command, not both by default. Use python3 source_read_oauth.py sheets status or docs status to see local configuration. This is not a verified network-read until a direct register refresh or passport read succeeds. Credentials live in separate private source-read-auth directories, mode 0700/0600, and must never be committed. Deliberate reconnect requires owner-directed revocation/credential rotation. Do not publish any read content. The current Control's register refresh uses the Sheets adapter; the passport reader is a bounded Python entrypoint for approved local project context integration.
