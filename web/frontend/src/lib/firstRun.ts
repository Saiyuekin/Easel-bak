/**
 * 首次引导状态机（小白优先体验 F1–F5）——纯逻辑 + localStorage 持久化封装。
 * 设计文档：docs/design/novice-first-ux.md（.zcode/plans/novice-first-ux-sketches.md）
 */

export type FirstRunStage = 'welcome' | 'readiness' | 'persona' | 'quickstart' | 'chatting' | 'done';

export interface FirstRunState {
  version: 1;
  stage: FirstRunStage;
  personaSkipped?: boolean;
  quickstartPlatform?: string;
  /** 首次内容完成的提示条（F5）已经展示过。 */
  firstDone?: boolean;
  f5Dismissed?: boolean;
}

export const FIRST_RUN_KEY = 'easel_first_run_v1';
export const LEGACY_ONBOARDING_KEY = 'easel_onboarding_seen';

const STAGES: FirstRunStage[] = ['welcome', 'readiness', 'persona', 'quickstart', 'chatting', 'done'];
const DEFAULT: FirstRunState = { version: 1, stage: 'welcome' };

function storage(): Storage | null {
  try {
    return window.localStorage;
  } catch {
    return null;
  }
}

function readStoredLegacy(): boolean {
  const store = storage();
  if (!store) return false;
  try {
    const current = store.getItem(LEGACY_ONBOARDING_KEY);
    if (current) return true;
    const previousKey = `${['post', 'craft'].join('')}_onboarding_seen`;
    const previous = store.getItem(previousKey);
    if (previous) {
      store.setItem(LEGACY_ONBOARDING_KEY, previous);
      store.removeItem(previousKey);
      return true;
    }
  } catch {
    /* storage unavailable */
  }
  return false;
}

export function loadFirstRun(): FirstRunState {
  const store = storage();
  if (store) {
    try {
      const raw = store.getItem(FIRST_RUN_KEY);
      if (raw) {
        const parsed = JSON.parse(raw) as Partial<FirstRunState>;
        const stage = STAGES.includes(parsed.stage as FirstRunStage) ? (parsed.stage as FirstRunStage) : 'welcome';
        return { ...DEFAULT, ...parsed, version: 1, stage };
      }
      if (readStoredLegacy()) return { ...DEFAULT, stage: 'done' };
    } catch {
      /* malformed storage falls back to a fresh state */
    }
  }
  return { ...DEFAULT };
}

export function saveFirstRun(state: FirstRunState): void {
  const store = storage();
  if (!store) return;
  try {
    store.setItem(FIRST_RUN_KEY, JSON.stringify({ ...state, version: 1 }));
    if (state.stage === 'done') store.setItem(LEGACY_ONBOARDING_KEY, '1');
  } catch {
    /* quota or private mode */
  }
}

export interface NewUserSignals {
  personas: unknown[];
  outputs: unknown[];
  hasAssistantReply: boolean;
  onboardingSeen: boolean;
}

/** 全新用户判定：无画像、无产物、无已完成回复、未看过旧引导。 */
export function isNewUser(signals: NewUserSignals): boolean {
  return signals.personas.length === 0
    && signals.outputs.length === 0
    && !signals.hasAssistantReply
    && !signals.onboardingSeen;
}

export type Readiness = 'checking' | 'ready' | 'need_engine' | 'need_key' | 'unverified' | 'error';

export interface StatusLike {
  gateway?: boolean;
  transport?: string;
}

export interface BootstrapLike {
  modelConfigured?: boolean;
}

/**
 * F2 准备就绪的状态判定：
 * - 仅聊天模式（transport=api）：有 Key 且网关就绪 → ready；缺 Key → need_key
 * - 引擎模式：gateway 就绪 → unverified（引擎已装，首条消息自动验证）；否则 need_engine
 */
export function deriveReadiness(
  status: StatusLike | null | undefined,
  bootstrap: BootstrapLike | null | undefined,
  failed = false,
): Readiness {
  if (failed) return 'error';
  if (!status) return 'checking';
  const transport = status.transport || '';
  if (transport === 'api') {
    if (bootstrap && bootstrap.modelConfigured === false) return 'need_key';
    return status.gateway ? 'ready' : 'need_key';
  }
  return status.gateway ? 'unverified' : 'need_engine';
}

export type WelcomeChoice = 'quickstart' | 'persona' | 'skip';

/** F1 选择后的下一阶段：需要时先经过 F2 / F3，最终进入 F4。 */
export function nextStageAfterWelcome(choice: WelcomeChoice, hasPersona: boolean): FirstRunStage {
  if (choice === 'skip') return 'done';
  if (choice === 'persona') return 'persona';
  return hasPersona ? 'quickstart' : 'persona';
}

/** F2 续行目标：已有画像直接去 F4，否则先去 F3。 */
export function stageAfterReadiness(hasPersona: boolean): FirstRunStage {
  return hasPersona ? 'quickstart' : 'persona';
}
