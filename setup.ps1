# 注意：本文件为 UTF-8 with BOM。Windows PowerShell 5.1 需 BOM 才能正确解析中文字符串（否则报「语法错误」）；请勿移除。
param(
    [switch]$SkipOpenClaw,
    [switch]$Dsh,
    [switch]$NonInteractive,
    [switch]$Plain
)

$ErrorActionPreference = 'Stop'
if ($SkipOpenClaw -and $Dsh) { throw '不能同时指定 -SkipOpenClaw 和 -Dsh。' }
# DeepSeek Harness 版本钉住：dsh 处于 developer preview（官方预告 breaking changes），EASEL_DSH_VERSION 可显式覆盖。
$Dsh = -not $SkipOpenClaw
$script:DshVersion = if ($env:EASEL_DSH_VERSION) { $env:EASEL_DSH_VERSION } else { '0.4.0-rc.1' }
# 默认安装 DeepSeek Harness（dsh）；-SkipOpenClaw 仅安装 Web（仅聊天模式）。
$Root = (Resolve-Path (Split-Path -Parent $MyInvocation.MyCommand.Path)).Path
$Venv = Join-Path $Root '.venv'
$Python = Join-Path $Venv 'Scripts\python.exe'
$env:PYTHONUTF8 = '1'
$script:InstallStartedAt = Get-Date
$script:InstallCompleted = $false
$script:InstallFatalMessage = $null
$script:InstallReportPath = Join-Path $Root 'outputs\_install\last-install.json'
$script:InstallLogDir = Join-Path $Root 'outputs\_install\logs'
$script:InstallLogs = New-Object System.Collections.ArrayList
$script:StepTimings = New-Object System.Collections.ArrayList
$script:CurrentStepName = $null
$script:CurrentStepStartedAt = $null
$script:TuiEnabled = $false
$script:TuiStepTotal = 8
$script:TuiSteps = @(
    [pscustomobject]@{ Index = '1/8'; Title = '检查系统环境'; Status = 'pending' }
    [pscustomobject]@{ Index = '2/8'; Title = '检测 DeepSeek Harness'; Status = 'pending' }
    [pscustomobject]@{ Index = '3/8'; Title = '安装 Easel 运行依赖'; Status = 'pending' }
    [pscustomobject]@{ Index = '4/8'; Title = '构建 Web 工作台'; Status = 'pending' }
    [pscustomobject]@{ Index = '5/8'; Title = '安装 Playwright Chromium'; Status = 'pending' }
    [pscustomobject]@{ Index = '6/8'; Title = '初始化 Easel profile'; Status = 'pending' }
    [pscustomobject]@{ Index = '7/8'; Title = '同步 skills 与配置'; Status = 'pending' }
    [pscustomobject]@{ Index = '8/8'; Title = '启动并验证'; Status = 'pending' }
)
$script:CurrentStepIndex = $null
$script:CurrentStepSubtitle = ''
$script:TuiMessages = New-Object System.Collections.ArrayList
$script:TuiFatalMessage = ''
$script:TuiLogo = @(
    '    _____    _    ____  _____ _'
    '   | ____|  / \  / ___|| ____| |'
    '   |  _|   / _ \ \___ \|  _| | |'
    '   | |___ / ___ \ ___) | |___| |___'
    '   |_____/_/   \_\____/|_____|_____|'
)
$script:TuiSpinnerAvailable = $false
$script:TuiSpinnerPosition = $null
$script:TuiPreviousOutputEncoding = $null
$script:TuiDetailsExpanded = $false

function Add-TuiMessage([string]$Message, [string]$Color = 'Cyan', [switch]$KeepAll) {
    if (-not $script:TuiEnabled) { return }
    foreach ($line in @((Get-NormalizedLines $Message))) {
        [void]$script:TuiMessages.Add([pscustomobject]@{ Text = $line; Color = $Color })
    }
    if (-not $KeepAll) {
        while ($script:TuiMessages.Count -gt 14) { $script:TuiMessages.RemoveAt(0) }
    }
}

function Info($Message) {
    if ($script:TuiEnabled) { Add-TuiMessage "[easel] $Message" 'Cyan' } else { Write-Host "[easel] $Message" -ForegroundColor Cyan }
    if ($script:TuiEnabled -and $script:CurrentStepIndex) { Render-TuiProgress $script:CurrentStepSubtitle }
}
function Ok($Message) {
    if ($script:TuiEnabled) { Add-TuiMessage "[OK] $Message" 'Green' } else { Write-Host "  [OK] $Message" -ForegroundColor Green }
    if ($script:TuiEnabled -and $script:CurrentStepIndex) { Render-TuiProgress $script:CurrentStepSubtitle }
}
function Warn($Message) {
    if ($script:TuiEnabled) { Add-TuiMessage "[!] $Message" 'Yellow' } else { Write-Host "  [!] $Message" -ForegroundColor Yellow }
    if ($script:TuiEnabled -and $script:CurrentStepIndex) { Render-TuiProgress $script:CurrentStepSubtitle }
}

function Test-UsableKey($Value) {
    return -not [string]::IsNullOrWhiteSpace($Value) -and $Value -notmatch 'REPLACE_ME|your[-_ ]?api[-_ ]?key'
}

