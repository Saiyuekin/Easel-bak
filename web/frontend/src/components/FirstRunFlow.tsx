import { useEffect, useMemo, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import {
  buildProfile, fetchTrends, profileBuildStatus,
} from '../lib/api';
import { deriveReadiness, nextStageAfterWelcome, stageAfterReadiness } from '../lib/firstRun';
import type { FirstRunStage, FirstRunState, Readiness, WelcomeChoice } from '../lib/firstRun';
import {
  QUICKSTART_PLATFORMS, loadQuickStartDraft, platformLabel, saveQuickStartDraft,
} from '../lib/quickstart';

interface FirstRunFlowProps {
  state: FirstRunState;
  gatewayStatus: string;
  apiDirect: boolean;
  modelConfigured: boolean | null;
  hasPersona: boolean;
  readinessError?: boolean;
  onStateChange: (patch: Partial<FirstRunState>) => void;
  onClose: () => void;
  onOpenSettings: () => void;
  onRefreshStatus: () => void;
  onProfileBuilt: (name: string) => void;
  onOpenFullWizard: () => void;
  onStartQuickStart: (platformId: string, platformLabelText: string, topic: string) => void;
}

const STAGE_FOR_FLOW: FirstRunStage[] = ['welcome', 'readiness', 'persona', 'quickstart'];
const READINESS_COPY: Record<Readiness, { title: string; body: string; primary: string; secondary?: string }> = {
  checking: { title: '正在检查环境…', body: '稍等一下，正在确认引擎与模型连接。', primary: '' },
  ready: { title: '一切就绪，开始吧', body: '引擎与模型连接已检查通过。', primary: '开始创作 →' },
  need_engine: { title: '还差一个执行引擎', body: 'Easel 需要先装好并选择一个执行引擎（如 DeepSeek Harness），或切换到仅聊天模式并填写 API Key。', primary: '去设置', secondary: '重新检查' },
  need_key: { title: '只差一个 API Key', body: '当前是仅聊天模式，填写模型 API Key 后就能开始对话。', primary: '填写 Key', secondary: '重新检查' },
  unverified: { title: '引擎已安装，发送第一条消息会自动验证', body: '连接看起来正常；如果模型配置有误，第一条消息会提示你如何修正。', primary: '继续 →', secondary: '重新检查' },
  error: { title: '暂时连不上 Easel 服务', body: '请确认 Easel Web 正在运行，然后重试。', primary: '重试', secondary: '去设置' },
};

function StageShell({ label, children, onClose }: { label: string; children: ReactNode; onClose: () => void }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') { event.stopPropagation(); onClose(); }
    };
    window.addEventListener('keydown', onKey);
    ref.current?.focus();
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);
  return (
    <div className="overlay fr-overlay">
      <div className="modal fr-modal" role="dialog" aria-modal="true" aria-label={label} tabIndex={-1} ref={ref}>
        {children}
      </div>
    </div>
  );
}

