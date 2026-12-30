#!/usr/bin/env bash
# Easel 部署脚本：一键安装 / 拉取 deepseek 最新分支并重启生效 / 状态与回滚
#
# 用法：
#   bash scripts/deploy.sh install [--dir /opt/Easel] [--repo URL] [--branch deepseek] [--port 7860]
#   bash scripts/deploy.sh update [--dir DIR] [--branch deepseek] [--port PORT] [--no-restart]
#   bash scripts/deploy.sh install-service [--dir DIR] [--user USER] [--port PORT]
#   bash scripts/deploy.sh restart [--dir DIR] [--port PORT]
#   bash scripts/deploy.sh status [--port PORT]
#   bash scripts/deploy.sh logs [-f]
#   bash scripts/deploy.sh rollback [COMMIT]
#
# 说明：以普通用户运行本脚本；仅在写入 systemd 服务/执行 systemctl 时自动调用 sudo。
set -euo pipefail

DEFAULT_REPO="https://github.com/Saiyuekin/Easel.git"
DEFAULT_BRANCH="deepseek"
DEFAULT_DIR="/opt/Easel"
DEFAULT_PORT="7860"
WEB_SERVICE="easel-web"
SCHEDULER_SERVICE="easel-scheduler"

RED=$'\033[0;31m'
GREEN=$'\033[0;32m'
YELLOW=$'\033[0;33m'
CYAN=$'\033[0;36m'
NC=$'\033[0m'

info() { printf '%s[easel]%s %s\n' "$CYAN" "$NC" "$*"; }
ok() { printf '%s  ✓%s %s\n' "$GREEN" "$NC" "$*"; }
warn() { printf '%s  ⚠%s %s\n' "$YELLOW" "$NC" "$*" >&2; }
die() { printf '%s  ✗ %s%s\n' "$RED" "$*" "$NC" >&2; exit 1; }

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

usage() {
    cat <<'EOF'
Easel 部署脚本

用法：
  bash scripts/deploy.sh install [--dir /opt/Easel] [--repo URL] [--branch deepseek]
                                 [--port 7860] [--user USER] [--no-service]
      在目标目录克隆（或复用已有仓库）、创建 .venv、运行 setup.sh 安装依赖与 dsh，
      然后生成并启动 systemd 服务（easel-web + easel-scheduler）并做健康检查。

  bash scripts/deploy.sh update [--dir DIR] [--branch deepseek] [--port PORT] [--no-restart]
      拉取 origin 最新分支（快进，工作区有改动会中止），按需更新 Python 依赖，
      重启 easel-web / easel-scheduler 服务，并做健康检查与调度进程在线检查。

  bash scripts/deploy.sh install-service [--dir DIR] [--user USER] [--port PORT]
      仅为已有安装生成/更新 systemd 服务并启动（需要 repo 下已有 .venv/bin/easel）。

  bash scripts/deploy.sh restart [--dir DIR] [--port PORT]
  bash scripts/deploy.sh status [--port PORT]
  bash scripts/deploy.sh logs [-f]
  bash scripts/deploy.sh rollback [COMMIT]

说明：
  - 请以普通用户运行本脚本（需要时自动调用 sudo 操作 systemd）；不要把整个脚本用 sudo 运行。
  - 更新脚本默认分支为 deepseek，远程为 origin（你自己的仓库）。
  - 不使用 systemd 的环境：install 时加 --no-service，直接前台运行 easel web（默认会拉起 sidecar 调度器）。
EOF
}

have_systemd() {
    command -v systemctl >/dev/null 2>&1 && [ -d /run/systemd/system ]
}

run_priv() {
    if [ "$(id -u)" -eq 0 ]; then
        "$@"
    else
        sudo "$@"
    fi
}

http_get() {
    local url="$1"
    if command -v curl >/dev/null 2>&1; then
        curl -fsS --max-time 3 "$url"
    else
        python3 - "$url" <<'PY'
import sys, urllib.request
with urllib.request.urlopen(sys.argv[1], timeout=3) as response:
    sys.stdout.write(response.read().decode("utf-8", "replace"))
PY
    fi
}

