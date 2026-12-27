param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$CliArgs
)

if ($null -eq $CliArgs) {
    $CliArgs = @()
}

$pwPy = Join-Path $PSScriptRoot "pw.py"
$pythonCmd = Get-Command python -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1

if ($null -ne $pythonCmd) {
    & $pythonCmd.Source -B $pwPy @CliArgs
    exit $LASTEXITCODE
}

$pyCmd = Get-Command py -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
if ($null -ne $pyCmd) {
    & $pyCmd.Source -3 -B $pwPy @CliArgs
    exit $LASTEXITCODE
}

[Console]::Error.WriteLine("Neither python nor py was found on PATH.")
exit 1
