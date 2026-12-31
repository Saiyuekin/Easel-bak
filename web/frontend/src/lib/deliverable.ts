/**
 * 成品卡（DeliverableCard）视图模型推导：纯函数，便于单测。
 * 设计文档：docs/design/novice-first-ux.md §3
 */
import type { ChatMessage } from './store';
import type { OutputMeta, OutputNode } from './api';

export type DeliverableKind = 'xhs-note' | 'article' | 'video' | 'cards' | 'poster' | 'audio' | 'script' | 'text';

export interface DeliverableArtifact {
  url: string;
  name: string;
  kind: 'image' | 'html' | 'video' | 'audio' | 'pdf';
}

export interface DeliverableCardModel {
  kind: DeliverableKind;
  platform?: string;
  title: string;
  bodyMarkdown: string;
  tags: string[];
  artifacts: DeliverableArtifact[];
  outputPath?: string;
  saved: boolean;
}

const MEDIA_EXT_RE = /\.(png|jpe?g|gif|webp|svg|avif|bmp|ico|mp4|webm|mov|m4v|mp3|wav|ogg|m4a|flac|pdf|html?)$/i;
const IMAGE_RE = /\.(png|jpe?g|gif|webp|svg|avif|bmp|ico)$/i;
const VIDEO_RE = /\.(mp4|webm|mov|m4v)$/i;
const AUDIO_RE = /\.(mp3|wav|ogg|m4a|flac)$/i;
const HTML_RE = /\.(html?)$/i;
const PDF_RE = /\.pdf$/i;

