import { useEffect, useRef, useState } from 'react';
import {
  ApiError, fetchEnvJob, fetchHarnessModels, fetchHarnessPackageJob, fetchHarnessSettings,
  fetchHarnessVersions, installHarness, saveHarnessSettings, uninstallHarness, updateHarness,
} from '../lib/api';
import type { HarnessModel, HarnessPackageJob, HarnessSettingsResponse, HarnessVersionInfo } from '../lib/api';
import SettingsSelect from './SettingsSelect';
import CodexConnection from './CodexConnection';

type PackageAction = 'install' | 'update' | 'uninstall';

const ACTION_LABELS: Record<PackageAction, string> = {
  install: '安装', update: '更新', uninstall: '卸载',
};

export default function HarnessSettings({ onChange, onSelect, previewRequest, onPreviewHandled }: {
  onChange: (runtime: string) => void;
  onSelect: (runtime: string) => void;
  previewRequest?: { runtime: string };
  onPreviewHandled?: () => void;
}) {
  const [settings, setSettings] = useState<HarnessSettingsResponse | null>(null);
  const [runtime, setRuntime] = useState('api');
  const [model, setModel] = useState('');
  const [sandbox, setSandbox] = useState('workspace-write');
  const [autoApprove, setAutoApprove] = useState(false);
  const [effort, setEffort] = useState('');
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState('');
  const [catalogs, setCatalogs] = useState<Record<string, HarnessModel[]>>({});
  const [modelLoading, setModelLoading] = useState(false);
  const [modelNote, setModelNote] = useState('');
  const [refresh, setRefresh] = useState(0);
  const [settingsLoading, setSettingsLoading] = useState(true);
  const [pkgJob, setPkgJob] = useState<{
    jobId: string;
    runtime: string;
    action: PackageAction;
    state: 'running' | 'ok' | 'fail';
    line: string;
    detail: string;
  } | null>(null);
  const [versions, setVersions] = useState<Record<string, HarnessVersionInfo>>({});
  const modelRequest = useRef(0);
  const pkgPollSeq = useRef(0);
  const handledPreview = useRef<{ runtime: string } | undefined>(undefined);

  const reloadAgents = async () => {
    try {
      setSettings(await fetchHarnessSettings());
    } catch {
      /* 安装/卸载后的状态刷新失败时保留当前列表，用户可手动「重新读取」 */
    }
  };
  const reloadVersions = async () => {
    try {
      setVersions((await fetchHarnessVersions()).versions || {});
    } catch { /* 版本检查失败时保留已有信息 */ }
  };
  const pollPackageJob = async (jobId: string, runtimeId: string, action: PackageAction) => {
    const sequence = ++pkgPollSeq.current;
    let failures = 0;
    for (;;) {
      // eslint-disable-next-line no-await-in-loop
      await new Promise((resolve) => setTimeout(resolve, 1500));
      if (pkgPollSeq.current !== sequence) return;
      let st;
      try {
        // eslint-disable-next-line no-await-in-loop
        st = await fetchEnvJob(jobId);
      } catch {
        failures += 1;
        if (failures >= 3) {
          if (pkgPollSeq.current === sequence) {
            setPkgJob({ jobId, runtime: runtimeId, action, state: 'fail', line: '',
              detail: '任务状态查询失败（服务可能已重启）' });
          }
          break;
        }
        continue;
      }
      if (pkgPollSeq.current !== sequence) return;
      const last = (st.lines || []).filter((line) => line.trim()).slice(-1)[0] || '';
      if (st.state === 'running') {
        setPkgJob({ jobId, runtime: runtimeId, action, state: 'running', line: last || '处理中…', detail: '' });
        continue;
      }
      const detail = st.result?.detail || last || '';
      setPkgJob({
        jobId, runtime: runtimeId, action, state: st.state === 'ok' ? 'ok' : 'fail', line: '', detail,
      });
      break;
    }
  };
  const resumePackageJob = async (job: HarnessPackageJob) => {
    if (job.state !== 'running') return;
    const last = (job.lines || []).filter((line) => line.trim()).slice(-1)[0] || '';
    setPkgJob({ jobId: job.jobId, runtime: job.id, action: job.action, state: 'running',
      line: last || '处理中…', detail: '' });
    await pollPackageJob(job.jobId, job.id, job.action);
    await reloadAgents();
    await reloadVersions();
  };

  useEffect(() => {
    let alive = true;
    setSettingsLoading(true);
    setNote('');
    fetchHarnessSettings().then((value) => {
      if (!alive) return;
      setSettings(value);
      setRuntime(value.runtime);
      setModel(value.models[value.runtime] || '');
      setSandbox(value.sandbox);
      setAutoApprove(value.codex_auto_approve ?? false);
      setEffort(value.codex_effort || '');
      onChange(value.runtime);
      onSelect(value.runtime);
      if (value.packageJob?.state === 'running') void resumePackageJob(value.packageJob);
    }).catch((error) => {
      if (alive) setNote(`读取失败：${error instanceof Error ? error.message : String(error)}`);
    }).finally(() => {
      if (alive) setSettingsLoading(false);
    });
    return () => { alive = false; modelRequest.current += 1; pkgPollSeq.current += 1; };
  }, [onChange, onSelect, refresh]);

  // 已安装版本 vs npm latest：用于显示「有新版本」与更新按钮；失败不阻塞设置页。
  useEffect(() => {
    let alive = true;
    fetchHarnessVersions().then((value) => {
      if (alive) setVersions(value.versions || {});
    }).catch(() => { /* 版本检查失败时仅不显示更新提示 */ });
    return () => { alive = false; };
  }, [refresh]);

  // A detected local CLI opens a preview here; saving remains the only mutation.
  useEffect(() => {
    if (!previewRequest || previewRequest === handledPreview.current || settingsLoading || !settings || busy) return;
    handledPreview.current = previewRequest;
    onPreviewHandled?.();
    if (settings.locked) {
      setNote('启动环境已固定底座，无法切换执行引擎。');
      return;
    }
    const agent = settings.agents.find((item) => item.id === previewRequest.runtime);
    if (!agent) return;
    setRuntime(agent.id);
    setModel(settings.models[agent.id] || '');
    setEffort(settings.codex_effort || '');
    modelRequest.current += 1;
    setModelLoading(false);
    setModelNote('');
    setNote('');
    onSelect(agent.id);
  }, [previewRequest, settingsLoading, settings, busy, onSelect, onPreviewHandled]);

  const selected = settings?.agents.find((agent) => agent.id === runtime);
  const nativeModels = catalogs[runtime] || [];
  const pullModels = async () => {
    const requested = runtime;
    const sequence = ++modelRequest.current;
    setModelLoading(true);
    setModelNote('');
    try {
      const result = await fetchHarnessModels(requested);
      if (modelRequest.current !== sequence) return;
      setCatalogs((previous) => ({ ...previous, [requested]: result.models }));
      if (!result.models.length) setModelNote('原生 CLI 没有返回模型，可使用默认模型或手动填写。');
    } catch (error) {
      if (modelRequest.current === sequence) {
        setModelNote(`读取失败：${error instanceof Error ? error.message : String(error)}`);
      }
    } finally {
      if (modelRequest.current === sequence) setModelLoading(false);
    }
  };
  const save = async () => {
    setBusy(true);
    setNote('');
    try {
      const value = await saveHarnessSettings(runtime, model, sandbox, runtime === 'codex' ? autoApprove : undefined,
        runtime === 'codex' ? effort : undefined);
      setSettings(value);
      onChange(value.runtime);
      setNote('已保存，请新建对话；旧对话仍保留在原底座，不迁移历史。');
    } catch (error) {
      setNote(`保存失败：${error instanceof Error ? error.message : String(error)}`);
    } finally {
      setBusy(false);
    }
  };
  const pkgRunning = pkgJob?.state === 'running';
  const runningFor = (id: string, action: PackageAction) =>
    pkgJob?.state === 'running' && pkgJob.runtime === id && pkgJob.action === action;
  const runPackageAction = async (action: PackageAction) => {
    if (!selected || !settings) return;
    const engine = selected;
    if (action === 'uninstall'
      && !window.confirm(`确定卸载 ${engine.label}？将执行 npm uninstall -g，并移除本机全局 CLI。`)) return;
    setPkgJob({ jobId: '', runtime: engine.id, action, state: 'running',
      line: `启动${ACTION_LABELS[action]}…`, detail: '' });
    try {
      const request = action === 'install' ? installHarness(engine.id)
        : action === 'update' ? updateHarness(engine.id) : uninstallHarness(engine.id);
      const { jobId } = await request;
      await pollPackageJob(jobId, engine.id, action);
    } catch (error) {
      if (error instanceof ApiError && error.status === 409) {
        try {
          const active = (await fetchHarnessPackageJob()).job;
          if (active && active.state === 'running') {
            const last = (active.lines || []).filter((line) => line.trim()).slice(-1)[0] || '';
            setPkgJob({ jobId: active.jobId, runtime: active.id, action: active.action, state: 'running',
              line: last || '处理中…', detail: '' });
            await pollPackageJob(active.jobId, active.id, active.action);
            await reloadAgents();
            await reloadVersions();
            return;
          }
        } catch {
          /* 接续查询失败时保留原始错误提示 */
        }
      }
      setPkgJob({ jobId: '', runtime: engine.id, action, state: 'fail', line: '',
        detail: error instanceof Error ? error.message : String(error) });
    }
    await reloadAgents();
    await reloadVersions();
  };

  return (
    <section className="st-panel active harness-settings" aria-label="Agent 底座设置">
      <div className="panel-top">
        <strong>Agent 底座</strong>
        <span className="desc">选择仅聊天，或使用 Agent 执行工具</span>
        <span className="spacer" />
        <button className="btn btn-sm" disabled={!settings || settingsLoading || busy || pkgRunning || settings.locked || !selected?.installed}
          onClick={() => void save()}>{busy ? '保存中…' : '保存底座'}</button>
        <button className="btn btn-sm" disabled={settingsLoading || busy}
          onClick={() => setRefresh((previous) => previous + 1)}>{settingsLoading ? '读取中…' : '重新读取'}</button>
      </div>
      <div className="settings-field">
        <span className="settings-field-label">执行引擎</span>
        <div className="settings-field-body">
          <div className="settings-engine-control">
            <SettingsSelect label="执行引擎" value={runtime} disabled={!settings || settingsLoading || busy || pkgRunning || settings.locked}
              options={(settings?.agents || [{ id: 'api', label: '仅聊天模式', installed: true }])
                .map((agent) => ({
                value: agent.id,
                label: `${agent.label}${agent.installed ? '' : '（未安装 / 未配置）'}`,
              }))}
              onChange={(value) => {
                setRuntime(value);
                setModel(settings?.models[value] || '');
                setEffort(settings?.codex_effort || '');
                modelRequest.current += 1;
                setModelLoading(false);
                setModelNote('');
                setNote('');
                onSelect(value);
              }} />
            <span className="settings-help">
              <button type="button" className="settings-help-trigger" aria-label="仅聊天模式说明"
                aria-describedby="chat-only-help">ⓘ</button>
              <span id="chat-only-help" className="settings-help-tooltip" role="tooltip">
                仅聊天模式直接调用模型 API，适合问答、写作和内容分析，不启动 Agent，
                不能操作本机文件、运行命令、使用浏览器或执行技能。请在下方配置模型、API 地址和 Key；
                需要工具时可切换到 DeepSeek Harness、OpenCode、Codex、Hermes 或其它 Agent。切换后请新建对话，旧历史保留。
              </span>
            </span>
          </div>
          <p className="desc">{runtime === 'api' ? '模型 API 直连 · 无需安装 Agent，模型在下方配置'
            : `${selected?.protocol || ''} · 连接由适配器管理，无需另选连接方式`}</p>
          <p className="desc">安装时默认安装 DeepSeek Harness，也可先跳过，进入这里选择已安装的其它引擎。选择引擎可查看对应配置，只有「保存底座」才切换；认证沿用各引擎自身配置。</p>
          {selected?.installable && (() => {
            const version = versions[selected.id];
            const jobHere = pkgJob && pkgJob.runtime === selected.id ? pkgJob : null;
            let versionNote = '';
            if (selected.installed) {
              if (version?.installedVersion) {
                if (version.updateAvailable && version.latestVersion) {
                  versionNote = `发现新版本 ${version.latestVersion}（当前 ${version.installedVersion}）`;
                } else if (version.latestVersion) {
                  versionNote = `已是最新版本（${version.installedVersion}）`;
                } else {
                  versionNote = `已安装版本 ${version.installedVersion}`;
                }
              } else if (version?.error) {
                versionNote = `版本检查失败：${version.error}`;
              }
            } else if (version?.latestVersion) {
              versionNote = `将安装最新版本 ${version.latestVersion}`;
            } else if (version?.error) {
              versionNote = `版本检查失败：${version.error}`;
            }
            return (
              <>
                <div className="harness-package-actions">
                  {!selected.installed ? (
                    <button className="btn btn-sm btn-fill" disabled={pkgRunning || settingsLoading || busy}
                      onClick={() => void runPackageAction('install')}>
                      {runningFor(selected.id, 'install') ? '安装中…' : `安装 ${selected.label}（最新版）`}
                    </button>
                  ) : (
                    <>
                      {version?.updateAvailable && version.latestVersion && (
                        <button className="btn btn-sm btn-fill" disabled={pkgRunning || settingsLoading || busy}
                          onClick={() => void runPackageAction('update')}>
                          {runningFor(selected.id, 'update') ? '更新中…' : `更新到 ${version.latestVersion}`}
                        </button>
                      )}
                      <button className="btn btn-sm" disabled={pkgRunning || settingsLoading || busy || settings?.runtime === selected.id}
                        title={settings?.runtime === selected.id ? '当前正在使用该底座，请先切换到其它引擎或仅聊天模式' : '卸载 npm 全局 CLI'}
                        onClick={() => void runPackageAction('uninstall')}>
                        {runningFor(selected.id, 'uninstall') ? '卸载中…' : `卸载 ${selected.label}`}
                      </button>
                    </>
                  )}
                  {jobHere && (
                    <span className={`harness-package-status ${jobHere.state}`} role="status">
                      {jobHere.state === 'running' ? (jobHere.line || '处理中…')
                        : jobHere.state === 'ok'
                          ? `${ACTION_LABELS[jobHere.action]}完成`
                          : `${ACTION_LABELS[jobHere.action]}失败：${jobHere.detail || '请查看服务日志'}`}
                    </span>
                  )}
                  {pkgRunning && !jobHere && pkgJob && (
                    <span className="harness-package-status running" role="status">
                      另一个底座正在{ACTION_LABELS[pkgJob.action]}，请稍候…
                    </span>
                  )}
                  {!pkgRunning && versionNote && (
                    <span className={`harness-package-status${version?.updateAvailable ? ' warn' : ''}`} role="status">{versionNote}</span>
                  )}
                </div>
              </>
            );
          })()}
          {selected?.installable && <p className="desc">安装/更新均在后台执行 npm 全局命令（默认 latest，可用 EASEL_DSH_VERSION 固定 dsh 版本），完成后自动刷新状态；卸载前请确认当前底座不是该引擎。</p>}
          {runtime === 'deepseek' && <p className="desc">DeepSeek Harness 通过标准 ACP（dsh --profile acp）驱动。推荐直接在「模型配置 → 对话与脚本」填写统一模型配置，保存后自动生成 dsh 覆盖层（--patch）并传给 dsh；留空则沿用 dsh 原生设置（dsh web → 设置 → 模型）。改动下一轮对话生效，无需重启 Easel。</p>}
          {runtime === 'hermes' && <p className="desc">Hermes 使用独立的 easel profile；请按安装提示创建并配置它。Easel 不复制默认 profile 的配置或凭证。</p>}
          {selected && !selected.installed && !selected.installable && (
            <p className="desc" role="status">未检测到 {selected.label}。请确认 CLI 已安装在运行 Web 的服务器账户下，并检查启动 PATH；
              安装或调整路径后重启 Web。原有配置未删除，安装前不能保存为执行引擎。</p>
          )}
          {runtime !== settings?.runtime && <p className="desc">当前为配置预览；请先「保存底座」，再保存下方 API 配置。旧对话不迁移。</p>}
        </div>
      </div>
      {runtime !== 'api' && (
        <>
          <div className="settings-field">
            <label className="settings-field-label" htmlFor="harness-model">模型覆盖</label>
            <div className="settings-field-body">
              {(runtime === 'codex' || runtime === 'opencode' || runtime === 'hermes') && (
                <div className="settings-native-models">
                  <SettingsSelect label="原生模型" value={model} disabled={busy || settings?.locked}
                    options={[
                      { value: '', label: '使用原生默认模型' },
                      ...nativeModels.map((item) => ({ value: item.id,
                        label: `${item.label}${item.default ? '（原生默认）' : ''}` })),
                      ...(model && !nativeModels.some((item) => item.id === model)
                        ? [{ value: model, label: `${model}（当前 / 自定义）` }] : []),
                    ]} onChange={(value) => { setModel(value); setEffort(''); }} />
                  <button className="btn btn-sm" disabled={modelLoading || busy || !selected?.installed}
                    onClick={() => void pullModels()}>{modelLoading ? '读取中…' : '拉取模型'}</button>
                </div>
              )}
              <input id="harness-model" className="mock" value={model} disabled={busy || settings?.locked} maxLength={240}
                onChange={(event) => { setModel(event.target.value); setEffort(''); }}
                placeholder={runtime === 'codex' ? '留空使用 Codex 原生配置'
                  : runtime === 'deepseek' ? '留空使用统一模型 / dsh 原生默认模型'
                  : runtime === 'hermes' ? '留空使用 Hermes 原生配置' : 'provider/model；留空使用原生配置'} />
              <p className="desc">可从原生 CLI 列表选择，也可手动填写；留空沿用原生默认模型，不修改其它底座的供应商配置。
                {runtime === 'deepseek' ? ' 填写后将作为模型覆盖写入生成的 dsh 覆盖层。' : ''}
                模型是否可用仍取决于当前账号、供应商和原生 CLI 支持。</p>
              {modelNote && <p className="desc" role="status">{modelNote}</p>}
            </div>
          </div>
          {runtime === 'codex' && (
            <>
            <div className="settings-field">
              <span className="settings-field-label">推理强度</span>
              <div className="settings-field-body">
                <SettingsSelect label="Codex 推理强度" value={effort} disabled={busy || settings?.locked}
                  options={[
                    { value: '', label: '使用原生默认强度' },
                    ...((nativeModels.find(item => model ? item.id === model : item.default)?.efforts || [])
                      .map(value => ({ value, label: value }))),
                    ...(effort && !(nativeModels.find(item => model ? item.id === model : item.default)?.efforts || []).includes(effort)
                      ? [{ value: effort, label: `${effort}（已保存，请拉取模型核对）` }] : []),
                  ]} onChange={setEffort} />
                <p className="desc">拉取模型后显示该模型支持的强度；更换模型时恢复默认，避免沿用不兼容的选项。</p>
              </div>
            </div>
            <CodexConnection model={model} effort={effort} disabled={!selected?.installed || settingsLoading} />
            <div className="settings-field">
              <span className="settings-field-label">Codex 沙箱</span>
              <div className="settings-field-body">
                <SettingsSelect label="Codex 沙箱" value={sandbox} disabled={busy || settings?.locked}
                  options={[
                    { value: 'workspace-write', label: '项目工作区写入' },
                    { value: 'read-only', label: '只读' },
                  ]}
                  onChange={setSandbox} />
                <p className="desc">保留所选沙箱边界，不授予系统完全访问权限。</p>
              </div>
            </div>
            <div className="settings-field">
              <label className="settings-field-label" htmlFor="codex-auto-approve">永久通过授权</label>
              <div className="settings-field-body">
                <button id="codex-auto-approve" type="button" role="switch"
                  aria-checked={autoApprove} aria-label="永久通过授权"
                  aria-describedby="codex-auto-approve-help" className="settings-permission-switch"
                  disabled={busy || settingsLoading || !settings || settings.locked}
                  onClick={() => setAutoApprove((previous) => !previous)}>
                  <span className="settings-permission-switch__thumb" />
                </button>
                <p id="codex-auto-approve-help" className="desc">保存后持续生效，仅影响 Easel 的 Codex：
                  自动批准普通文件读取、搜索、Git 查看/拉取，以及项目工作区内的文件修改授权。
                  sudo、删除、系统修改、执行脚本及无法判断安全性的操作仍需确认；不是无限权限，可随时关闭。</p>
              </div>
            </div>
            </>
          )}
          <p className="desc">认证由原生 CLI 管理，Easel 不迁移密钥。未自动批准的额外权限需在对话中确认；
            OpenCode / 通用 ACP 使用其原生权限策略，不是 Codex 沙箱。</p>
          {!selected?.installed && <p className="desc"><code>{selected?.install_hint}</code></p>}
          {runtime === 'deepseek' && <p className="desc">统一模型配置保存后会自动同步给 dsh（Key 只通过启动环境变量传递，不写入 dsh 配置文件）；未填写统一模型时沿用 dsh 原生设置（dsh web → 设置 → 模型）。换 Key 或换模型对下一轮对话即时生效。</p>}
          {runtime === 'hermes' && <p className="desc">Easel 固定使用 Hermes 的独立 easel profile；认证仍由 Hermes 管理。请先创建并配置该 profile，再把 Easel 技能同步到它的 HERMES_HOME。</p>}
          <p className="desc">{runtime === 'codex'
            ? '登录后可点击「测试连接」确认模型可用，再保存底座并新建对话。'
            : '“已安装”仅表示找到 CLI，不代表模型已登录；保存后请发送消息验证。'}</p>
        </>
      )}
      {settings?.locked && <p className="desc">启动环境 EASEL_AGENT_RUNTIME 已固定底座，请修改启动环境后重启。</p>}
      {note && <div className={`save-note${note.includes('失败') ? ' err' : ''}`} role="status">{note}</div>}
    </section>
  );
}
