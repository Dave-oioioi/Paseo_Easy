[CmdletBinding()]
param(
    [ValidateSet('wizard','check','plan','guided','auto','rollback')]
    [string]$Mode = 'check',
    [ValidateSet('all','codex','paseo')]
    [string]$Scope = 'all',
    [string]$PaseoHome,
    [string]$Project,
    [string]$RunId,
    [string]$Rules,
    [string]$ConfigDraft,
    [switch]$Astra,
    [string]$Approve,
    [switch]$Offline,
    [switch]$InitializePaseo,
    [switch]$Json,
    [switch]$NoBrowser
)

$ErrorActionPreference = 'Stop'
$repoRoot = $PSScriptRoot
$pythonCommand = $null
$pythonPrefix = @()
$probe = 'import sys; raise SystemExit(0 if sys.version_info >= (3,11) else 1)'
foreach ($candidate in (Get-Command py, python -ErrorAction SilentlyContinue)) {
    if (-not $candidate) { continue }
    if ($candidate.Name -eq 'py.exe') {
        & $candidate.Source -3 -c $probe *> $null
        if ($LASTEXITCODE -eq 0) { $pythonCommand = $candidate; $pythonPrefix = @('-3'); break }
    } else {
        & $candidate.Source -c $probe *> $null
        if ($LASTEXITCODE -eq 0) { $pythonCommand = $candidate; break }
    }
}
if (-not $pythonCommand) {
    [Console]::Error.WriteLine('需要 Python 3.11 或更高版本。请从 python.org 安装后重新运行。')
    exit 2
}

$arguments = @('-X','utf8','-B','-m', 'engine', '--mode', $Mode, '--scope', $Scope)
if ($PaseoHome) { $arguments += @('--paseo-home', $PaseoHome) }
if ($Project) { $arguments += @('--project', $Project) }
if ($RunId) { $arguments += @('--run-id', $RunId) }
if ($Rules) { $arguments += @('--rules', $Rules) }
if ($ConfigDraft) { $arguments += @('--config-draft', $ConfigDraft) }
if ($Astra) { $arguments += '--astra' }
if ($Approve) { $arguments += @('--approve', $Approve) }
if ($Offline) { $arguments += '--offline' }
if ($InitializePaseo) { $arguments += '--init-paseo' }
if ($Json) { $arguments += '--json' }
if ($NoBrowser) { $arguments += '--no-browser' }

Push-Location -LiteralPath $repoRoot
try {
    & $pythonCommand.Source @pythonPrefix @arguments
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
