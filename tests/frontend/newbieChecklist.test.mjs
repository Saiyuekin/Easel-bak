import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { runInNewContext } from 'node:vm';
import { test } from 'node:test';

const require = createRequire(new URL('../../web/frontend/package.json', import.meta.url));
const ts = require('typescript');

function transpile(file) {
  const source = readFileSync(new URL(`../../web/frontend/src/${file}`, import.meta.url), 'utf8');
  return ts.transpileModule(source, { compilerOptions: {
    module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, jsx: ts.JsxEmit.ReactJSX,
  } }).outputText;
}

function loadLib(name) {
  const exports = {};
  runInNewContext(transpile(`lib/${name}`), { exports, module: { exports }, require: () => ({}) });
  return exports;
}

const baseInput = {
  gateway: true,
  transport: 'deepseek',
  modelConfigured: true,
  personasCount: 0,
  personaSkipped: false,
  outputs: [],
  hasReply: false,
  schedule: [],
  accounts: [],
  apiDirect: false,
};
const freshState = { skipped: [], dismissed: false, collapsed: false, sticky: [], graduated: false };

test('deriveChecklistDone reads real data signals', () => {
  const { deriveChecklistDone } = loadLib('checklist.ts');
  const empty = deriveChecklistDone(baseInput);
  assert.deepEqual({ ...empty }, { ready: true, persona: false, first: false, media: false, schedule: false, account: false });

  const done = deriveChecklistDone({
    ...baseInput,
    personasCount: 1,
    outputs: [{ name: 'proj', type: 'dir', path: 'proj', children: [{ name: 'a.md', type: 'file', path: 'proj/a.md', kind: 'text' }] }],
    schedule: [{ id: 's1', title: '内容', date: '2027-01-01', platform: '', time: '', status: 'scheduled', note: '', kind: 'content' }],
    accounts: [{ platform: 'xiaohongshu', name: '小红书', backend: 'xhs', supported: true, loggedIn: true, note: '' }],
  });
  assert.equal(done.persona, true);
  assert.equal(done.first, true);
  assert.equal(done.schedule, true);
  assert.equal(done.account, true);
  // 只有文本文件不满足素材步骤
  assert.equal(done.media, false);
});

test('media step accepts media files, media meta kinds and deliverables', () => {
  const { hasMediaNode } = loadLib('checklist.ts');
  assert.equal(hasMediaNode({ name: 'a.png', type: 'file', path: 'a.png', kind: 'image' }), true);
  assert.equal(hasMediaNode({ name: 'a.txt', type: 'file', path: 'a.txt', kind: 'text' }), false);
  assert.equal(hasMediaNode({ name: 'p', type: 'dir', path: 'p', meta: { kind: 'poster' }, children: [] }), true);
  assert.equal(hasMediaNode({ name: 'p', type: 'dir', path: 'p', meta: { deliverables: ['封面.png'] }, children: [] }), true);
  assert.equal(hasMediaNode({ name: 'p', type: 'dir', path: 'p', children: [{ name: 'v.mp4', type: 'file', path: 'p/v.mp4' }] }), true);
});

test('buildChecklistSteps handles skip, sticky and api-only mode', () => {
  const { buildChecklistSteps } = loadLib('checklist.ts');
  const input = {
    ...baseInput,
    apiDirect: true,
    transport: 'api',
    modelConfigured: true,
    gateway: true,
    hasReply: true,
  };
  const steps = buildChecklistSteps(input, { ...freshState, skipped: ['persona'] });
  const ids = steps.map((step) => step.id);
  assert.deepEqual([...ids], ['ready', 'persona', 'first', 'schedule', 'account']);
  assert.equal(steps.find((step) => step.id === 'first').title, '完成第一次对话');
  const persona = steps.find((step) => step.id === 'persona');
  assert.equal(persona.done, true);
  assert.equal(persona.skipped, true);
  assert.equal(steps.find((step) => step.id === 'first').done, true);
  // 当前高亮是第一个未完成步骤
  const current = steps.find((step) => step.current);
  assert.equal(current.id, 'schedule');

  const stickySteps = buildChecklistSteps({ ...baseInput, personasCount: 0, outputs: [] }, { ...freshState, sticky: ['persona'] });
  assert.equal(stickySteps.find((step) => step.id === 'persona').done, true);
});

test('visibility hides graduates, dismissed users and settled veterans', () => {
  const { checklistVisibility } = loadLib('checklist.ts');
  assert.equal(checklistVisibility(baseInput, freshState), 'visible');
  assert.equal(checklistVisibility(baseInput, { ...freshState, dismissed: true }), 'hidden');
  assert.equal(checklistVisibility(baseInput, { ...freshState, graduated: true }), 'hidden');
  const veteran = { ...baseInput, outputs: [1, 2, 3].map((index) => ({ name: `p${index}`, type: 'dir', path: `p${index}` })) };
  assert.equal(checklistVisibility(veteran, freshState), 'hidden');

  const completed = {
    ...baseInput,
    personasCount: 1,
    outputs: [{ name: 'p', type: 'dir', path: 'p', meta: { kind: 'poster' } }],
    schedule: [{ id: 's', title: 't', date: '2027-01-01', platform: '', time: '', status: 'scheduled', note: '', kind: 'content' }],
    accounts: [{ platform: 'x', name: 'x', backend: 'x', supported: true, loggedIn: true, note: '' }],
  };
  assert.equal(checklistVisibility(completed, freshState), 'completed');
});

test('NewbieChecklist renders progress, steps and completion state', () => {
  const checklist = loadLib('checklist.ts');
  const jsx = { jsx: (type, props) => ({ type, props }), jsxs: (type, props) => ({ type, props }) };
  const react = { useEffect() {}, useRef: (value) => ({ current: value }), useState: (init) => [init, () => {}] };
  const icons = { IconSpark: (props) => ({ type: 'spark', props }) };
  const exports = {};
  runInNewContext(transpile('components/NewbieChecklist.tsx'), {
    exports, module: { exports },
    require: (name) => ({ react, 'react/jsx-runtime': jsx, '../lib/checklist': checklist, './icons': icons }[name] ?? {}),
  });
  const NewbieChecklist = exports.default;

  const tree = NewbieChecklist({
    input: baseInput, state: freshState, onStateChange() {}, onCta() {}, onAction() {},
  });
  assert.equal(tree.type, 'section');
  assert.match(JSON.stringify(tree.props.children), /新手起步/);
  assert.match(JSON.stringify(tree.props.children), /推荐下一步/);
  assert.match(JSON.stringify(tree.props.children), /role":"progressbar"/);

  const hidden = NewbieChecklist({
    input: baseInput, state: { ...freshState, dismissed: true }, onStateChange() {}, onCta() {},
  });
  assert.equal(hidden, null);

  const completed = NewbieChecklist({
    input: {
      ...baseInput,
      personasCount: 1,
      outputs: [{ name: 'p', type: 'dir', path: 'p', meta: { kind: 'poster' } }],
      schedule: [{ id: 's', title: 't', date: '2027-01-01', platform: '', time: '', status: 'scheduled', note: '', kind: 'content' }],
      accounts: [{ platform: 'x', name: 'x', backend: 'x', supported: true, loggedIn: true, note: '' }],
    },
    state: freshState, onStateChange() {}, onCta() {}, onAction() {},
  });
  assert.match(JSON.stringify(completed), /你已经跑通完整流程/);
});
