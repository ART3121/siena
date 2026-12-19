# Installs SIENA from the main branch of github.com/ART3121/siena (no release
# needed), on Windows 10 and 11, in PowerShell:
#
#   irm https://raw.githubusercontent.com/ART3121/siena/main/install.ps1 | iex
#
# 1. uv, from astral.sh, if it is not installed;
# 2. the siena command, with numpy and h5py (and torch with SIENA_PYTORCH),
#    by uv, in a Python from 3.11 to 3.14;
# 3. Icarus Verilog and Yosys, if siena does not find them: AURORA, which on
#    Windows carries them with YANC, Verilator and the g++, make and Perl that
#    Verilator uses (its own installer), or nothing. The OSS CAD Suite is not
#    offered here: install.sh offers it on Linux and macOS;
# 4. siena tools: what was found.
#
# Optional variables, set before the line above:
#   $env:SIENA_TOOLS = "aurora"     or "none": no question about the tools
#   $env:SIENA_PYTORCH = "1"         torch too, for PyTorch models
#   $env:SIENA_REF = "main"          a branch or a commit
#   $env:SIENA_SOURCE = "C:\siena"   install from that path or address instead
#                                    (to test a change before it is on GitHub)
# Running it again updates siena. A siena installed from a clone
# (uv tool install --editable) is left as it is: git pull updates that one.

& {
    $ErrorActionPreference = 'Stop'
    $ProgressPreference = 'SilentlyContinue'
    # PowerShell 5.1 on Windows 10 may not turn on TLS 1.2, which GitHub requires
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12

    function Say([string]$Text) { Write-Host "siena-install: $Text" }

    $repo = if ($env:SIENA_REPO) { $env:SIENA_REPO } else { 'ART3121/siena' }
    $ref = if ($env:SIENA_REF) { $env:SIENA_REF } else { 'main' }
    $range = '>=3.11,<3.15'    # as requires-python in pyproject.toml
    $tools = $env:SIENA_TOOLS
    if ($tools -and $tools -ne 'aurora' -and $tools -ne 'none') {
        throw "SIENA_TOOLS takes aurora or none, not $tools"
    }

    # 1. uv
    function Find-Uv {
        $found = Get-Command uv -ErrorAction SilentlyContinue
        if ($found) { return $found.Source }
        foreach ($c in @((Join-Path $env:USERPROFILE '.local\bin\uv.exe'), (Join-Path $env:USERPROFILE '.cargo\bin\uv.exe'))) {
            if (Test-Path $c) { return $c }
        }
        return $null
    }
    $uv = Find-Uv
    if (-not $uv) {
        Say 'installing uv (astral.sh), which installs siena and its Python'
        powershell -NoProfile -ExecutionPolicy ByPass -Command 'irm https://astral.sh/uv/install.ps1 | iex'
        $uv = Find-Uv
        if (-not $uv) { throw 'uv was installed but not found: open a new PowerShell and run this again' }
    }

    # 2. siena
    $bin = (& $uv tool dir --bin | Out-String).Trim()
    $receipt = Join-Path (& $uv tool dir | Out-String).Trim() 'siena\uv-receipt.toml'
    if ((Test-Path $receipt) -and (Select-String -Path $receipt -Pattern 'editable' -Quiet)) {
        Say 'siena is installed from a clone (editable), and stays as it is: git pull in the clone updates it'
    } else {
        $source = if ($env:SIENA_SOURCE) { $env:SIENA_SOURCE } else { "https://github.com/$repo/archive/$ref.tar.gz" }
        $spec = if ($env:SIENA_PYTORCH -eq '1') { "siena[pytorch] @ $source" } else { $source }
        Say "installing siena from $source"
        & $uv tool install --python $range --reinstall --refresh $spec
        if ($LASTEXITCODE -ne 0) { throw 'Could not install siena' }
    }
    $siena = Join-Path $bin 'siena.exe'
    if (-not (Test-Path $siena)) { throw "siena was installed but not found in $bin" }

    # 3. Icarus Verilog and Yosys
    # Continue: in PowerShell 5.1 a redirected line on stderr would stop the script
    $ErrorActionPreference = 'Continue'
    & $siena tools --check *> $null
    $missing = $LASTEXITCODE -ne 0
    $ErrorActionPreference = 'Stop'
    if (-not $missing -and -not $tools) {
        Say 'Icarus Verilog and Yosys found'
    } else {
        if (-not $tools) {
            Write-Host ''
            Write-Host 'siena needs Icarus Verilog to test and Yosys to measure, and did not find them. Install:'
            Write-Host '  1) AURORA, with YANC, Icarus Verilog, Verilator and Yosys, and the g++, make and Perl'
            Write-Host '     that Verilator uses (recommended)'
            Write-Host '  2) nothing: I install them myself'
            $answer = Read-Host 'Choice [1]'
            $tools = if ($answer -eq '2') { 'none' } else { 'aurora' }
        }
        if ($tools -eq 'aurora') {
            $aurora = Get-Command aurora -ErrorAction SilentlyContinue
            if ($aurora) {
                Say 'AURORA is installed: adding YANC, Icarus Verilog, Verilator and Yosys to it'
                & $aurora.Source install yanc icarus verilator yosys
                if ($LASTEXITCODE -ne 0) { throw 'aurora install did not finish' }
            } else {
                Say 'installing AURORA with YANC, Icarus Verilog, Verilator and Yosys (its installer, from its latest release)'
                $env:AURORA_SETUP_ARGS = '/VERYSILENT /SUPPRESSMSGBOXES /CURRENTUSER /TYPE=avancada /COMPONENTS="aurora,yanc,icarus,verilator,yosys" /TASKS=path'
                Invoke-RestMethod https://raw.githubusercontent.com/nipscernlab-sandbox/aurora/main/install.ps1 | Invoke-Expression
                Remove-Item Env:AURORA_SETUP_ARGS -ErrorAction SilentlyContinue
            }
        } else {
            Say 'no tools installed: see the section Install of docs/guide.md'
        }
    }

    # 4. what was found
    Write-Host ''
    & $siena tools
    Write-Host ''
    if (($env:PATH -split ';') -notcontains $bin) {
        Say "$bin is not on the PATH: run `"$uv tool update-shell`", then open a new PowerShell"
    }
    Say 'done. Next: siena start my_net (a folder with the trained model and samples of its input)'
    Say "the guide: https://github.com/$repo/blob/main/docs/guide.md"
}
