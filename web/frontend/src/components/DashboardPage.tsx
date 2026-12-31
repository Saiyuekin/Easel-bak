import { useState, useEffect, useRef } from 'react';
import {
  fetchTrends, fetchSchedule, fetchOutputs, fetchAccounts, fetchIdeas,
  fetchAnalyticsPlatforms, fetchAccountAnalytics,
} from '../lib/api';
import type {
  TrendGroup, ScheduleItem, OutputNode, AccountItem, Idea,
  AnalyticsPlatform, AccountAnalytics, AccountWhoami,
} from '../lib/api';
import type { Page } from './Sidebar';
import { getWhoamiCache, verifyStale } from '../lib/whoami';
import ContentPanel from './ContentPanel';
import NewbieChecklist from './NewbieChecklist';
import { loadChecklist, saveChecklist } from '../lib/checklist';
import type { ChecklistId, ChecklistInput, ChecklistState } from '../lib/checklist';
import {
  IconFire, IconCalendar, IconOutputs, IconChat, IconSkills, IconAccounts,
  IconIdea, IconPublish, IconNewChat,
} from './icons';

/** 大数格式化：12000 → 1.2万。 */
function fmtNum(n: number | null): string {
  if (n == null) return '—';
  const a = Math.abs(n);
  if (a >= 10000) return (n / 10000).toFixed(a >= 100000 ? 0 : 1) + '万';
  return String(n);
}
/** 增长量渲染信息：正=绿↑，负=红↓，0/缺失=不显示。 */
function growthInfo(n: number | null): { text: string; color: string } | null {
  if (n == null || n === 0) return null;
  return n > 0
    ? { text: `▲+${fmtNum(n)}`, color: 'var(--trend-up)' }
    : { text: `▼${fmtNum(Math.abs(n))}`, color: 'var(--trend-down)' };
}

interface DashboardProps {
  persona: string;
  gatewayStatus: string;
  apiDirect: boolean;
  agentRuntime: string;
  onNavigate: (page: Page) => void;
  onUseTopic: (title: string) => void;
  onNewChat: () => void;
  modelConfigured?: boolean | null;
  personaSkipped?: boolean;
  onOpenFirstRun: (stage: 'readiness' | 'persona' | 'quickstart') => void;
  hasPersona: boolean;
  hasReply: boolean;
}

const STATUS_LABEL: Record<string, string> = { idea: '选题', draft: '草稿', scheduled: '待发', published: '已发' };

