# run_task.ps1 —— 长时间检索任务包装器（禁睡眠 / 合盖动作 / 休眠，结束自动恢复）
#
# 用法：
#   .\run_task.ps1 "<实体名>" <person|company> <小时数>   # 启动前禁用睡眠等，结束后恢复
#   .\run_task.ps1 -RestoreOnly                           # 仅恢复上次未恢复的电源状态
#   .\run_task.ps1 -Test                                  # 自测：捕获 → 应用 → 恢复（不启动任务）
#
# 说明：
# - 启动时把「待机超时 / 合盖动作 / 休眠超时」的 AC+DC 都设为 0（永不睡眠、合盖不动作），
#   并把原值存到 data/power_state.json；任务结束（含 Ctrl+C、异常）在 finally 中恢复。
# - 若脚本被强杀或机器重启导致没来得及恢复：状态文件会残留，下次启动本脚本或
#   -RestoreOnly 会先恢复上次的原值。
# - 个别机型电源方案里没有「合盖动作」设置项（如 S0 现代待机机型），恢复时无法恢复
#   「不存在」状态，会保留为 0（合盖不动作）；其余设置一律恢复原值。
# - 修改的是当前活动电源方案（SCHEME_CURRENT），不新建方案。

param(
    [Parameter(Position = 0)][string]$Entity = "",
    [Parameter(Position = 1)][ValidateSet('person', 'company')][string]$Type = 'person',
    [Parameter(Position = 2)][double]$Hours = 2.0,
    [switch]$RestoreOnly,
    [switch]$Test
)

$Project = Split-Path -Parent $MyInvocation.MyCommand.Path
$StateFile = Join-Path $Project 'data\power_state.json'
$Python = Join-Path $Project '.venv\Scripts\python.exe'

# powercfg 子组 / 设置 GUID（标准值，不随语言变化）
$SUB_SLEEP = '238c9fa8-0aad-41ed-83f4-97be242c8f20'      # 睡眠设置
$STANDBY_IDLE = '29f6c1db-86da-48c5-9fdb-f2b67b1f44da'   # 待机超时
$HIBERNATE_IDLE = '9d7815a6-7ee4-497e-8888-515a05f02364' # 休眠超时
$SUB_BUTTONS = '4f971e89-eebd-4455-a8de-9e59040e7347'    # 电源按钮和盖子
$LID_ACTION = '5ca83367-6e45-459f-a27b-476b1d01c936'     # 合盖动作

function Get-Idx([string]$Sub, [string]$Setting) {
    # 读取当前 AC / DC 设置值；设置项不存在时返回 $null
    $out = powercfg /query SCHEME_CURRENT $Sub $Setting 2>$null
    if ($LASTEXITCODE -ne 0 -or -not $out) { return $null }
    $ac = $null; $dc = $null
    foreach ($line in $out) {
        if ($line -match '当前交流电源设置索引:\s*0x([0-9a-fA-F]+)') { $ac = [int]('0x' + $Matches[1]) }
        elseif ($line -match '当前直流电源设置索引:\s*0x([0-9a-fA-F]+)') { $dc = [int]('0x' + $Matches[1]) }
    }
    # 非中文系统兜底：按出现顺序取两个 0x 值（AC 在前、DC 在后）
    if ($null -eq $ac -and $null -eq $dc) {
        $vals = [regex]::Matches(($out -join "`n"), '0x([0-9a-fA-F]+)') | ForEach-Object { [int]('0x' + $_.Groups[1].Value) }
        if ($vals.Count -ge 2) { $ac = $vals[0]; $dc = $vals[1] }
    }
    if ($null -eq $ac -and $null -eq $dc) { return $null }
    return @{ ac = $ac; dc = $dc }
}

function Set-Idx([string]$Sub, [string]$Setting, [int]$Value) {
    powercfg /setacvalueindex SCHEME_CURRENT $Sub $Setting $Value 2>$null | Out-Null
    powercfg /setdcvalueindex SCHEME_CURRENT $Sub $Setting $Value 2>$null | Out-Null
}