# 轻量 TUI 只负责选择和恢复操作；安装核心仍由下面的普通 PowerShell 函数执行。
# 不依赖第三方模块，确保 Python/venv 尚未创建时也能启动；重定向、CI 和
# -NonInteractive 自动回到原来的纯文本模式。
function Initialize-Tui {
    if ($Plain -or $NonInteractive -or $env:CI -or -not [Environment]::UserInteractive -or
        [Console]::IsInputRedirected -or [Console]::IsOutputRedirected) { return }
    try {
        $null = [Console]::WindowWidth
        if ([Console]::WindowWidth -lt 40) { return }
        $null = [Console]::KeyAvailable
        $script:TuiPreviousOutputEncoding = [Console]::OutputEncoding
        [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false
        $script:TuiEnabled = $true
        $spinnerType = 'EaselTuiSpinner' -as [type]
        if (-not $spinnerType) {
            $spinnerSource = @'
using System;
using System.Threading;

public static class EaselTuiSpinner
{
    private static readonly object Gate = new object();
    private static readonly string[] Frames = new string[] { "⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏" };
    private static Timer timer;
    private static int frame;
    private static int left;
    private static int top;

    public static void Start(int cursorLeft, int cursorTop)
    {
        lock (Gate)
        {
            if (timer != null) timer.Dispose();
            left = cursorLeft;
            top = cursorTop;
            frame = 0;
            timer = new Timer(Tick, null, 100, 100);
        }
    }

    public static void Stop()
    {
        lock (Gate)
        {
            if (timer != null) timer.Dispose();
            timer = null;
        }
    }

    private static void Tick(object state)
    {
        lock (Gate)
        {
            if (timer == null) return;
            try
            {
                int oldLeft = Console.CursorLeft;
                int oldTop = Console.CursorTop;
                ConsoleColor oldColor = Console.ForegroundColor;
                Console.SetCursorPosition(left, top);
                Console.ForegroundColor = ConsoleColor.Yellow;
                Console.Write(Frames[frame]);
                Console.ForegroundColor = oldColor;
                frame = (frame + 1) % Frames.Length;
                Console.SetCursorPosition(oldLeft, oldTop);
            }
            catch { }
        }
    }
}
'@
            try {
                Add-Type -TypeDefinition $spinnerSource -ErrorAction Stop | Out-Null
                $spinnerType = 'EaselTuiSpinner' -as [type]
            } catch { $spinnerType = $null }
        }
        $script:TuiSpinnerAvailable = ($null -ne $spinnerType)
    } catch {
        $script:TuiEnabled = $false
        Restore-TuiConsoleEncoding
    }
}

function Stop-TuiSpinner {
    if ($script:TuiSpinnerAvailable) { [EaselTuiSpinner]::Stop() }
}

function Restore-TuiConsoleEncoding {
    if ($null -ne $script:TuiPreviousOutputEncoding) {
        try { [Console]::OutputEncoding = $script:TuiPreviousOutputEncoding } catch { }
        $script:TuiPreviousOutputEncoding = $null
    }
}

function Update-TuiDetailsFromKeys {
    if (-not $script:TuiEnabled) { return $false }
    $changed = $false
    try {
        while ([Console]::KeyAvailable) {
            $key = [Console]::ReadKey($true)
            if ($key.Key -eq [ConsoleKey]::DownArrow -and -not $script:TuiDetailsExpanded) {
                $script:TuiDetailsExpanded = $true
                $changed = $true
            } elseif ($key.Key -eq [ConsoleKey]::UpArrow -and $script:TuiDetailsExpanded) {
                $script:TuiDetailsExpanded = $false
                $changed = $true
            }
        }
    } catch { }
    return $changed
}

function Wait-TuiRetryDelay([int]$Milliseconds = 500) {
    $deadline = (Get-Date).AddMilliseconds($Milliseconds)
    while ((Get-Date) -lt $deadline) {
        if ($script:TuiEnabled -and (Update-TuiDetailsFromKeys)) {
            Render-TuiProgress $script:CurrentStepSubtitle
        }
        Start-Sleep -Milliseconds 100
    }
}

function ConvertTo-ProcessArgument([string]$Argument) {
    # Windows CRT quoting: double trailing backslashes and those before quotes.
    if ([string]::IsNullOrEmpty($Argument)) { return '""' }
    if ($Argument -notmatch '[\s"]') { return $Argument }
    $escaped = [regex]::Replace($Argument, '(\\*)"', '$1$1\"')
    $escaped = [regex]::Replace($escaped, '(\\+)$', '$1$1')
    return '"' + $escaped + '"'
}

function Resolve-TuiExecutable([string]$Exe) {
    if ([string]::IsNullOrWhiteSpace($Exe)) { return $Exe }
    if ([System.IO.Path]::IsPathRooted($Exe) -or $Exe -match '[\\/]') { return $Exe }
    foreach ($candidate in @("$Exe.cmd", "$Exe.exe", "$Exe.bat", $Exe)) {
        $command = Get-Command $candidate -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($command -and $command.Source) { return $command.Source }
    }
    return $Exe
}

function Start-TuiSpinner {
    if (-not $script:TuiEnabled -or -not $script:TuiSpinnerAvailable -or -not $script:TuiSpinnerPosition) { return }
    [EaselTuiSpinner]::Start($script:TuiSpinnerPosition.Left, $script:TuiSpinnerPosition.Top)
}

function Get-TuiDisplayWidth([string]$Text) {
    $width = 0
    # Windows PowerShell 5.1 不会把字符串 foreach 成字符；必须显式转成 Char[]。
    foreach ($char in ([string]$Text).ToCharArray()) {
        if ([int][char]$char -gt 127) { $width += 2 } else { $width++ }
    }
    return $width
}

function Split-TuiLine([string]$Text, [int]$Width = 78) {
    $value = [string]$Text
    if ($value.Length -eq 0) { return @('') }
    $parts = New-Object System.Collections.ArrayList
    $current = ''
    $used = 0
    foreach ($char in $value.ToCharArray()) {
        $charWidth = Get-TuiDisplayWidth ([string]$char)
        if ($used -gt 0 -and ($used + $charWidth) -gt $Width) {
            [void]$parts.Add($current)
            $current = ''
            $used = 0
        }
        $current += [string]$char
        $used += $charWidth
    }
    if ($current -or $parts.Count -eq 0) { [void]$parts.Add($current) }
    return @($parts)
}

function Write-TuiFrame([object[]]$Lines, [string]$Title = 'Windows 安装向导') {
    if (-not $script:TuiEnabled) { return }
    # 78 个内容列，足以容纳中文菜单；所有输出都在框内，长路径自动换行。
    $width = [math]::Min(78, [math]::Max(20, [Console]::WindowWidth - 4))
    Write-Host ('+' + ('-' * ($width + 2)) + '+') -ForegroundColor DarkCyan
    $separator = ' ' + ('-' * ($width - 2)) + ' '
    $logoLines = foreach ($logoLine in $script:TuiLogo) {
        [pscustomobject]@{ Text = $logoLine; Color = 'White'; Align = 'Logo'; Highlight = $false }
    }
    $logoBlockWidth = 0
    foreach ($logoLine in $script:TuiLogo) {
        $logoBlockWidth = [math]::Max($logoBlockWidth, (Get-TuiDisplayWidth $logoLine))
    }
    $allLines = @(
        [pscustomobject]@{ Text = ''; Color = 'DarkGray'; Align = 'Left'; Highlight = $false }
    ) + @($logoLines) + @(
        [pscustomobject]@{ Text = $Title; Color = 'DarkGray'; Align = 'Center'; Highlight = $false }
        [pscustomobject]@{ Text = ''; Color = 'DarkGray'; Align = 'Left'; Highlight = $false }
        [pscustomobject]@{ Text = $separator; Color = 'DarkCyan'; Align = 'Center'; Highlight = $false }
    ) + @($Lines)
    $renderedRows = 1 # 顶部边框
    $spinnerRow = $null
    foreach ($line in $allLines) {
        if ($line -is [string]) { $item = [pscustomobject]@{ Text = $line; Color = 'Cyan'; Align = 'Left'; Highlight = $false } }
        else { $item = $line }
        $wrappedLines = @(Split-TuiLine ([string]$item.Text) $width)
        if ($item.Spinner -and $script:TuiSpinnerAvailable) { $spinnerRow = $renderedRows }
        foreach ($text in $wrappedLines) {
            $displayWidth = Get-TuiDisplayWidth $text
            $leftPadding = 0
            if ($item.Align -eq 'Logo') { $leftPadding = [math]::Floor([math]::Max(0, $width - $logoBlockWidth) / 2) }
            elseif ($item.Align -eq 'Center') { $leftPadding = [math]::Floor([math]::Max(0, $width - $displayWidth) / 2) }
            $rightPadding = [math]::Max(0, $width - $displayWidth - $leftPadding)
            $writeParams = @{ ForegroundColor = $item.Color }
            if ($item.Highlight) { $writeParams['BackgroundColor'] = 'DarkCyan' }
            Write-Host ('| ' + (' ' * $leftPadding) + $text + (' ' * $rightPadding) + ' |') @writeParams
            $renderedRows++
        }
    }
    Write-Host ('+' + ('-' * ($width + 2)) + '+') -ForegroundColor DarkCyan
    if ($null -ne $spinnerRow -and $script:TuiSpinnerAvailable) {
        try {
            # 从整帧底部反向定位，避免不同 Windows 主机对帧起始 CursorTop 的差异。
            # renderedRows 包含顶部边框和内容行；底部边框写完后再多前进一行。
            $totalRows = $renderedRows + 1
            $script:TuiSpinnerPosition = [pscustomobject]@{ Left = 2; Top = ([Console]::CursorTop - ($totalRows - $spinnerRow)) }
        } catch { $script:TuiSpinnerPosition = $null }
    }
}

function Write-TuiHeader([string]$Subtitle = '', [string]$Instruction = '操作：↑/↓ 选择，Enter 确认，Esc 返回/放弃。') {
    if (-not $script:TuiEnabled) { return }
    $lines = @([pscustomobject]@{ Text = $Subtitle; Color = 'Yellow'; Align = 'Center' })
    $lines += [pscustomobject]@{ Text = $Instruction; Color = 'DarkGray'; Align = 'Center' }
    Clear-Host
    Write-TuiFrame $lines
}

function Read-TuiInput([string]$Prompt, [switch]$Secret) {
    if (-not $script:TuiEnabled) {
        if ($Secret) { $secure = Read-Host $Prompt -AsSecureString; return [System.Net.NetworkCredential]::new('', $secure).Password }
        return Read-Host $Prompt
    }
    Stop-TuiSpinner
    Clear-Host
    Write-TuiFrame @(
        [pscustomobject]@{ Text = '输入设置'; Color = 'Yellow'; Align = 'Center' }
        [pscustomobject]@{ Text = '操作：输入内容后按 Enter；Ctrl+C 放弃安装。'; Color = 'DarkGray'; Align = 'Center' }
        [pscustomobject]@{ Text = $Prompt; Color = 'Cyan' }
    )
    if ($Secret) {
        $secure = Read-Host -AsSecureString
        return [System.Net.NetworkCredential]::new('', $secure).Password
    }
    return [Console]::ReadLine()
}

function Set-TuiStepStatus([string]$Index, [string]$Status, [string]$Title = '') {
    if (-not $script:TuiEnabled) { return }
    foreach ($step in $script:TuiSteps) {
        if ($step.Index -eq $Index) {
            $step.Status = $Status
            if ($Title) { $step.Title = $Title }
            return
        }
    }
}

function Render-TuiProgress([string]$Subtitle = '') {
    if (-not $script:TuiEnabled) { return }
    Update-TuiDetailsFromKeys | Out-Null
    Stop-TuiSpinner
    $script:TuiSpinnerPosition = $null
    if ($Subtitle) { $script:CurrentStepSubtitle = $Subtitle }
    $lines = @([pscustomobject]@{ Text = '安装进度'; Color = 'Yellow'; Align = 'Center' })
    $detailHint = if ($script:TuiDetailsExpanded) {
        '操作：详细信息已展开；按 ↑ 收起，按 Ctrl+C 放弃安装。'
    } else {
        '操作：按 ↓ 展开详细安装信息，按 ↑ 收起；按 Ctrl+C 放弃安装。'
    }
    $lines += [pscustomobject]@{ Text = $detailHint; Color = 'DarkGray'; Align = 'Center' }
    foreach ($step in $script:TuiSteps) {
        $mark = '○   '; $color = 'White'
        switch ($step.Status) {
            'complete' { $mark = '✓   '; $color = 'Green' }
            'running' { $mark = '⠋   '; $color = 'Yellow' }
            'skipped' { $mark = '[--]'; $color = 'DarkGray' }
            'failed' { $mark = '[!!]'; $color = 'Red' }
        }
        $lines += [pscustomobject]@{ Text = ("{0} {1} {2}" -f $mark, $step.Index, $step.Title); Color = $color; Spinner = ($step.Status -eq 'running') }
    }
    $activeStep = $script:TuiSteps | Where-Object { $_.Status -eq 'running' } | Select-Object -First 1
    $progressPercent = 0
    if ($activeStep) { $progressPercent = [int]($activeStep.Index.Split('/')[0] - 1) * 100 / $script:TuiStepTotal }
    elseif (($script:TuiSteps | Where-Object { $_.Status -eq 'complete' -or $_.Status -eq 'skipped' }).Count -eq $script:TuiStepTotal) { $progressPercent = 100 }
    $barWidth = 48
    $filled = [int][math]::Round($barWidth * $progressPercent / 100)
    $bar = ('#' * $filled) + ('.' * ($barWidth - $filled))
    $lines += [pscustomobject]@{ Text = ''; Color = 'DarkGray' }
    $lines += [pscustomobject]@{ Text = ("[{0}] {1,3}%" -f $bar, [int]$progressPercent); Color = 'Cyan'; Align = 'Center' }
    if ($script:TuiDetailsExpanded) {
        $lines += [pscustomobject]@{ Text = ''; Color = 'Cyan' }
        $lines += [pscustomobject]@{ Text = '详细安装信息'; Color = 'Yellow'; Align = 'Center' }
        if ($script:CurrentStepIndex) {
            $current = $script:TuiSteps | Where-Object { $_.Index -eq $script:CurrentStepIndex } | Select-Object -First 1
            if ($current) {
                $lines += [pscustomobject]@{ Text = ("当前阶段：[{0}] {1}" -f $current.Index, $current.Title); Color = 'Cyan' }
                if ($script:CurrentStepSubtitle) { $lines += [pscustomobject]@{ Text = $script:CurrentStepSubtitle; Color = 'DarkGray' } }
            }
        }
    }
    if ($script:TuiDetailsExpanded -and $script:TuiMessages.Count -gt 0) {
        foreach ($message in $script:TuiMessages) { $lines += $message }
    }
    Clear-Host
    Write-TuiFrame $lines
    if ($activeStep) { Start-TuiSpinner }
}

function Read-TuiMenu([string]$Title, [string[]]$Items, [int]$Default = 0, [string]$Instruction = '操作：↑/↓ 选择，Enter 确认，Esc 返回/放弃。') {
    if (-not $script:TuiEnabled) { return -1 }
    Stop-TuiSpinner
    $selected = [math]::Max(0, [math]::Min($Default, $Items.Count - 1))
    while ($true) {
        Clear-Host
        $lines = @([pscustomobject]@{ Text = $Title; Color = 'Yellow'; Align = 'Center' }, [pscustomobject]@{ Text = $Instruction; Color = 'DarkGray'; Align = 'Center' }, '')
        for ($i = 0; $i -lt $Items.Count; $i++) {
            if ($i -eq $selected) {
                $lines += [pscustomobject]@{ Text = ("> {0}" -f $Items[$i]); Color = 'White'; Highlight = $true }
            } else { $lines += [pscustomobject]@{ Text = ("  {0}" -f $Items[$i]); Color = 'Cyan'; Highlight = $false } }
        }
        if ($script:TuiMessages.Count -gt 0) {
            $lines += [pscustomobject]@{ Text = ''; Color = 'Cyan' }
            foreach ($message in $script:TuiMessages) { $lines += $message }
        }
        Write-TuiFrame $lines
        try { $key = [Console]::ReadKey($true) } catch { return -1 }
        switch ($key.Key.ToString()) {
            'UpArrow' { if ($selected -gt 0) { $selected-- } else { $selected = $Items.Count - 1 } }
            'DownArrow' { if ($selected -lt ($Items.Count - 1)) { $selected++ } else { $selected = 0 } }
            'Enter' { return $selected }
            'Escape' { return -1 }
        }
    }
}

function Invoke-WithRecovery([string]$Label, [scriptblock]$Action, [switch]$Optional) {
    while ($true) {
        try { $result = & $Action } catch { Warn "$Label 失败：$($_.Exception.Message)"; $result = $false }
        if ($result) { return $true }
        # 非交互模式保持原语义：核心失败终止，可选组件失败降级。
        if (-not $script:TuiEnabled) { if ($Optional) { return $null } return $false }
        $items = if ($Optional) { @('重试', '跳过（继续安装）', '放弃安装（中止安装）') } else { @('重试', '放弃安装（中止安装）') }
        $choice = Read-TuiMenu "$Label 失败：请选择操作" $items 0 '操作：↑/↓ 选择，Enter 确认；可选择放弃安装。'
        if ($choice -eq 0) { continue }
        if ($Optional -and $choice -eq 1) { return $null }
        return $false
    }
}

# 普通 CLI 继续使用 ASCII 标记；TUI 进度页在已切换 UTF-8 的交互终端中使用 Unicode 状态图标。
function Complete-CurrentStep([string]$FinalStatus = 'complete') {
    if (-not $script:CurrentStepName -or -not $script:CurrentStepStartedAt) { return }
    Stop-TuiSpinner
    $seconds = [math]::Round(((Get-Date) - $script:CurrentStepStartedAt).TotalSeconds, 1)
    [void]$script:StepTimings.Add([pscustomobject]@{ name = $script:CurrentStepName; seconds = $seconds })
    if ($script:TuiEnabled) { Add-TuiMessage ("阶段耗时：{0}s" -f $seconds) 'DarkGray' } else { Write-Host ("  阶段耗时：{0}s" -f $seconds) -ForegroundColor DarkGray }
    Set-TuiStepStatus $script:CurrentStepIndex $FinalStatus
    $script:CurrentStepName = $null
    $script:CurrentStepStartedAt = $null
    $script:CurrentStepIndex = $null
    $script:CurrentStepSubtitle = ''
    if ($script:TuiEnabled) { Render-TuiProgress }
}

function Step($Index, $Title, $Subtitle) {
    Complete-CurrentStep
    $script:CurrentStepIndex = $Index
    $script:CurrentStepSubtitle = $Subtitle
    Set-TuiStepStatus $Index 'running' $Title
    if ($script:TuiEnabled) {
        Render-TuiProgress $Subtitle
    } else {
        Write-Host ''
        Write-Host ('-' * 52) -ForegroundColor DarkBlue
        Write-Host "  [$Index] " -NoNewline -ForegroundColor Magenta
        Write-Host $Title -ForegroundColor Cyan
        Write-Host "  $Subtitle" -ForegroundColor DarkGray
    }
    $script:CurrentStepName = "$Index $Title"
    $script:CurrentStepStartedAt = Get-Date
}

function Get-NormalizedLines([string]$Text) {
    if ($null -eq $Text) { return @() }
    return @($Text -split '\r?\n' | ForEach-Object { $_.Trim() } | Where-Object { $_ })
}

function Read-InstallLogTail([string]$Path) {
    # UTF-8 for streamed logs, with BOM detection for PowerShell 5.1 UTF-16 redirects.
    $reader = New-Object System.IO.StreamReader($Path, [Text.Encoding]::UTF8, $true)
    $lines = New-Object 'System.Collections.Generic.Queue[string]'
    try {
        while (-not $reader.EndOfStream) {
            $lines.Enqueue($reader.ReadLine())
            if ($lines.Count -gt 40) { [void]$lines.Dequeue() }
        }
        return $lines.ToArray()
    } finally { $reader.Dispose() }
}

function Write-NativeOutput([string]$Text) {
    $lines = @(Get-NormalizedLines $Text)
    $emitted = $false
    foreach ($line in $lines) {
        if ($line -ne 'No change') {
            if ($script:TuiEnabled) { Add-TuiMessage $line 'Cyan' } else { Write-Host $line }
            $emitted = $true
        }
    }
    # 成功但没有 stdout 时按“可能已变更”处理，确保运行中的 Gateway 不会继续使用旧配置。
    if ($lines.Count -eq 0) { $emitted = $true }
    if ($script:TuiEnabled -and $emitted -and $script:CurrentStepIndex) { Render-TuiProgress $script:CurrentStepSubtitle }
    return $emitted
}

# 长耗时步骤转圈。注意三点：
#   1. 普通模式直接调用原生命令并读取 $LASTEXITCODE；TUI 模式使用
#      System.Diagnostics.Process，以便在重定向输出时可靠读取 ExitCode。
#   2. 非 TTY（CI、重定向）下不要转圈：1Hz 的 `r 会刷出几千行无用日志。
#   3. 详细 stdout/stderr 始终落到 outputs/_install/logs；失败时再把尾部打出来，
#      成功时不把 pip/npm 的依赖清单和开发者提示刷满终端。
function Invoke-WithProgress([string]$Label, [string]$Exe, [string[]]$Arguments, [string]$WorkDir = $null) {
    New-Item -ItemType Directory -Force -Path $script:InstallLogDir | Out-Null
    $stamp = (Get-Date -Format 'yyyyMMdd-HHmmss') + '-' + [guid]::NewGuid().ToString('N').Substring(0, 8)
    $safeLabel = ($Label -replace '[^A-Za-z0-9._-]+', '-')
    $log = Join-Path $script:InstallLogDir "$stamp-$safeLabel.out.log"
    $errLog = Join-Path $script:InstallLogDir "$stamp-$safeLabel.err.log"
    [void]$script:InstallLogs.Add([pscustomobject]@{ label = $Label; stdout = $log; stderr = $errLog })
    if ($script:TuiEnabled) { Add-TuiMessage "[....] $Label 开始" 'DarkGray'; Add-TuiMessage "详细日志：$log" 'DarkGray' } else { Write-Host "  [....] $Label 开始（详细日志：$log）" }
    if ($script:TuiEnabled -and $script:CurrentStepIndex) { Render-TuiProgress $script:CurrentStepSubtitle }
    $t0 = Get-Date
    $previousPreference = $ErrorActionPreference
    $exitCode = 1
    try {
        $ErrorActionPreference = 'Continue'
        if ($script:TuiEnabled) {
            $capture = Invoke-TuiProcessCapture $Exe $Arguments -WorkDir $WorkDir -StdoutPath $log -StderrPath $errLog
            $exitCode = $capture.Code
        } elseif ($WorkDir) {
            Push-Location $WorkDir
            try {
                & $Exe @Arguments 1> $log 2> $errLog
                $exitCode = $LASTEXITCODE
            } finally { Pop-Location }
        } else {
            & $Exe @Arguments 1> $log 2> $errLog
            $exitCode = $LASTEXITCODE
        }
    } catch {
        $_ | Out-File -FilePath $errLog -Encoding UTF8
        $exitCode = 1
    } finally { $ErrorActionPreference = $previousPreference }
    if ($exitCode -eq 0) {
        $elapsed = [int]((Get-Date) - $t0).TotalSeconds
        Ok "$Label 完成（${elapsed}s）"
        return $true
    }
    if ($script:TuiEnabled) {
        Add-TuiMessage "[FAIL] $Label 失败" 'Red'
        Add-TuiMessage '日志尾部：' 'Yellow'
        foreach ($f in @($log, $errLog)) {
            if (Test-Path $f) { Read-InstallLogTail $f | ForEach-Object { Add-TuiMessage $_ 'Red' } }
        }
        Add-TuiMessage "详细日志：$log；$errLog" 'DarkGray'
        if ($script:CurrentStepIndex) { Render-TuiProgress $script:CurrentStepSubtitle }
    } else {
        Write-Host "  [FAIL] $Label 失败" -ForegroundColor Red
        foreach ($f in @($log, $errLog)) {
            if (Test-Path $f) { Read-InstallLogTail $f | ForEach-Object { Write-Host $_ } }
        }
        Write-Host "      详细日志：$log；$errLog" -ForegroundColor DarkGray
    }
    return $false
}

# 结尾汇总。TUI 模式下汇总、警告和下一步全部在同一个框内；普通模式保留原来的输出。
function Show-Summary([string]$FatalMessage = '') {
    Complete-CurrentStep
    if ($script:TuiEnabled) {
        $innerSeparator = ' ' + ('-' * 72) + ' '
        $lines = @(
            [pscustomobject]@{ Text = ''; Color = 'DarkGray' }
            [pscustomobject]@{ Text = $(if ($FatalMessage) { '[ INSTALLATION ABORTED ]' } else { '[ INSTALLATION COMPLETE ]' }); Color = $(if ($FatalMessage) { 'Red' } else { 'Green' }); Align = 'Center' }
            [pscustomobject]@{ Text = $(if ($FatalMessage) { 'Easel 安装未完成。' } else { $(if ($script:Warnings.Count) { 'Easel 安装完成，部分能力仍需处理。' } else { 'Easel 安装完成。' }) }); Color = $(if ($FatalMessage) { 'Red' } else { 'White' }); Align = 'Center' }
            [pscustomobject]@{ Text = '操作：安装已结束；可关闭此窗口。'; Color = 'DarkGray'; Align = 'Center' }
            [pscustomobject]@{ Text = ''; Color = 'DarkGray' }
        )
        if ($FatalMessage) {
        } else {
            $lines += [pscustomobject]@{ Text = ('[' + ('#' * 48) + '] 100%'); Color = 'Cyan'; Align = 'Center' }
            $lines += [pscustomobject]@{ Text = '[OK] 所有必需组件安装完成'; Color = 'Green' }
            $lines += [pscustomobject]@{ Text = $(if ($script:Warnings.Count) { '[!] 请检查下方降级项' } else { '[OK] 环境检查完成' }); Color = 'Green' }
            $lines += [pscustomobject]@{ Text = '[OK] 安装过程顺利结束'; Color = 'Green' }
        }
        if ($FatalMessage) { $lines += [pscustomobject]@{ Text = "[X] 安装中止：$FatalMessage"; Color = 'Red' } }
        if ($script:Warnings.Count -gt 0) {
            $lines += [pscustomobject]@{ Text = ''; Color = 'Cyan' }
            $lines += [pscustomobject]@{ Text = $innerSeparator; Color = 'DarkCyan'; Align = 'Center' }
            $lines += [pscustomobject]@{ Text = "需要处理（$($script:Warnings.Count)）："; Color = 'Yellow' }
            foreach ($sev in @('high', 'low')) {
                foreach ($w in $script:Warnings) {
                    if ($w.Severity -ne $sev) { continue }
                    $lines += [pscustomobject]@{ Text = "[!] $($w.Label) - $($w.Detail)"; Color = 'Yellow' }
                    if ($w.Fix) { $lines += [pscustomobject]@{ Text = "-> $($w.Fix)"; Color = 'DarkGray' } }
                }
            }
        }
        $lines += [pscustomobject]@{ Text = ''; Color = 'Cyan' }
        $lines += [pscustomobject]@{ Text = $innerSeparator; Color = 'DarkCyan'; Align = 'Center' }
        $lines += [pscustomobject]@{ Text = '开始使用'; Color = 'Yellow'; Align = 'Center' }
        $lines += [pscustomobject]@{ Text = ''; Color = 'Cyan' }
        $lines += [pscustomobject]@{ Text = "安装报告：$script:InstallReportPath"; Color = 'DarkGray' }
        if ([bool]$Dsh) {
            $lines += [pscustomobject]@{ Text = '下一步：运行 dsh web，在「设置 → 模型」保存 DeepSeek API Key'; Color = 'Cyan' }
            $lines += [pscustomobject]@{ Text = '默认执行引擎：DeepSeek Harness；Key 或模型改动对 Easel 即时生效，无需重启。'; Color = 'DarkGray' }
        } else {
            $lines += [pscustomobject]@{ Text = '下一步：启动 Web，在设置 → 模型配置中填写 API Key（仅聊天模式）'; Color = 'Yellow' }
            $lines += [pscustomobject]@{ Text = '需要工具执行时，重新运行 .\setup.ps1 安装 DeepSeek Harness 后在设置中切换。'; Color = 'DarkGray' }
        }
        $lines += [pscustomobject]@{ Text = "启动 Web：$Venv\Scripts\easel.exe web"; Color = 'Cyan' }
        $lines += [pscustomobject]@{ Text = "检查环境：$Venv\Scripts\easel.exe doctor"; Color = 'Cyan' }
        Clear-Host
        Write-TuiFrame $lines
        Restore-TuiConsoleEncoding
        return
    }
    $n = $script:Warnings.Count
    Write-Host ''
    if ($n -eq 0) { Write-Host '  [OK] Easel 安装完成' -ForegroundColor Green }
    else { Write-Host "  [OK] Easel 安装完成（有 $n 项降级）" -ForegroundColor Yellow }
    if ($n -gt 0) {
        Write-Host ''
        Write-Host "  需要处理（$n）：" -ForegroundColor Yellow
        foreach ($sev in @('high', 'low')) {
            foreach ($w in $script:Warnings) {
                if ($w.Severity -ne $sev) { continue }
                Write-Host "   [!] $($w.Label) - $($w.Detail)" -ForegroundColor Yellow
                if ($w.Fix) { Write-Host "       -> $($w.Fix)" -ForegroundColor DarkGray }
            }
        }
        Write-Host ''
        Write-Host '  以上均不影响已装好的部分；逐项修完可用 easel doctor 复检。' -ForegroundColor DarkGray
        Write-Host '  若希望这些问题直接让安装失败（CI/自动化场景）：$env:EASEL_SETUP_STRICT=1' -ForegroundColor DarkGray
    }
    Write-Host "  安装报告：$script:InstallReportPath" -ForegroundColor DarkGray
}

function Write-InstallReport([string]$FatalMessage = '') {
    Complete-CurrentStep
    try {
        $reportDir = Split-Path -Parent $script:InstallReportPath
        New-Item -ItemType Directory -Force -Path $reportDir | Out-Null
        $report = [ordered]@{
            timestamp = (Get-Date).ToUniversalTime().ToString('o')
            installer = 'setup.ps1'
            root = $Root
            fatal = if ($FatalMessage) { $FatalMessage } else { $null }
            warnings = @($script:Warnings)
            timings = @($script:StepTimings)
            logs = @($script:InstallLogs)
            strict = [bool]$env:EASEL_SETUP_STRICT
        }
        $json = ConvertTo-Json -InputObject $report -Depth 8
        [System.IO.File]::WriteAllText($script:InstallReportPath, $json, (New-Object System.Text.UTF8Encoding($false)))
    } catch {
        Warn "无法写入安装报告：$($_.Exception.Message)"
    }
}

# 致命退出前也要把汇总打出来：第 8 步挂掉时，用户仍然需要知道第 4~7 步降级了什么。
function Fail($Message) {
    $script:InstallFatalMessage = [string]$Message
    Complete-CurrentStep 'failed'
    Write-InstallReport $Message
    if ($script:TuiEnabled) { Show-Summary $Message; exit 1 }
    if ($script:Warnings) { Show-Summary }
    Write-Host ''
    Write-Host "  [X] 安装中止：$Message" -ForegroundColor Red
    exit 1
}
function Assert-Command($Name, $Hint) { if (-not (Get-Command $Name -ErrorAction SilentlyContinue)) { Fail "$Name 未找到。$Hint" } }
function Install-RequiredCommand($Name, $PackageId, $Hint) {
    if (Get-Command $Name -ErrorAction SilentlyContinue) { return }
    if (-not (Get-Command winget -ErrorAction SilentlyContinue)) { Fail "$Name 未找到。$Hint`n也可以先安装 Windows App Installer（winget）后重试。" }
    Info "未找到 $Name，使用 winget 安装 $PackageId..."
    $wingetArgs = @('install','--id',$PackageId,'--exact','--accept-source-agreements','--accept-package-agreements')
    if ($script:TuiEnabled) {
        $winget = Invoke-NativeCapture 'winget' $wingetArgs
        [void](Write-NativeOutput $winget.Output)
        if (-not $winget.Ok) { Fail "$Name 自动安装失败。$Hint" }
    } else {
        & winget @wingetArgs
        if ($LASTEXITCODE -ne 0) { Fail "$Name 自动安装失败。$Hint" }
    }
    $env:Path = $env:Path + ';' + [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' + [Environment]::GetEnvironmentVariable('Path', 'User')
    Assert-Command $Name $Hint
}
function Read-EnvFile($Path) {
    $values = @{}
    # 显式 -Encoding UTF8：PS 5.1 的 Get-Content 默认按系统 ANSI 代码页解码，
    # 而 .env 由 UTF-8 的 .env.example 复制而来，中文系统上会解出乱码。
    if (Test-Path $Path) { Get-Content $Path -Encoding UTF8 | ForEach-Object { if ($_ -match '^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)\s*$') { $values[$matches[1]] = $matches[2].Trim().Trim('"').Trim("'") } } }
    return $values
}
function Read-Secret($Prompt) {
    return Read-TuiInput $Prompt -Secret
}
# ---- 失败收集（与 setup.sh 的 warn_collect 对等）----
# 非致命问题不再中断安装，收集起来在结尾汇总。即时打印也要有：用户盯着十几分钟的
# 安装，问题发生时就该看见，而不是只在最后的汇总里（还可能被滚屏冲掉）。
$script:Warnings = New-Object System.Collections.ArrayList
function Add-Warning([string]$Label, [string]$Detail, [string]$Fix = '', [string]$Severity = 'low') {
    [void]$script:Warnings.Add([pscustomobject]@{
        Label = $Label; Detail = $Detail; Fix = $Fix; Severity = $Severity })
    if ($script:TuiEnabled) {
        Add-TuiMessage "[!] $Label : $Detail" 'Yellow'
        if ($Fix) { Add-TuiMessage "-> $Fix" 'DarkGray' }
        if ($script:CurrentStepIndex) { Render-TuiProgress $script:CurrentStepSubtitle }
    } else {
        Write-Host "  [!] $Label : $Detail" -ForegroundColor Yellow
        if ($Fix) { Write-Host "      -> $Fix" -ForegroundColor DarkGray }
    }
    if ($env:EASEL_SETUP_STRICT) {
        Fail "$Label : $Detail（EASEL_SETUP_STRICT 下警告视为致命）"
    }
}

function Invoke-TuiProcessCapture {
    param([string]$Exe, [string[]]$Arguments, [string]$InputText = $null,
          [string]$WorkDir = $null, [string]$StdoutPath = $null, [string]$StderrPath = $null)
    $resolvedExe = Resolve-TuiExecutable $Exe
    # ProcessStartInfo with UseShellExecute=false cannot execute Windows command shims.
    # Use the current PowerShell host to invoke .cmd/.bat, with data encoded as literals.
    if ($resolvedExe -match '\.(cmd|bat)$') {
        $commandLiteral = "'" + $resolvedExe.Replace("'", "''") + "'"
        $jsonLiteral = "'" + (ConvertTo-Json -InputObject @($Arguments) -Compress).Replace("'", "''") + "'"
        $bridge = '$ErrorActionPreference="Continue"; $command=' + $commandLiteral +
                  '; [string[]]$nativeArgs=@(ConvertFrom-Json ' + $jsonLiteral +
                  '); & $command @nativeArgs; exit $LASTEXITCODE'
        $hostExe = Join-Path $PSHOME 'powershell.exe'
        if (-not (Test-Path $hostExe)) { $hostExe = Join-Path $PSHOME 'pwsh.exe' }
        $resolvedExe = $hostExe
        $Arguments = @('-NoLogo','-NoProfile','-NonInteractive','-EncodedCommand',
                       [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($bridge)))
    }
    $quotedArguments = @($Arguments | ForEach-Object { ConvertTo-ProcessArgument $_ }) -join ' '
    $startInfo = New-Object System.Diagnostics.ProcessStartInfo
    $startInfo.FileName = $resolvedExe
    $startInfo.Arguments = $quotedArguments
    $startInfo.UseShellExecute = $false
    $startInfo.CreateNoWindow = $true
    $startInfo.RedirectStandardInput = $true
    $startInfo.RedirectStandardOutput = $true
    $startInfo.RedirectStandardError = $true
    $hasInputEncoding = $null -ne $startInfo.PSObject.Properties['StandardInputEncoding']
    if ($hasInputEncoding) {
        $startInfo.StandardInputEncoding = New-Object System.Text.UTF8Encoding($false)
    }
    $startInfo.StandardOutputEncoding = New-Object System.Text.UTF8Encoding($false)
    $startInfo.StandardErrorEncoding = New-Object System.Text.UTF8Encoding($false)
    if ($WorkDir) { $startInfo.WorkingDirectory = $WorkDir }
    $process = New-Object System.Diagnostics.Process
    $process.StartInfo = $startInfo
    $started = $false
    $outStream = $null; $errStream = $null
    try {
        # .NET Framework creates an autoflushing stdin writer using Console.InputEncoding.
        # Select BOM-free UTF-8 before Start, then restore the console immediately.
        $previousInputEncoding = $null
        try {
            if (-not $hasInputEncoding) {
                $previousInputEncoding = [Console]::InputEncoding
                [Console]::InputEncoding = New-Object System.Text.UTF8Encoding($false)
            }
            if (-not $process.Start()) { throw "无法启动进程：$Exe" }
        } finally {
            if ($previousInputEncoding) { [Console]::InputEncoding = $previousInputEncoding }
        }
        $started = $true
        # Drain both streams before writing stdin, so chatty programs cannot deadlock.
        if ($StdoutPath) {
            $outStream = [IO.File]::Create($StdoutPath)
            $preamble = [byte[]]@(0xef, 0xbb, 0xbf)
            $outStream.Write($preamble, 0, $preamble.Length)
            $stdoutTask = $process.StandardOutput.BaseStream.CopyToAsync($outStream)
        } else { $stdoutTask = $process.StandardOutput.ReadToEndAsync() }
        if ($StderrPath) {
            $errStream = [IO.File]::Create($StderrPath)
            $preamble = [byte[]]@(0xef, 0xbb, 0xbf)
            $errStream.Write($preamble, 0, $preamble.Length)
            $stderrTask = $process.StandardError.BaseStream.CopyToAsync($errStream)
        } else { $stderrTask = $process.StandardError.ReadToEndAsync() }
        if ($null -ne $InputText) {
            $inputBytes = [Text.Encoding]::UTF8.GetBytes($InputText)
            $process.StandardInput.BaseStream.Write($inputBytes, 0, $inputBytes.Length)
        }
        $process.StandardInput.BaseStream.Close()
        while (-not $process.HasExited) {
            if ((Update-TuiDetailsFromKeys) -and $script:CurrentStepIndex) {
                Render-TuiProgress $script:CurrentStepSubtitle
            }
            Start-Sleep -Milliseconds 100
        }
        $process.WaitForExit()
        if (-not $stdoutTask.Wait(5000) -or -not $stderrTask.Wait(5000)) {
            throw '命令已退出，但输出流未关闭'
        }
        $stdout = ''; $stderr = ''
        if (-not $StdoutPath) { $stdout = [string]$stdoutTask.Result }
        if (-not $StderrPath) { $stderr = [string]$stderrTask.Result }
        return [pscustomobject]@{ Ok = ($process.ExitCode -eq 0); Output = $stdout + $stderr;
                                  Code = $process.ExitCode; Stdout = $stdout; Stderr = $stderr }
    } finally {
        # Cancellation or startup/pipe failure must not leave this install command running.
        if ($started -and -not $process.HasExited) {
            if ($env:OS -eq 'Windows_NT') {
                $cleanupPreference = $ErrorActionPreference
                try {
                    $ErrorActionPreference = 'Continue'
                    & taskkill.exe /PID $process.Id /T /F 2>&1 | Out-Null
                } finally { $ErrorActionPreference = $cleanupPreference }
            }
            if (-not $process.HasExited) { $process.Kill() }
            [void]$process.WaitForExit(5000)
        }
        if ($outStream) { $outStream.Dispose() }
        if ($errStream) { $errStream.Dispose() }
        $process.Dispose()
    }
}

# 任何对原生命令做 stderr 重定向的地方都必须走这里（原因见上）。
function Invoke-NativeCapture([string]$Exe, [string[]]$Arguments) {
    $prev = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        if ($script:TuiEnabled) {
            return Invoke-TuiProcessCapture $Exe $Arguments
        }
        $out = (& $Exe @Arguments 2>&1 | Out-String)
        $code = $LASTEXITCODE
    } catch {
        $out = ($_ | Out-String)
        $code = 1
    } finally {
        $ErrorActionPreference = $prev
    }
    return [pscustomobject]@{ Ok = ($code -eq 0); Output = $out; Code = $code }
}

function Invoke-PythonStdinCapture([string]$Code, [string[]]$Arguments) {
    $prev = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        if ($script:TuiEnabled) {
            return Invoke-TuiProcessCapture $Python $Arguments $Code
        }
        $out = $Code | & $Python @Arguments 2>&1 | Out-String
        $code = $LASTEXITCODE
    } catch {
        $out = ($_ | Out-String)
        $code = 1
    } finally { $ErrorActionPreference = $prev }
    return [pscustomobject]@{ Ok = ($code -eq 0); Output = $out; Code = $code }
}