export default function DashboardPage({
  persona, gatewayStatus, apiDirect, onNavigate, onUseTopic,
  onNewChat, hasPersona, hasReply,
  modelConfigured, personaSkipped, onOpenFirstRun,
}: DashboardProps) {
  const [trends, setTrends] = useState<TrendGroup[]>([]);
  const [schedule, setSchedule] = useState<ScheduleItem[]>([]);
  const [outputs, setOutputs] = useState<OutputNode[]>([]);
  const [accounts, setAccounts] = useState<AccountItem[]>([]);
  const [ideas, setIdeas] = useState<Idea[]>([]);
  const [checklist, setChecklist] = useState<ChecklistState>(loadChecklist);
  // 归因层：账号创作数据
  const [anaPlats, setAnaPlats] = useState<AnalyticsPlatform[]>([]);
  const [anaSel, setAnaSel] = useState('');
  const [anaData, setAnaData] = useState<Record<string, AccountAnalytics | 'loading' | 'error'>>(() => {
    try {
      const cache = JSON.parse(localStorage.getItem('easel_analytics') || '{}') as Record<string, AccountAnalytics | 'loading' | 'error'>;
      return Object.fromEntries(Object.entries(cache).filter(([platform, value]) =>
        value && typeof value === 'object' && value.platform === platform
        && typeof value.loggedIn === 'boolean'));
    } catch { return {}; }
  });
  const anaPending = useRef(new Set<string>());
  const [anaErrors, setAnaErrors] = useState<Record<string, string>>({});
  const [anaWin, setAnaWin] = useState<'last' | 'day' | 'week' | 'month' | 'year'>('week');
  // whoami 自愈：登录态以真实 profile 为准（与账号页共享 localStorage 缓存）
  const [whoamiMap, setWhoamiMap] = useState<Record<string, AccountWhoami>>(() => getWhoamiCache());
  // 与 AccountsPage 同款：卸载后不再触发 setState（whoami 每个平台要起浏览器，最慢数秒）
  const aliveRef = useRef(true);
  useEffect(() => {
    aliveRef.current = true;
    return () => { aliveRef.current = false; };
  }, []);

  useEffect(() => {
    fetchTrends(undefined, 6).then((d) => setTrends(d.trends)).catch(() => {});
    fetchSchedule().then(setSchedule).catch(() => {});
    fetchOutputs().then(setOutputs).catch(() => {});
    fetchAccounts().then(setAccounts).catch(() => {});
    fetchIdeas().then(setIdeas).catch(() => {});
    fetchAnalyticsPlatforms().then((ps) => {
      setAnaPlats(ps);
      const cache = getWhoamiCache();
      const isLog = (p: AnalyticsPlatform) => p.loggedIn || !!cache[p.platform]?.loggedIn;
      const first = ps.find(isLog);
      if (first) setAnaSel((s) => s || first.platform);
      // 开页后台自愈：对非 API 式的归因平台真校验（whoami），刷新登录态；
      // B 站走 cookie、公众号走凭证/官方 API 判定，都不起浏览器。
      const API_BASED = new Set(['bilibili', 'wechat-oa']);
      verifyStale(ps.filter((p) => !API_BASED.has(p.platform)).map((p) => p.platform), {
        alive: () => aliveRef.current,
        onUpdate: (platform, r) => {
          setWhoamiMap((m) => ({ ...m, [platform]: r }));
          if (r.loggedIn) setAnaSel((s) => s || platform);
        },
      });
    }).catch(() => {});
  }, []);

  const runAna = (platform: string) => {
    setAnaSel(platform);
    if (anaPending.current.has(platform)) return;
    anaPending.current.add(platform);
    setAnaErrors((errors) => ({ ...errors, [platform]: '' }));
    setAnaData((d) => ({ ...d, [platform]: 'loading' }));
    fetchAccountAnalytics(platform)
      .then((r) => setAnaData((d) => {
        const next = { ...d, [platform]: r };
        const cache = Object.fromEntries(Object.entries(next).filter(([, value]) =>
          value && typeof value === 'object'));
        try { localStorage.setItem('easel_analytics', JSON.stringify(cache)); } catch { /* quota */ }
        return next;
      }))
      .catch((error: unknown) => {
        setAnaErrors((errors) => ({ ...errors, [platform]: error instanceof Error
          ? error.message : '抓取失败，请稍后重试' }));
        setAnaData((d) => ({ ...d, [platform]: 'error' as const }));
      })
      .finally(() => anaPending.current.delete(platform));
  };

  const updateChecklist = (next: ChecklistState) => {
    setChecklist(next);
    saveChecklist(next);
  };
  const checklistInput: ChecklistInput = {
    gateway: gatewayStatus === 'connected',
    transport: apiDirect ? 'api' : 'engine',
    modelConfigured: modelConfigured ?? null,
    personasCount: hasPersona ? 1 : 0,
    personaSkipped: Boolean(personaSkipped),
    outputs,
    hasReply,
    schedule,
    accounts,
    apiDirect,
  };
  const handleChecklistCta = (id: ChecklistId, done: boolean) => {
    if (done) {
      if (id === 'persona') onNavigate('profile');
      else if (id === 'first') onNavigate(apiDirect ? 'chat' : 'outputs');
      else if (id === 'media') onNavigate('outputs');
      else if (id === 'schedule') onNavigate('calendar');
      else if (id === 'account') onNavigate('accounts');
      else onOpenFirstRun('readiness');
      return;
    }
    if (id === 'ready') onOpenFirstRun('readiness');
    else if (id === 'persona') onOpenFirstRun('persona');
    else if (id === 'first') onOpenFirstRun('quickstart');
    else if (id === 'media') onNavigate('chat');
    else if (id === 'schedule') onNavigate('calendar');
    else if (id === 'account') onNavigate('accounts');
  };

  const hour = new Date().getHours();
  const greet = hour < 6 ? '夜深了' : hour < 12 ? '上午好' : hour < 14 ? '中午好' : hour < 18 ? '下午好' : '晚上好';
  // 本地日期（与日历页 ymd 一致）：toISOString 是 UTC，会把「今天」错判成昨天/明天
  const today = new Date();
  const todayStr = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, '0')}-${String(today.getDate()).padStart(2, '0')}`;
  const upcoming = [...schedule]
    .filter((s) => s.date >= todayStr && s.status !== 'published')
    .sort((a, b) => (a.date + a.time).localeCompare(b.date + b.time)).slice(0, 5);
  const recent = outputs.slice(0, 5);
  const pendingIdeas = ideas.filter((i) => i.status === 'pending');
  const loggedIn = accounts.filter((a) => a.loggedIn).length;

  const quick: { label: string; page: Page; Icon: typeof IconChat }[] = [
    { label: '开始对话', page: 'chat', Icon: IconChat },
    { label: '看热点', page: 'trends', Icon: IconFire },
    { label: '拆爆款', page: 'breakdown', Icon: IconSkills },
    { label: '记选题', page: 'ideas', Icon: IconIdea },
    { label: '排日历', page: 'calendar', Icon: IconCalendar },
    { label: '去发布', page: 'publish', Icon: IconPublish },
  ];

  const stats: { label: string; value: string; page: Page; Icon: typeof IconChat; tone: string }[] = [
    { label: '待做选题', value: String(pendingIdeas.length), page: 'ideas', Icon: IconIdea, tone: 'lemon' },
    { label: '待发排期', value: String(upcoming.length), page: 'calendar', Icon: IconCalendar, tone: 'teal' },
    { label: '内容项目', value: String(outputs.length), page: 'outputs', Icon: IconOutputs, tone: 'blue' },
    { label: '已登录账号', value: `${loggedIn}/${accounts.length}`, page: 'accounts', Icon: IconAccounts, tone: 'rose' },
  ];

  return (
    <div className="page-scroll dash-page">
      <section className="wb-hero">
        <div>
          <div className="wb-eyebrow">{greet} 👋</div>
          <h1>{persona ? `围绕「${persona}」，开始今天的创作。` : '把灵感变成作品，开始今天的创作。'}</h1>
          <p>从热点到发布，一站式搞定今天的内容。</p>
          <div className="dash-quick">
            {quick.map((q) => (
              <button key={q.page} type="button" className="dash-quick-btn" onClick={() => onNavigate(q.page)}>
                <q.Icon size={14} /><span>{q.label}</span>
              </button>
            ))}
          </div>
        </div>
        <div className="wb-hero-actions">
          <button type="button" className="btn btn-primary" onClick={onNewChat}>
            <IconNewChat size={16} /> 开始创作
          </button>
          <button type="button" className="btn" onClick={() => onNavigate('outputs')}>
            <IconOutputs size={15} /> 内容库
          </button>
        </div>
      </section>

      <NewbieChecklist
        input={checklistInput}
        state={checklist}
        onStateChange={updateChecklist}
        onCta={handleChecklistCta}
        onAction={(action) => (action === 'outputs' ? onNavigate('outputs') : onNewChat())}
      />

      {/* 概览数字 */}
      <div className="dash-stats">
        {stats.map((s) => (
          <button key={s.label} type="button" className="card card-hover dash-stat" onClick={() => onNavigate(s.page)}>
            <span className={`dash-stat-ic tone-${s.tone}`}><s.Icon size={16} /></span>
            <span className="dash-stat-val">{s.value}</span>
            <span className="dash-stat-label">{s.label}</span>
          </button>
        ))}
      </div>

      <div className="dash-grid">
        {/* 今日热点 */}
        <ContentPanel className="dash-card" label="今日热点列表" header={<div className="dash-card-head">
            <span><span className="wb-panel-tile peach"><IconFire size={15} /></span> 今日热点</span>
            <button className="dash-more" onClick={() => onNavigate('trends')}>更多 →</button>
          </div>}>
          {trends.length === 0 && (
            <div className="dash-empty">
              暂无热点，去热点雷达看看数据源状态。
              <br /><button type="button" className="btn btn-sm" onClick={() => onNavigate('trends')}>去热点雷达</button>
            </div>
          )}
          {trends.map((g) => (
            <div key={g.platform} className="dash-trend-group">
              <div className="dash-trend-plat">{g.label}{g.stale ? ' · 过期缓存' : ''}</div>
              {g.error && <div className="dash-empty">{g.error.message}</div>}
              {g.ok && g.items.length === 0 && <div className="dash-empty">采集成功，暂无热点</div>}
              {g.items.slice(0, 3).map((it, i) => (
                <div key={i} className="dash-trend-item" title={`${it.title}（点击做成内容）`}>
                  <span className="dash-trend-title" onClick={() => onUseTopic(it.title)}>{it.title}</span>
                </div>
              ))}
            </div>
          ))}
        </ContentPanel>

        {/* 选题库 */}
        <ContentPanel className="dash-card" label="待做选题列表" header={<div className="dash-card-head">
            <span><span className="wb-panel-tile lemon"><IconIdea size={15} /></span> 选题库 · 待做</span>
            <button className="dash-more" onClick={() => onNavigate('ideas')}>全部 →</button>
          </div>}>
          {pendingIdeas.length === 0 && (
            <div className="dash-empty">
              还没攒选题，去热点雷达收藏几个吧。
              <br /><button type="button" className="btn btn-sm" onClick={() => onNavigate('trends')}>去热点雷达</button>
            </div>
          )}
          {pendingIdeas.slice(0, 5).map((it) => (
            <div key={it.id} className="dash-idea" onClick={() => onUseTopic(it.title)} title="点击做成内容">
              <span className="dash-idea-title">{it.title}</span>
              {it.source && <span className="badge">{it.source}</span>}
            </div>
          ))}
        </ContentPanel>

        {/* 近期排期 */}
        <ContentPanel className="dash-card" label="近期排期列表" header={<div className="dash-card-head">
            <span><span className="wb-panel-tile teal"><IconCalendar size={15} /></span> 近期排期</span>
            <button className="dash-more" onClick={() => onNavigate('calendar')}>日历 →</button>
          </div>}>
          {upcoming.length === 0 && (
            <div className="dash-empty">
              暂无排期，做出内容后在成品卡或日历里安排一条。
              <br /><button type="button" className="btn btn-sm" onClick={() => onNavigate('calendar')}>打开日历</button>
            </div>
          )}
          {upcoming.map((s) => (
            <div key={s.id} className="dash-sched" onClick={() => onNavigate('calendar')}>
              <span className="dash-sched-date">{s.date.slice(5)}</span>
              <span className="dash-sched-title">{s.platform ? `[${s.platform}] ` : ''}{s.title}</span>
              <span className="badge">{STATUS_LABEL[s.status] || s.status}</span>
            </div>
          ))}
        </ContentPanel>

        {/* 最近产物 */}
        <ContentPanel className="dash-card dash-card-top" label="最近产物列表" header={<div className="dash-card-head">
            <span><span className="wb-panel-tile blue"><IconOutputs size={15} /></span> 最近产物</span>
            <button className="dash-more" onClick={() => onNavigate('outputs')}>内容库 →</button>
          </div>}>
          {recent.length === 0 && (
            <div className="dash-empty">
              还没有产物，去对话生成第一条吧。
              <br /><button type="button" className="btn btn-sm" onClick={onNewChat}>去创作</button>
            </div>
          )}
          {recent.map((g) => (
            <div key={g.name} className="dash-output" onClick={() => onNavigate('outputs')}>
              <span className="dash-output-name">{g.meta?.title || g.name}</span>
              <span className="badge">{g.meta?.platform || (g.type === 'dir' ? `${g.fileCount ?? 0} 文件` : '单文件')}</span>
            </div>
          ))}
        </ContentPanel>

        {/* 创作数据（归因层）：选平台自动拉取登录账号的粉丝/获赞/关注 + 多窗口增长 + 近7日环比 + 最新笔记 */}
        <ContentPanel className="dash-card dash-card-wide" label="创作数据" header={<div className="dash-card-head">
            <span><span className="wb-panel-tile lemon"><IconAccounts size={15} /></span> 创作数据</span>
            {anaSel && anaData[anaSel] && anaData[anaSel] !== 'loading' && (
              <button className="dash-more" onClick={() => runAna(anaSel)}>刷新 →</button>
            )}
          </div>}>
          {(() => {
            const logged = anaPlats.filter((p) => p.loggedIn || whoamiMap[p.platform]?.loggedIn);
            if (anaPlats.length === 0) return <div className="dash-empty">加载中 / 需配置代理</div>;
            if (logged.length === 0) {
              return (
                <div className="dash-empty" style={{ cursor: 'pointer' }} onClick={() => onNavigate('accounts')}>
                  去账号页登录后，这里看各平台粉丝 / 获赞 / 关注、增长趋势与最新笔记 →
                </div>
              );
            }
            const d = anaSel ? anaData[anaSel] : undefined;
            const WIN: [typeof anaWin, string][] = [
              ['last', '较上次'], ['day', '较昨日'], ['week', '较上周'], ['month', '较上月'], ['year', '较去年'],
            ];
            return (
              <>
                <div className="ana-plats">
                  {logged.map((p) => (
                    <button key={p.platform} className={`chip ${anaSel === p.platform ? 'active' : ''}`}
                      onClick={() => runAna(p.platform)}>{p.name}</button>
                  ))}
                </div>
                {!d && <div className="dash-empty">点上方平台查看该账号数据</div>}
                {d === 'loading' && (
                  <div className="loading" style={{ padding: '28px 0' }}><div className="spinner" />抓取中…正在校验登录态并读取平台数据</div>
                )}
                {d === 'error' && (
                  <div className="dash-empty" style={{ color: 'var(--red)' }}>{anaErrors[anaSel] || '抓取失败，请稍后重试'}；点平台重试</div>
                )}
                {d && d !== 'loading' && d !== 'error' && (!d.loggedIn ? (
                  <div className="dash-empty" onClick={() => onNavigate('accounts')} style={{ cursor: 'pointer' }}>
                    该平台登录态已失效，去账号页重登 →
                  </div>
                ) : (
                  <div className="ana-body">
                    {d.warning && <div className="dash-empty" role="status" style={{ gridColumn: '1 / -1' }}>{d.warning}</div>}
                    {/* 概览 + 增长对比 */}
                    <div className="ana-col ana-col-main">
                      <div className="ana-id">{d.nickname ? `@${d.nickname}` : d.name}</div>
                      <div className="ana-overview">
                        {([['粉丝', 'followers'], ['获赞', 'likes'], ['关注', 'following']] as const).map(([label, key]) => {
                          const w = d.growth?.[anaWin] ?? null;
                          const g = w ? growthInfo(w[key as 'followers' | 'likes']) : null;
                          return (
                            <div key={key} className="ana-stat">
                              <div className="ana-stat-val">{fmtNum(d[key])}</div>
                              <div className="ana-stat-label">{label}</div>
                              {g ? <div className="ana-stat-delta" style={{ color: g.color }}>{g.text}</div>
                                 : <div className="ana-stat-delta ana-muted">—</div>}
                            </div>
                          );
                        })}
                      </div>
                      <div className="ana-wins">
                        {WIN.map(([k, lab]) => (
                          <button key={k} className={`ana-win ${anaWin === k ? 'on' : ''}`}
                            onClick={() => setAnaWin(k)}>{lab}</button>
                        ))}
                      </div>
                      <div className="ana-wins-note">
                        {d.growth?.[anaWin]?.since_days != null
                          ? `对比 ${d.growth[anaWin]!.since_days} 天前的快照`
                          : '暂无该时段历史快照，多刷新几次即可积累对比'}
                      </div>
                    </div>

                    {/* 近7日平台指标 + 环比 */}
                    <div className="ana-col ana-col-metrics">
                      <div className="ana-sub">近 7 日 · 环比</div>
                      {(d.metrics ?? []).length === 0 ? (
                        <div className="dash-empty">该平台未提供近 7 日指标</div>
                      ) : (
                        <div className="ana-metrics">
                          {(d.metrics ?? []).map((m) => {
                            const vs = m.vs ?? '';
                            const up = vs.startsWith('+');
                            const has = vs && vs !== '-';
                            return (
                              <div key={m.label} className="ana-metric">
                                <div className="ana-metric-val">{m.value}</div>
                                <div className="ana-metric-label">{m.label}</div>
                                {has && <div className="ana-metric-vs" style={{ color: up ? 'var(--trend-up)' : 'var(--trend-down)' }}>环比{vs}</div>}
                              </div>
                            );
                          })}
                        </div>
                      )}
                    </div>

                    {/* 最新笔记（可点进原文） */}
                    <div className="ana-col ana-col-notes">
                      <div className="ana-sub">最新笔记</div>
                      {(d.notes ?? []).length === 0 ? (
                        <div className="dash-empty">该账号暂无可读取的已发布笔记</div>
                      ) : (
                        <div className="ana-notes">
                          {(d.notes ?? []).slice(0, 6).map((n, i) => (
                            <a key={i} className="ana-note" href={n.url} target="_blank" rel="noreferrer" title={n.title}>
                              {n.cover
                                ? <img className="ana-note-cover" src={n.cover} alt="" referrerPolicy="no-referrer" />
                                : <span className="ana-note-cover ana-note-cover-ph">📝</span>}
                              <span className="ana-note-main">
                                <span className="ana-note-title">{n.title || '(无标题)'}</span>
                                {n.stat && <span className="ana-note-stat">{n.stat}</span>}
                              </span>
                              <span className="ana-note-go">↗</span>
                            </a>
                          ))}
                        </div>
                      )}
                    </div>
                  </div>
                ))}
              </>
            );
          })()}
        </ContentPanel>
      </div>
    </div>
  );
}