env_file_value() {
    local root="$1" key="$2" line
    [ -f "$root/.env" ] || return 0
    line="$(grep -E "^${key}=" "$root/.env" | tail -1 || true)"
    [ -n "$line" ] || return 0
    line="${line#*=}"
    line="${line%$'\r'}"
    line="$(printf '%s' "$line" | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//')"
    case "$line" in
        \"*\") line="${line#\"}"; line="${line%\"}" ;;
        \'*\') line="${line#\'}"; line="${line%\'}" ;;
    esac
    printf '%s' "$line"
}

outputs_dir() {
    local root="$1" value=""
    value="${EASEL_OUTPUTS_DIR:-}"
    if [ -z "$value" ]; then value="$(env_file_value "$root" EASEL_OUTPUTS_DIR)"; fi
    if [ -n "$value" ]; then
        case "$value" in
            /*) printf '%s' "$value" ;;
            *) printf '%s/%s' "$root" "$value" ;;
        esac
        return 0
    fi
    value="${EASEL_DATA_DIR:-}"
    if [ -z "$value" ]; then value="$(env_file_value "$root" EASEL_DATA_DIR)"; fi
    if [ -n "$value" ]; then
        case "$value" in
            /*) printf '%s/outputs' "$value" ;;
            *) printf '%s/%s/outputs' "$root" "$value" ;;
        esac
        return 0
    fi
    printf '%s/outputs' "$root"
}

detect_port() {
    local port="$DEFAULT_PORT" env_port unit_port
    if [ -f "$REPO_ROOT/.env" ]; then
        env_port="$(grep -E '^EASEL_PORT=' "$REPO_ROOT/.env" | tail -1 | cut -d= -f2- | tr -d '"'"'"' ' || true)"
        if [[ "$env_port" =~ ^[0-9]+$ ]]; then port="$env_port"; fi
    fi
    if [ -r "/etc/systemd/system/${WEB_SERVICE}.service" ]; then
        unit_port="$(sed -n 's/.*--port[ =]\([0-9]\+\).*/\1/p' "/etc/systemd/system/${WEB_SERVICE}.service" | head -1 || true)"
        if [[ "$unit_port" =~ ^[0-9]+$ ]]; then port="$unit_port"; fi
    fi
    printf '%s' "$port"
}

health_check() {
    local port="$1" url="http://127.0.0.1:${port}/api/status" attempt auto
    for attempt in $(seq 1 30); do
        if http_get "$url" >/dev/null 2>&1; then
            ok "健康检查通过：$url"
            auto="$(http_get "http://127.0.0.1:${port}/api/automation/status" 2>/dev/null || true)"
            if printf '%s' "$auto" | grep -q '"online":[[:space:]]*true'; then
                ok "自动化调度进程在线"
            else
                warn "自动化调度进程尚未在线（检查 easel-scheduler 服务；首次启动可能需要几秒）"
            fi
            return 0
        fi
        sleep 1
    done
    die "健康检查失败：30 秒内 $url 未就绪；查看日志：bash scripts/deploy.sh logs"
}

write_unit() {
    local target="$1" content="$2" tmp
    tmp="$(mktemp)"
    printf '%s' "$content" > "$tmp"
    run_priv install -m 644 "$tmp" "/etc/systemd/system/${target}"
    rm -f "$tmp"
}

install_services() {
    local dir="$1" port="$2" service_user="$3"
    local easel_bin="$dir/.venv/bin/easel"
    [ -x "$easel_bin" ] || die "未找到 $easel_bin：请先运行 bash setup.sh 或 bash scripts/deploy.sh install"
    have_systemd || die "当前系统未使用 systemd，无法安装服务；可直接运行 easel web（默认自带 sidecar 调度器）"
    id "$service_user" >/dev/null 2>&1 || die "服务用户不存在：$service_user"

    write_unit "${WEB_SERVICE}.service" "[Unit]
Description=Easel Web Workbench
After=network.target
Wants=network-online.target

[Service]
Type=simple
User=${service_user}
WorkingDirectory=${dir}
Environment=EASEL_ROOT=${dir}
Environment=PYTHONUNBUFFERED=1
EnvironmentFile=-${dir}/.env
ExecStart=${easel_bin} web --port ${port} --scheduler off
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
"

    write_unit "${SCHEDULER_SERVICE}.service" "[Unit]
Description=Easel Automation Scheduler
After=network.target

[Service]
Type=simple
User=${service_user}
WorkingDirectory=${dir}
Environment=EASEL_ROOT=${dir}
Environment=PYTHONUNBUFFERED=1
EnvironmentFile=-${dir}/.env
ExecStart=${easel_bin} scheduler
# 重启/更新调度器时不误杀正在执行的自动化运行子进程（runner 完成后自行写回 SQLite）
KillMode=process
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
"

    run_priv systemctl daemon-reload
    run_priv systemctl enable "${WEB_SERVICE}.service" "${SCHEDULER_SERVICE}.service" >/dev/null
    run_priv systemctl restart "${WEB_SERVICE}.service" "${SCHEDULER_SERVICE}.service"

    # 允许 Web 进程（服务用户）通过 sudo -n 重启 Easel 服务：设置页「更新与运维」的重启/更新按钮依赖此项。
    local systemctl_path sudoers_tmp
    systemctl_path="$(command -v systemctl || true)"
    if [ -n "$systemctl_path" ]; then
        sudoers_tmp="$(mktemp)"
        cat > "$sudoers_tmp" <<EOF
# Easel Web 更新/重启运维接口（deploy.sh install-service 生成）
${service_user} ALL=(root) NOPASSWD: ${systemctl_path} --no-block restart ${WEB_SERVICE}.service, ${systemctl_path} --no-block restart ${SCHEDULER_SERVICE}.service
EOF
        if command -v visudo >/dev/null 2>&1 && run_priv visudo -cf "$sudoers_tmp" >/dev/null 2>&1; then
            run_priv install -m 440 "$sudoers_tmp" /etc/sudoers.d/easel-deploy
            ok "已配置 sudoers：允许服务用户重启 Easel 服务"
        else
            warn "未能校验/安装 sudoers 规则；页面「重启/更新」可能因缺少 sudo 权限失败（可手动执行 bash scripts/deploy.sh restart）"
        fi
        rm -f "$sudoers_tmp"
    fi

    ok "systemd 服务已安装并启动：${WEB_SERVICE} / ${SCHEDULER_SERVICE}（用户 ${service_user}，端口 ${port}）"
    health_check "$port"
}

cmd_install_service() {
    local dir="$REPO_ROOT" port="$DEFAULT_PORT" service_user=""
    while [ $# -gt 0 ]; do
        case "$1" in
            --dir) dir="$2"; shift 2 ;;
            --port) port="$2"; shift 2 ;;
            --user) service_user="$2"; shift 2 ;;
            -h|--help) usage; return 0 ;;
            *) die "install-service 未知参数：$1" ;;
        esac
    done
    dir="$(cd "$dir" 2>/dev/null && pwd)" || die "目录不存在：$dir"
    if [ -z "$service_user" ]; then
        service_user="${SUDO_USER:-$(stat -c '%U' "$dir" 2>/dev/null || id -un)}"
    fi
    install_services "$dir" "$port" "$service_user"
}

