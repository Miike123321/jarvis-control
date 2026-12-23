# JARVIS Control Setup Wizard

For first installation on a new computer, run `./start.command --setup` or open `http://127.0.0.1:8765/setup` after starting the local server. The regular Control dashboard never loads or displays this wizard. Successful launch returns to the dashboard.

A bounded, reusable, framework-free browser UI component (`setup_wizard.js` + `setup_wizard.css`) for guiding operators through JARVIS Control setup without collecting secrets or faking provider connections.

> **Scope notice:** The reusable UI component does not itself connect to providers or store credentials. The live Control host (`setup_wizard_host.js`, `setup_status.py`, `drive_oauth.py`) checks the local services and manages Desktop OAuth on the Mac. Seven green core steps do not mean every optional integration is connected. The Drive permission is per-app files only; source refresh and other connectors are separately verified. Browser storage is not used for credentials. When `backendAvailable` is `false`, the component explicitly shows **Demo / Awaiting backend connection** and emits callbacks to the parent host.

## Files

- `setup_wizard.js` — UMD module exposing `window.JarvisSetupWizard` in browsers and CommonJS exports in Node.
- `setup_wizard.css` — Scoped stylesheet using the existing JARVIS Control palette variables (`--bg`, `--panel`, `--line`, `--text`, `--muted`, `--accent`, `--mint`, `--amber`).
- `setup_wizard.test.cjs` — Zero-dependency verification suite using Node's built-in `node:assert`.
- `SETUP_WIZARD.md` — API reference and example synthetic fixture.

## Seven Steps

| # | ID | Title | Required | Skippable | Actions |
| --- | --- | --- | --- | --- | --- |
| 1 | `device-readiness` | Device Readiness | Yes | No | `check` |
| 2 | `telegram` | Telegram | No | Yes | `login`, `check` |
| 3 | `ai-login` | Official AI Account Login | Yes | No | `login`, `check` |
| 4 | `integrations` | Other Integrations | No | Yes | `login`, `check` |
| 5 | `gateway-watch` | Gateway / Watch | Yes | No | `check`, `start`, `stop` |
| 6 | `diagnostic-review` | Diagnostic Review | Yes | No | `check` |
| 7 | `launch` | Launch | Yes | No | `start`, `stop`, `check` |

Supported step statuses: `unknown`, `disconnected`, `connected`, `blocked`, `skipped`.

## Mounting API (Browser)

```js
const wizard = window.JarvisSetupWizard.mount(containerElement, {
  idPrefix: 'jarvis-setup',
  data: initialSnapshot,
  onAction(event) {
    // event: { action: 'login'|'check'|'start'|'stop', stepId, stepIndex, demoMode, backendAvailable, timestamp, snapshot }
  },
  onNavigate(event) {
    // event: { type: 'select'|'next'|'back'|'skip'|'restart'|'resume'|'programmatic', fromStep, toStep, stepId, snapshot }
  },
  onPersist(snapshot) {
    // Parent-owned persistence only (e.g., backend store or in-memory state). No localStorage.
  },
  onResumeRequest() {
    // Optional: return a previously persisted snapshot from the parent host.
    return savedSnapshot;
  }
});
```

### Controller Methods

- `wizard.update(nextData)` — Replace wizard state from parent status data and re-render safely.
- `wizard.setError(message, stepId?)` — Display a global or step-scoped error safely via `textContent`.
- `wizard.clearError(stepId?)` — Clear a global or step-scoped error.
- `wizard.goToStep(indexOrId)` — Navigate to a step index (`0..6`) or step ID.
- `wizard.next()` / `wizard.back()` — Move one step forward or backward.
- `wizard.skip()` — Skip the active step only if it is optional (`skippable && !required`).
- `wizard.restart()` — Return to step 0 and reset statuses to `unknown` pending backend check.
- `wizard.resume(snapshot)` — Restore step position and statuses from a parent-supplied snapshot.
- `wizard.getState()` — Return the normalized state object.
- `wizard.getLaunchReadiness()` — Return `{ backendAvailable, canLaunch, blockedRequiredIds, incompleteRequiredIds, skippedOptionalIds, blockers, reason }`.
- `wizard.getPersistenceSnapshot()` — Return a serializable snapshot (`version`, `currentStep`, `backendAvailable`, `stepStatuses`, `updatedAt`).
- `wizard.destroy()` — Remove the mounted DOM tree.

