import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  createAutomationTask, deleteAutomationTask, fetchAutomationRun, fetchAutomationRuns,
  fetchAutomationStatus, fetchAutomationTasks, fetchPersonas, runAutomationTask, updateAutomationTask,
} from '../lib/api';
import type {
  AutomationConfig, AutomationKindMeta, AutomationRun, AutomationStatusResponse, AutomationTask,
  AutomationTiming, PersonaItem,
} from '../lib/api';
import { IconTimer, IconEdit, IconTrash } from './icons';

const WEEKDAYS: { value: string; label: string }[] = [
  { value: 'mon', label: '周一' }, { value: 'tue', label: '周二' }, { value: 'wed', label: '周三' },
  { value: 'thu', label: '周四' }, { value: 'fri', label: '周五' }, { value: 'sat', label: '周六' },
  { value: 'sun', label: '周日' },
];

const STATUS_LABELS: Record<string, string> = {
  queued: '排队中', running: '运行中', ok: '成功', failed: '失败', timeout: '超时', cancelled: '已取消',
};

interface FormState {
  id: string | null;
  name: string;
  kind: string;
  enabled: boolean;
  prompt: string;
  timingKind: 'daily' | 'weekly' | 'interval' | 'cron';
  time: string;
  days: string[];
  minutes: number;
  cron: string;
  persona: string;
  platforms: string[];
  topic_count: number;
  min_score: number;
  draft_count: number;
  daysCount: number;
  notifyChannel: string;
  webhookEnv: string;
  webhook: string;
  onFailure: boolean;
}

const EMPTY_FORM: FormState = {
  id: null, name: '', kind: 'daily-topics', enabled: true, prompt: '',
  timingKind: 'daily', time: '08:00', days: ['mon', 'wed', 'fri'], minutes: 60, cron: '0 9 * * 1-5',
  persona: '', platforms: ['xiaohongshu', 'douyin', 'zhihu'],
  topic_count: 3, min_score: 70, draft_count: 2, daysCount: 7,
  notifyChannel: '', webhookEnv: 'EASEL_NOTIFY_WEBHOOK', webhook: '', onFailure: true,
};