cmd_install() {
    local dir="$DEFAULT_DIR" repo="$DEFAULT_REPO" branch="$DEFAULT_BRANCH"
    local port="$DEFAULT_PORT" service_user="" no_service=false
    while [ $# -gt 0 ]; do
        case "$1" in
            --dir) dir="$2"; shift 2 ;;
            --repo) repo="$2"; shift 2 ;;
            --branch) branch="$2"; shift 2 ;;
            --port) port="$2"; shift 2 ;;
            --user) service_user="$2"; shift 2 ;;
            --no-service) no_service=true; shift ;;
            -h|--help) usage; return 0 ;;
            *) die "install 未知参数：$1" ;;
        esac
    done
    command -v git >/dev/null 2>&1 || die "未找到 git，请先安装 git"
    command -v python3 >/dev/null 2>&1 || die "未找到 python3（需要 Python 3.10+）"
    if [ ! -d "$dir/.git" ]; then
        if [ -d "$dir" ] && [ -n "$(ls -A "$dir" 2>/dev/null || true)" ]; then
            die "$dir 已存在且不是 Git 仓库，已中止（请换目录或先清理）"
        fi
        info "克隆仓库：$repo（分支 $branch）-> $dir"
        if ! mkdir -p "$dir" 2>/dev/null; then
            run_priv mkdir -p "$dir"
            run_priv chown "$(id -un):$(id -gn)" "$dir"
        fi
        git clone --branch "$branch" --single-branch "$repo" "$dir" || die "git clone 失败"
    fi
    cd "$dir"
    if [ ! -x "$dir/.venv/bin/python" ]; then
        python3 -c 'import venv' >/dev/null 2>&1 || die "当前 Python 缺少 venv 模块；Debian/Ubuntu 请先 sudo apt install -y python3-venv"
        info "创建虚拟环境 .venv ..."
        python3 -m venv "$dir/.venv"
        ok "已创建 .venv"
    fi
    info "运行 setup.sh（安装 Python/Web 依赖、DeepSeek Harness 等；首次可能需要几分钟）..."
    if ! bash setup.sh --dsh </dev/null; then
        die "setup.sh 执行失败，请查看上方输出后重试"
    fi
    ok "Easel 依赖与执行引擎已安装完成"
    if [ "$no_service" = true ]; then
        info "已跳过 systemd 服务安装（--no-service）。手动启动：cd $dir && .venv/bin/easel web"
        return 0
    fi
    if ! have_systemd; then
        warn "当前系统未使用 systemd，已跳过服务安装；手动启动：cd $dir && .venv/bin/easel web"
        return 0
    fi
    if [ -z "$service_user" ]; then
        service_user="${SUDO_USER:-$(id -un)}"
    fi
    install_services "$dir" "$port" "$service_user"
}

