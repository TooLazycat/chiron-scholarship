$ErrorActionPreference = 'Stop'
$entry = Join-Path $PSScriptRoot 'scripts/install.py'
if ($env:CHIRON_INSTALL_PYTHON) {
    & $env:CHIRON_INSTALL_PYTHON $entry @args
    exit $LASTEXITCODE
}
foreach ($candidate in @('py', 'python', 'python3')) {
    $exe = Get-Command $candidate -ErrorAction SilentlyContinue
    if ($exe) {
        $prefix = @()
        if ($candidate -eq 'py') { $prefix = @('-3') }
        & $exe.Source @prefix -c "import sys; sys.exit(sys.version_info < (3,12))"
        if ($LASTEXITCODE -eq 0) {
            & $exe.Source @prefix $entry @args
            exit $LASTEXITCODE
        }
    }
}
[Console]::Error.WriteLine('Python 3.12 or newer is required.')
exit 1
