import { useEffect } from 'react';
import { CHECKLIST_CTA, buildChecklistSteps, checklistVisibility, deriveChecklistDone, nextSticky } from '../lib/checklist';
import type { ChecklistId, ChecklistInput, ChecklistState } from '../lib/checklist';
import { IconSpark } from './icons';

interface NewbieChecklistProps {
  input: ChecklistInput;
  state: ChecklistState;
  onStateChange: (state: ChecklistState) => void;
  onCta: (id: ChecklistId, done: boolean) => void;
  onAction?: (action: 'outputs' | 'new-content') => void;
}

/** 新手任务清单（设计文档 §2）：真实数据自动打勾、收起/跳过/毕业。 */
export default function NewbieChecklist({ input, state, onStateChange, onCta, onAction }: NewbieChecklistProps) {
  const visibility = checklistVisibility(input, state);
  const steps = buildChecklistSteps(input, state);
  const derived = deriveChecklistDone(input);

  // 已达成过的步骤写入 sticky：之后即使删掉产物/退出账号，也不把进度打回原点。
  useEffect(() => {
    const sticky = nextSticky(derived, state);
    if (sticky.length !== state.sticky.length) onStateChange({ ...state, sticky });
  }, [input.outputs.length, input.accounts.length, input.schedule.length, input.personasCount,
    input.gateway, input.apiDirect, input.modelConfigured, input.hasReply, state]);

  if (visibility === 'hidden') return null;

  const update = (patch: Partial<ChecklistState>) => onStateChange({ ...state, ...patch });

  if (visibility === 'completed') {
    return (
      <section className="card wb-checklist-done" aria-label="新手任务已完成">
        <span className="wb-panel-tile teal" aria-hidden="true"><IconSpark size={18} /></span>
        <div className="done-main">
          <h3>🎉 你已经跑通完整流程！</h3>
          <p>第一条内容 → 配图 → 排期 → 发布账号，你已经会用了。</p>
        </div>
        <div className="wb-cl-done-actions">
          <button type="button" className="btn btn-sm" onClick={() => { onAction?.('outputs'); }}>看看我的内容库</button>
          <button type="button" className="btn btn-sm btn-primary" onClick={() => { onAction?.('new-content'); }}>做个新内容</button>
          <button type="button" className="wb-link-btn muted" onClick={() => update({ graduated: true })}>完成，关闭</button>
        </div>
      </section>
    );
  }

  const doneCount = steps.filter((step) => step.done).length;
  const progressPct = steps.length ? Math.round((doneCount / steps.length) * 100) : 0;
  const firstPending = steps.find((step) => !step.done);

  if (state.collapsed) {
    return (
      <section className="card wb-checklist-collapsed" aria-label="新手起步">
        <span className="wb-panel-tile teal"><IconSpark size={15} /></span>
        <strong>新手起步 {doneCount}/{steps.length}</strong>
        <div className="wb-progress" aria-hidden="true"><i style={{ width: `${progressPct}%` }} /></div>
        <button type="button" className="btn btn-sm" onClick={() => update({ collapsed: false })}>展开</button>
      </section>
    );
  }

  const lead = doneCount === 0
    ? '从第一件事开始，很快就能顺手。'
    : `已经完成 ${doneCount} 件，再做 ${steps.length - doneCount} 件就更顺手啦`;

  return (
    <section className="card wb-checklist" aria-label="新手任务清单">
      <div className="wb-cl-head">
        <div className="wb-cl-title"><span className="wb-panel-tile teal"><IconSpark size={15} /></span>新手起步</div>
        <span className="wb-cl-progress">{doneCount} / {steps.length}</span>
        <button type="button" className="btn btn-sm btn-ghost" onClick={() => update({ collapsed: true })} title="收起任务清单">收起</button>
      </div>
      <div className="wb-progress" role="progressbar" aria-valuemin={0} aria-valuemax={steps.length} aria-valuenow={doneCount} aria-label="新手任务进度">
        <i style={{ width: `${progressPct}%` }} />
      </div>
      <div className="wb-cl-lead">{lead}</div>
      {steps.map((step) => {
        const isCurrent = step.id === firstPending?.id;
        const label = step.done ? (step.skipped ? '已跳过' : '已完成') : (isCurrent ? '推荐下一步' : '待完成');
        return (
          <div key={step.id} className={`wb-cl-step${step.done ? ' done' : ''}${isCurrent ? ' current' : ''}`} aria-label={`${step.title}：${label}`}>
            <span className={`wb-cl-status ${step.done ? (step.skipped ? 'skipped' : 'done') : 'pending'}`} aria-hidden="true">
              {step.done ? (step.skipped ? '–' : '✓') : ''}
            </span>
            <div className="wb-cl-main">
              <div className="wb-cl-step-title">
                {step.title}
                {step.optional && <span className="wb-cl-optional">可选</span>}
                {isCurrent && <span className="wb-cl-recommend">· 推荐下一步</span>}
              </div>
              <div className="wb-cl-desc">{step.desc}</div>
            </div>
            <div className="wb-cl-actions">
              {step.done ? (
                !step.skipped && (
                  <button type="button" className="wb-link-btn" onClick={() => onCta(step.id, true)}>查看 ›</button>
                )
              ) : (
                <>
                  <button type="button" className={`btn btn-sm${isCurrent ? ' btn-primary' : ''}`} onClick={() => onCta(step.id, false)}>
                    {CHECKLIST_CTA[step.id]}
                  </button>
                  {step.optional && (
                    <button type="button" className="wb-link-btn muted" onClick={() => update({ skipped: state.skipped.includes(step.id) ? state.skipped : [...state.skipped, step.id] })}>跳过</button>
                  )}
                </>
              )}
            </div>
          </div>
        );
      })}
      <div className="wb-cl-foot">
        <button type="button" className="wb-link-btn muted" onClick={() => update({ dismissed: true })}>不再显示这些</button>
      </div>
    </section>
  );
}