function formatEpoch(value: number | null | undefined): string {
  if (!value) return '-';
  const date = new Date(value * 1000);
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${date.getMonth() + 1}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

function formatIso(value: string | null | undefined): string {
  if (!value) return '-';
  return value.replace('T', ' ').slice(0, 16);
}

function timingFromTask(task: AutomationTask): Partial<FormState> {
  const timing = task.timing || { kind: 'daily' };
  const base: Partial<FormState> = { timingKind: (timing.kind as FormState['timingKind']) || 'daily' };
  if (timing.kind === 'daily') base.time = timing.time || '08:00';
  if (timing.kind === 'weekly') {
    base.time = timing.time || '09:00';
    base.days = (timing.days || []).map((day) => (typeof day === 'number' ? WEEKDAYS[day]?.value || 'mon' : String(day)));
  }
  if (timing.kind === 'interval') base.minutes = Number(timing.minutes) || 60;
  if (timing.kind === 'cron') base.cron = timing.expression || '';
  return base;
}

function statusClass(status: string): string {
  if (status === 'ok') return 'ok';
  if (status === 'running' || status === 'queued') return 'warn';
  if (status === 'failed' || status === 'timeout') return 'fail';
  return 'off';
}

export default function AutomationPage() {
  const [status, setStatus] = useState<AutomationStatusResponse | null>(null);
  const [tasks, setTasks] = useState<AutomationTask[]>([]);
  const [runs, setRuns] = useState<AutomationRun[]>([]);
  const [personas, setPersonas] = useState<PersonaItem[]>([]);
  const [loadError, setLoadError] = useState('');
  const [toast, setToast] = useState('');
  const [form, setForm] = useState<FormState | null>(null);
  const [formError, setFormError] = useState('');
  const [saving, setSaving] = useState(false);
  const [runTaskFilter, setRunTaskFilter] = useState('');
  const [runDetail, setRunDetail] = useState<AutomationRun | null>(null);
  const pollRef = useRef<number | null>(null);

  const showToast = (message: string) => {
    setToast(message);
    window.setTimeout(() => setToast(''), 2400);
  };

  const loadAll = useCallback(async () => {
    try {
      const [nextStatus, nextTasks, nextRuns] = await Promise.all([
        fetchAutomationStatus(), fetchAutomationTasks(), fetchAutomationRuns(undefined, 30),
      ]);
      setStatus(nextStatus);
      setTasks(nextTasks.tasks || []);
      setRuns(nextRuns.runs || []);
      setLoadError('');
    } catch (error) {
      setLoadError(error instanceof Error ? error.message : '读取自动化任务失败');
    }
  }, []);

  useEffect(() => {
    void loadAll();
    fetchPersonas().then(setPersonas).catch(() => { /* 画像列表失败不影响任务管理 */ });
  }, [loadAll]);

  useEffect(() => {
    pollRef.current = window.setInterval(() => { void loadAll(); }, 5000);
    return () => { if (pollRef.current !== null) window.clearInterval(pollRef.current); };
  }, [loadAll]);

  const kinds: AutomationKindMeta[] = status?.kinds || [];
  const platforms = status?.platforms || {};
  const kindMeta = useMemo(() => kinds.find((item) => item.id === form?.kind), [kinds, form?.kind]);
  const visibleRuns = useMemo(
    () => (runTaskFilter ? runs.filter((run) => run.task_id === runTaskFilter) : runs),
    [runs, runTaskFilter]);

  const openNew = () => {
    setFormError('');
    setForm({ ...EMPTY_FORM });
  };

  const openEdit = (task: AutomationTask) => {
    const config = task.config || {};
    const notify = (config.notify || {}) as NonNullable<AutomationConfig['notify']>;
    setFormError('');
    setForm({
      ...EMPTY_FORM,
      id: task.id,
      name: task.name,
      kind: task.kind,
      enabled: task.enabled,
      prompt: task.prompt || '',
      ...timingFromTask(task),
      persona: String(config.persona || ''),
      platforms: Array.isArray(config.platforms) ? config.platforms.map(String) : [],
      topic_count: Number(config.topic_count ?? EMPTY_FORM.topic_count),
      min_score: Number(config.min_score ?? EMPTY_FORM.min_score),
      draft_count: Number(config.draft_count ?? EMPTY_FORM.draft_count),
      daysCount: Number(config.days ?? EMPTY_FORM.daysCount),
      notifyChannel: String(notify.channel || ''),
      webhookEnv: String(notify.webhook_env || 'EASEL_NOTIFY_WEBHOOK'),
      webhook: String(notify.webhook || ''),
      onFailure: notify.on_failure !== false,
    });
  };

  const submitForm = async () => {
    if (!form || !form.name.trim()) { setFormError('请填写任务名称'); return; }
    const timing: AutomationTiming = { kind: form.timingKind };
    if (form.timingKind === 'daily') timing.time = form.time;
    if (form.timingKind === 'weekly') { timing.time = form.time; timing.days = form.days; }
    if (form.timingKind === 'interval') timing.minutes = Number(form.minutes);
    if (form.timingKind === 'cron') timing.expression = form.cron;
    const config: AutomationConfig = {};
    const fields = kindMeta?.fields || [];
    if (fields.includes('persona')) config.persona = form.persona;
    if (fields.includes('platforms')) config.platforms = form.platforms;
    if (fields.includes('topic_count')) config.topic_count = Number(form.topic_count);
    if (fields.includes('min_score')) config.min_score = Number(form.min_score);
    if (fields.includes('draft_count')) config.draft_count = Number(form.draft_count);
    if (fields.includes('days')) config.days = Number(form.daysCount);
    if (form.notifyChannel) {
      config.notify = {
        channel: form.notifyChannel,
        webhook_env: form.webhookEnv.trim() || 'EASEL_NOTIFY_WEBHOOK',
        webhook: form.webhook.trim(),
        on_failure: form.onFailure,
      };
    }
    setSaving(true);
    setFormError('');
    try {
      if (form.id) {
        await updateAutomationTask(form.id, {
          name: form.name.trim(), kind: form.kind, timing, config, prompt: form.prompt, enabled: form.enabled,
        });
      } else {
        await createAutomationTask({
          name: form.name.trim(), kind: form.kind, timing, config, prompt: form.prompt, enabled: form.enabled,
        });
      }
      setForm(null);
      await loadAll();
      showToast(form.id ? '任务已更新' : '任务已创建');
    } catch (error) {
      setFormError(error instanceof Error ? error.message : '保存失败');
    } finally {
      setSaving(false);
    }
  };

  const toggleEnabled = async (task: AutomationTask) => {
    try {
      await updateAutomationTask(task.id, { enabled: !task.enabled });
      await loadAll();
    } catch (error) {
      showToast(error instanceof Error ? error.message : '切换失败');
    }
  };

  const runNow = async (task: AutomationTask) => {
    try {
      await runAutomationTask(task.id);
      showToast('已加入执行队列');
      await loadAll();
    } catch (error) {
      showToast(error instanceof Error ? error.message : '触发失败');
    }
  };

  const removeTask = async (task: AutomationTask) => {
    if (!window.confirm(`确定删除自动化任务「${task.name}」及其运行记录？`)) return;
    try {
      await deleteAutomationTask(task.id);
      await loadAll();
      showToast('已删除');
    } catch (error) {
      showToast(error instanceof Error ? error.message : '删除失败');
    }
  };

  const openRun = async (run: AutomationRun) => {
    try {
      const detail = await fetchAutomationRun(run.id);
      setRunDetail(detail);
    } catch (error) {
      showToast(error instanceof Error ? error.message : '读取运行详情失败');
    }
  };

  const schedulerOnline = status?.scheduler.online ?? false;

  return (
    <div className="page-scroll automation-page">
      <div className="page-head">
        <div>
          <h1 className="page-title"><IconTimer size={21} /> 自动化</h1>
          <p className="page-subtitle">定时执行热点扫描、每日选题、写作评估、进度巡检与计划安排；结果可推送到企业微信 / 飞书 / 钉钉 / Webhook。</p>
        </div>
        <div className="auto-head-actions">
          <span className={`auto-status ${schedulerOnline ? 'online' : 'offline'}`}>
            {schedulerOnline ? '调度进程在线' : '调度进程未运行'}
          </span>
          <button className="btn btn-sm" onClick={() => void loadAll()}>刷新</button>
          <button className="btn btn-sm btn-primary" onClick={openNew}>+ 新建自动化任务</button>
        </div>
      </div>

      {loadError && <div className="notice-error" role="alert">{loadError}</div>}
      {status && !schedulerOnline && (
        <div className="auto-warning" role="status">
          未检测到调度进程心跳：<code>easel web</code> 默认会随进程拉起 sidecar 调度器；若用独立服务，请运行
          {' '}<code>easel scheduler</code>（或 systemd 服务）。调度进程启动后到期任务才会自动触发，「立即运行」也会排队等待。
        </div>
      )}

      <div className="auto-grid">
        {tasks.length === 0 && (
          <div className="card auto-empty">
            还没有自动化任务。点击「新建自动化任务」配置：例如每天 08:00 执行「每日选题流水线」。
          </div>
        )}
        {tasks.map((task) => (
          <div className="card auto-card" key={task.id}>
            <div className="auto-card-head">
              <span className="auto-card-name">{task.name}</span>
              <span className="badge">{task.kind_label || task.kind}</span>
              <span className={`auto-enabled ${task.enabled ? 'on' : 'off'}`}>{task.enabled ? '已启用' : '已停用'}</span>
            </div>
            <div className="auto-card-meta">
              <div>定时：{task.timing_text || '—'}</div>
              <div>下次执行：{formatIso(task.next_run_at)}</div>
              <div>
                上次运行：{task.last_run_at ? formatIso(task.last_run_at) : '—'}
                {task.last_status ? `（${STATUS_LABELS[task.last_status] || task.last_status}）` : ''}
              </div>
            </div>
            <div className="auto-card-actions">
              <button className="btn btn-sm btn-primary" onClick={() => void runNow(task)}>立即运行</button>
              <button className="btn btn-sm" onClick={() => openEdit(task)}><IconEdit size={13} /> 编辑</button>
              <button className="btn btn-sm" onClick={() => void toggleEnabled(task)}>{task.enabled ? '停用' : '启用'}</button>
              <button className="btn btn-sm" onClick={() => { setRunTaskFilter(task.id); document.getElementById('auto-runs')?.scrollIntoView({ behavior: 'smooth' }); }}>
                运行记录
              </button>
              <button className="btn btn-sm" title="删除任务" onClick={() => void removeTask(task)}><IconTrash size={13} /></button>
            </div>
          </div>
        ))}
      </div>

      <div className="auto-runs" id="auto-runs">
        <div className="auto-runs-head">
          <h2>最近运行记录</h2>
          <select className="auto-filter" value={runTaskFilter} onChange={(event) => setRunTaskFilter(event.target.value)}>
            <option value="">全部任务</option>
            {tasks.map((task) => <option key={task.id} value={task.id}>{task.name}</option>)}
          </select>
        </div>
        {visibleRuns.length === 0 && <div className="auto-empty">暂无运行记录。</div>}
        {visibleRuns.map((run) => (
          <div className="auto-run-row" key={run.id} onClick={() => void openRun(run)} role="button" tabIndex={0}
            onKeyDown={(event) => { if (event.key === 'Enter') void openRun(run); }}>
            <span className={`auto-run-status ${statusClass(run.status)}`}>{STATUS_LABELS[run.status] || run.status}</span>
            <span className="auto-run-name">{run.name || run.kind}</span>
            <span className="auto-run-meta">{run.trigger === 'manual' ? '手动触发' : '定时触发'}</span>
            <span className="auto-run-meta">{formatEpoch(run.started_at || run.created_at)}</span>
            <span className="auto-run-meta">{run.error ? String(run.error).slice(0, 60) : (run.result_path || '')}</span>
            <span className="auto-run-id">{run.id}</span>
          </div>
        ))}
      </div>

      {runDetail && (
        <div className="overlay" onClick={() => setRunDetail(null)}>
          <div className="modal auto-run-modal" onClick={(event) => event.stopPropagation()}>
            <div className="auto-modal-head">
              <h3>运行详情 · {runDetail.id}</h3>
              <button className="icon-btn" onClick={() => setRunDetail(null)}>×</button>
            </div>
            <p className="auto-run-meta">
              状态：{STATUS_LABELS[runDetail.status] || runDetail.status} · 触发：{runDetail.trigger}
              {runDetail.error ? ` · 错误：${runDetail.error}` : ''}
            </p>
            {runDetail.report && (
              <>
                <h4>报告（report.md）</h4>
                <pre className="auto-pre">{runDetail.report}</pre>
              </>
            )}
            {!runDetail.report && runDetail.result_path && (
              <p className="auto-run-meta">结果文件：{runDetail.result_path}</p>
            )}
            {runDetail.log_tail && (
              <>
                <h4>运行日志</h4>
                <pre className="auto-pre">{runDetail.log_tail}</pre>
              </>
            )}
          </div>
        </div>
      )}

      {form && (
        <div className="overlay" onClick={() => setForm(null)}>
          <div className="modal auto-form-modal" onClick={(event) => event.stopPropagation()}>
            <div className="auto-modal-head">
              <h3>{form.id ? '编辑自动化任务' : '新建自动化任务'}</h3>
              <button className="icon-btn" onClick={() => setForm(null)}>×</button>
            </div>
            <label className="field-label">任务名称 *</label>
            <input className="field" value={form.name} maxLength={80} autoFocus placeholder="例如：每日选题流水线"
              onChange={(event) => setForm({ ...form, name: event.target.value })} />

            <label className="field-label">任务类型</label>
            <select className="field" value={form.kind}
              onChange={(event) => {
                const kind = event.target.value;
                const defaults = kinds.find((item) => item.id === kind)?.defaultConfig || {};
                setForm({
                  ...form, kind,
                  persona: form.persona || String(defaults.persona || ''),
                  platforms: Array.isArray(defaults.platforms) && form.platforms.length === 0
                    ? defaults.platforms.map(String) : form.platforms,
                  topic_count: Number(defaults.topic_count ?? form.topic_count),
                  min_score: Number(defaults.min_score ?? form.min_score),
                  draft_count: Number(defaults.draft_count ?? form.draft_count),
                  daysCount: Number(defaults.days ?? form.daysCount),
                });
              }}>
              {kinds.map((item) => <option key={item.id} value={item.id}>{item.label} — {item.description}</option>)}
            </select>

            <label className="field-label">执行时间（服务器本地时间）</label>
            <div className="auto-timing-row">
              <select className="field auto-timing-kind" value={form.timingKind}
                onChange={(event) => setForm({ ...form, timingKind: event.target.value as FormState['timingKind'] })}>
                <option value="daily">每天</option>
                <option value="weekly">每周</option>
                <option value="interval">固定间隔</option>
                <option value="cron">Cron 表达式</option>
              </select>
              {(form.timingKind === 'daily' || form.timingKind === 'weekly') && (
                <input className="field auto-time" type="time" value={form.time}
                  onChange={(event) => setForm({ ...form, time: event.target.value })} />
              )}
              {form.timingKind === 'interval' && (
                <input className="field auto-time" type="number" min={1} max={10080} value={form.minutes}
                  onChange={(event) => setForm({ ...form, minutes: Number(event.target.value) || 1 })} />
              )}
              {form.timingKind === 'interval' && <span className="auto-run-meta">分钟一次</span>}
              {form.timingKind === 'cron' && (
                <input className="field" placeholder="分 时 日 月 周，例如 0 9 * * 1-5" value={form.cron}
                  onChange={(event) => setForm({ ...form, cron: event.target.value })} />
              )}
            </div>
            {form.timingKind === 'weekly' && (
              <div className="auto-days">
                {WEEKDAYS.map((day) => (
                  <button key={day.value} type="button"
                    className={`chip ${form.days.includes(day.value) ? 'active' : ''}`}
                    onClick={() => setForm({
                      ...form,
                      days: form.days.includes(day.value)
                        ? form.days.filter((item) => item !== day.value)
                        : [...form.days, day.value],
                    })}>{day.label}</button>
                ))}
              </div>
            )}

            {kindMeta?.fields.includes('persona') && (
              <>
                <label className="field-label">账号画像</label>
                <select className="field" value={form.persona} onChange={(event) => setForm({ ...form, persona: event.target.value })}>
                  <option value="">不使用画像（通用模式）</option>
                  {personas.map((persona) => <option key={persona.name} value={persona.name}>{persona.name}</option>)}
                  {form.persona && !personas.some((persona) => persona.name === form.persona) && (
                    <option value={form.persona}>{form.persona}</option>
                  )}
                </select>
              </>
            )}

            {kindMeta?.fields.includes('platforms') && (
              <>
                <label className="field-label">目标平台</label>
                <div className="auto-days">
                  {Object.entries(platforms).map(([id, label]) => (
                    <button key={id} type="button"
                      className={`chip ${form.platforms.includes(id) ? 'active' : ''}`}
                      onClick={() => setForm({
                        ...form,
                        platforms: form.platforms.includes(id)
                          ? form.platforms.filter((item) => item !== id)
                          : [...form.platforms, id],
                      })}>{label}</button>
                  ))}
                </div>
              </>
            )}

            <div className="auto-form-grid">
              {kindMeta?.fields.includes('topic_count') && (
                <div>
                  <label className="field-label">候选选题数</label>
                  <input className="field" type="number" min={1} max={10} value={form.topic_count}
                    onChange={(event) => setForm({ ...form, topic_count: Number(event.target.value) || 1 })} />
                </div>
              )}
              {kindMeta?.fields.includes('min_score') && (
                <div>
                  <label className="field-label">选题分数线（0-100）</label>
                  <input className="field" type="number" min={0} max={100} value={form.min_score}
                    onChange={(event) => setForm({ ...form, min_score: Number(event.target.value) || 0 })} />
                </div>
              )}
              {kindMeta?.fields.includes('draft_count') && (
                <div>
                  <label className="field-label">试写篇数</label>
                  <input className="field" type="number" min={1} max={5} value={form.draft_count}
                    onChange={(event) => setForm({ ...form, draft_count: Number(event.target.value) || 1 })} />
                </div>
              )}
              {kindMeta?.fields.includes('days') && (
                <div>
                  <label className="field-label">规划天数</label>
                  <input className="field" type="number" min={1} max={31} value={form.daysCount}
                    onChange={(event) => setForm({ ...form, daysCount: Number(event.target.value) || 7 })} />
                </div>
              )}
            </div>

            {form.kind === 'custom' && (
              <>
                <label className="field-label">自定义任务说明</label>
                <textarea className="field" style={{ minHeight: 90 }} maxLength={8000} value={form.prompt}
                  placeholder="告诉 Agent 要做什么，结果会写入本次运行目录的 report.md"
                  onChange={(event) => setForm({ ...form, prompt: event.target.value })} />
              </>
            )}

            <label className="field-label">结果通知</label>
            <div className="auto-form-grid">
              <select className="field" value={form.notifyChannel}
                onChange={(event) => setForm({ ...form, notifyChannel: event.target.value })}>
                <option value="">不通知</option>
                {(status?.notifyChannels || []).map((channel) => (
                  <option key={channel} value={channel}>{channel}</option>
                ))}
              </select>
              {form.notifyChannel && (
                <input className="field" value={form.webhookEnv} placeholder="Webhook 环境变量名"
                  onChange={(event) => setForm({ ...form, webhookEnv: event.target.value })} />
              )}
            </div>
            {form.notifyChannel && (
              <input className="field" value={form.webhook} placeholder="或直接填写 Webhook 地址（留空则读环境变量名）"
                onChange={(event) => setForm({ ...form, webhook: event.target.value })} />
            )}
            {form.notifyChannel && (
              <label className="auto-check">
                <input type="checkbox" checked={form.onFailure}
                  onChange={(event) => setForm({ ...form, onFailure: event.target.checked })} /> 失败时也发送通知
              </label>
            )}

            <label className="auto-check">
              <input type="checkbox" checked={form.enabled}
                onChange={(event) => setForm({ ...form, enabled: event.target.checked })} /> 启用定时执行
            </label>

            {formError && <div className="notice-error" role="alert">{formError}</div>}
            <div className="auto-modal-actions">
              <button className="btn btn-sm" onClick={() => setForm(null)}>取消</button>
              <button className="btn btn-sm btn-primary" disabled={saving} onClick={() => void submitForm()}>
                {saving ? '保存中…' : '保存任务'}
              </button>
            </div>
          </div>
        </div>
      )}

      {toast && <div className="toast ok"><span className="toast-icon">✓</span>{toast}</div>}
    </div>
  );
}