## Exported Pure Helpers

Available on both `window.JarvisSetupWizard` and `require('./setup_wizard.js')`:

- `STEP_DEFINITIONS`, `VALID_STATUSES`, `VALID_ACTIONS`, `STATUS_LABELS`, `ACTION_LABELS`
- `sanitizeText(value)`
- `sanitizePayload(object)` (strips sensitive keys such as `token`, `secret`, `password`, `apiKey`, `authorization`, `cookie`, `credential`)
- `normalizeStatus(value)`
- `normalizeStepState(stepDef, raw)`
- `normalizeWizardData(input)`
- `computeProgress(stepsState)`
- `evaluateLaunchReadiness(stepsState, { backendAvailable })`
- `canSkipStep(stepDef)`
- `resolveStepIndex(value, total)`
- `getNextStepIndex(currentIndex, total)` / `getPrevStepIndex(currentIndex)`
- `createPersistenceSnapshot(state)`
- `applyPersistenceSnapshot(currentData, snapshot)`

## Example Synthetic Fixture

This fixture is strictly synthetic for UI integration and testing; it does not represent any real connected account or service.

```json
{
  "backendAvailable": false,
  "currentStep": 2,
  "error": "",
  "updatedAt": "2026-12-22T21:00:00.000Z",
  "steps": {
    "device-readiness": {
      "status": "connected",
      "summary": "Synthetic host check passed (example only).",
      "details": ["Runtime prerequisite check reported ready by fixture."]
    },
    "telegram": {
      "status": "skipped",
      "summary": "Skipped optional Telegram integration."
    },
    "ai-login": {
      "status": "blocked",
      "summary": "Awaiting official account login via parent backend.",
      "error": "Required sign-in has not been completed in the host."
    },
    "integrations": {
      "status": "unknown",
      "summary": "Not checked yet."
    },
    "gateway-watch": {
      "status": "disconnected",
      "summary": "Gateway/Watch service is stopped."
    },
    "diagnostic-review": {
      "status": "unknown",
      "summary": "Review pending unresolved blockers."
    },
    "launch": {
      "status": "unknown",
      "summary": "Launch disabled until required steps are connected and backend is live."
    }
  }
}
```

## Security & Accessibility Notes

- All dynamic DOM text is assigned with `textContent`; no `innerHTML`, `outerHTML`, or `insertAdjacentHTML` is used.
- No password, token, or API key `<input>` fields exist in the component.
- `sanitizePayload` removes common secret/token keys from metadata.
- Uses semantic `<section>`, `<nav>`, `<ol>`, `<article>`, `<button type="button">`, `aria-current="step"`, `role="progressbar"`, `role="alert"`, and a polite `role="status"` live region.
- Status badges pair color with explicit text labels (`Unknown`, `Disconnected`, `Connected`, `Blocked`, `Skipped`).

## Running Tests

```bash
node setup_wizard.test.cjs
```

## Safety correction after independent review
The parent must provide backendAvailable:true and a fresh backendHealth:{status:'ok',checkedAt:ISO8601} obtained by a genuine health check. The component expires that proof after 60 seconds; service starts/stops are blocked absent fresh health, gateway/watch start also requires earlier required steps, and launch requires every required step. The backend itself must enforce auth and readiness independently. Persistence deliberately saves navigation and optional skips only; resume invalidates connection statuses and requires a fresh check. No raw summaries or secret-bearing metadata are persisted.