cmd_update() {
    local dir="$REPO_ROOT" branch="$DEFAULT_BRANCH" port="" no_restart=false
    while [ $# -gt 0 ]; do
        case "$1" in
            --dir) dir="$2"; shift 2 ;;
            --branch) branch="$2"; shift 2 ;;
            --port) port="$2"; shift 2 ;;
            --no-restart) no_restart=true; shift ;;
            -h|--help) usage; return 0 ;;
            *) die "update 未知参数：$1" ;;
        esac
    done
    [ -d "$dir/.git" ] || die "$dir 不是 Git 仓库（请先 git clone -b $branch <repo> $dir）"
    cd "$dir"
    local current old new
    current="$(git rev-parse --abbrev-ref HEAD)"
    if [ "$current" != "$branch" ]; then
        info "切换分支：$current -> $branch"
        git checkout "$branch" || die "切换分支失败"
    fi
    if [ -n "$(git status --porcelain --untracked-files=no)" ]; then
        die "工作区有未提交改动，已中止更新（请先 git stash / 清理后再执行）"
    fi
    info "拉取 origin/$branch ..."
    git fetch origin "$branch"
    old="$(git rev-parse HEAD)"
    git merge --ff-only "origin/$branch" >/dev/null || die "无法快进更新（本地与 origin/$branch 有分叉）"
    new="$(git rev-parse HEAD)"
    mkdir -p "$(outputs_dir "$dir")/_deploy"
    printf '%s\n' "$old" > "$(outputs_dir "$dir")/_deploy/previous_commit"
    if [ "$old" = "$new" ]; then
        info "代码已是最新：${new:0:9}"
    else
        info "代码已更新：${old:0:9} -> ${new:0:9}"
    fi
    if [ -x "$dir/.venv/bin/python" ]; then
        if [ "$old" != "$new" ] && git diff --name-only "$old" "$new" | grep -qE '^(pyproject\.toml|setup\.py|requirements[^/]*\.txt)$'; then
            info "检测到依赖清单变更，更新 Python 依赖 ..."
            "$dir/.venv/bin/python" -m pip install -q --prefer-binary -e . || die "依赖安装失败"
            ok "Python 依赖已更新"
        fi
    else
        warn "未找到 .venv，跳过依赖更新；首次部署请运行 bash setup.sh 或 bash scripts/deploy.sh install"
    fi
    if [ -z "$port" ]; then port="$(detect_port)"; fi
    if [ "$no_restart" = true ]; then
        info "已跳过重启（--no-restart）；手动重启：bash scripts/deploy.sh restart --port $port"
        return 0
    fi
    if ! have_systemd || [ ! -f "/etc/systemd/system/${WEB_SERVICE}.service" ]; then
        warn "未检测到已安装的 systemd 服务，跳过自动重启；请手动重启 easel web（或先执行 bash scripts/deploy.sh install-service）"
        return 0
    fi
    restart_services "$port"
}

restart_services() {
    local port="$1"
    local services=("${WEB_SERVICE}.service")
    if [ -f "/etc/systemd/system/${SCHEDULER_SERVICE}.service" ]; then
        services+=("${SCHEDULER_SERVICE}.service")
    fi
    info "重启服务：${services[*]} ..."
    run_priv systemctl restart "${services[@]}"
    ok "服务已重启"
    health_check "$port"
}

cmd_restart() {
    local port=""
    while [ $# -gt 0 ]; do
        case "$1" in
            --port) port="$2"; shift 2 ;;
            --dir) shift 2 ;;
            -h|--help) usage; return 0 ;;
            *) die "restart 未知参数：$1" ;;
        esac
    done
    have_systemd || die "未检测到 systemd；请手动重启 easel web 进程"
    [ -f "/etc/systemd/system/${WEB_SERVICE}.service" ] || die "未安装 easel-web 服务；请先执行 bash scripts/deploy.sh install-service"
    [ -z "$port" ] && port="$(detect_port)"
    restart_services "$port"
}