/** 首次引导 F1–F4（F5 完成提示条在 App 的对话页顶部渲染）。 */
export default function FirstRunFlow({
  state, gatewayStatus, apiDirect, modelConfigured, hasPersona, readinessError,
  onStateChange, onClose, onOpenSettings, onRefreshStatus, onProfileBuilt, onOpenFullWizard, onStartQuickStart,
}: FirstRunFlowProps) {
  const stage = state.stage;
  if (!STAGE_FOR_FLOW.includes(stage)) return null;

  // ---------- F1 欢迎 ----------
  if (stage === 'welcome') {
    const choose = (choice: WelcomeChoice) => {
      if (choice === 'skip') { onClose(); return; }
      if (choice === 'persona') { onStateChange({ stage: 'persona' }); return; }
      const readiness = deriveReadiness(
        { gateway: gatewayStatus === 'connected', transport: apiDirect ? 'api' : 'engine' },
        { modelConfigured: modelConfigured ?? undefined },
        readinessError,
      );
      if (readiness === 'need_engine' || readiness === 'need_key' || readiness === 'error') {
        onStateChange({ stage: 'readiness' });
        return;
      }
      const next = nextStageAfterWelcome('quickstart', hasPersona);
      onStateChange({ stage: next });
    };
    return (
      <StageShell label="欢迎使用 Easel" onClose={onClose}>
        <div className="fr-welcome">
          <div className="fr-logo" aria-hidden="true">
            <img src="./static/easel-icon-transparent.png" alt="" />
          </div>
          <h2>欢迎使用 Easel 👋</h2>
          <p className="fr-sub">不用学教程，跟着做，5 分钟拿到第一条成品</p>
          <button type="button" className="fr-choice fr-choice-primary" onClick={() => choose('quickstart')}>
            <span className="fr-choice-main">✨ 带我做第一条内容（推荐）</span>
            <span className="fr-choice-sub">选平台 → 说个主题 → 拿到标题 / 正文 / 配图</span>
            <span className="fr-choice-cta">开始 →</span>
          </button>
          <button type="button" className="fr-choice" onClick={() => choose('persona')}>
            <span className="fr-choice-main">👤 先花 3 分钟建个账号画像</span>
            <span className="fr-choice-sub">只问 3 个问题，之后的内容会更像你</span>
            <span className="fr-choice-cta">建画像 →</span>
          </button>
          <button type="button" className="wb-link-btn fr-skip" onClick={() => choose('skip')}>我先随便看看，直接进工作台 →</button>
          <p className="fr-foot">都可以跳过；随时点右上角「?」重看引导</p>
        </div>
      </StageShell>
    );
  }

  // ---------- F2 准备就绪 ----------
  if (stage === 'readiness') {
    const readiness = deriveReadiness(
      { gateway: gatewayStatus === 'connected', transport: apiDirect ? 'api' : 'engine' },
      { modelConfigured: modelConfigured ?? undefined },
      readinessError,
    );
    const copy = READINESS_COPY[readiness];
    const next = () => {
      if (readiness === 'need_engine' || readiness === 'need_key' || readiness === 'error') {
        if (readiness === 'error') onRefreshStatus();
        else onOpenSettings();
        return;
      }
      onStateChange({ stage: stageAfterReadiness(hasPersona) });
    };
    return (
      <StageShell label="准备就绪" onClose={onClose}>
        <div className="fr-readiness">
          <h2>开始前，先确认两件事</h2>
          <div className="fr-ready-rows">
            <div className="fr-ready-row">
              <span className={`fr-dot${gatewayStatus === 'connected' ? ' ok' : ''}`} aria-hidden="true" />
              <div><b>① 执行引擎</b><small>{apiDirect ? '仅聊天模式' : 'DeepSeek Harness'}{gatewayStatus === 'connected' ? ' · 已就绪 ✓' : ''}</small></div>
            </div>
            <div className="fr-ready-row">
              <span className={`fr-dot${(modelConfigured !== false && readiness !== 'need_key') ? ' ok' : ''}`} aria-hidden="true" />
              <div><b>② 模型连接</b><small>{readiness === 'need_key' ? '还未填写 API Key' : readiness === 'unverified' ? '已连接，首条消息会自动验证' : '已就绪'}</small></div>
            </div>
          </div>
          <div className={`fr-ready-status fr-ready-${readiness}`} role="status">
            <strong>{copy.title}</strong>
            <p>{copy.body}</p>
          </div>
          {readiness === 'need_key' || readiness === 'need_engine' ? (
            <p className="fr-ready-help">「填一次就好，填好后会自动测试」；也可以切到「仅聊天模式」只填一个 API Key。</p>
          ) : null}
          <div className="fr-ready-actions">
            <button type="button" className="btn" onClick={onRefreshStatus}>重新检查</button>
            {readiness === 'checking' ? null : (
              <button type="button" className="btn btn-primary" onClick={next} disabled={!copy.primary}>
                {readiness === 'ready' || readiness === 'unverified' ? '继续 →' : copy.primary}
              </button>
            )}
          </div>
          <button type="button" className="wb-link-btn fr-skip" onClick={onClose}>先跳过，直接进工作台</button>
        </div>
      </StageShell>
    );
  }

  // ---------- F3 三问画像 ----------
  if (stage === 'persona') {
    return (
      <QuickPersonaCard
        onBuilt={onProfileBuilt}
        onSkip={() => onStateChange({ personaSkipped: true, stage: 'quickstart' })}
        onMore={onOpenFullWizard}
        onClose={onClose}
      />
    );
  }

  // ---------- F4 第一条内容向导 ----------
  return (
    <QuickStartWizard
      onStart={onStartQuickStart}
      onClose={onClose}
      onBack={() => onStateChange({ stage: 'welcome' })}
    />
  );
}

