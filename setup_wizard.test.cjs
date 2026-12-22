'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const wizard = require('./setup_wizard.js');

// Minimal DOM stub to verify safe rendering (textContent only, no innerHTML)
function createMockElement(tagName, ownerDocument) {
  const el = {
    tagName: tagName.toUpperCase(),
    className: '',
    textContent: '',
    disabled: false,
    style: {},
    attributes: Object.create(null),
    children: [],
    parentNode: null,
    ownerDocument,
    listeners: Object.create(null),
    setAttribute(name, value) {
      this.attributes[name] = String(value);
      if (name === 'disabled') {
        this.disabled = true;
      }
    },
    getAttribute(name) {
      return Object.prototype.hasOwnProperty.call(this.attributes, name)
        ? this.attributes[name]
        : null;
    },
    appendChild(child) {
      if (child.parentNode) {
        child.parentNode.removeChild(child);
      }
      child.parentNode = this;
      this.children.push(child);
      return child;
    },
    removeChild(child) {
      const idx = this.children.indexOf(child);
      if (idx !== -1) {
        this.children.splice(idx, 1);
        child.parentNode = null;
      }
      return child;
    },
    get firstChild() {
      return this.children.length > 0 ? this.children[0] : null;
    },
    addEventListener(type, fn) {
      if (!this.listeners[type]) {
        this.listeners[type] = [];
      }
      this.listeners[type].push(fn);
    },
    click() {
      const list = this.listeners.click || [];
      for (const fn of list) {
        fn({ type: 'click', target: this });
      }
    }
  };
  return el;
}

function createMockDocument() {
  const doc = {
    createElement(tag) {
      return createMockElement(tag, doc);
    }
  };
  return doc;
}

function findAll(node, predicate, out = []) {
  if (!node) return out;
  if (predicate(node)) out.push(node);
  if (Array.isArray(node.children)) {
    for (const child of node.children) {
      findAll(child, predicate, out);
    }
  }
  return out;
}

function collectText(node) {
  let out = node.textContent || '';
  if (Array.isArray(node.children)) {
    for (const child of node.children) {
      out += ' ' + collectText(child);
    }
  }
  return out;
}

const tests = [];
const freshHealth = () => ({status:'ok',checkedAt:new Date().toISOString()});
function test(name, fn) {
  tests.push({ name, fn });
}

test('defines all 7 required JARVIS setup steps in order', () => {
  const ids = wizard.STEP_DEFINITIONS.map((s) => s.id);
  assert.deepEqual(ids, [
    'device-readiness',
    'telegram',
    'ai-login',
    'integrations',
    'gateway-watch',
    'diagnostic-review',
    'launch'
  ]);
  assert.equal(wizard.STEP_DEFINITIONS.length, 7);
});

test('normalizes statuses safely and defaults invalid values to unknown', () => {
  for (const status of wizard.VALID_STATUSES) {
    assert.equal(wizard.normalizeStatus(status), status);
  }
  assert.equal(wizard.normalizeStatus('CONNECTED'), 'connected');
  assert.equal(wizard.normalizeStatus('fake-success'), 'unknown');
  assert.equal(wizard.normalizeStatus(null), 'unknown');
});

test('default wizard data is explicitly demo/awaiting connection with all unknown', () => {
  const data = wizard.normalizeWizardData();
  assert.equal(data.backendAvailable, false);
  assert.equal(data.mode, 'demo');
  assert.match(data.modeLabel, /demo/i);
  assert.match(data.modeLabel, /awaiting/i);
  assert.equal(data.currentStep, 0);
  for (const step of data.steps) {
    assert.equal(step.status, 'unknown');
  }
});

test('computeProgress counts only connected and skipped optional steps', () => {
  const data = wizard.normalizeWizardData({
    backendAvailable:true, backendHealth:freshHealth(),
    steps: {
      'device-readiness': { status: 'connected' },
      telegram: { status: 'skipped' },
      'ai-login': { status: 'blocked' },
      integrations: { status: 'disconnected' },
      'gateway-watch': { status: 'unknown' },
      'diagnostic-review': { status: 'skipped' }, // required: must NOT count as ready
      launch: { status: 'unknown' }
    }
  });
  const progress = wizard.computeProgress(data.steps);
  assert.equal(progress.total, 7);
  assert.equal(progress.connectedCount, 1);
  assert.equal(progress.skippedCount, 2);
  assert.equal(progress.completedCount, 2);
  assert.equal(progress.blockedCount, 1);
  assert.equal(progress.disconnectedCount, 1);
  assert.equal(progress.unknownCount, 2);
  assert.equal(progress.percent, Math.round((2 / 7) * 100));
});

