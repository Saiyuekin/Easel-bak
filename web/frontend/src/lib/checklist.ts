/**
 * 新手任务清单（Newbie checklist）的纯逻辑：步骤定义、完成判定、sticky/跳过/毕业。
 * 设计文档：docs/design/novice-first-ux.md §2
 */
import type { AccountItem, OutputNode, ScheduleItem } from './api';

export type ChecklistId = 'ready' | 'persona' | 'first' | 'media' | 'schedule' | 'account';

export const CHECKLIST_IDS: ChecklistId[] = ['ready', 'persona', 'first', 'media', 'schedule', 'account'];

export interface ChecklistStepDef {
  id: ChecklistId;
  title: string;
  desc: string;
  optional?: boolean;
}

export const CHECKLIST_DEFS: ChecklistStepDef[] = [
  { id: 'ready', title: '让 Easel 准备就绪', desc: '引擎和模型连接已检查通过' },
  { id: 'persona', title: '建立账号画像', desc: '只问 3 个问题，之后内容更像你', optional: true },
  { id: 'first', title: '做出第一条内容', desc: '直接告诉 Easel 你想做什么' },
  { id: 'media', title: '给它配上图 / 素材', desc: '生成封面或配图，内容更完整' },
  { id: 'schedule', title: '排进内容日历', desc: '定个时间，到点提醒你发' },
  { id: 'account', title: '登录一个发布账号', desc: '可选，想直接发布时再做', optional: true },
];

export const CHECKLIST_CTA: Record<ChecklistId, string> = {
  ready: '检查环境',
  persona: '3 分钟建画像',
  first: '开始创作',
  media: '去配图',
  schedule: '去排期',
  account: '去登录',
};

export const CHECKLIST_KEY = 'easel_checklist_v1';
export const GRADUATION_OUTPUTS_THRESHOLD = 3;

export interface ChecklistState {
  skipped: ChecklistId[];
  dismissed: boolean;
  collapsed: boolean;
  sticky: ChecklistId[];
  graduated: boolean;
}

export const DEFAULT_CHECKLIST_STATE: ChecklistState = {
  skipped: [],
  dismissed: false,
  collapsed: false,
  sticky: [],
  graduated: false,
};

function validIds(value: unknown): ChecklistId[] {
  if (!Array.isArray(value)) return [];
  return CHECKLIST_IDS.filter((id) => value.includes(id));
}

export function loadChecklist(): ChecklistState {
  try {
    const raw = window.localStorage.getItem(CHECKLIST_KEY);
    if (!raw) return { ...DEFAULT_CHECKLIST_STATE };
    const parsed = JSON.parse(raw) as Partial<ChecklistState>;
    return {
      skipped: validIds(parsed.skipped),
      sticky: validIds(parsed.sticky),
      dismissed: parsed.dismissed === true,
      collapsed: parsed.collapsed === true,
      graduated: parsed.graduated === true,
    };
  } catch {
    return { ...DEFAULT_CHECKLIST_STATE };
  }
}

export function saveChecklist(state: ChecklistState): void {
  try {
    window.localStorage.setItem(CHECKLIST_KEY, JSON.stringify(state));
  } catch {
    /* quota */
  }
}

const MEDIA_EXT_RE = /\.(png|jpe?g|gif|webp|svg|avif|bmp|ico|mp4|webm|mov|m4v|mp3|wav|ogg|m4a|flac)$/i;
const MEDIA_META_KINDS = new Set(['xhs-note', 'cards', 'poster', 'video', 'audio']);

export function hasMediaNode(node: OutputNode): boolean {
  if (node.type === 'file') {
    return node.kind === 'image' || node.kind === 'video' || node.kind === 'audio' || MEDIA_EXT_RE.test(node.name);
  }
  const deliverables = [...(node.meta?.deliverables || []), ...(node.meta?.deliverablePaths || [])];
  if (node.meta?.kind && MEDIA_META_KINDS.has(node.meta.kind)) return true;
  if (deliverables.length > 0) return true;
  if ((node.children || []).some(hasMediaNode)) return true;
  return deliverables.some((name) => MEDIA_EXT_RE.test(name));
}

export interface ChecklistInput {
  gateway: boolean;
  transport?: string;
  modelConfigured?: boolean | null;
  personasCount: number;
  personaSkipped?: boolean;
  outputs: OutputNode[];
  hasReply: boolean;
  schedule: ScheduleItem[];
  accounts: AccountItem[];
  apiDirect: boolean;
}

export function deriveChecklistDone(input: ChecklistInput): Record<ChecklistId, boolean> {
  const apiMode = input.apiDirect || input.transport === 'api';
  const ready = apiMode
    ? input.gateway && input.modelConfigured !== false
    : input.gateway;
  const first = apiMode ? input.hasReply : input.outputs.length > 0;
  return {
    ready,
    persona: input.personasCount > 0 || Boolean(input.personaSkipped),
    first,
    media: input.outputs.some(hasMediaNode),
    schedule: input.schedule.some((item) => (item.kind || 'content') !== 'event'),
    account: input.accounts.some((account) => account.loggedIn),
  };
}

export interface ChecklistStep extends ChecklistStepDef {
  done: boolean;
  skipped: boolean;
  current: boolean;
}

export function buildChecklistSteps(input: ChecklistInput, state: ChecklistState): ChecklistStep[] {
  const derived = deriveChecklistDone(input);
  const apiMode = input.apiDirect || input.transport === 'api';
  const base = CHECKLIST_DEFS
    .filter((def) => !(apiMode && def.id === 'media'))
    .map((def) => {
      const title = apiMode && def.id === 'first' ? '完成第一次对话' : def.title;
      const derivedDone = Boolean(derived[def.id] || state.sticky.includes(def.id));
      const skipped = Boolean(def.optional && state.skipped.includes(def.id) && !derivedDone);
      return { ...def, title, done: derivedDone || skipped, skipped };
    });
  const firstPending = base.find((step) => !step.done);
  return base.map((step) => ({ ...step, current: !!firstPending && step.id === firstPending.id }));
}

export function nextSticky(done: Record<ChecklistId, boolean>, state: ChecklistState): ChecklistId[] {
  const add = CHECKLIST_IDS.filter((id) => done[id] && !state.sticky.includes(id));
  return add.length ? [...state.sticky, ...add] : state.sticky;
}

export type ChecklistVisibility = 'hidden' | 'completed' | 'visible';

/** 清单是否展示：老用户（outputs≥3）、已关闭或已毕业不展示；全部完成为完成态。 */
export function checklistVisibility(input: ChecklistInput, state: ChecklistState): ChecklistVisibility {
  if (state.dismissed || state.graduated) return 'hidden';
  if (input.outputs.length >= GRADUATION_OUTPUTS_THRESHOLD) return 'hidden';
  const steps = buildChecklistSteps(input, state);
  if (!steps.length) return 'hidden';
  return steps.every((step) => step.done) ? 'completed' : 'visible';
}