// ---------------------------------------------------------------- F3

const PERSONA_STYLES = ['亲切日常', '干货实用', '轻松幽默', '专业严谨', '还没想好，帮我推荐'];
const PERSONA_PLATFORMS = ['小红书', '抖音', '公众号', 'B站', '视频号'];

function QuickPersonaCard({
  onBuilt, onSkip, onMore, onClose,
}: { onBuilt: (name: string) => void; onSkip: () => void; onMore: () => void; onClose: () => void }) {
  const [name, setName] = useState('');
  const [platforms, setPlatforms] = useState<string[]>(['小红书']);
  const [tone, setTone] = useState('亲切日常');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');
  const [baselineReady, setBaselineReady] = useState(false);
  const aliveRef = useRef(true);
  useEffect(() => {
    aliveRef.current = true;
    return () => { aliveRef.current = false; };
  }, []);

  const togglePlatform = (item: string) => {
    setPlatforms((prev) => (prev.includes(item) ? prev.filter((value) => value !== item) : [...prev, item]));
  };

  const submit = async () => {
    const clean = name.trim();
    if (!clean || submitting) return;
    setSubmitting(true);
    setError('');
    try {
      await buildProfile(clean, {
        platforms,
        tone: tone === '还没想好，帮我推荐' ? '' : tone,
        direction: clean,
      });
      setBaselineReady(true);
      onBuilt(clean);
      // 后台 AI 增强不阻塞用户；轮询只是为了让状态页后续能显示完成度。
      void profileBuildStatus(clean).catch(() => {});
    } catch (err) {
      if (aliveRef.current) setError(err instanceof Error ? err.message : '创建画像失败，请稍后重试');
    } finally {
      if (aliveRef.current) setSubmitting(false);
    }
  };

  return (
    <StageShell label="先认识你" onClose={onClose}>
      <div className="fr-persona">
        <h2>先认识你（约 1 分钟）</h2>
        <label className="fr-field">
          <span>① 你想做什么账号？</span>
          <input
            value={name}
            onChange={(event) => setName(event.target.value)}
            placeholder="例如：周末探店"
            maxLength={40}
            autoFocus
          />
        </label>
        <div className="fr-chip-row">
          {['美食探店', '职场干货', 'AI 工具', '读书成长'].map((item) => (
            <button key={item} type="button" className="fr-chip" onClick={() => setName(item)}>{item}</button>
          ))}
        </div>
        <div className="fr-field">
          <span>② 主要发哪些平台？（可多选）</span>
          <div className="fr-chip-row">
            {PERSONA_PLATFORMS.map((item) => (
              <button
                key={item}
                type="button"
                className={`fr-chip${platforms.includes(item) ? ' active' : ''}`}
                aria-pressed={platforms.includes(item)}
                onClick={() => togglePlatform(item)}
              >
                {item}
              </button>
            ))}
          </div>
        </div>
        <div className="fr-field">
          <span>③ 想要什么风格？</span>
          <div className="fr-chip-row">
            {PERSONA_STYLES.map((item) => (
              <button
                key={item}
                type="button"
                className={`fr-chip${tone === item ? ' active' : ''}`}
                aria-pressed={tone === item}
                onClick={() => setTone(item)}
              >
                {item}
              </button>
            ))}
          </div>
        </div>
        <button type="button" className="wb-link-btn" onClick={onMore}>补充更多（可选，打开完整画像向导）</button>
        {baselineReady && <p className="fr-ok">画像已创建 ✓，AI 正在后台补充细节，可以继续下一步。</p>}
        {error && <div className="fr-error" role="alert">{error}</div>}
        <div className="fr-persona-actions">
          <button type="button" className="wb-link-btn muted" onClick={onSkip}>跳过，先用通用模式</button>
          <button type="button" className="btn btn-primary" onClick={() => { void submit(); }} disabled={!name.trim() || submitting}>
            {submitting ? '正在生成…' : '生成画像 →'}
          </button>
        </div>
      </div>
    </StageShell>
  );
}

