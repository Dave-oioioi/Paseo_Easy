[CmdletBinding()]
param(
    [switch]$SkipTests
)

$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $PSScriptRoot

Push-Location -LiteralPath $repoRoot
try {
    $python = Get-Command python -ErrorAction SilentlyContinue
    if (-not $python) {
        [Console]::Error.WriteLine('未找到 python，请先安装 Python 3.11+。')
        exit 2
    }
    & $python.Source -c "import sys; raise SystemExit(0 if sys.version_info >= (3,11) else 1)"
    if ($LASTEXITCODE -ne 0) {
        [Console]::Error.WriteLine('需要 Python 3.11 或更高版本。')
        exit 2
    }

    if (-not $SkipTests) {
        Write-Host '运行单元测试...'
        & $python.Source -B -m unittest discover -s tests -v
        if ($LASTEXITCODE -ne 0) {
            [Console]::Error.WriteLine('单元测试未通过，已中止打包。')
            exit $LASTEXITCODE
        }
    }

    & $python.Source -c "import PyInstaller" 2>$null
    if ($LASTEXITCODE -ne 0) {
        [Console]::Error.WriteLine('未安装 PyInstaller。请先在开发环境中执行：python -m pip install pyinstaller')
        exit 2
    }

    Write-Host '开始构建单文件免安装 Paseo-Easy.exe...'
    & $python.Source -m PyInstaller --clean --noconfirm Paseo-Easy.spec
    if ($LASTEXITCODE -ne 0) {
        exit $LASTEXITCODE
    }

    $exe = Join-Path $repoRoot 'dist\Paseo-Easy.exe'
    if (Test-Path -LiteralPath $exe) {
        Write-Host "打包完成：$exe"
    }
}
finally {
    Pop-Location
}
