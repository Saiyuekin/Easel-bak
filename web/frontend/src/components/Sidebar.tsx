import { useEffect, useState } from 'react';
import type { ChatSession } from '../lib/store';
import type { ComponentType } from 'react';
import {
  IconChat, IconSkills, IconOutputs, IconAccounts, IconProfile,
  IconNewChat, IconEdit, IconArchive, IconUnarchive, IconTrash, IconChevron,
  IconDashboard, IconSideSession, IconFire, IconIdea, IconCalendar,
  IconPublish, IconTimer, IconCompetitorAnalysis,
} from './icons';
import { IconGear } from './settingsIcons';

export type Page = 'dashboard' | 'chat' | 'trends' | 'ideas' | 'calendar' | 'publish' | 'breakdown' | 'automation' | 'skills' | 'outputs' | 'accounts' | 'profile';

interface SidebarProps {
  currentPage: Page;
  onPageChange: (page: Page) => void;
  sessions: ChatSession[];
  activeSessionId: string | null;
  onSessionSelect: (id: string) => void;
  onSessionDelete: (id: string) => void;
  onSessionRename: (id: string, title: string) => void;
  onSessionArchive: (id: string, archived: boolean) => void;
  onNewChat: () => void;
  gatewayStatus: string;
  apiDirect: boolean;
  agentRuntime: string;
  onOpenSettings: () => void;
  /** 移动端抽屉是否展开 */
  open: boolean;
  onClose: () => void;
}

interface NavItem {
  page: Page;
  Icon: ComponentType<{ size?: number }>;
  label: string;
  tone: string;
}

// 分组导航：全部能力都在侧栏可见，避免工具藏在二级导航里找不到。
const NAV_GROUPS: { label: string; items: NavItem[] }[] = [
  {
    label: '开始创作',
    items: [
      { page: 'dashboard', Icon: IconDashboard, label: '工作台', tone: 'teal' },
      { page: 'chat', Icon: IconChat, label: '对话', tone: 'blue' },
    ],
  },
  {
    label: '找灵感',
    items: [
      { page: 'trends', Icon: IconFire, label: '热点雷达', tone: 'peach' },
      { page: 'breakdown', Icon: IconCompetitorAnalysis, label: '爆款拆解', tone: 'lilac' },
      { page: 'ideas', Icon: IconIdea, label: '选题库', tone: 'lemon' },
    ],
  },
  {
    label: '做与发',
    items: [
      { page: 'calendar', Icon: IconCalendar, label: '内容日历', tone: 'teal' },
      { page: 'outputs', Icon: IconOutputs, label: '内容库', tone: 'blue' },
      { page: 'publish', Icon: IconPublish, label: '发布中心', tone: 'rose' },
    ],
  },
  {
    label: '运营与系统',
    items: [
      { page: 'accounts', Icon: IconAccounts, label: '账号', tone: 'teal' },
      { page: 'profile', Icon: IconProfile, label: '画像', tone: 'lilac' },
      { page: 'skills', Icon: IconSkills, label: '技能库', tone: 'gray' },
      { page: 'automation', Icon: IconTimer, label: '自动化', tone: 'gray' },
    ],
  },
];

function runtimeLabel(runtime: string, apiDirect: boolean): string {
  if (apiDirect || runtime === 'api') return '仅聊天模式';
  const map: Record<string, string> = {
    deepseek: 'DeepSeek Harness',
    opencode: 'OpenCode',
    codex: 'Codex',
    hermes: 'Hermes',
    acp: '通用 ACP',
  };
  return map[runtime] || '创作助手';
}