// ---------------------------------------------------------------- F4

function QuickStartWizard({
  onStart, onClose, onBack,
}: {
  onStart: (platformId: string, platformLabelText: string, topic: string) => void;
  onClose: () => void;
  onBack: () => void;
}) {
  const draft0 = useMemo(() => loadQuickStartDraft(), []);
  const [platformId, setPlatformId] = useState(draft0.platform || 'xiaohongshu');
  const [topic, setTopic] = useState(draft0.topic || '');
  const [hot, setHot] = useState<string[]>([]);

  useEffect(() => {
    let active = true;
    fetchTrends(undefined, 3)
      .then((data) => {
        if (!active) return;
        const titles: string[] = [];
        for (const group of data.trends || []) {
          for (const item of group.items || []) {
            if (item.title && !titles.includes(item.title)) titles.push(item.title);
            if (titles.length >= 3) break;
          }
          if (titles.length >= 3) break;
        }
        setHot(titles);
      })
      .catch(() => { /* 热点未加载时不显示这一行 */ });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    saveQuickStartDraft({ platform: platformId, topic });
  }, [platformId, topic]);

  const label = platformLabel(platformId);
  const canStart = !topic.trim() || topic.trim().length <= 120;

  return (
    <StageShell label="做第一条内容" onClose={onClose}>
      <div className="fr-quickstart">
        <h2>做第一条内容</h2>
        <div className="fr-field">
          <span>1 做哪个平台？</span>
          <div className="fr-chip-row">
            {QUICKSTART_PLATFORMS.map((item) => (
              <button
                key={item.id}
                type="button"
                className={`fr-chip${platformId === item.id ? ' active' : ''}`}
                aria-pressed={platformId === item.id}
                onClick={() => setPlatformId(item.id)}
              >
                {item.label}
              </button>
            ))}
          </div>
        </div>
        <label className="fr-field">
          <span>2 想做什么主题？</span>
          <input
            value={topic}
            onChange={(event) => setTopic(event.target.value)}
            placeholder="例如：周末探店｜老城区的 3 家宝藏小店"
            maxLength={120}
          />
          <small>没想法也可以留空，Easel 会先问你 1-2 个问题</small>
        </label>
        {hot.length > 0 && (
          <div className="fr-hot">
            <span>从热点挑：</span>
            {hot.map((title) => (
              <button key={title} type="button" className="fr-chip" onClick={() => setTopic(title)}>{title}</button>
            ))}
          </div>
        )}
        <p className="fr-produce">会产出：标题 ×3 · 正文 · 话题标签 · 配图建议</p>
        {!canStart && <div className="fr-error" role="alert">主题太长啦，请控制在 120 字以内</div>}
        <div className="fr-persona-actions">
          <button type="button" className="wb-link-btn muted" onClick={onBack}>上一步</button>
          <span className="fr-spacer" />
          <button type="button" className="btn" onClick={onClose}>取消</button>
          <button
            type="button"
            className="btn btn-primary"
            disabled={!canStart}
            onClick={() => onStart(platformId, label, topic.trim())}
          >
            开始创作 →
          </button>
        </div>
        <p className="fr-foot">第一条内容会按你选的平台自动起草；完成后可以排期或去发布。</p>
      </div>
    </StageShell>
  );
}

