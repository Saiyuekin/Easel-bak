import type { Page } from './Sidebar';
import ThemeControl from './ThemeControl';
import { IconNewChat } from './icons';
import { IconGear } from './settingsIcons';

interface TopbarProps {
  currentPage: Page;
  onOpenSidebar: () => void;
  onNewChat: () => void;
  onOpenSettings: () => void;
  gatewayStatus: string;
  apiDirect: boolean;
  agentRuntime: string;
}

const PAGE_META: Record<Page, { title: string; sub: string }> = {
  dashboard: { title: '工作台', sub: '今天从哪开始' },
  chat: { title: '对话', sub: '说人话，Easel 帮你做成内容' },
  trends: { title: '热点雷达', sub: '多数据源发现值得做的选题' },
  breakdown: { title: '爆款拆解', sub: '把爆款拆开看结构和套路' },
  ideas: { title: '选题库', sub: '攒下的灵感推进到做完' },
  calendar: { title: '内容日历', sub: '排期与平台活动一目了然' },
  outputs: { title: '内容库', sub: '项目、成品与过程文件' },
  publish: { title: '发布中心', sub: '自动发布 / 人工审核发布' },
  accounts: { title: '账号', sub: '管理平台登录与凭证' },
  profile: { title: '画像', sub: '让内容更像你' },
  skills: { title: '技能库', sub: '所有能做的事' },
  automation: { title: '自动化', sub: '定时任务与运行记录' },
};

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

export default function Topbar({
  currentPage,
  onOpenSidebar,
  onNewChat,
  onOpenSettings,
  gatewayStatus,
  apiDirect,
  agentRuntime,
}: TopbarProps) {
  const meta = PAGE_META[currentPage] || PAGE_META.dashboard;
  const connected = gatewayStatus === 'connected';
  const statusText = connected
    ? `已连接 · ${runtimeLabel(agentRuntime, apiDirect)}`
    : gatewayStatus === 'disconnected'
      ? '服务未连接'
      : '加载中…';

  return (
    <header className="topbar">
      <div className="topbar-left">
        <button
          type="button"
          className="tb-icon-btn topbar-menu-btn"
          onClick={onOpenSidebar}
          aria-label="打开导航"
          title="打开导航"
        >
          <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" aria-hidden="true">
            <path d="M4 6h16M4 12h16M4 18h16" />
          </svg>
        </button>
        <div className="crumb">
          <strong>{meta.title}</strong>
          <small>{meta.sub}</small>
        </div>
      </div>
      <div className="topbar-right">
        <span className="tb-pill" title={statusText}>
          <span className={`status-dot${connected ? '' : ' offline'}`} />
          {statusText}
        </span>
        <button
          type="button"
          className="btn btn-sm tb-newchat-btn"
          onClick={onNewChat}
          title="新建对话"
        >
          <IconNewChat size={13} /> 新建对话
        </button>
        <ThemeControl />
        <button
          type="button"
          className="tb-icon-btn tb-settings-btn"
          onClick={onOpenSettings}
          title="设置（模型 · 环境 · 更多）"
        >
          <IconGear size={15} />
          <span className="tb-settings-label">设置</span>
        </button>
      </div>
    </header>
  );
}