export default function Sidebar({
  currentPage,
  onPageChange,
  sessions,
  activeSessionId,
  onSessionSelect,
  onSessionDelete,
  onSessionRename,
  onSessionArchive,
  onNewChat,
  gatewayStatus,
  apiDirect,
  agentRuntime,
  onOpenSettings,
  open,
  onClose,
}: SidebarProps) {
  const [renamingId, setRenamingId] = useState<string | null>(null);
  const [renameValue, setRenameValue] = useState('');
  const [showArchived, setShowArchived] = useState(false);
  // 旁路会话默认折叠在所属主会话下：记录哪些主会话被手动展开（避免侧栏被大量旁路刷屏）
  const [expandedIds, setExpandedIds] = useState<Set<string>>(new Set());

  const startRename = (s: ChatSession) => { setRenamingId(s.id); setRenameValue(s.title); };
  const commitRename = () => {
    if (renamingId) onSessionRename(renamingId, renameValue);
    setRenamingId(null);
  };

  const visible = sessions.filter((s) => !s.archived && (s.messages.length > 0 || s.id === activeSessionId));
  // 主会话 / 旁路会话分开：旁路挂在所属主会话下，父会话已删除的作为孤儿单独列出
  const mains = visible.filter((s) => !s.parentSessionId);
  const orphans = visible.filter((s) => s.parentSessionId && !sessions.some((p) => p.id === s.parentSessionId));
  const archived = sessions.filter((s) => s.archived);
  const childrenOf = (parentId: string) => visible.filter((s) => s.parentSessionId === parentId);
  const hasConversations = mains.length > 0 || orphans.length > 0;

  // 当前停在某个旁路会话时，自动展开它的父会话，让「我在哪条支线」一目了然
  const activeParentId = sessions.find((s) => s.id === activeSessionId)?.parentSessionId;
  useEffect(() => {
    if (!activeParentId) return;
    setExpandedIds((prev) => (prev.has(activeParentId) ? prev : new Set(prev).add(activeParentId)));
  }, [activeParentId]);

  const toggleExpand = (id: string) => setExpandedIds((prev) => {
    const next = new Set(prev);
    if (next.has(id)) next.delete(id); else next.add(id);
    return next;
  });

  const selectSession = (id: string) => {
    onSessionSelect(id);
    onClose();
  };

  const renderItem = (s: ChatSession, isArchived: boolean, depth: 0 | 1 = 0) => {
    if (renamingId === s.id) {
      return (
        <div key={s.id} className={`session-item ${depth === 1 ? 'session-sub' : ''}`}>
          <input
            className="session-rename-input"
            value={renameValue}
            autoFocus
            onChange={(e) => setRenameValue(e.target.value)}
            onClick={(e) => e.stopPropagation()}
            onKeyDown={(e) => {
              if (e.key === 'Enter') commitRename();
              else if (e.key === 'Escape') setRenamingId(null);
            }}
            onBlur={commitRename}
          />
        </div>
      );
    }
    // 血缘提示：旁路会话 tooltip 指向父会话标题（父已删除则降级提示，不崩溃）
    const parent = s.parentSessionId ? sessions.find((p) => p.id === s.parentSessionId) : undefined;
    const derivedTip = s.parentSessionId
      ? (parent ? `派生自「${parent.title}」` : '所属主会话已删除')
      : undefined;
    const kids = depth === 0 ? childrenOf(s.id) : [];
    const expanded = expandedIds.has(s.id);
    // 旁路会话的「旁路 · 」前缀由派生时注入，用于旧版平铺列表区分；
    // 现在旁路已嵌套并用分支图标标识，侧栏显示时去掉该前缀，只留真实标题。
    const displayTitle = s.parentSessionId ? s.title.replace(/^旁路\s*·\s*/, '') : s.title;

    const row = (
      <div
        key={s.id}
        className={`session-item ${depth === 1 ? 'session-sub' : ''} ${s.id === activeSessionId ? 'active' : ''}`}
        onClick={() => selectSession(s.id)}
      >
        {depth === 0 && kids.length > 0 ? (
          <button className={`session-toggle ${expanded ? 'open' : ''}`}
            onClick={(e) => { e.stopPropagation(); toggleExpand(s.id); }}
            title={expanded ? '收起旁路会话' : `展开 ${kids.length} 条旁路会话`}>
            <IconChevron size={12} />
          </button>
        ) : (
          <span className={`session-lead ${s.parentSessionId ? 'side' : ''}`}>
            {s.parentSessionId ? <IconSideSession size={12} /> : null}
          </span>
        )}
        <span className="session-item-title" title={derivedTip || displayTitle}>{displayTitle}</span>
        {depth === 0 && kids.length > 0 && (
          <span className="session-side-count" title={`${kids.length} 条旁路会话`}>{kids.length}</span>
        )}
        <div className="session-actions">
          <button className="session-act" title="重命名"
            onClick={(e) => { e.stopPropagation(); startRename(s); }}><IconEdit size={14} /></button>
          <button className="session-act" title={isArchived ? '取消归档' : '归档'}
            onClick={(e) => { e.stopPropagation(); onSessionArchive(s.id, !isArchived); }}>
            {isArchived ? <IconUnarchive size={14} /> : <IconArchive size={14} />}
          </button>
          <button className="session-act danger" title="删除"
            onClick={(e) => { e.stopPropagation(); onSessionDelete(s.id); }}><IconTrash size={14} /></button>
        </div>
      </div>
    );

    return (
      <div key={s.id} className="session-group">
        {row}
        {kids.length > 0 && expanded && (
          <div className="session-children">
            {kids.map((k) => renderItem(k, isArchived, 1))}
          </div>
        )}
      </div>
    );
  };

  const statusText = gatewayStatus === 'connected'
    ? `已连接 · ${runtimeLabel(agentRuntime, apiDirect)}`
    : gatewayStatus === 'disconnected'
      ? '请检查设置'
      : '加载中…';

  return (
    <aside className={`sidebar${open ? ' open' : ''}`} aria-label="主导航">
      <div className="brand">
        <span className="brand-mark">
          <img src="./static/easel-icon-transparent.png" alt="" />
        </span>
        <span className="brand-text">
          <strong>Easel</strong>
          <span>你的内容工作台</span>
        </span>
        <button type="button" className="sidebar-close" onClick={onClose} aria-label="关闭导航" title="关闭导航">✕</button>
      </div>

      <button type="button" className="new-chat-full" onClick={() => { onNewChat(); onClose(); }} title="新建对话">
        <IconNewChat size={14} /> 新建对话
      </button>

      <div className="sidebar-scroll">
        <nav aria-label="工作台导航">
          {NAV_GROUPS.map((group) => (
            <div key={group.label} className="nav-group">
              <div className="nav-group-label">{group.label}</div>
              {group.items.map(({ page, Icon, label, tone }) => (
                <button
                  key={page}
                  type="button"
                  className={`wb-nav-item ${currentPage === page ? 'active' : ''}`}
                  aria-current={currentPage === page ? 'page' : undefined}
                  onClick={() => { onPageChange(page); onClose(); }}
                >
                  <span className={`nav-tile ${tone}`}><Icon size={15} /></span>
                  <span className="nav-label">{label}</span>
                </button>
              ))}
            </div>
          ))}
        </nav>

        <div className="sidebar-conversations">
          <div className="sidebar-section-header">
            <span className="sidebar-section-title">最近对话</span>
          </div>
          {!hasConversations && (
            <div className="sidebar-empty">还没有对话，点上面「新建对话」开始。</div>
          )}
          {mains.map((s) => renderItem(s, false))}
          {orphans.map((s) => renderItem(s, false))}

          {archived.length > 0 && (
            <>
              <div className="archived-header" onClick={() => setShowArchived((v) => !v)}>
                <span className={`archived-chevron ${showArchived ? 'open' : ''}`}><IconChevron size={12} /></span>
                已归档 · {archived.length}
              </div>
              {showArchived && archived.map((s) => renderItem(s, true))}
            </>
          )}
        </div>
      </div>

      <div className="sidebar-foot">
        <button
          type="button"
          className="status-btn"
          onClick={() => { onOpenSettings(); onClose(); }}
          title="设置（模型 · 环境 · 更多）"
        >
          <span className={`status-dot ${gatewayStatus === 'connected' ? '' : 'offline'}`} />
          <span className="sb-text">{statusText}</span>
          <IconGear size={14} />
        </button>
      </div>
    </aside>
  );
}