function Set-Idx-Restore([string]$Sub, [string]$Setting, $pair) {
    # 按捕获值恢复；某项原本不存在（$null）则跳过
    if ($null -eq $pair) { return }
    if ($null -ne $pair.ac) { powercfg /setacvalueindex SCHEME_CURRENT $Sub $Setting ([int]$pair.ac) 2>$null | Out-Null }
    if ($null -ne $pair.dc) { powercfg /setdcvalueindex SCHEME_CURRENT $Sub $Setting ([int]$pair.dc) 2>$null | Out-Null }
}

function Capture-State() {
    return @{
        saved_at = (Get-Date -Format 'yyyy-MM-dd HH:mm:ss')
        standby = Get-Idx $SUB_SLEEP $STANDBY_IDLE
        hibernate = Get-Idx $SUB_SLEEP $HIBERNATE_IDLE
        lid = Get-Idx $SUB_BUTTONS $LID_ACTION
    }
}

function Apply-KeepAwake() {
    Set-Idx $SUB_SLEEP $STANDBY_IDLE 0
    Set-Idx $SUB_SLEEP $HIBERNATE_IDLE 0
    Set-Idx $SUB_BUTTONS $LID_ACTION 0
    powercfg /setactive SCHEME_CURRENT 2>$null | Out-Null
}

function Restore-State($state) {
    if ($null -eq $state) { return }
    Set-Idx-Restore $SUB_SLEEP $STANDBY_IDLE $state.standby
    Set-Idx-Restore $SUB_SLEEP $HIBERNATE_IDLE $state.hibernate
    Set-Idx-Restore $SUB_BUTTONS $LID_ACTION $state.lid
    powercfg /setactive SCHEME_CURRENT 2>$null | Out-Null
}

function Save-State($state) {
    $dir = Split-Path -Parent $StateFile
    if (-not (Test-Path $dir)) { New-Item -ItemType Directory -Force $dir | Out-Null }
    $state | ConvertTo-Json | Set-Content -Path $StateFile -Encoding UTF8
}

function Load-State() {
    if (-not (Test-Path $StateFile)) { return $null }
    try { return Get-Content $StateFile -Raw -Encoding UTF8 | ConvertFrom-Json } catch { return $null }
}

# ---- 上次未恢复的残留状态：先恢复 ----
if (Test-Path $StateFile) {
    $left = Load-State
    if ($null -ne $left) {
        Write-Host "[run_task] 发现上次未恢复的电源状态（$($left.saved_at)），先恢复…"
        Restore-State $left
    }
    Remove-Item $StateFile -Force -ErrorAction SilentlyContinue
    if ($RestoreOnly) { Write-Host "[run_task] 已恢复上次的电源设置。"; exit 0 }
}
elseif ($RestoreOnly) {
    Write-Host "[run_task] 无待恢复的状态文件。"
    exit 0
}

# ---- 自测：捕获 → 应用 → 恢复 ----
if ($Test) {
    $s = Capture-State
    Apply-KeepAwake
    Write-Host ("[run_task] 自测：已应用禁睡眠设置。捕获到 standby={0} hibernate={1} lid={2}" -f ($s.standby | ConvertTo-Json -Compress), ($s.hibernate | ConvertTo-Json -Compress), ($s.lid | ConvertTo-Json -Compress))
    Restore-State $s
    Write-Host "[run_task] 自测完成：已恢复原设置。"
    exit 0
}

# ---- 正常流程：禁睡眠 → 跑任务 → finally 恢复 ----
if (-not (Test-Path $Python)) {
    Write-Error "[run_task] 找不到 Python：$Python"
    exit 2
}
$state = Capture-State
Apply-KeepAwake
Save-State $state
Write-Host "[run_task] 已禁用睡眠/合盖/休眠，原状态存至 $StateFile"
Write-Host "[run_task] 启动任务：run_deep.py `"$Entity`" $Type $Hours 小时"

$exitCode = 1
try {
    & $Python (Join-Path $Project 'run_deep.py') $Entity $Type ([string]$Hours)
    $exitCode = $LASTEXITCODE
}
finally {
    Restore-State $state
    Remove-Item $StateFile -Force -ErrorAction SilentlyContinue
    Write-Host "[run_task] 任务结束，已恢复原电源设置。"
}
exit $exitCode