cmd_status() {
    local port=""
    while [ $# -gt 0 ]; do
        case "$1" in
            --port) port="$2"; shift 2 ;;
            -h|--help) usage; return 0 ;;
            *) die "status 未知参数：$1" ;;
        esac
    done
    [ -z "$port" ] && port="$(detect_port)"
    cd "$REPO_ROOT"
    info "目录：$REPO_ROOT"
    if [ -d .git ]; then
        info "分支：$(git rev-parse --abbrev-ref HEAD 2>/dev/null)  提交：$(git log --oneline -1 2>/dev/null)"
    fi
    if have_systemd && [ -f "/etc/systemd/system/${WEB_SERVICE}.service" ]; then
        local svc state
        for svc in "$WEB_SERVICE" "$SCHEDULER_SERVICE"; do
            if [ -f "/etc/systemd/system/${svc}.service" ]; then
                state="$(systemctl is-active "${svc}.service" 2>/dev/null || true)"
                printf '  %-18s %s\n' "$svc" "${state:-unknown}"
            fi
        done
    else
        warn "未检测到 easel-web systemd 服务（可能以手动方式运行 easel web）"
    fi
    if http_get "http://127.0.0.1:${port}/api/status" >/dev/null 2>&1; then
        ok "Web 健康检查通过：http://127.0.0.1:${port}/api/status"
        if http_get "http://127.0.0.1:${port}/api/automation/status" 2>/dev/null | grep -q '"online":[[:space:]]*true'; then
            ok "自动化调度进程在线"
        else
            warn "自动化调度进程未在线（easel-scheduler 未运行或未安装）"
        fi
    else
        warn "Web 未响应：http://127.0.0.1:${port}/api/status"
    fi
}

cmd_logs() {
    local follow=()
    while [ $# -gt 0 ]; do
        case "$1" in
            -f|--follow) follow=(-f); shift ;;
            -h|--help) usage; return 0 ;;
            *) die "logs 未知参数：$1" ;;
        esac
    done
    have_systemd || die "未检测到 systemd，无法使用 journalctl；请直接查看 easel web 终端输出"
    local units=(-u "${WEB_SERVICE}.service")
    if [ -f "/etc/systemd/system/${SCHEDULER_SERVICE}.service" ]; then
        units+=(-u "${SCHEDULER_SERVICE}.service")
    fi
    run_priv journalctl "${units[@]}" -n 150 --no-pager "${follow[@]}"
}

cmd_rollback() {
    local target="${1:-}" dir="$REPO_ROOT" port=""
    [ $# -gt 0 ] && shift
    while [ $# -gt 0 ]; do
        case "$1" in
            --port) port="$2"; shift 2 ;;
            -h|--help) usage; return 0 ;;
            *) die "rollback 未知参数：$1" ;;
        esac
    done
    cd "$dir"
    if [ -n "$(git status --porcelain --untracked-files=no)" ]; then
        die "工作区有未提交改动，已中止回滚（请先 git stash / 清理后再执行）"
    fi
    if [ -z "$target" ]; then
        [ -f "$(outputs_dir "$dir")/_deploy/previous_commit" ] || die "没有可回滚的上一次提交记录（请指定 COMMIT）"
        target="$(cat "$(outputs_dir "$dir")/_deploy/previous_commit")"
    fi
    git rev-parse --verify "$target^{commit}" >/dev/null 2>&1 || die "无效提交：$target"
    info "回滚代码到：$target"
    git reset --hard "$target" >/dev/null
    if [ -x "$dir/.venv/bin/python" ]; then
        "$dir/.venv/bin/python" -m pip install -q --prefer-binary -e . || warn "依赖更新失败，请手动 pip install -e ."
    fi
    if have_systemd && [ -f "/etc/systemd/system/${WEB_SERVICE}.service" ]; then
        [ -z "$port" ] && port="$(detect_port)"
        restart_services "$port"
    else
        warn "未检测到 systemd 服务，请手动重启 easel web 使回滚生效"
    fi
}

case "${1:-}" in
    install) shift; cmd_install "$@" ;;
    update) shift; cmd_update "$@" ;;
    install-service) shift; cmd_install_service "$@" ;;
    restart) shift; cmd_restart "$@" ;;
    status) shift; cmd_status "$@" ;;
    logs) shift; cmd_logs "$@" ;;
    rollback) shift; cmd_rollback "$@" ;;
    -h|--help|help) usage ;;
    *) usage >&2; exit 2 ;;
esac