test('blocked required step prevents dependent launch even when backendAvailable is true', () => {
  const data = wizard.normalizeWizardData({
    backendAvailable: true, backendHealth: freshHealth(),
    steps: {
      'device-readiness': { status: 'connected' },
      telegram: { status: 'skipped' },
      'ai-login': { status: 'blocked', error: 'Account verification required.' },
      integrations: { status: 'skipped' },
      'gateway-watch': { status: 'connected' },
      'diagnostic-review': { status: 'connected' },
      launch: { status: 'disconnected' }
    }
  });
  const readiness = wizard.evaluateLaunchReadiness(data.steps, {
    backendAvailable: true, backendHealth: data.backendHealth
  });
  assert.equal(readiness.canLaunch, false);
  assert.deepEqual(readiness.blockedRequiredIds, ['ai-login']);
  assert.match(readiness.reason, /ai-login/);
});

test('launch is disabled when backend is unavailable even if steps look connected', () => {
  const data = wizard.normalizeWizardData({
    backendAvailable: false,
    steps: {
      'device-readiness': { status: 'connected' },
      telegram: { status: 'connected' },
      'ai-login': { status: 'connected' },
      integrations: { status: 'connected' },
      'gateway-watch': { status: 'connected' },
      'diagnostic-review': { status: 'connected' },
      launch: { status: 'disconnected' }
    }
  });
  const readiness = wizard.evaluateLaunchReadiness(data.steps, {
    backendAvailable: data.backendAvailable, backendHealth: data.backendHealth
  });
  assert.equal(readiness.canLaunch, false);
  assert.match(readiness.reason, /unavailable|demo/i);
});

test('launch is allowed only when backendAvailable is true and all non-launch required steps are connected', () => {
  const data = wizard.normalizeWizardData({
    backendAvailable: true, backendHealth: freshHealth(),
    steps: {
      'device-readiness': { status: 'connected' },
      telegram: { status: 'skipped' },
      'ai-login': { status: 'connected' },
      integrations: { status: 'skipped' },
      'gateway-watch': { status: 'connected' },
      'diagnostic-review': { status: 'connected' },
      launch: { status: 'disconnected' }
    }
  });
  const readiness = wizard.evaluateLaunchReadiness(data.steps, {
    backendAvailable: true, backendHealth: data.backendHealth
  });
  assert.equal(readiness.canLaunch, true);
  assert.equal(readiness.blockers.length, 0);
});

test('sanitizePayload strips secret/token keys', () => {
  const cleaned = wizard.sanitizePayload({
    host: 'local',
    token: 'do-not-keep',
    apiKey: 'secret-value',
    bot_token: '123',
    password: 'abc',
    Authorization: 'Bearer xyz',
    version: '1.0'
  });
  assert.deepEqual(cleaned, { host: 'local', version: '1.0' });
});

test('persistence restores only optional skips and currentStep, never connection proof', () => {
  const initial = wizard.normalizeWizardData({
    backendAvailable: false,
    currentStep: 2,
    steps: {
      'device-readiness': { status: 'connected', summary: 'OS verified' },
      telegram: { status: 'skipped' },
      'ai-login': { status: 'blocked' }
    }
  });
  const snapshot = wizard.createPersistenceSnapshot(initial);
  const restored = wizard.applyPersistenceSnapshot({}, snapshot);
  assert.equal(restored.currentStep, 2);
  assert.equal(restored.steps[0].status, 'unknown');
  assert.equal(restored.steps[1].status, 'skipped');
  assert.equal(restored.steps[2].status, 'unknown');
});