const OUTPUT_PATH_RE = /(?<![A-Za-z0-9:./])outputs\/([^\s`"'()<>[\]{}，。；：、！？]+)/g;
const LINK_TARGET_RE = /!?\[[^\]]*\]\(([^)\s]+)\)/g;

export function mediaUrlFor(relPath: string): string {
  return `/api/media/${relPath.split('/').map(encodeURIComponent).join('/')}`;
}

function kindForExtension(name: string): DeliverableArtifact['kind'] | null {
  if (IMAGE_RE.test(name)) return 'image';
  if (VIDEO_RE.test(name)) return 'video';
  if (AUDIO_RE.test(name)) return 'audio';
  if (HTML_RE.test(name)) return 'html';
  if (PDF_RE.test(name)) return 'pdf';
  return null;
}

function artifactOf(relPath: string): DeliverableArtifact | null {
  const clean = relPath.replace(/^outputs\//, '').replace(/[.,;:!?]+$/, '').replace(/\/+$/, '');
  if (!clean || clean.split('/').some((part) => !part || part === '.' || part === '..')) return null;
  if (!MEDIA_EXT_RE.test(clean)) return null;
  const kind = kindForExtension(clean);
  if (!kind) return null;
  return { url: mediaUrlFor(clean), name: clean.split('/').at(-1) || clean, kind };
}

/** 从正文里提取可展示的媒体产物（裸 outputs/ 路径、/api/media/ 链接、#/outputs/ 锚点）。 */
export function extractDeliverableArtifacts(markdown: string): DeliverableArtifact[] {
  const found = new Map<string, DeliverableArtifact>();
  const add = (artifact: DeliverableArtifact | null) => {
    if (artifact && !found.has(artifact.url)) found.set(artifact.url, artifact);
  };
  for (const match of markdown.matchAll(OUTPUT_PATH_RE)) add(artifactOf(`outputs/${match[1]}`));
  for (const match of markdown.matchAll(LINK_TARGET_RE)) {
    const target = match[1].replace(/^<|>$/g, '');
    let rel = '';
    try {
      if (target.startsWith('/api/media/')) rel = decodeURIComponent(target.slice('/api/media/'.length).split(/[?#]/)[0]);
      else if (target.startsWith('#/outputs/')) rel = decodeURIComponent(target.slice('#/outputs/'.length).split(/[?#]/)[0]);
    } catch {
      rel = '';
    }
    if (rel) add(artifactOf(rel));
  }
  return [...found.values()];
}

/** 正文里第一个产物路径（相对 outputs/），用于「已保存到内容库」。 */
export function firstOutputPath(markdown: string): string | undefined {
  for (const match of markdown.matchAll(OUTPUT_PATH_RE)) {
    const rel = match[1].replace(/^outputs\//, '').replace(/[.,;:!?]+$/, '').replace(/\/+$/, '');
    if (rel && !rel.split('/').some((part) => part === '..')) return rel;
  }
  for (const match of markdown.matchAll(LINK_TARGET_RE)) {
    const target = match[1].replace(/^<|>$/g, '');
    try {
      if (target.startsWith('/api/media/')) return decodeURIComponent(target.slice('/api/media/'.length).split(/[?#]/)[0]);
      if (target.startsWith('#/outputs/')) return decodeURIComponent(target.slice('#/outputs/'.length).split(/[?#]/)[0]);
    } catch {
      /* ignore malformed link */
    }
  }
  return undefined;
}

export function extractTags(markdown: string): string[] {
  const tags: string[] = [];
  const seen = new Set<string>();
  for (const match of markdown.matchAll(/(?:^|\s)#([^\s#，,。、]{1,24})/g)) {
    const tag = match[1].trim();
    if (tag && !seen.has(tag)) {
      seen.add(tag);
      tags.push(tag);
    }
  }
  return tags.slice(0, 12);
}

const PLATFORM_HINTS: [RegExp, string][] = [
  [/小红书/, '小红书'],
  [/抖音/, '抖音'],
  [/快手/, '快手'],
  [/视频号/, '视频号'],
  [/公众号/, '公众号'],
  [/知乎/, '知乎'],
  [/哔哩哔哩|B站/i, 'B站'],
  [/今日头条|头条号/, '今日头条'],
  [/掘金/, '掘金'],
  [/推特|Twitter|\bX\b/, '推特 X'],
];

export function guessPlatform(text: string): string | undefined {
  for (const [pattern, label] of PLATFORM_HINTS) {
    if (pattern.test(text)) return label;
  }
  return undefined;
}

export function platformKeyFromLabel(label: string | undefined): string | undefined {
  if (!label) return undefined;
  const map: Record<string, string> = {
    小红书: 'xiaohongshu', 抖音: 'douyin', 快手: 'kuaishou', 视频号: 'weixin-channels',
    知乎: 'zhihu', 掘金: 'juejin', B站: 'bilibili', 今日头条: 'toutiao',
    公众号: 'wechat-oa', '推特 X': 'twitter-x',
  };
  if (map[label]) return map[label];
  const found = PLATFORM_HINTS.find(([pattern]) => pattern.test(label));
  return found ? map[found[1]] : undefined;
}

export function platformLabelFromKey(key: string): string {
  const map: Record<string, string> = {
    xiaohongshu: '小红书', douyin: '抖音', kuaishou: '快手', 'weixin-channels': '视频号',
    zhihu: '知乎', juejin: '掘金', bilibili: 'B站', toutiao: '今日头条',
    'wechat-oa': '公众号', 'twitter-x': '推特 X',
  };
  return map[key] || key;
}

const KIND_SET = new Set<DeliverableKind>(['xhs-note', 'article', 'video', 'cards', 'poster', 'audio', 'script', 'text']);

export function inferKind(text: string, platform?: string): DeliverableKind {
  if (/口播|脚本/.test(text)) return 'script';
  if (/卡片/.test(text)) return 'cards';
  if (/海报/.test(text)) return 'poster';
  if (/视频/.test(text)) return 'video';
  if (/播客|音频|配音/.test(text)) return 'audio';
  if (platform === '小红书' || /小红书/.test(text)) return 'xhs-note';
  if (platform === '公众号' || /公众号|知乎|长文|文章/.test(text)) return 'article';
  return 'text';
}

export function pickTitle(meta: OutputMeta | undefined, markdown: string): string {
  const fromMeta = (meta?.title || '').trim();
  if (fromMeta) return fromMeta;
  const heading = markdown.match(/^#{1,2}\s+(.+)$/m);
  if (heading && heading[1].trim()) return heading[1].trim().slice(0, 40);
  const firstLine = markdown.split(/\r?\n/).map((line) => line.replace(/^[#>*\-\s]+/, '').trim()).find(Boolean);
  return (firstLine || '未命名内容').slice(0, 24);
}

function topSegment(relPath: string): string {
  const clean = relPath.replace(/^outputs\//, '').replace(/\/+$/, '');
  const parts = clean.split('/');
  return parts.length > 1 ? parts[0] : clean;
}

function matchOutputNode(outputs: OutputNode[], relPath: string | undefined): OutputNode | undefined {
  if (!relPath) return undefined;
  const first = topSegment(relPath);
  return outputs.find((node) => node.name === first || node.path === first || node.path === relPath);
}

export interface DeriveOptions {
  /** 第一条内容向导发起的会话：即使没有文件产物也按纯文字成品卡渲染。 */
  forceText?: boolean;
  /** 向导里用户选择的平台（label）。 */
  platform?: string;
}

/**
 * 判定并推导成品卡视图模型；不满足成品条件时返回 null（按普通气泡渲染）。
 */
export function deriveDeliverableCard(
  message: ChatMessage,
  outputs: OutputNode[],
  options: DeriveOptions = {},
): DeliverableCardModel | null {
  if (message.role !== 'assistant') return null;
  const body = (message.content || '').trim();
  if (!body) return null;
  const artifacts = extractDeliverableArtifacts(body);
  const path = firstOutputPath(body);
  const signal = Boolean(path) || artifacts.length > 0;
  if (!signal && !options.forceText) return null;

  const project = matchOutputNode(outputs, path);
  const meta = project?.meta;
  const platform = (meta?.platform || '').trim() || options.platform || guessPlatform(body);
  const metaKind = meta?.kind && KIND_SET.has(meta.kind as DeliverableKind) ? (meta.kind as DeliverableKind) : undefined;
  const kind = metaKind || inferKind(body, platform);
  const tags = meta?.tags && meta.tags.length ? meta.tags.slice(0, 12) : extractTags(body);
  const outputPath = project ? (project.path || project.name) : (path ? topSegment(path) : undefined);
  return {
    kind,
    ...(platform ? { platform } : {}),
    title: pickTitle(meta, body),
    bodyMarkdown: message.content,
    tags,
    artifacts,
    ...(outputPath ? { outputPath } : {}),
    saved: Boolean(outputPath),
  };
}

/** 展开判定：正文超过 6 行或 280 字时默认折叠。 */
export function shouldCollapseBody(bodyMarkdown: string): boolean {
  const text = bodyMarkdown.trim();
  if (!text) return false;
  return text.split(/\r?\n/).length > 6 || text.length > 280;
}