# faster-whisper 依赖 onnxruntime；onnxruntime 只发 wheel 不发 sdist，Windows wheel 目前只到 CPython 3.14。
# 用 3.15 等更新的 Python 建 venv 时，pip 会报 faster-whisper 与 onnxruntime 依赖冲突（#223）。
# onnxruntime 发布新 Python 版本的 wheel 后，再上调这个上限。
$PythonMaxMinor = 14
function Test-SupportedPython([string]$Exe, [string[]]$Arguments = @()) {
    $check = "import sys; raise SystemExit(0 if (3, 10) <= sys.version_info[:2] <= (3, $PythonMaxMinor) else 1)"
    return (Invoke-NativeCapture $Exe ($Arguments + @('-c', $check))).Ok
}
# Write-Host "`nEasel · Windows 安装向导"
try {
Initialize-Tui
if ($script:TuiEnabled) {
    Clear-Host
    Write-TuiFrame @(
        [pscustomobject]@{ Text = '欢迎使用 Windows 安装向导'; Color = 'Yellow'; Align = 'Center' }
        [pscustomobject]@{ Text = '操作：↑/↓ 选择，Enter 确认，Esc 返回/放弃。'; Color = 'DarkGray'; Align = 'Center' }
    )
} else {
    Write-Host "`nEasel · Windows 安装向导" -ForegroundColor Magenta
}

if ($Dsh) {
    Set-TuiStepStatus '7/8' 'skipped' '同步 skills 与配置（DeepSeek Harness 通过提示注入读取技能，无需同步）'
    Set-TuiStepStatus '8/8' 'skipped' '启动并验证（无网关步骤；dsh 每会话独立启动）'
    Info 'DeepSeek Harness 模式：安装 dsh（@deepseek-ai/dsh）；模型与 API Key 在 dsh 自身设置中配置。'
} else {
    Set-TuiStepStatus '2/8' 'skipped' '检测 DeepSeek Harness（因为选择跳过 Agent CLI）'
    Set-TuiStepStatus '7/8' 'skipped' '同步 skills 与配置（因为选择跳过 Agent CLI）'
    Set-TuiStepStatus '8/8' 'skipped' '启动并验证（因为选择跳过 Agent CLI）'
    Info '只安装 Easel 与 Web 依赖（仅聊天模式）；已有底座与凭证保留。'
}

Step '1/8' '检查系统环境' 'Python · Node.js · Git · FFmpeg'
Info '检查系统环境...'
Install-RequiredCommand 'git' 'Git.Git' '请安装 Git for Windows 并加入 PATH。'
Install-RequiredCommand 'node' 'OpenJS.NodeJS.LTS' '请安装 Node.js 24.22.1+ 并加入 PATH。'
Install-RequiredCommand 'npm' 'OpenJS.NodeJS.LTS' '请安装 Node.js 24.22.1+ 并加入 PATH。'
if (-not (Get-Command python -ErrorAction SilentlyContinue) -and -not (Get-Command py -ErrorAction SilentlyContinue)) { Install-RequiredCommand 'python' 'Python.Python.3.12' '请安装 Python 3.10+ 并勾选 Add Python to PATH。' }
Install-RequiredCommand 'ffmpeg' 'Gyan.FFmpeg' '请安装 FFmpeg 并加入 PATH。'
# dsh 0.4.0-rc.1 engines：^24.22.3 || >=26.13.1；仅聊天模式沿用 Web 下限。
$nodeParts = (& node -p 'process.versions.node').Split('.') | ForEach-Object { [int]$_ }
$nodeOk = ($nodeParts[0] -eq 24 -and ($nodeParts[1] -gt 22 -or ($nodeParts[1] -eq 22 -and $nodeParts[2] -ge 1))) -or ($nodeParts[0] -eq 26 -and ($nodeParts[1] -gt 12 -or ($nodeParts[1] -eq 12 -and $nodeParts[2] -ge 1))) -or ($nodeParts[0] -ge 27)
if ($Dsh) {
    # dsh 0.4.0-rc.1 engines：^24.22.3 || >=26.13.1。
    $nodeOk = ($nodeParts[0] -eq 24 -and ($nodeParts[1] -gt 22 -or ($nodeParts[1] -eq 22 -and $nodeParts[2] -ge 3))) -or ($nodeParts[0] -eq 26 -and ($nodeParts[1] -gt 13 -or ($nodeParts[1] -eq 13 -and $nodeParts[2] -ge 1))) -or ($nodeParts[0] -ge 27)
} elseif (-not $Dsh) {
    $nodeOk = ($nodeParts[0] -eq 20 -and $nodeParts[1] -ge 19) -or ($nodeParts[0] -eq 22 -and $nodeParts[1] -ge 12) -or ($nodeParts[0] -ge 23)
}
if (-not $nodeOk) { Fail '当前 Node.js 不满足安装依赖；DeepSeek Harness 需要 24.22.3+（24.x）或 26.13.1+，仅安装 Web 需要 20.19+（20.x）或 22.12+。' }
$NpmCommand = (Get-Command npm.cmd -ErrorAction SilentlyContinue).Source
if ([string]::IsNullOrWhiteSpace($NpmCommand)) { $NpmCommand = (Get-Command npm -CommandType Application -ErrorAction SilentlyContinue).Source }
if ([string]::IsNullOrWhiteSpace($NpmCommand)) { $NpmCommand = 'npm.cmd' }
$pythonCommand = $null; $pythonArgs = @()
$pathPython = (Get-Command python -ErrorAction SilentlyContinue).Source
if ((Test-Path $Python) -and (Test-SupportedPython $Python)) { $pythonCommand = $Python }
if (-not $pythonCommand -and $pathPython -and (Test-SupportedPython $pathPython)) { $pythonCommand = $pathPython }
$pyLauncher = (Get-Command py -ErrorAction SilentlyContinue).Source
if (-not $pythonCommand -and $pyLauncher) {
    foreach ($minor in $PythonMaxMinor..10) {
        if (Test-SupportedPython $pyLauncher @("-3.$minor")) { $pythonCommand = $pyLauncher; $pythonArgs = @("-3.$minor"); break }
    }
}
if (-not $pythonCommand) { Fail "未找到受支持的 Python（需要 3.10 至 3.$($PythonMaxMinor)）。faster-whisper 依赖的 onnxruntime 还没有更新 Python 版本的 Windows wheel。请安装 Python 3.12（winget install Python.Python.3.12）后重试。" }
if ((Test-Path $Python) -and -not (Test-SupportedPython $Python)) { Fail "现有 .venv 的 Python 版本不受支持（需要 3.10 至 3.$($PythonMaxMinor)）。请删除 $Venv 后重新运行 setup.ps1。" }
if (-not (Test-Path $Venv)) { Info '创建 Python 虚拟环境...'; & $pythonCommand @pythonArgs -m venv $Venv }
if (-not (Test-Path $Python)) { Fail 'Python venv 创建失败。' }
Ok '系统环境检查完成'

if ($Dsh) {
Step '2/8' '检测 DeepSeek Harness' 'dsh 已有安装将直接复用'
    if (-not (Get-Command dsh -ErrorAction SilentlyContinue)) {
        Info "安装 DeepSeek Harness (@deepseek-ai/dsh@$script:DshVersion)..."
        # @deepseek-ai/dsh 尚未同步到 npmmirror（实测 ETARGET）：默认 registry 查不到该版本时
        # 强制改用官方源安装，而不是把「包不存在」当成网络故障吞掉。
        # 注意 stderr 必须经 Invoke-NativeCapture（ErrorActionPreference=Continue）读取，
        # 不能在脚本层直接 2>$null —— PS 5.1 在 Stop 偏好下会把原生命令 stderr 变成终止错误。
        $script:DshRegistryArgs = @()
        $npmView = Invoke-NativeCapture $NpmCommand @('view', "@deepseek-ai/dsh@$script:DshVersion", 'version', '--fetch-timeout=5000', '--fetch-retries=0')
        if (-not $npmView.Ok) {
            Warn "当前 npm registry 未收录 @deepseek-ai/dsh@$script:DshVersion，改用官方源安装"
            $script:DshRegistryArgs = @('--registry', 'https://registry.npmjs.org')
        }
        $dshInstall = Invoke-WithRecovery 'DeepSeek Harness 安装' {
            Invoke-WithProgress 'dsh' $NpmCommand (@('install','-g',"@deepseek-ai/dsh@$script:DshVersion",'--loglevel','error','--no-fund','--no-audit') + $script:DshRegistryArgs)
        }
        if (-not $dshInstall) { Fail 'DeepSeek Harness 安装失败。' }
    }
    Assert-Command 'dsh' '请确认 npm 全局 bin 已加入 PATH。'
    Info '安装完成后在 dsh 中配置模型：运行 dsh web，在「设置 → 模型」保存 DeepSeek API Key；Key 或模型改动对 Easel 即时生效，无需重启。'
}
Step '3/8' '安装 Easel 运行依赖' 'Web · 媒体 · 浏览器发布'
Info '安装 Easel Python 依赖...'
$pipUpgrade = Invoke-WithRecovery 'pip 升级' {
    Invoke-WithProgress 'Python pip' $Python @('-m','pip','install','--upgrade','pip','--disable-pip-version-check','--quiet')
}
if (-not $pipUpgrade) { Fail 'pip 升级失败。' }
$pythonDeps = Invoke-WithRecovery 'Easel Python 依赖' {
    Invoke-WithProgress 'Easel Python 依赖' $Python @('-m','pip','install','-e',$Root,'--prefer-binary','--disable-pip-version-check','--quiet')
}
if (-not $pythonDeps) { Fail 'Easel Python 依赖安装失败。' }
Step '4/8' '构建 Web 工作台' 'React production bundle'
Info '构建 Web 前端...'
$Frontend = Join-Path $Root 'web\frontend'
Push-Location $Frontend
try {
    $frontendDeps = Invoke-WithRecovery 'Web 前端依赖' {
        Invoke-WithProgress 'Web 前端依赖' $NpmCommand @('install','--no-fund','--no-audit','--loglevel','error') $Frontend
    }
    if (-not $frontendDeps) { Fail 'Web 前端依赖安装失败。' }
    $frontendBuild = Invoke-WithRecovery 'Web 前端构建' {
        Invoke-WithProgress 'Web 前端构建' $NpmCommand @('run','build') $Frontend
    }
    if (-not $frontendBuild) { Fail 'Web 前端构建失败。' }
} finally { Pop-Location }
Step '5/8' '安装 Playwright Chromium' '浏览器登录与发布'
Info '安装 Playwright Chromium...'
# 降级而非中断：这是个 ~300MB 的下载，弱网下失败很常见，且只影响浏览器登录/发布。
$playwrightInstall = Invoke-WithRecovery 'Playwright Chromium' {
    Invoke-WithProgress 'Playwright Chromium' $Python @('-m','playwright','install','chromium')
} -Optional
if ($playwrightInstall -eq $false) {
    Fail 'Playwright Chromium 安装失败。'
}
if ($null -eq $playwrightInstall) {
    Add-Warning 'Playwright Chromium' '下载失败，浏览器登录/发布不可用' `
        "$Python -m playwright install chromium"
}

$envPath = Join-Path $Root '.env'
if (-not (Test-Path $envPath)) { Copy-Item (Join-Path $Root '.env.example') $envPath }
$envValues = Read-EnvFile $envPath

if ($True) {
    Step '6/8' '准备执行引擎设置' '进入 Web 后选择已安装的 Agent；不迁移原生凭证'
    $engineDefault = if ($Dsh) { 'deepseek' } else { 'api' }
    if ($script:TuiEnabled) {
        $engineSetup = Invoke-NativeCapture $Python @('-m','easel.installation',$Root,$engineDefault)
        [void](Write-NativeOutput $engineSetup.Output)
        if (-not $engineSetup.Ok) { Fail '执行引擎设置初始化失败；已有配置未覆盖，请检查文件后重试。' }
    } elseif ($Dsh) {
        & $Python -m easel.installation $Root deepseek
        if ($LASTEXITCODE -ne 0) { Fail '执行引擎设置初始化失败；已有配置未覆盖，请检查文件后重试。' }
    } else {
        & $Python -m easel.installation $Root api
        if ($LASTEXITCODE -ne 0) { Fail '执行引擎设置初始化失败；已有配置未覆盖，请检查文件后重试。' }
    }
}
Write-InstallReport
Show-Summary
if (-not $script:TuiEnabled) {
    Write-Host ''
    if ($Dsh) {
        Write-Host '  下一步：运行 dsh web，在「设置 → 模型」保存 DeepSeek API Key' -ForegroundColor Cyan
        Write-Host '  然后启动 Web，在 设置 → Agent 底座 确认执行引擎为 DeepSeek Harness，新建对话即可使用。' -ForegroundColor Cyan
        Write-Host '  Key 或模型改动对 Easel 即时生效，无需重启。' -ForegroundColor DarkGray
    } else {
        Write-Host '  下一步：启动 Web，在 设置 → 模型配置 填写 API 配置（仅聊天模式）' -ForegroundColor Cyan
        Write-Host '  需要工具执行时，安装 DeepSeek Harness（重新运行 .\setup.ps1）或其它已装引擎后在设置中切换。' -ForegroundColor DarkGray
    }
    Write-Host ''
    Write-Host "  启动 Web：$Venv\Scripts\easel.exe web" -ForegroundColor Cyan
    Write-Host "  检查环境：$Venv\Scripts\easel.exe doctor" -ForegroundColor Cyan
    Write-Host '  连通性：easel ping（DeepSeek Harness 请在 dsh 配好 Key 后执行）' -ForegroundColor Cyan
}

$script:InstallCompleted = $true
} finally {
    Stop-TuiSpinner
    Restore-TuiConsoleEncoding
    if (-not $script:InstallCompleted -and -not $script:InstallFatalMessage) {
        Complete-CurrentStep 'failed'
        Write-InstallReport '安装已中断，请检查最后一个阶段的日志后重试。'
    }
}
