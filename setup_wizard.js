(function (root, factory) {
  'use strict';
  if (typeof module === 'object' && module.exports) {
    module.exports = factory();
  }
  if (root && typeof root === 'object') {
    root.JarvisSetupWizard = factory();
  }
}(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  'use strict';

  var VALID_STATUSES = Object.freeze([
    'unknown',
    'disconnected',
    'connected',
    'blocked',
    'skipped'
  ]);

  var VALID_ACTIONS = Object.freeze([
    'login',
    'check',
    'start',
    'stop'
  ]);

  var ACTION_LABELS = Object.freeze({
    login: 'Login',
    check: 'Check',
    start: 'Start',
    stop: 'Stop'
  });

  var STATUS_LABELS = Object.freeze({
    unknown: 'Unknown',
    disconnected: 'Disconnected',
    connected: 'Connected',
    blocked: 'Blocked',
    skipped: 'Skipped'
  });

  var SENSITIVE_KEY_PATTERN = /(token|secret|password|passwd|api[-_]?key|authorization|bearer|cookie|credential|private[-_]?key)/i;

  var STEP_DEFINITIONS = Object.freeze([
    Object.freeze({
      id: 'device-readiness',
      index: 0,
      title: 'Device Readiness',
      shortTitle: 'Device',
      description: 'Verify local operating system prerequisites, runtime environment, and host readiness reported by the backend.',
      required: true,
      skippable: false,
      actions: Object.freeze(['check'])
    }),
    Object.freeze({
      id: 'telegram',
      index: 1,
      title: 'Telegram',
      shortTitle: 'Telegram',
      description: 'Review optional Telegram integration status managed by the backend. No bot tokens or secrets are entered or stored here.',
      required: false,
      skippable: true,
      actions: Object.freeze(['login', 'check'])
    }),
    Object.freeze({
      id: 'ai-login',
      index: 2,
      title: 'Official AI Account Login',
      shortTitle: 'AI Login',
      description: 'Start official account authentication through the parent host. Credentials are never collected, saved, or logged by this UI.',
      required: true,
      skippable: false,
      actions: Object.freeze(['login', 'check'])
    }),
    Object.freeze({
      id: 'integrations',
      index: 3,
      title: 'Other Integrations',
      shortTitle: 'Integrations',
      description: 'Check optional third-party connectors reported by the host backend.',
      required: false,
      skippable: true,
      actions: Object.freeze(['login', 'check'])
    }),
    Object.freeze({
      id: 'gateway-watch',
      index: 4,
      title: 'Gateway / Watch',
      shortTitle: 'Gateway',
      description: 'Inspect status and request start or stop for the Gateway/Watch service via parent callbacks.',
      required: true,
      skippable: false,
      actions: Object.freeze(['check', 'start', 'stop'])
    }),
    Object.freeze({
      id: 'diagnostic-review',
      index: 5,
      title: 'Diagnostic Review',
      shortTitle: 'Diagnostics',
      description: 'Review readiness summary, unresolved blockers, and backend connectivity before attempting launch.',
      required: true,
      skippable: false,
      actions: Object.freeze(['check'])
    }),
    Object.freeze({
      id: 'launch',
      index: 6,
      title: 'Launch',
      shortTitle: 'Launch',
      description: 'Request runtime launch only after backend connectivity is confirmed and required steps are unblocked.',
      required: true,
      skippable: false,
      actions: Object.freeze(['start', 'stop', 'check'])
    })
  ]);

  function isPlainObject(value) {
    return value !== null && typeof value === 'object' && !Array.isArray(value);
  }

  function sanitizeText(value) {
    if (value === null || value === undefined) {
      return '';
    }
    return String(value);
  }

  function normalizeStatus(value) {
    var normalized = sanitizeText(value).trim().toLowerCase();
    return VALID_STATUSES.indexOf(normalized) !== -1 ? normalized : 'unknown';
  }

  function sanitizePayload(input) {
    if (!isPlainObject(input)) {
      return {};
    }
    var clean = {};
    var keys = Object.keys(input);
    for (var i = 0; i < keys.length; i += 1) {
      var key = keys[i];
      if (SENSITIVE_KEY_PATTERN.test(key)) {
        continue;
      }
      var val = input[key];
      if (
        val === null ||
        typeof val === 'string' ||
        typeof val === 'number' ||
        typeof val === 'boolean'
      ) {
        clean[key] = val;
      }
    }
    return clean;
  }

  function canSkipStep(stepDef) {
    return Boolean(stepDef && stepDef.skippable && !stepDef.required);
  }

  function resolveStepIndex(value, total) {
    var count = typeof total === 'number' && total > 0 ? total : STEP_DEFINITIONS.length;
    if (typeof value === 'number' && isFinite(value)) {
      var idx = Math.floor(value);
      if (idx < 0) return 0;
      if (idx >= count) return count - 1;
      return idx;
    }
    if (typeof value === 'string') {
      var target = value.trim();
      for (var i = 0; i < STEP_DEFINITIONS.length; i += 1) {
        if (STEP_DEFINITIONS[i].id === target) {
          return i;
        }
      }
    }
    return 0;
  }

  function getNextStepIndex(currentIndex, total) {
    var count = typeof total === 'number' && total > 0 ? total : STEP_DEFINITIONS.length;
    var current = resolveStepIndex(currentIndex, count);
    return current < count - 1 ? current + 1 : count - 1;
  }

  function getPrevStepIndex(currentIndex) {
    var current = resolveStepIndex(currentIndex, STEP_DEFINITIONS.length);
    return current > 0 ? current - 1 : 0;
  }

  function extractRawStepMap(stepsInput) {
    var map = {};
    if (Array.isArray(stepsInput)) {
      for (var i = 0; i < stepsInput.length; i += 1) {
        var entry = stepsInput[i];
        if (isPlainObject(entry) && typeof entry.id === 'string') {
          map[entry.id] = entry;
        }
      }
    } else if (isPlainObject(stepsInput)) {
      var keys = Object.keys(stepsInput);
      for (var j = 0; j < keys.length; j += 1) {
        var key = keys[j];
        var val = stepsInput[key];
        if (typeof val === 'string') {
          map[key] = { status: val };
        } else if (isPlainObject(val)) {
          map[key] = val;
        }
      }
    }
    return map;
  }

  function normalizeStepState(stepDef, raw) {
    var source = isPlainObject(raw) ? raw : {};
    var status = normalizeStatus(source.status);
    var detailList = [];
    if (Array.isArray(source.details)) {
      for (var i = 0; i < source.details.length; i += 1) {
        var item = sanitizeText(source.details[i]).trim();
        if (item) {
          detailList.push(item);
        }
      }
    }
    var safeMeta = sanitizePayload(source.meta);
    return {
      id: stepDef.id,
      index: stepDef.index,
      title: stepDef.title,
      shortTitle: stepDef.shortTitle,
      description: stepDef.description,
      required: stepDef.required,
      skippable: stepDef.skippable,
      actions: stepDef.actions.slice(),
      status: status,
      summary: sanitizeText(source.summary),
      error: sanitizeText(source.error),
      details: detailList,
      updatedAt: sanitizeText(source.updatedAt),
      meta: safeMeta
    };
  }

  function backendFresh(health) {
    if (!isPlainObject(health) || health.status !== 'ok') return false;
    var at = Date.parse(health.checkedAt);
    if (!Number.isFinite(at)) return false;
    var age = Date.now() - at;
    return age >= -5000 && age <= 60000;
  }

  function normalizeWizardData(input) {
    var source = isPlainObject(input) ? input : {};
    var rawMap = extractRawStepMap(source.steps);
    var steps = [];
    for (var i = 0; i < STEP_DEFINITIONS.length; i += 1) {
      var def = STEP_DEFINITIONS[i];
      steps.push(normalizeStepState(def, rawMap[def.id]));
    }
    var backendAvailable = source.backendAvailable === true && backendFresh(source.backendHealth);
    if (!backendAvailable) steps.forEach(function (step) { if (step.status === 'connected') {step.status='unknown';step.summary='Connection requires a fresh check.';} });
    return {
      backendAvailable: backendAvailable,
      backendHealth: backendAvailable ? {status:'ok',checkedAt:source.backendHealth.checkedAt} : null,
      mode: backendAvailable ? 'live' : 'demo',
      modeLabel: backendAvailable
        ? 'Backend connected'
        : 'Demo / Awaiting backend connection',
      currentStep: resolveStepIndex(source.currentStep, steps.length),
      globalError: sanitizeText(source.error || source.globalError),
      updatedAt: sanitizeText(source.updatedAt),
      steps: steps
    };
  }

  function computeProgress(stepsState) {
    var list = Array.isArray(stepsState) ? stepsState : [];
    var counts = {
      unknown: 0,
      disconnected: 0,
      connected: 0,
      blocked: 0,
      skipped: 0
    };
    var completedCount = 0;

    for (var i = 0; i < list.length; i += 1) {
      var step = list[i];
      var status = normalizeStatus(step && step.status);
      counts[status] += 1;
      if (status === 'connected') {
        completedCount += 1;
      } else if (status === 'skipped' && step && !step.required) {
        completedCount += 1;
      }
    }

    var total = list.length;
    var percent = total > 0 ? Math.round((completedCount / total) * 100) : 0;

    return {
      total: total,
      completedCount: completedCount,
      connectedCount: counts.connected,
      skippedCount: counts.skipped,
      blockedCount: counts.blocked,
      disconnectedCount: counts.disconnected,
      unknownCount: counts.unknown,
      percent: percent,
      summary: completedCount + ' of ' + total + ' steps ready'
    };
  }

  function evaluateLaunchReadiness(stepsState, options) {
    var list = Array.isArray(stepsState) ? stepsState : [];
    var opts = isPlainObject(options) ? options : {};
    var backendAvailable = opts.backendAvailable === true && backendFresh(opts.backendHealth);
    var blockedRequiredIds = [];
    var incompleteRequiredIds = [];
    var skippedOptionalIds = [];
    var blockers = [];

    for (var i = 0; i < list.length; i += 1) {
      var step = list[i];
      if (!step || step.id === 'launch') {
        continue;
      }
      var status = normalizeStatus(step.status);
      if (step.required) {
        if (status === 'blocked') {
          blockedRequiredIds.push(step.id);
          blockers.push({
            id: step.id,
            title: sanitizeText(step.title || step.id),
            status: status,
            reason: sanitizeText(step.error || step.summary || 'Required step is blocked.')
          });
        } else if (status !== 'connected') {
          incompleteRequiredIds.push(step.id);
          blockers.push({
            id: step.id,
            title: sanitizeText(step.title || step.id),
            status: status,
            reason: sanitizeText(
              step.summary || ('Required step status is ' + status + '; must be connected.')
            )
          });
        }
      } else if (status === 'skipped') {
        skippedOptionalIds.push(step.id);
      }
    }

    var required = STEP_DEFINITIONS.filter(function (d) { return d.required && d.id !== 'launch'; });
    required.forEach(function (d) { if (!list.some(function (step) {return step && step.id === d.id && step.required === true;})) { incompleteRequiredIds.push(d.id); blockers.push({id:d.id,title:d.title,status:'unknown',reason:'Missing verified required step.'}); } });
    var canLaunch = backendAvailable &&
      blockedRequiredIds.length === 0 &&
      incompleteRequiredIds.length === 0;

    var reason = '';
    if (!backendAvailable) {
      reason = 'Backend unavailable (demo / awaiting connection). Launch is disabled until a real backend reports readiness.';
    } else if (blockedRequiredIds.length > 0) {
      reason = 'Launch blocked by required step(s): ' + blockedRequiredIds.join(', ') + '.';
    } else if (incompleteRequiredIds.length > 0) {
      reason = 'Launch waiting on required step(s): ' + incompleteRequiredIds.join(', ') + '.';
    } else {
      reason = 'All required prerequisites are connected and unblocked.';
    }

    return {
      backendAvailable: backendAvailable,
      canLaunch: canLaunch,
      blockedRequiredIds: blockedRequiredIds,
      incompleteRequiredIds: incompleteRequiredIds,
      skippedOptionalIds: skippedOptionalIds,
      blockers: blockers,
      reason: reason
    };
  }

  function createPersistenceSnapshot(state) {
    var normalized = normalizeWizardData(state);
    var stepStatuses = {};
    for (var i = 0; i < normalized.steps.length; i += 1) {
      var step = normalized.steps[i];
      stepStatuses[step.id] = {
        status: !step.required && step.status === 'skipped' ? 'skipped' : 'unknown'
      };
    }
    return {
      version: 1,
      currentStep: normalized.currentStep,
      stepStatuses: stepStatuses,
      updatedAt: normalized.updatedAt || new Date().toISOString()
    };
  }

  function applyPersistenceSnapshot(currentData, snapshot) {
    var base = normalizeWizardData(currentData);
    if (!isPlainObject(snapshot)) {
      return base;
    }
    var savedStatuses = isPlainObject(snapshot.stepStatuses)
      ? snapshot.stepStatuses
      : {};
    var mergedSteps = {};
    for (var i = 0; i < base.steps.length; i += 1) {
      var step = base.steps[i];
      var saved = isPlainObject(savedStatuses[step.id])
        ? savedStatuses[step.id]
        : null;
      mergedSteps[step.id] = {
        status: !step.required && saved && saved.status === 'skipped' ? 'skipped' : 'unknown',
        summary: '', error: '', details: [], updatedAt: '', meta: {}
      };
    }
    return normalizeWizardData({
      backendAvailable: false,
      backendHealth: null,
      currentStep: snapshot.currentStep !== undefined
        ? snapshot.currentStep
        : base.currentStep,
      error: '',
      updatedAt: sanitizeText(snapshot.updatedAt || base.updatedAt),
      steps: mergedSteps
    });
  }

  function getDoc(container) {
    if (container && container.ownerDocument) {
      return container.ownerDocument;
    }
    if (typeof document !== 'undefined') {
      return document;
    }
    return null;
  }

  function createEl(doc, tag, className, text) {
    var el = doc.createElement(tag);
    if (className) {
      el.className = className;
    }
    if (text !== undefined && text !== null) {
      el.textContent = sanitizeText(text);
    }
    return el;
  }

  function setAttrs(el, attrs) {
    var keys = Object.keys(attrs);
    for (var i = 0; i < keys.length; i += 1) {
      var key = keys[i];
      var val = attrs[key];
      if (val !== undefined && val !== null) {
        el.setAttribute(key, String(val));
      }
    }
  }

  function clearNode(node) {
    while (node.firstChild) {
      node.removeChild(node.firstChild);
    }
  }

  function mount(container, options) {
    if (!container || typeof container.appendChild !== 'function') {
      throw new TypeError('JarvisSetupWizard.mount requires a valid DOM container element.');
    }
    var doc = getDoc(container);
    if (!doc || typeof doc.createElement !== 'function') {
      throw new Error('JarvisSetupWizard.mount requires a DOM document.');
    }

    var opts = isPlainObject(options) ? options : {};
    var idPrefix = sanitizeText(opts.idPrefix || 'jsw').replace(/[^a-zA-Z0-9_-]/g, '') || 'jsw';
    var onAction = typeof opts.onAction === 'function' ? opts.onAction : null;
    var onNavigate = typeof opts.onNavigate === 'function' ? opts.onNavigate : null;
    var onPersist = typeof opts.onPersist === 'function' ? opts.onPersist : null;
    var state = normalizeWizardData(opts.data);
    var destroyed = false;
    var lastAnnouncement = '';
    var healthTimer = null;

    var rootEl = createEl(doc, 'section', 'jsw-root');
    setAttrs(rootEl, {
      id: idPrefix + '-wizard',
      role: 'region',
      'aria-label': 'JARVIS Control Setup Wizard',
      'data-mode': state.mode
    });

    function emitPersist() {
      if (onPersist) {
        onPersist(createPersistenceSnapshot(state));
      }
    }

    function emitNavigate(type, fromStep, toStep) {
      var stepDef = STEP_DEFINITIONS[toStep];
      if (onNavigate) {
        onNavigate({
          type: type,
          fromStep: fromStep,
          toStep: toStep,
          stepId: stepDef ? stepDef.id : '',
          snapshot: createPersistenceSnapshot(state)
        });
      }
    }

    function runtimeAllowed(action, step, launchCheck) {
      if (action !== 'start' && action !== 'stop') return true;
      if (!state.backendAvailable || !backendFresh(state.backendHealth)) return false;
      if (action === 'stop') return true;
      if (step.id === 'launch') return launchCheck.canLaunch;
      if (step.id === 'gateway-watch') return state.steps.every(function(s){return !s.required || s.index >= step.index || s.status === 'connected';});
      return false;
    }

    function emitAction(action, step) {
      state = normalizeWizardData(state);
      if (VALID_ACTIONS.indexOf(action) === -1) {
        return;
      }
      var launchCheck = evaluateLaunchReadiness(state.steps, {
        backendAvailable: state.backendAvailable, backendHealth: state.backendHealth
      });
      if (!runtimeAllowed(action, step, launchCheck)) {
        state.globalError = !state.backendAvailable ? 'Fresh backend confirmation required.' : launchCheck.reason;
        lastAnnouncement = launchCheck.reason;
        render();
        return;
      }
      var eventPayload = {
        action: action,
        stepId: step.id,
        stepIndex: step.index,
        demoMode: !state.backendAvailable,
        backendAvailable: state.backendAvailable,
        timestamp: new Date().toISOString(),
        snapshot: createPersistenceSnapshot(state)
      };
      lastAnnouncement = (state.backendAvailable
        ? 'Requested '
        : 'Demo callback sent for ') + ACTION_LABELS[action] + ' on ' + step.title + '.';
      if (onAction) {
        onAction(eventPayload);
      }
      render();
    }

    function handleGoTo(indexOrId, reason) {
      if (destroyed) return;
      var prev = state.currentStep;
      var next = resolveStepIndex(indexOrId, state.steps.length);
      state.currentStep = next;
      var nextStep = state.steps[next];
      lastAnnouncement = 'Moved to step ' + (next + 1) + ' of ' + state.steps.length + ': ' + nextStep.title + '.';
      emitNavigate(reason || 'select', prev, next);
      emitPersist();
      render();
    }

    function handleSkip() {
      if (destroyed) return;
      var step = state.steps[state.currentStep];
      if (!canSkipStep(step)) {
        return;
      }
      var prev = state.currentStep;
      step.status = 'skipped';
      step.summary = 'Skipped by operator (optional step).';
      step.error = '';
      step.updatedAt = new Date().toISOString();
      var next = getNextStepIndex(prev, state.steps.length);
      state.currentStep = next;
      lastAnnouncement = 'Skipped optional step ' + step.title + '.';
      emitNavigate('skip', prev, next);
      emitPersist();
      render();
    }

    function handleRestart() {
      if (destroyed) return;
      var prev = state.currentStep;
      state.currentStep = 0;
      state.globalError = '';
      state.backendAvailable = false;
      state.backendHealth = null;
      for (var i = 0; i < state.steps.length; i += 1) {
        state.steps[i].status = 'unknown';
        state.steps[i].summary = '';
        state.steps[i].error = '';
        state.steps[i].updatedAt = '';
      }
      lastAnnouncement = 'Wizard restarted. All step statuses reset to unknown pending backend check.';
      emitNavigate('restart', prev, 0);
      emitPersist();
      render();
    }

    function handleResume(savedSnapshot) {
      if (destroyed) return;
      var prev = state.currentStep;
      if (savedSnapshot) {
        state = applyPersistenceSnapshot(state, savedSnapshot);
      }
      lastAnnouncement = 'Resumed at step ' + (state.currentStep + 1) + ': ' + state.steps[state.currentStep].title + '.';
      emitNavigate('resume', prev, state.currentStep);
      render();
    }

    function renderBadge(status) {
      var normalized = normalizeStatus(status);
      var badge = createEl(doc, 'span', 'jsw-badge jsw-status-' + normalized, STATUS_LABELS[normalized]);
      setAttrs(badge, { 'data-status': normalized });
      return badge;
    }

    function render() {
      if (destroyed) return;
      state = normalizeWizardData(state);
      if (healthTimer) clearTimeout(healthTimer);
      if (state.backendAvailable) {
        healthTimer = setTimeout(render, Math.max(1, 60001 - (Date.now() - Date.parse(state.backendHealth.checkedAt))));
        if (healthTimer && typeof healthTimer.unref === 'function') healthTimer.unref();
      }
      clearNode(rootEl);

      var progress = computeProgress(state.steps);
      var launchCheck = evaluateLaunchReadiness(state.steps, {
        backendAvailable: state.backendAvailable, backendHealth: state.backendHealth
      });
      var currentStep = state.steps[state.currentStep];
      var headingId = idPrefix + '-heading';
      var stepPanelId = idPrefix + '-panel-' + currentStep.id;

      rootEl.setAttribute('data-mode', state.mode);
      rootEl.setAttribute('aria-labelledby', headingId);

      // Header
      var header = createEl(doc, 'header', 'jsw-header');
      var titleGroup = createEl(doc, 'div', 'jsw-title-group');
      var eyebrow = createEl(doc, 'p', 'jsw-eyebrow', 'JARVIS CONTROL');
      var title = createEl(doc, 'h2', 'jsw-title', 'Setup Wizard');
      title.setAttribute('id', headingId);
      titleGroup.appendChild(eyebrow);
      titleGroup.appendChild(title);

      var modeChip = createEl(
        doc,
        'span',
        state.backendAvailable ? 'jsw-mode-chip jsw-mode-live' : 'jsw-mode-chip jsw-mode-demo',
        state.modeLabel
      );
      setAttrs(modeChip, { 'data-backend-available': state.backendAvailable ? 'true' : 'false' });

      header.appendChild(titleGroup);
      header.appendChild(modeChip);
      rootEl.appendChild(header);

      // Explicit demo / awaiting backend notice
      if (!state.backendAvailable) {
        var demoBanner = createEl(doc, 'div', 'jsw-banner jsw-banner-demo');
        setAttrs(demoBanner, { role: 'note' });
        var demoStrong = createEl(doc, 'strong', 'jsw-banner-label', 'Demo / Awaiting Connection: ');
        var demoText = createEl(
          doc,
          'span',
          'jsw-banner-text',
          'No live backend is attached. Action buttons invoke parent onAction callbacks only and never report fake provider connections.'
        );
        demoBanner.appendChild(demoStrong);
        demoBanner.appendChild(demoText);
        rootEl.appendChild(demoBanner);
      }

      // Security boundary notice
      var privacyNote = createEl(
        doc,
        'p',
        'jsw-privacy-note',
        'UI skeleton only: no secrets, passwords, or API tokens are collected, saved, or logged here. Persistence uses parent callbacks only.'
      );
      rootEl.appendChild(privacyNote);

      // Progress bar
      var progressSection = createEl(doc, 'div', 'jsw-progress');
      var progressMeta = createEl(doc, 'div', 'jsw-progress-meta');
      progressMeta.appendChild(createEl(doc, 'span', 'jsw-progress-label', progress.summary));
      progressMeta.appendChild(createEl(doc, 'span', 'jsw-progress-percent', progress.percent + '%'));
      var track = createEl(doc, 'div', 'jsw-progress-track');
      setAttrs(track, {
        role: 'progressbar',
        'aria-label': 'Setup completion progress',
        'aria-valuemin': '0',
        'aria-valuemax': '100',
        'aria-valuenow': String(progress.percent),
        'aria-valuetext': progress.summary
      });
      var fill = createEl(doc, 'div', 'jsw-progress-fill');
      fill.style.width = progress.percent + '%';
      track.appendChild(fill);
      progressSection.appendChild(progressMeta);
      progressSection.appendChild(track);
      rootEl.appendChild(progressSection);

      // Global error banner (safe textContent)
      if (state.globalError) {
        var errorBanner = createEl(doc, 'div', 'jsw-alert jsw-alert-error');
        setAttrs(errorBanner, { role: 'alert' });
        errorBanner.appendChild(createEl(doc, 'strong', 'jsw-alert-title', 'Error: '));
        errorBanner.appendChild(createEl(doc, 'span', 'jsw-alert-text', state.globalError));
        rootEl.appendChild(errorBanner);
      }

      // Stepper navigation
      var nav = createEl(doc, 'nav', 'jsw-stepper');
      setAttrs(nav, { 'aria-label': 'Setup wizard steps' });
      var list = createEl(doc, 'ol', 'jsw-step-list');

      for (var i = 0; i < state.steps.length; i += 1) {
        (function (step) {
          var isCurrent = step.index === state.currentStep;
          var li = createEl(
            doc,
            'li',
            'jsw-step-item' + (isCurrent ? ' is-current' : '')
          );
          var btn = createEl(doc, 'button', 'jsw-step-button');
          setAttrs(btn, {
            type: 'button',
            'data-step-id': step.id,
            'data-step-index': String(step.index),
            'aria-current': isCurrent ? 'step' : undefined,
            'aria-label': 'Step ' + (step.index + 1) + ': ' + step.title + ' (' + STATUS_LABELS[step.status] + ')'
          });
          btn.appendChild(createEl(doc, 'span', 'jsw-step-num', String(step.index + 1)));
          var textWrap = createEl(doc, 'span', 'jsw-step-text');
          textWrap.appendChild(createEl(doc, 'span', 'jsw-step-short', step.shortTitle));
          textWrap.appendChild(renderBadge(step.status));
          btn.appendChild(textWrap);
          btn.addEventListener('click', function () {
            handleGoTo(step.index, 'select');
          });
          li.appendChild(btn);
          list.appendChild(li);
        }(state.steps[i]));
      }
      nav.appendChild(list);
      rootEl.appendChild(nav);

      // Active step panel
      var panel = createEl(doc, 'article', 'jsw-panel');
      setAttrs(panel, {
        id: stepPanelId,
        'aria-label': currentStep.title
      });

      var panelHeader = createEl(doc, 'div', 'jsw-panel-header');
      var panelHeading = createEl(doc, 'div', 'jsw-panel-heading');
      panelHeading.appendChild(
        createEl(
          doc,
          'span',
          'jsw-step-counter',
          'Step ' + (currentStep.index + 1) + ' of ' + state.steps.length + ' · ' + (currentStep.required ? 'Required' : 'Optional')
        )
      );
      panelHeading.appendChild(createEl(doc, 'h3', 'jsw-step-title', currentStep.title));
      panelHeader.appendChild(panelHeading);
      panelHeader.appendChild(renderBadge(currentStep.status));
      panel.appendChild(panelHeader);

      panel.appendChild(createEl(doc, 'p', 'jsw-step-desc', currentStep.description));

      if (currentStep.summary) {
        var summaryBox = createEl(doc, 'p', 'jsw-step-summary', currentStep.summary);
        panel.appendChild(summaryBox);
      }

      if (currentStep.error) {
        var stepErr = createEl(doc, 'div', 'jsw-alert jsw-alert-error');
        setAttrs(stepErr, { role: 'alert' });
        stepErr.appendChild(createEl(doc, 'strong', 'jsw-alert-title', 'Step Error: '));
        stepErr.appendChild(createEl(doc, 'span', 'jsw-alert-text', currentStep.error));
        panel.appendChild(stepErr);
      }

      if (currentStep.details.length > 0) {
        var detailsList = createEl(doc, 'ul', 'jsw-details-list');
        for (var d = 0; d < currentStep.details.length; d += 1) {
          detailsList.appendChild(createEl(doc, 'li', 'jsw-detail-item', currentStep.details[d]));
        }
        panel.appendChild(detailsList);
      }

      // Diagnostic summary table on step 6
      if (currentStep.id === 'diagnostic-review') {
        var diagWrap = createEl(doc, 'div', 'jsw-diagnostics');
        var diagTitle = createEl(doc, 'h4', 'jsw-section-subtitle', 'Status Overview');
        diagWrap.appendChild(diagTitle);
        var diagList = createEl(doc, 'ul', 'jsw-diag-list');
        for (var s = 0; s < state.steps.length; s += 1) {
          var st = state.steps[s];
          if (st.id === 'diagnostic-review') continue;
          var row = createEl(doc, 'li', 'jsw-diag-row');
          var rowLabel = createEl(
            doc,
            'span',
            'jsw-diag-label',
            st.title + (st.required ? ' (Required)' : ' (Optional)')
          );
          row.appendChild(rowLabel);
          row.appendChild(renderBadge(st.status));
          diagList.appendChild(row);
        }
        diagWrap.appendChild(diagList);
        panel.appendChild(diagWrap);
      }

      // Launch readiness gate on step 7
      if (currentStep.id === 'launch') {
        var gate = createEl(
          doc,
          'div',
          launchCheck.canLaunch ? 'jsw-launch-gate is-ready' : 'jsw-launch-gate is-blocked'
        );
        gate.appendChild(
          createEl(
            doc,
            'strong',
            'jsw-launch-gate-title',
            launchCheck.canLaunch ? 'Ready for Launch Request' : 'Launch Prevented'
          )
        );
        gate.appendChild(createEl(doc, 'p', 'jsw-launch-gate-reason', launchCheck.reason));

        if (launchCheck.blockers.length > 0) {
          var blockerList = createEl(doc, 'ul', 'jsw-blocker-list');
          for (var b = 0; b < launchCheck.blockers.length; b += 1) {
            var blocker = launchCheck.blockers[b];
            var bItem = createEl(
              doc,
              'li',
              'jsw-blocker-item',
              blocker.title + ' [' + STATUS_LABELS[blocker.status] + ']: ' + blocker.reason
            );
            blockerList.appendChild(bItem);
          }
          gate.appendChild(blockerList);
        }
        panel.appendChild(gate);
      }

      // Step action buttons (login, check, start, stop)
      var actionsBar = createEl(doc, 'div', 'jsw-actions');
      for (var a = 0; a < currentStep.actions.length; a += 1) {
        (function (action) {
          var isBlockedLaunchStart = !runtimeAllowed(action, currentStep, launchCheck);
          var btn = createEl(
            doc,
            'button',
            'jsw-btn jsw-btn-action jsw-action-' + action,
            ACTION_LABELS[action]
          );
          setAttrs(btn, {
            type: 'button',
            'data-action': action,
            'data-step-id': currentStep.id,
            disabled: isBlockedLaunchStart ? 'disabled' : undefined,
            'aria-disabled': isBlockedLaunchStart ? 'true' : undefined,
            'aria-label': ACTION_LABELS[action] + ' ' + currentStep.title
          });
          if (isBlockedLaunchStart) {
            btn.disabled = true;
          }
          btn.addEventListener('click', function () {
            if (!btn.disabled) {
              emitAction(action, currentStep);
            }
          });
          actionsBar.appendChild(btn);
        }(currentStep.actions[a]));
      }
      panel.appendChild(actionsBar);
      rootEl.appendChild(panel);

      // Footer navigation
      var footer = createEl(doc, 'footer', 'jsw-footer');
      var leftControls = createEl(doc, 'div', 'jsw-footer-left');
      var restartBtn = createEl(doc, 'button', 'jsw-btn jsw-btn-ghost', 'Restart');
      setAttrs(restartBtn, { type: 'button', 'data-nav': 'restart' });
      restartBtn.addEventListener('click', handleRestart);
      leftControls.appendChild(restartBtn);

      if (typeof opts.onResumeRequest === 'function') {
        var resumeBtn = createEl(doc, 'button', 'jsw-btn jsw-btn-ghost', 'Resume Saved');
        setAttrs(resumeBtn, { type: 'button', 'data-nav': 'resume' });
        resumeBtn.addEventListener('click', function () {
          var saved = opts.onResumeRequest();
          handleResume(saved);
        });
        leftControls.appendChild(resumeBtn);
      }

      var rightControls = createEl(doc, 'div', 'jsw-footer-right');
      var backBtn = createEl(doc, 'button', 'jsw-btn jsw-btn-secondary', 'Back');
      setAttrs(backBtn, {
        type: 'button',
        'data-nav': 'back',
        disabled: state.currentStep === 0 ? 'disabled' : undefined
      });
      if (state.currentStep === 0) {
        backBtn.disabled = true;
      }
      backBtn.addEventListener('click', function () {
        handleGoTo(getPrevStepIndex(state.currentStep), 'back');
      });
      rightControls.appendChild(backBtn);

      if (canSkipStep(currentStep)) {
        var skipBtn = createEl(doc, 'button', 'jsw-btn jsw-btn-ghost', 'Skip Optional Step');
        setAttrs(skipBtn, { type: 'button', 'data-nav': 'skip' });
        skipBtn.addEventListener('click', handleSkip);
        rightControls.appendChild(skipBtn);
      }

      var isLast = state.currentStep === state.steps.length - 1;
      var nextBtn = createEl(doc, 'button', 'jsw-btn jsw-btn-primary', 'Next');
      setAttrs(nextBtn, {
        type: 'button',
        'data-nav': 'next',
        disabled: isLast ? 'disabled' : undefined
      });
      if (isLast) {
        nextBtn.disabled = true;
      }
      nextBtn.addEventListener('click', function () {
        handleGoTo(getNextStepIndex(state.currentStep, state.steps.length), 'next');
      });
      rightControls.appendChild(nextBtn);

      footer.appendChild(leftControls);
      footer.appendChild(rightControls);
      rootEl.appendChild(footer);

      // Accessible live region
      var live = createEl(doc, 'div', 'jsw-sr-only', lastAnnouncement);
      setAttrs(live, {
        role: 'status',
        'aria-live': 'polite',
        'aria-atomic': 'true'
      });
      rootEl.appendChild(live);
    }

    container.appendChild(rootEl);
    render();

    return {
      element: rootEl,
      update: function (nextData) {
        if (destroyed) return;
        state = normalizeWizardData(nextData);
        lastAnnouncement = 'Setup wizard status updated.';
        render();
      },
      setError: function (message, stepId) {
        if (destroyed) return;
        var safeMsg = sanitizeText(message);
        if (stepId) {
          for (var i = 0; i < state.steps.length; i += 1) {
            if (state.steps[i].id === stepId) {
              state.steps[i].error = safeMsg;
              break;
            }
          }
        } else {
          state.globalError = safeMsg;
        }
        lastAnnouncement = safeMsg ? 'Error: ' + safeMsg : 'Error cleared.';
        render();
      },
      clearError: function (stepId) {
        if (destroyed) return;
        if (stepId) {
          for (var i = 0; i < state.steps.length; i += 1) {
            if (state.steps[i].id === stepId) {
              state.steps[i].error = '';
              break;
            }
          }
        } else {
          state.globalError = '';
        }
        render();
      },
      goToStep: function (indexOrId) {
        handleGoTo(indexOrId, 'programmatic');
      },
      next: function () {
        handleGoTo(getNextStepIndex(state.currentStep, state.steps.length), 'next');
      },
      back: function () {
        handleGoTo(getPrevStepIndex(state.currentStep), 'back');
      },
      skip: handleSkip,
      restart: handleRestart,
      resume: handleResume,
      getState: function () {
        return normalizeWizardData(state);
      },
      getLaunchReadiness: function () {
        return evaluateLaunchReadiness(state.steps, {
          backendAvailable: state.backendAvailable, backendHealth: state.backendHealth
        });
      },
      getPersistenceSnapshot: function () {
        return createPersistenceSnapshot(state);
      },
      destroy: function () {
        if (destroyed) return;
        destroyed = true;
        if (healthTimer) clearTimeout(healthTimer);
        if (rootEl.parentNode) {
          rootEl.parentNode.removeChild(rootEl);
        }
      }
    };
  }

  return Object.freeze({
    STEP_DEFINITIONS: STEP_DEFINITIONS,
    VALID_STATUSES: VALID_STATUSES,
    VALID_ACTIONS: VALID_ACTIONS,
    STATUS_LABELS: STATUS_LABELS,
    ACTION_LABELS: ACTION_LABELS,
    sanitizeText: sanitizeText,
    sanitizePayload: sanitizePayload,
    normalizeStatus: normalizeStatus,
    normalizeStepState: normalizeStepState,
    normalizeWizardData: normalizeWizardData,
    computeProgress: computeProgress,
    evaluateLaunchReadiness: evaluateLaunchReadiness,
    canSkipStep: canSkipStep,
    resolveStepIndex: resolveStepIndex,
    getNextStepIndex: getNextStepIndex,
    getPrevStepIndex: getPrevStepIndex,
    createPersistenceSnapshot: createPersistenceSnapshot,
    applyPersistenceSnapshot: applyPersistenceSnapshot,
    mount: mount
  });
}));
