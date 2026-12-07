# Run explicitly to install the standalone Windows CPU fitting environment.
param([string]$PythonVersion = '3.13')

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$workspacePath = (Resolve-Path (Join-Path $PSScriptRoot '../../..')).Path

function Invoke-Checked {
    param([string]$Executable, [string[]]$Arguments)
    & $Executable @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Command failed: $Executable (exit $LASTEXITCODE)" }
}

function Initialize-Checkout {
    param([string]$Repository, [string]$Directory, [string]$Commit)
    if (-not (Test-Path -LiteralPath $Directory)) {
        Invoke-Checked -Executable 'git' -Arguments @('clone', '--depth', '1', $Repository, $Directory)
        Invoke-Checked -Executable 'git' -Arguments @('-C', $Directory, 'fetch', '--depth', '1', 'origin', $Commit)
        Invoke-Checked -Executable 'git' -Arguments @('-C', $Directory, 'checkout', '--detach', $Commit)
    }
    $actualCommit = & git -C $Directory rev-parse HEAD
    if ($LASTEXITCODE -ne 0 -or $actualCommit -ne $Commit) {
        throw "Unexpected checkout revision in $Directory. Existing files were preserved."
    }
}

Push-Location $workspacePath
try {
    $fittingPython = Join-Path $workspacePath '.venv-smpl/Scripts/python.exe'
    if (-not (Test-Path -LiteralPath $fittingPython)) {
        Invoke-Checked -Executable 'py' -Arguments @("-$PythonVersion", '-m', 'venv', '.venv-smpl')
    }
    Initialize-Checkout -Repository 'https://github.com/cseeyangchen/smplifyx-skeleton.git' `
        -Directory 'data/smpl_tools/smplifyx-skeleton' -Commit '245b8e354df1959551a0a033692be765e22e1d5b'
    Initialize-Checkout -Repository 'https://github.com/nghorbani/human_body_prior.git' `
        -Directory 'data/smpl_tools/human_body_prior' -Commit '1936f38aec4bb959f6a8bf4ed304b6aafb42fa30'
    Initialize-Checkout -Repository 'https://github.com/nghorbani/configer.git' `
        -Directory 'data/smpl_tools/configer' -Commit '5f2b82e5aa847e79b6434d949d8e4c42ab0659ba'

    Invoke-Checked -Executable $fittingPython -Arguments @('src/backend/smpl/prepare_dependencies.py')
    Invoke-Checked -Executable $fittingPython -Arguments @(
        '-m', 'pip', 'install', 'torch==2.15.0+cpu', '--index-url', 'https://download.pytorch.org/whl/cpu'
    )
    Invoke-Checked -Executable $fittingPython -Arguments @(
        '-m', 'pip', 'install', '-r', 'src/backend/smpl/requirements-smpl.txt'
    )
    Invoke-Checked -Executable $fittingPython -Arguments @('src/backend/smpl/prepare_dependencies.py')
    Invoke-Checked -Executable $fittingPython -Arguments @(
        '-m', 'pip', 'install', './data/smpl_tools/configer', './data/smpl_tools/human_body_prior'
    )
    Invoke-Checked -Executable $fittingPython -Arguments @('-m', 'pip', 'check')
    Write-Output 'SMPL CPU environment ready: .venv-smpl/Scripts/python.exe'
} finally {
    Pop-Location
}
