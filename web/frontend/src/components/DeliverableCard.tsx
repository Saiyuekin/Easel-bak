import { useEffect, useMemo, useRef, useState } from 'react';
import ArtifactGallery from './ArtifactGallery';
import { renderMarkdown } from '../lib/sanitize';
import { externalizeMediaLinks, linkifyOutputs } from '../lib/linkifyOutputs';
import { FEEDBACK_CHIPS, buildFollowUpPrompt } from '../lib/followUp';
import { platformKeyFromLabel, shouldCollapseBody } from '../lib/deliverable';
import type { DeliverableCardModel, DeliverableKind } from '../lib/deliverable';
import { createSchedule } from '../lib/api';
import { loadPublishDraft, savePublishDraft } from '../lib/store';
import type { Page } from './Sidebar';

const KIND_LABEL: Record<DeliverableKind, string> = {
  'xhs-note': '小红书图文',
  article: '文章',
  video: '视频',
  cards: '卡片',
  poster: '海报',
  audio: '音频',
  script: '脚本',
  text: '内容',
};

const PLATFORM_PICKER = ['小红书', '抖音', '公众号', '知乎', 'B站'];

function localDate(offsetDays = 0): string {
  const date = new Date();
  date.setDate(date.getDate() + offsetDays);
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`;
}

export interface DeliverableCardProps {
  card: DeliverableCardModel;
  /** 最新一张成品卡默认展开；历史卡片收成一行摘要。 */
  latest: boolean;
  apiDirect: boolean;
  busy?: boolean;
  onFollowUp: (prompt: string) => void;
  onNavigate: (page: Page) => void;
  onOpenOutput: (path: string) => void;
}

/** 对话里的「成品卡」（设计文档 §3）：折叠预览 + 复制/换一版/存日历/去发布/反馈 chips。 */
export default function DeliverableCard({
  card, latest, apiDirect, busy, onFollowUp, onNavigate, onOpenOutput,
}: DeliverableCardProps) {
  const [expanded, setExpanded] = useState(false);
  const [compactOpen, setCompactOpen] = useState(false);
  const [copied, setCopied] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const [platformPicker, setPlatformPicker] = useState(false);
  const [toast, setToast] = useState('');
  const [sheetOpen, setSheetOpen] = useState(false);
  const [schedTitle, setSchedTitle] = useState(card.title);
  const [schedPlatform, setSchedPlatform] = useState(card.platform || '小红书');
  const [schedDate, setSchedDate] = useState(localDate(1));
  const [schedTime, setSchedTime] = useState('20:00');
  const [schedSaving, setSchedSaving] = useState(false);
  const [schedError, setSchedError] = useState('');
  const [scheduled, setScheduled] = useState<string | null>(null);
  const sheetTrigger = useRef<HTMLButtonElement>(null);
  const toastTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const collapsible = useMemo(() => shouldCollapseBody(card.bodyMarkdown), [card.bodyMarkdown]);
  const html = useMemo(
    () => externalizeMediaLinks(renderMarkdown(linkifyOutputs(card.bodyMarkdown))),
    [card.bodyMarkdown],
  );

  useEffect(() => () => { if (toastTimer.current) clearTimeout(toastTimer.current); }, []);

  useEffect(() => {
    if (!sheetOpen) return undefined;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.stopPropagation();
        setSheetOpen(false);
        sheetTrigger.current?.focus();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [sheetOpen]);

  const flashToast = (text: string) => {
    setToast(text);
    if (toastTimer.current) clearTimeout(toastTimer.current);
    toastTimer.current = setTimeout(() => setToast(''), 2600);
  };

  const copyBody = () => {
    void navigator.clipboard?.writeText(card.bodyMarkdown);
    setCopied(true);
    setTimeout(() => setCopied(false), 1200);
  };

  const followUp = (prompt: string) => {
    if (busy) return;
    onFollowUp(prompt);
  };

  if (!latest && !compactOpen) {
    return (
      <article className="deliverable-summary" aria-label="成品卡片">
        <span className="deliverable-badge">✨ 成品</span>
        <span className="deliverable-summary-title">{card.title}</span>
        <button type="button" className="wb-link-btn" onClick={() => setCompactOpen(true)}>展开</button>
        <button type="button" className="wb-link-btn" onClick={copyBody}>{copied ? '已复制' : '复制'}</button>
      </article>
    );
  }

  const openSchedule = () => {
    setSchedError('');
    setSheetOpen(true);
  };

  const submitSchedule = async () => {
    if (schedSaving) return;
    if (!schedTitle.trim()) {
      setSchedError('标题不能为空');
      return;
    }
    setSchedSaving(true);
    setSchedError('');
    try {
      await createSchedule({
        title: schedTitle.trim(),
        date: schedDate,
        time: schedTime,
        platform: schedPlatform,
        status: 'scheduled',
        note: card.outputPath ? `产出：${card.outputPath}` : '',
        kind: 'content',
        source: 'chat',
      });
      setScheduled(`${schedDate} ${schedTime}`.trim());
      setSheetOpen(false);
      flashToast('已排进内容日历');
    } catch (error) {
      setSchedError(error instanceof Error ? error.message : '保存失败，请稍后重试');
    } finally {
      setSchedSaving(false);
    }
  };

  const goPublish = () => {
    const draft = loadPublishDraft();
    const key = platformKeyFromLabel(card.platform);
    savePublishDraft({
      ...draft,
      title: card.title,
      body: card.bodyMarkdown,
      tags: card.tags.join(', '),
      platforms: key ? [key] : draft.platforms,
      overrides: {},
    });
    flashToast('已把成品带到发布中心，检查一下再发吧');
    onNavigate('publish');
  };

  const collapsed = collapsible && !expanded;

  return (
    <article className={`deliverable-card${collapsed ? ' is-collapsed' : ''}`} aria-label="成品卡片">
      <header className="deliverable-head">
        <div className="deliverable-head-left">
          <span className="deliverable-badge">✨ 成品{card.platform ? ` · ${card.platform}` : ''}</span>
          <span className="deliverable-kind">{KIND_LABEL[card.kind] || '内容'}</span>
        </div>
        {card.saved && card.outputPath && (
          <button
            type="button"
            className="deliverable-saved"
            onClick={() => onOpenOutput(card.outputPath as string)}
            title="在内容库中打开"
          >
            已保存到内容库 →
          </button>
        )}
      </header>

      <h3 className="deliverable-title">{card.title}</h3>

      <div className={`deliverable-body-wrap${collapsed ? ' is-collapsed' : ''}`}>
        <div className="deliverable-body msg-text" dangerouslySetInnerHTML={{ __html: html }} />
        {collapsed && <div className="deliverable-fade" aria-hidden="true" />}
      </div>
      {collapsible && (
        <button
          type="button"
          className="wb-link-btn deliverable-expand"
          aria-expanded={expanded}
          onClick={() => setExpanded((value) => !value)}
        >
          {expanded ? '收起全文 ▴' : '展开全文 ▾'}
        </button>
      )}

      {card.artifacts.length > 0 && (
        <div className="deliverable-media">
          <ArtifactGallery artifacts={card.artifacts} />
        </div>
      )}

      {card.tags.length > 0 && (
        <div className="deliverable-tags">
          {card.tags.map((tag) => <span key={tag} className="deliverable-tag">#{tag}</span>)}
        </div>
      )}

      <div className="deliverable-actions">
        <button type="button" className="btn btn-sm" onClick={copyBody}>{copied ? '已复制' : '复制正文'}</button>
        <button type="button" className="btn btn-sm" disabled={busy} onClick={() => followUp(buildFollowUpPrompt('revise'))}>换一版</button>
        <button
          type="button"
          className="btn btn-sm"
          ref={sheetTrigger}
          onClick={openSchedule}
          disabled={schedSaving}
        >
          {scheduled ? `已排期 ${scheduled} ✓` : '存进日历'}
        </button>
        <button type="button" className="btn btn-sm" onClick={goPublish}>去发布</button>
        <div className="deliverable-more">
          <button
            type="button"
            className="btn btn-sm btn-ghost"
            aria-haspopup="menu"
            aria-expanded={menuOpen}
            onClick={() => setMenuOpen((value) => !value)}
          >
            ⋯ 更多
          </button>
          {menuOpen && (
            <div className="deliverable-menu" role="menu">
              <button type="button" role="menuitem" disabled={busy} onClick={() => { setMenuOpen(false); followUp(buildFollowUpPrompt('shorter')); }}>改短一点</button>
              <button type="button" role="menuitem" disabled={busy} onClick={() => setPlatformPicker((value) => !value)}>换个平台…</button>
              {platformPicker && (
                <div className="deliverable-platforms">
                  {PLATFORM_PICKER.map((platform) => (
                    <button
                      key={platform}
                      type="button"
                      disabled={busy}
                      onClick={() => { setMenuOpen(false); setPlatformPicker(false); followUp(buildFollowUpPrompt('platform', { platform })); }}
                    >
                      {platform}
                    </button>
                  ))}
                </div>
              )}
              <button
                type="button"
                role="menuitem"
                disabled={busy || apiDirect}
                title={apiDirect ? '仅聊天模式不能生成图片' : undefined}
                onClick={() => { setMenuOpen(false); followUp(buildFollowUpPrompt('image', { platform: card.platform || '小红书' })); }}
              >
                配一张图
              </button>
              {card.outputPath && (
                <button type="button" role="menuitem" onClick={() => { setMenuOpen(false); onOpenOutput(card.outputPath as string); }}>查看内容库</button>
              )}
            </div>
          )}
        </div>
      </div>

      <div className="deliverable-feedback" aria-label="反馈改写">
        <span className="deliverable-feedback-label">哪里不满意？</span>
        {FEEDBACK_CHIPS.map((chip) => (
          <button
            key={chip.action}
            type="button"
            className="deliverable-chip"
            disabled={busy}
            onClick={() => followUp(buildFollowUpPrompt(chip.action))}
          >
            {chip.label}
          </button>
        ))}
      </div>

      {toast && <div className="deliverable-toast" role="status">{toast}</div>}

      {sheetOpen && (
        <div className="overlay deliverable-sheet-overlay" role="presentation" onClick={() => { setSheetOpen(false); sheetTrigger.current?.focus(); }}>
          <div
            className="modal deliverable-sheet"
            role="dialog"
            aria-modal="true"
            aria-label="排进内容日历"
            onClick={(event) => event.stopPropagation()}
          >
            <h3>排进内容日历</h3>
            <label className="deliverable-field">
              <span>标题</span>
              <input value={schedTitle} onChange={(event) => setSchedTitle(event.target.value)} maxLength={80} />
            </label>
            <label className="deliverable-field">
              <span>平台</span>
              <select value={schedPlatform} onChange={(event) => setSchedPlatform(event.target.value)}>
                {[...new Set([schedPlatform, ...PLATFORM_PICKER, '快手', '视频号', '今日头条', '掘金', '推特 X'])].map((platform) => (
                  <option key={platform} value={platform}>{platform}</option>
                ))}
              </select>
            </label>
            <div className="deliverable-field-row">
              <label className="deliverable-field">
                <span>日期</span>
                <input type="date" value={schedDate} onChange={(event) => setSchedDate(event.target.value)} />
              </label>
              <label className="deliverable-field">
                <span>时间</span>
                <input type="time" value={schedTime} onChange={(event) => setSchedTime(event.target.value)} />
              </label>
            </div>
            {schedError && <div className="deliverable-error" role="alert">{schedError}</div>}
            <div className="deliverable-sheet-actions">
              <button type="button" className="btn" onClick={() => { setSheetOpen(false); sheetTrigger.current?.focus(); }} disabled={schedSaving}>取消</button>
              <button type="button" className="btn btn-primary" onClick={() => { void submitSchedule(); }} disabled={schedSaving}>
                {schedSaving ? '保存中…' : '保存排期'}
              </button>
            </div>
          </div>
        </div>
      )}
    </article>
  );
}