test('source code uses no localStorage, no innerHTML, and no token input fields', () => {
  const jsSource = fs.readFileSync(path.join(__dirname, 'setup_wizard.js'), 'utf8');
  assert.equal(/\blocalStorage\b/.test(jsSource), false, 'must not use localStorage');
  assert.equal(/\bsessionStorage\b/.test(jsSource), false, 'must not use sessionStorage');
  assert.equal(/\binnerHTML\b/.test(jsSource), false, 'must not use innerHTML');
  assert.equal(/\bouterHTML\b/.test(jsSource), false, 'must not use outerHTML');
  assert.equal(/\binsertAdjacentHTML\b/.test(jsSource), false, 'must not use insertAdjacentHTML');
  assert.equal(/\bcreateElement\([^)]*['"]input['"]/.test(jsSource), false, 'must not create input fields');
});

test('mount renders safely with textContent, handles actions, skip, blocked launch, restart, resume, and errors', () => {
  const doc = createMockDocument();
  const container = createMockElement('div', doc);
  const actions = [];
  const navEvents = [];
  const persisted = [];

  const instance = wizard.mount(container, {
    data: {
      backendAvailable: false,
      currentStep: 1, // Telegram (optional, skippable)
      steps: {
        'device-readiness': { status: 'connected' },
        telegram: { status: 'disconnected' },
        'ai-login': { status: 'blocked', error: '<script>alert(1)</script>' }
      }
    },
    onAction: (ev) => actions.push(ev),
    onNavigate: (ev) => navEvents.push(ev),
    onPersist: (snap) => persisted.push(snap)
  });

  // Trigger check on Telegram (demo mode callback)
  const checkBtn = findAll(instance.element, (n) => n.getAttribute('data-action') === 'check')[0];
  assert.ok(checkBtn, 'check button should exist on Telegram step');
  checkBtn.click();
  assert.equal(actions.length, 1);
  assert.equal(actions[0].action, 'check');
  assert.equal(actions[0].stepId, 'telegram');
  assert.equal(actions[0].demoMode, true);

  // Skip optional Telegram step advances to AI Login
  const skipBtn = findAll(instance.element, (n) => n.getAttribute('data-nav') === 'skip')[0];
  assert.ok(skipBtn, 'skip button should exist on optional Telegram step');
  skipBtn.click();
  assert.equal(instance.getState().currentStep, 2);
  assert.equal(instance.getState().steps[1].status, 'skipped');
  assert.ok(persisted.length >= 1, 'onPersist should receive snapshot');

  // Error text is preserved verbatim as plain textContent
  const fullText = collectText(instance.element);
  assert.ok(fullText.includes('<script>alert(1)</script>'), 'error must be rendered literally via textContent');

  // Jump to Launch step — Start button must be disabled
  instance.goToStep('launch');
  const launchStart = findAll(
    instance.element,
    (n) => n.getAttribute('data-step-id') === 'launch' && n.getAttribute('data-action') === 'start'
  )[0];
  assert.ok(launchStart, 'launch start button should exist');
  assert.equal(launchStart.disabled, true, 'launch start button must be disabled when blocked/demo');

  const saved = persisted[persisted.length - 1];

  // Restart resets statuses to unknown and returns to step 0
  instance.restart();
  assert.equal(instance.getState().currentStep, 0);
  assert.equal(instance.getState().steps[0].status, 'unknown');

  // Resume restores saved snapshot
  instance.resume(saved);
  assert.equal(instance.getState().currentStep, saved.currentStep);
  assert.equal(instance.getState().steps[1].status, 'skipped');

  // Global error API
  instance.setError('Backend timeout');
  assert.ok(collectText(instance.element).includes('Backend timeout'));
  instance.clearError();
  assert.equal(instance.getState().globalError, '');

  // Navigate metadata recorded
  assert.ok(navEvents.some((e) => e.type === 'skip'));
  assert.ok(navEvents.some((e) => e.type === 'restart'));
  assert.ok(navEvents.some((e) => e.type === 'resume'));

  // Destroy removes mounted node
  instance.destroy();
  assert.equal(container.children.length, 0);
});

test('fake or expired health cannot mark connected or start runtime', () => {
  const raw={backendAvailable:true,steps:{'device-readiness':{status:'connected'},'ai-login':{status:'connected'},'gateway-watch':{status:'connected'},'diagnostic-review':{status:'connected'}}};
  for (const health of [undefined,{status:'ok',checkedAt:new Date(Date.now()-120000).toISOString()}]) {
    const state=wizard.normalizeWizardData({...raw,backendHealth:health});
    assert.equal(state.backendAvailable,false);
    assert.equal(state.steps[0].status,'unknown');
    assert.equal(wizard.evaluateLaunchReadiness(state.steps,state).canLaunch,false);
  }
  assert.equal(wizard.evaluateLaunchReadiness([], {backendAvailable:true,backendHealth:freshHealth()}).canLaunch,false);
  const doc=createMockDocument(),container=createMockElement('div',doc),actions=[];
  const m=wizard.mount(container,{data:raw,onAction:e=>actions.push(e)});
  m.goToStep('gateway-watch');
  const start=findAll(m.element,n=>n.getAttribute('data-action')==='start')[0];
  assert.equal(start.disabled,true);start.click();assert.equal(actions.length,0);
  m.update({...raw,backendHealth:freshHealth(),currentStep:4});
  const liveStart=findAll(m.element,n=>n.getAttribute('data-action')==='start')[0];
  assert.equal(liveStart.disabled,false);liveStart.click();assert.equal(actions.length,1);
  const snapshot=wizard.createPersistenceSnapshot(m.getState());
  m.resume(snapshot);
  assert.equal(m.getState().backendAvailable,false);
  assert.equal(m.getState().steps[0].status,'unknown');
  assert.equal(findAll(m.element,n=>n.getAttribute('data-action')==='start')[0].disabled,true);
  m.destroy();
});

let passed = 0;
for (const t of tests) {
  t.fn();
  passed += 1;
  console.log('PASS:', t.name);
}
console.log(`\n${passed}/${tests.length} tests passed.`);
