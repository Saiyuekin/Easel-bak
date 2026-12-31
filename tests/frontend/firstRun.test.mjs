import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { runInNewContext } from 'node:vm';
import { test } from 'node:test';

const require = createRequire(new URL('../../web/frontend/package.json', import.meta.url));
const ts = require('typescript');

function loadLib(name, globals = {}) {
  const source = readFileSync(new URL(`../../web/frontend/src/lib/${name}`, import.meta.url), 'utf8');
  const { outputText } = ts.transpileModule(source, { compilerOptions: {
    module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022,
  } });
  const exports = {};
  runInNewContext(outputText, { exports, module: { exports }, require: () => ({}), ...globals });
  return exports;
}

function memoryStorage(initial = {}) {
  const data = new Map(Object.entries(initial));
  return {
    getItem: (key) => (data.has(key) ? data.get(key) : null),
    setItem: (key, value) => { data.set(key, String(value)); },
    removeItem: (key) => { data.delete(key); },
    _data: data,
  };
}

test('deriveReadiness covers api and engine modes', () => {
  const { deriveReadiness } = loadLib('firstRun.ts');
  assert.equal(deriveReadiness(null, null), 'checking');
  assert.equal(deriveReadiness({ gateway: true }, null, true), 'error');
  // 仅聊天模式：缺 Key → need_key；有 Key 且网关就绪 → ready
  assert.equal(deriveReadiness({ gateway: false, transport: 'api' }, { modelConfigured: false }), 'need_key');
  assert.equal(deriveReadiness({ gateway: true, transport: 'api' }, { modelConfigured: false }), 'need_key');
  assert.equal(deriveReadiness({ gateway: true, transport: 'api' }, { modelConfigured: true }), 'ready');
  // 引擎模式：网关就绪 → unverified（首条消息验证）；否则 need_engine
  assert.equal(deriveReadiness({ gateway: true, transport: 'deepseek' }, { modelConfigured: true }), 'unverified');
  assert.equal(deriveReadiness({ gateway: false, transport: 'deepseek' }, { modelConfigured: true }), 'need_engine');
});

test('isNewUser requires no personas, outputs, replies or legacy onboarding', () => {
  const { isNewUser } = loadLib('firstRun.ts');
  const base = { personas: [], outputs: [], hasAssistantReply: false, onboardingSeen: false };
  assert.equal(isNewUser(base), true);
  assert.equal(isNewUser({ ...base, personas: [1] }), false);
  assert.equal(isNewUser({ ...base, outputs: [1] }), false);
  assert.equal(isNewUser({ ...base, hasAssistantReply: true }), false);
  assert.equal(isNewUser({ ...base, onboardingSeen: true }), false);
});

test('welcome/readiness transitions follow the design flow', () => {
  const { nextStageAfterWelcome, stageAfterReadiness } = loadLib('firstRun.ts');
  assert.equal(nextStageAfterWelcome('skip', false), 'done');
  assert.equal(nextStageAfterWelcome('persona', true), 'persona');
  assert.equal(nextStageAfterWelcome('quickstart', true), 'quickstart');
  assert.equal(nextStageAfterWelcome('quickstart', false), 'persona');
  assert.equal(stageAfterReadiness(false), 'persona');
  assert.equal(stageAfterReadiness(true), 'quickstart');
});

test('loadFirstRun migrates legacy onboarding key to done and persists state', () => {
  const storage = memoryStorage({ easel_onboarding_seen: '1' });
  const globals = { window: { localStorage: storage } };
  const { loadFirstRun, saveFirstRun, FIRST_RUN_KEY } = loadLib('firstRun.ts', globals);
  assert.equal(loadFirstRun().stage, 'done');

  const freshStorage = memoryStorage();
  const mod = loadLib('firstRun.ts', { window: { localStorage: freshStorage } });
  assert.equal(mod.loadFirstRun().stage, 'welcome');
  mod.saveFirstRun({ ...mod.loadFirstRun(), stage: 'persona', personaSkipped: true });
  const saved = JSON.parse(freshStorage.getItem(FIRST_RUN_KEY));
  assert.equal(saved.stage, 'persona');
  assert.equal(saved.personaSkipped, true);
  assert.equal(mod.loadFirstRun().stage, 'persona');

  // 完成时同步写旧键，兼容旧逻辑
  mod.saveFirstRun({ ...mod.loadFirstRun(), stage: 'done' });
  assert.equal(freshStorage.getItem('easel_onboarding_seen'), '1');
});

test('malformed stored state falls back safely', () => {
  const storage = memoryStorage({ easel_first_run_v1: '{bad json' });
  const { loadFirstRun } = loadLib('firstRun.ts', { window: { localStorage: storage } });
  assert.equal(loadFirstRun().stage, 'welcome');
});

test('quickstart prompt keeps blank topics as clarifying questions', () => {
  const { buildQuickStartPrompt, platformLabel } = loadLib('quickstart.ts');
  assert.equal(platformLabel('xiaohongshu'), '小红书');
  const filled = buildQuickStartPrompt('小红书', '周末探店');
  assert.match(filled, /我想做一条小红书内容，主题是：周末探店。/);
  assert.match(filled, /3 个备选标题/);
  assert.match(filled, /保存到 outputs\//);
  const blank = buildQuickStartPrompt('公众号', '   ');
  assert.match(blank, /还没想好，请先问我 1-2 个关键问题/);
  assert.match(blank, /适合公众号/);
});

test('quickstart draft round-trips through storage', () => {
  const storage = memoryStorage();
  const mod = loadLib('quickstart.ts', { window: { localStorage: storage } });
  assert.deepEqual({ ...mod.loadQuickStartDraft() }, { platform: 'xiaohongshu', topic: '' });
  mod.saveQuickStartDraft({ platform: 'bilibili', topic: 'AI 工具' });
  assert.deepEqual({ ...mod.loadQuickStartDraft() }, { platform: 'bilibili', topic: 'AI 工具' });
});

test('follow-up prompts cover every designer action', () => {
  const { buildFollowUpPrompt, FEEDBACK_CHIPS } = loadLib('followUp.ts');
  assert.match(buildFollowUpPrompt('revise'), /重写一版/);
  assert.match(buildFollowUpPrompt('shorter'), /改短一点/);
  assert.match(buildFollowUpPrompt('platform', { platform: '抖音' }), /适合「抖音」/);
  assert.match(buildFollowUpPrompt('image', { platform: '小红书' }), /封面\/配图/);
  assert.match(buildFollowUpPrompt('too-long'), /短一点/);
  assert.match(buildFollowUpPrompt('too-stiff'), /口语/);
  assert.match(buildFollowUpPrompt('not-me'), /画像/);
  assert.match(buildFollowUpPrompt('new-direction'), /不同角度/);
  assert.deepEqual(Array.from({ length: FEEDBACK_CHIPS.length }, (_, index) => FEEDBACK_CHIPS[index].action), ['too-long', 'too-stiff', 'not-me', 'new-direction']);
});
