import { useCallback, useEffect, useRef, useState } from 'react';
import {
  checkDeployUpdate, fetchDeployLogs, fetchDeployOp, fetchDeployStatus, startDeployRestart,
  startDeployRollback, startDeployUpdate,
} from '../lib/api';
import type { DeployOp, DeployStatusResponse } from '../lib/api';

const ACTION_LABELS: Record<string, string> = {
  update: '拉取更新', rollback: '回滚', restart: '重启服务',
};

const STATE_LABELS: Record<string, string> = {
  running: '执行中', restarting: '服务重启中', ok: '完成', failed: '失败',
};

function formatTime(value: number | null | undefined): string {
  if (!value) return '-';
  const date = new Date(value * 1000);
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${date.getMonth() + 1}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`;
}

function activeLabel(active: string | null | undefined, installed: boolean): string {
  if (!installed) return '未安装';
  if (active === 'active') return '运行中';
  if (!active) return '未知';
  return active;
}

export default function DeployPanel() {
  const [status, setStatus] = useState<DeployStatusResponse | null>(null);
  const [op, setOp] = useState<DeployOp | null>(null);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState('');
  const [error, setError] = useState('');
  const [checked, setChecked] = useState<{ behind: number | null; latestShort: string; latestSubject: string } | null>(null);
  const [logs, setLogs] = useState<{ available: boolean; lines: string[]; detail: string } | null>(null);
  const [logsOpen, setLogsOpen] = useState(false);
  const [logsLoading, setLogsLoading] = useState(false);
  const [logsLive, setLogsLive] = useState(false);
  const pollRef = useRef<number | null>(null);

  const loadStatus = useCallback(async () => {
    try {
      const value = await fetchDeployStatus();
      setStatus(value);
      setError('');
      if (value.op) setOp((previous) => (previous && previous.id !== value.op!.id && previous.state === 'ok' ? previous : value.op));
    } catch (err) {
      setError(err instanceof Error ? err.message : '读取部署状态失败');
    }
  }, []);

  useEffect(() => {
    void loadStatus();
    return () => { if (pollRef.current !== null) window.clearInterval(pollRef.current); };
  }, [loadStatus]);

  const stopPolling = () => {
    if (pollRef.current !== null) {
      window.clearInterval(pollRef.current);
      pollRef.current = null;
    }
  };

  const pollOperation = useCallback((initial: DeployOp) => {
    stopPolling();
    setOp(initial);
    let misses = 0;
    const tick = async () => {
      try {
        const result = await fetchDeployOp();
        misses = 0;
        if (result.op) {
          setOp(result.op);
          if (result.op.state === 'ok' || result.op.state === 'failed') {
            stopPolling();
            setBusy(false);
            await loadStatus();
            if (result.op.state === 'ok') setNote(`${ACTION_LABELS[result.op.action] || result.op.action}完成：${result.op.detail || ''}`);
          }
        }
      } catch {
        // The Web process restarts itself during update/rollback/restart; keep polling until it comes back.
        misses += 1;
        if (misses > 90) {
          stopPolling();
          setBusy(false);
          setError('等待服务恢复超时，请刷新页面或查看服务日志');
        }
      }
    };
    pollRef.current = window.setInterval(() => { void tick(); }, 1500);
  }, [loadStatus]);

  useEffect(() => () => stopPolling(), []);

  const runAction = async (action: 'update' | 'restart' | 'rollback') => {
    if (action === 'update') {
      const targetBranch = status?.git.branch || status?.defaultBranch || 'deepseek';
      if (!window.confirm(`将从 origin/${targetBranch} 拉取最新代码并重启服务（约几秒内页面会短暂断连后自动恢复）。正在进行的对话会中断；正在执行的自动化任务、配置、账号和产物不受影响。继续吗？`)) return;
    }
    if (action === 'restart' && !window.confirm('确定重启 Easel Web 与自动化调度服务？页面会短暂断连；正在进行的对话会中断，自动化任务与数据不受影响。')) return;
    if (action === 'rollback' && !window.confirm('确定回滚到上次更新前的提交并重启服务？')) return;
    setBusy(true);
    setError('');
    setNote('');
    setChecked(null);
    try {
      const response = action === 'update' ? await startDeployUpdate()
        : action === 'restart' ? await startDeployRestart() : await startDeployRollback();
      pollOperation(response.op);
    } catch (err) {
      setBusy(false);
      setError(err instanceof Error ? err.message : '操作启动失败');
    }
  };

  const checkUpdate = async () => {
    setBusy(true);
    setError('');
    setNote('');
    try {
      const info = await checkDeployUpdate(status?.git.branch || undefined);
      setStatus((previous) => (previous ? { ...previous, git: info } : previous));
      setChecked({ behind: info.behind, latestShort: info.latestShort, latestSubject: info.latestSubject });
      setNote(info.behind === 0 ? '已是最新版本' : `发现 ${info.behind} 个新提交`);
    } catch (err) {
      setError(err instanceof Error ? err.message : '检查更新失败');
    } finally {
      setBusy(false);
    }
  };

  const loadLogs = useCallback(async () => {
    setLogsLoading(true);
    try {
      setLogs(await fetchDeployLogs(200));
    } catch (err) {
      setLogs({ available: false, lines: [], detail: err instanceof Error ? err.message : '读取日志失败' });
    } finally {
      setLogsLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!logsOpen) return undefined;
    void loadLogs();
    if (!logsLive) return undefined;
    const timer = window.setInterval(() => { void loadLogs(); }, 2500);
    return () => window.clearInterval(timer);
  }, [logsOpen, logsLive, loadLogs]);

  const git = status?.git;
  const systemd = status?.systemd;
  const webUnit = systemd?.units['easel-web'];
  const schedulerUnit = systemd?.units['easel-scheduler'];
  const hasSystemd = Boolean(systemd?.available && webUnit?.installed);
  const running = op?.state === 'running' || op?.state === 'restarting';
  const behind = checked?.behind ?? git?.behind ?? null;

  return (
    <div className="deploy-panel">
      <div className="deploy-head">
        <span className={`pill ${behind && behind > 0 ? 'warn' : 'ok'}`}><span className="dot" />
          {behind && behind > 0 ? `有 ${behind} 个新提交` : '代码状态'}</span>
        <span className="desc">更新 Easel 自身代码 / 重启服务 / 回滚 / 查看日志（与 scripts/deploy.sh 等价）</span>
      </div>
      <div className="deploy-grid">
        <div>
          <div className="deploy-line"><b>分支</b> {git?.branch || '-'}</div>
          <div className="deploy-line"><b>当前提交</b> <code>{git?.short || '-'}</code> {git?.subject || ''}</div>
          {git?.dirty && <div className="deploy-line warn">工作区有未提交改动：更新会中止，请先清理或 git stash。</div>}
          {checked && (
            <div className="deploy-line">
              <b>远端</b> <code>{checked.latestShort}</code> {checked.latestSubject}
            </div>
          )}
          {!checked && git?.behind !== null && git?.behind !== undefined && (
            <div className="deploy-line"><b>远端缓存</b> {git.behind === 0 ? '已是最新' : `落后 ${git.behind} 个提交（点「检查更新」刷新）`}</div>
          )}
          {git?.previousCommit && (
            <div className="deploy-line"><b>可回滚提交</b> <code>{git.previousCommit.slice(0, 9)}</code></div>
          )}
        </div>
        <div>
          <div className="deploy-line">
            <b>Web 服务</b> {hasSystemd ? activeLabel(webUnit?.active, Boolean(webUnit?.installed)) : '未检测到 systemd 服务（手动运行）'}
          </div>
          <div className="deploy-line">
            <b>调度进程</b> {schedulerUnit?.installed ? activeLabel(schedulerUnit.active, true) : (status?.scheduler.online ? '在线（sidecar / 手动）' : '未运行')}
            {schedulerUnit?.installed && status?.scheduler.online ? ' · 心跳在线' : ''}
          </div>
          {!hasSystemd && (
            <div className="deploy-line warn">未检测到 easel-web systemd 服务：更新后需要手动重启 easel web，界面无法自动重启。</div>
          )}
        </div>
      </div>
      {error && <div className="env-error" style={{ marginTop: 8 }}>{error}</div>}
      {note && <div className="foot-note" style={{ marginTop: 8 }}>{note}</div>}
      <div className="deploy-actions">
        <button className="btn btn-sm" disabled={busy || running} onClick={() => void checkUpdate()}>检查更新</button>
        <button className="btn btn-sm btn-primary" disabled={busy || running}
          onClick={() => void runAction('update')}>拉取最新并重启</button>
        <button className="btn btn-sm" disabled={busy || running || !hasSystemd}
          title={hasSystemd ? '' : '未检测到 systemd 服务'} onClick={() => void runAction('restart')}>重启服务</button>
        <button className="btn btn-sm" disabled={busy || running || !git?.previousCommit || !hasSystemd}
          title={!git?.previousCommit ? '尚无上次更新记录' : (!hasSystemd ? '未检测到 systemd 服务' : '')}
          onClick={() => void runAction('rollback')}>回滚上一版本</button>
        <button className="btn btn-sm" onClick={() => setLogsOpen((v) => !v)}>{logsOpen ? '收起日志' : '查看日志'}</button>
      </div>
      {op && (
        <div className="deploy-op">
          <div>
            <b>{ACTION_LABELS[op.action] || op.action}</b> · {STATE_LABELS[op.state] || op.state} · {formatTime(op.started)}
            {op.fromCommit && op.toCommit && op.fromCommit !== op.toCommit
              ? ` · ${op.fromCommit.slice(0, 9)} → ${op.toCommit.slice(0, 9)}` : ''}
            {op.detail ? ` · ${op.detail}` : ''}
            {op.error ? ` · ${op.error}` : ''}
          </div>
          {op.lines.length > 0 && <pre className="deploy-lines">{op.lines.slice(-12).join('\n')}</pre>}
        </div>
      )}
      {logsOpen && (
        <div className="deploy-logs">
          <div className="deploy-logs-head">
            <b>服务日志（journalctl · easel-web / easel-scheduler）</b>
            <span className="spacer" />
            <label className="auto-check" style={{ marginTop: 0 }}>
              <input type="checkbox" checked={logsLive} onChange={(event) => setLogsLive(event.target.checked)} /> 实时刷新
            </label>
            <button className="btn btn-sm" disabled={logsLoading} onClick={() => void loadLogs()}>{logsLoading ? '读取中…' : '刷新'}</button>
          </div>
          {logs && !logs.available && <div className="foot-note">无法读取系统日志：{logs.detail || '不可用'}</div>}
          {logs?.available && <pre className="deploy-lines deploy-logs-pre">{logs.lines.join('\n') || '（暂无日志）'}</pre>}
        </div>
      )}
    </div>
  );
}
