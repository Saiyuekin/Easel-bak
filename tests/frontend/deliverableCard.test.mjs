import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { runInNewContext } from 'node:vm';
import { test } from 'node:test';

const require = createRequire(new URL('../../web/frontend/package.json', import.meta.url));
const ts = require('typescript');

function loadLib(name) {
  const source = readFileSync(new URL(`../../web/frontend/src/lib/${name}`, import.meta.url), 'utf8');
  const { outputText } = ts.transpileModule(source, { compilerOptions: {
    module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022,
  } });
  const exports = {};
  runInNewContext(outputText, { exports, module: { exports }, require: () => ({}) });
  return exports;
}

const outputsTree = [
  {
    name: '老街探店', path: '老街探店', type: 'dir',
    meta: {
      title: '老街探店｜藏在巷子里的 3 家宝藏小店',
      platform: '小红书', kind: 'xhs-note',
      tags: ['周末探店', '老街探店'],
      deliverables: ['小红书文案.md'],
    },
    children: [
      { name: '小红书文案.md', path: '老街探店/小红书文案.md', type: 'file', kind: 'text' },
      { name: '封面.png', path: '老街探店/封面.png', type: 'file', kind: 'image' },
    ],
  },
];

test('plain assistant messages are not deliverables unless forceText is set', () => {
  const { deriveDeliverableCard } = loadLib('deliverable.ts');
  const message = { role: 'assistant', content: '你好，我是 Easel，有什么可以帮你？' };
  assert.equal(deriveDeliverableCard(message, outputsTree), null);
  const card = deriveDeliverableCard(message, outputsTree, { forceText: true, platform: '小红书' });
  assert.ok(card);
  assert.equal(card.kind, 'xhs-note');
  assert.equal(card.platform, '小红书');
  assert.equal(card.title, '你好，我是 Easel，有什么可以帮你？');
  assert.equal(card.saved, false);
  assert.equal(card.outputPath, undefined);
});

test('a message referencing an output project builds a full deliverable card', () => {
  const { deriveDeliverableCard } = loadLib('deliverable.ts');
  const message = {
    role: 'assistant',
    content: '# 老街探店\n\n周末拐进老街，挖到 3 家宝藏小店。\n\n已保存到 outputs/老街探店/小红书文案.md，配图 outputs/老街探店/封面.png\n\n#周末探店 #老街探店',
  };
  const card = deriveDeliverableCard(message, outputsTree);
  assert.ok(card);
  assert.equal(card.title, '老街探店｜藏在巷子里的 3 家宝藏小店');
  assert.equal(card.platform, '小红书');
  assert.equal(card.kind, 'xhs-note');
  assert.deepEqual([...card.tags], ['周末探店', '老街探店']);
  assert.equal(card.outputPath, '老街探店');
  assert.equal(card.saved, true);
  const image = card.artifacts.find((item) => item.name === '封面.png');
  assert.ok(image);
  assert.equal(image.kind, 'image');
  assert.equal(image.url, `/api/media/${encodeURIComponent('老街探店')}/${encodeURIComponent('封面.png')}`);
});

test('without outputs metadata the card falls back to content heuristics', () => {
  const { deriveDeliverableCard } = loadLib('deliverable.ts');
  const message = {
    role: 'assistant',
    content: '做一条抖音口播脚本：\n\n已保存 outputs/新项目/口播.txt\n\n#文案 #口播',
  };
  const card = deriveDeliverableCard(message, []);
  assert.ok(card);
  assert.equal(card.kind, 'script');
  assert.equal(card.platform, '抖音');
  assert.equal(card.outputPath, '新项目');
  assert.equal(card.saved, true);
  assert.deepEqual([...card.tags], ['文案', '口播']);
  assert.match(card.title, /做一条抖音口播脚本/);
});

test('artifact, tag, path and platform helpers behave as specified', () => {
  const mod = loadLib('deliverable.ts');
  const artifacts = mod.extractDeliverableArtifacts(
    '![封面](/api/media/a%2Fb/cover.png) 和 outputs/a/b/video.mp4 以及 [目录](#/outputs/a/b) 与 outputs/a/b/doc.md',
  );
  const urls = artifacts.map((item) => item.url);
  assert.ok(urls.includes(mod.mediaUrlFor('a/b/cover.png')));
  assert.ok(urls.includes(mod.mediaUrlFor('a/b/video.mp4')));
  // 文本文件（doc.md）不进入媒体画廊
  assert.ok(!urls.some((url) => url.endsWith('doc.md')));

  assert.equal(mod.firstOutputPath('见 outputs/老街探店/小红书文案.md。'), '老街探店/小红书文案.md');
  assert.equal(mod.firstOutputPath('[打开](#/outputs/' + encodeURIComponent('老街探店/封面.png') + ')'), '老街探店/封面.png');
  assert.equal(mod.firstOutputPath('没有路径'), undefined);
  assert.deepEqual([...mod.extractTags('# 标题\n正文 #话题一 #话题二 #话题一')], ['话题一', '话题二']);

  assert.equal(mod.platformKeyFromLabel('小红书'), 'xiaohongshu');
  assert.equal(mod.platformKeyFromLabel('公众号'), 'wechat-oa');
  assert.equal(mod.platformKeyFromLabel('B站'), 'bilibili');
  assert.equal(mod.platformLabelFromKey('twitter-x'), '推特 X');
  assert.equal(mod.guessPlatform('适合发在小红书的图文'), '小红书');
  assert.equal(mod.inferKind('生成一张海报', '小红书'), 'poster');

  assert.equal(mod.shouldCollapseBody('短正文'), false);
  assert.equal(mod.shouldCollapseBody('长'.repeat(281)), true);
  assert.equal(mod.shouldCollapseBody('1\n2\n3\n4\n5\n6\n7'), true);
});

test('outputPath prefers the matched project node and handles nested files', () => {
  const { deriveDeliverableCard } = loadLib('deliverable.ts');
  const message = { role: 'assistant', content: '已保存 outputs/老街探店/子目录/图.png' };
  const card = deriveDeliverableCard(message, outputsTree);
  assert.ok(card);
  assert.equal(card.outputPath, '老街探店');
  assert.equal(card.saved, true);
  assert.equal(card.kind, 'xhs-note');

  const nested = deriveDeliverableCard({ role: 'assistant', content: '存到 outputs/单文件.png' }, []);
  assert.equal(nested.outputPath, '单文件.png');
});
