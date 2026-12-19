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
# 4. what siena finds, as siena tools shows it.
#
# In a console it draws a screen, as siena start does: the steps with a
# spinner and their time, and the choice of the tools with the arrows; the
# output of each step goes to a log, shown when the step fails. With
# SIENA_PLAIN, or out of a console, it prints lines.
#
# Optional variables, set before the line above:
#   $env:SIENA_TOOLS = "aurora"     or "none": no question about the tools
#   $env:SIENA_PYTORCH = "1"         torch too, for PyTorch models
#   $env:SIENA_REF = "main"          a branch or a commit
#   $env:SIENA_SOURCE = "C:\siena"   install from that path or address instead
#                                    (to test a change before it is on GitHub)
#   $env:SIENA_PLAIN = "1"           lines, no screen
# Running it again updates siena. A siena installed from a clone
# (uv tool install --editable) is left as it is: git pull updates that one.
#
# The file is ASCII: the characters of the screen are written by their codes,
# so that Windows PowerShell 5.1 reads it the same in any code page.

& {
    $ErrorActionPreference = 'Stop'
    $ProgressPreference = 'SilentlyContinue'
    # PowerShell 5.1 on Windows 10 may not turn on TLS 1.2, which GitHub requires
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12

    $repo = if ($env:SIENA_REPO) { $env:SIENA_REPO } else { 'ART3121/siena' }
    $ref = if ($env:SIENA_REF) { $env:SIENA_REF } else { 'main' }
    $range = '>=3.11,<3.15'    # as requires-python in pyproject.toml
    $tools = $env:SIENA_TOOLS
    if ($tools -and $tools -ne 'aurora' -and $tools -ne 'none') {
        Write-Host "siena-install: SIENA_TOOLS takes aurora or none, not $tools" -ForegroundColor Red
        return
    }

    # ------------------------------------------------------------ the screen

    # The banner of siena start, drawn by siena/start.py itself: the fan of the
    # identity, in 24-bit colour, and the name
    $banner = @{
        fan_t_0 = '  \u001b[38;2;196;87;43m\u2584\u2588\u2584\u001b[0m        '
        fan_t_1 = ' \u001b[38;2;210;121;70m\u2584\u001b[0m \u001b[38;2;196;87;43m\u2580\u2588\u2588\u2584\u001b[0m      '
        fan_t_2 = ' \u001b[38;2;210;121;70m\u2588\u2588\u2588\u2584\u2584\u001b[0m\u001b[38;2;196;87;43m\u2580\u2588\u2584\u001b[0m    '
        fan_t_3 = '\u001b[38;2;227;163;104m\u2584\u2584\u2584\u2584\u2584\u001b[0m\u001b[38;2;210;121;70;48;2;227;163;104m\u2580\u2580\u001b[0m\u001b[38;2;210;121;70m\u2580\u001b[0m\u001b[38;2;205;108;60m\u2580\u001b[0m \u2584\u2588\u2584'
        fan_t_4 = '\u001b[38;2;227;163;104m\u2580\u2580\u2580\u2580\u2580\u001b[0m\u001b[38;2;227;163;104;48;2;210;121;70m\u2580\u2580\u001b[0m\u001b[38;2;210;121;70m\u2584\u001b[0m\u001b[38;2;205;108;60m\u2584\u001b[0m \u2580\u2588\u2580'
        fan_t_5 = ' \u001b[38;2;210;121;70m\u2588\u2588\u2588\u2580\u2580\u001b[0m\u001b[38;2;196;87;43m\u2584\u2588\u2580\u001b[0m    '
        fan_t_6 = ' \u001b[38;2;210;121;70m\u2580\u001b[0m \u001b[38;2;196;87;43m\u2584\u2588\u2588\u2580\u001b[0m      '
        fan_t_7 = '  \u001b[38;2;196;87;43m\u2580\u2588\u2580\u001b[0m        '
        name_0 = '\u001b[1m\u2588\u2588\u2588\u2588\u2588\u2588\u2588\u001b[0m\u001b[2m\u2557\u001b[0m\u001b[1m \u2588\u2588\u001b[0m\u001b[2m\u2557\u001b[0m\u001b[1m \u2588\u2588\u2588\u2588\u2588\u2588\u2588\u001b[0m\u001b[2m\u2557\u001b[0m\u001b[1m \u2588\u2588\u2588\u001b[0m\u001b[2m\u2557\u001b[0m\u001b[1m   \u2588\u2588\u001b[0m\u001b[2m\u2557\u001b[0m\u001b[1m  \u2588\u2588\u2588\u2588\u2588\u001b[0m\u001b[2m\u2557\u001b[0m\u001b[1m \u001b[0m'
        name_1 = '\u001b[1m\u2588\u2588\u001b[0m\u001b[2m\u2554\u2550\u2550\u2550\u2550\u255d\u001b[0m\u001b[1m \u2588\u2588\u001b[0m\u001b[2m\u2551\u001b[0m\u001b[1m \u2588\u2588\u001b[0m\u001b[2m\u2554\u2550\u2550\u2550\u2550\u255d\u001b[0m\u001b[1m \u2588\u2588\u2588\u2588\u001b[0m\u001b[2m\u2557\u001b[0m\u001b[1m  \u2588\u2588\u001b[0m\u001b[2m\u2551\u001b[0m\u001b[1m \u2588\u2588\u001b[0m\u001b[2m\u2554\u2550\u2550\u001b[0m\u001b[1m\u2588\u2588\u001b[0m\u001b[2m\u2557\u001b[0m'
        name_2 = '\u001b[1m\u2588\u2588\u2588\u2588\u2588\u2588\u2588\u001b[0m\u001b[2m\u2557\u001b[0m\u001b[1m \u2588\u2588\u001b[0m\u001b[2m\u2551\u001b[0m\u001b[1m \u2588\u2588\u2588\u2588\u2588\u001b[0m\u001b[2m\u2557\u001b[0m\u001b[1m   \u2588\u2588\u001b[0m\u001b[2m\u2554\u001b[0m\u001b[1m\u2588\u2588\u001b[0m\u001b[2m\u2557\u001b[0m\u001b[1m \u2588\u2588\u001b[0m\u001b[2m\u2551\u001b[0m\u001b[1m \u2588\u2588\u2588\u2588\u2588\u2588\u2588\u001b[0m\u001b[2m\u2551\u001b[0m'
        name_3 = '\u001b[2m\u255a\u2550\u2550\u2550\u2550\u001b[0m\u001b[1m\u2588\u2588\u001b[0m\u001b[2m\u2551\u001b[0m\u001b[1m \u2588\u2588\u001b[0m\u001b[2m\u2551\u001b[0m\u001b[1m \u2588\u2588\u001b[0m\u001b[2m\u2554\u2550\u2550\u255d\u001b[0m\u001b[1m   \u2588\u2588\u001b[0m\u001b[2m\u2551\u255a\u001b[0m\u001b[1m\u2588\u2588\u001b[0m\u001b[2m\u2557\u001b[0m\u001b[1m\u2588\u2588\u001b[0m\u001b[2m\u2551\u001b[0m\u001b[1m \u2588\u2588\u001b[0m\u001b[2m\u2554\u2550\u2550\u001b[0m\u001b[1m\u2588\u2588\u001b[0m\u001b[2m\u2551\u001b[0m'
        name_4 = '\u001b[1m\u2588\u2588\u2588\u2588\u2588\u2588\u2588\u001b[0m\u001b[2m\u2551\u001b[0m\u001b[1m \u2588\u2588\u001b[0m\u001b[2m\u2551\u001b[0m\u001b[1m \u2588\u2588\u2588\u2588\u2588\u2588\u2588\u001b[0m\u001b[2m\u2557\u001b[0m\u001b[1m \u2588\u2588\u001b[0m\u001b[2m\u2551\u001b[0m\u001b[1m \u001b[0m\u001b[2m\u255a\u001b[0m\u001b[1m\u2588\u2588\u2588\u2588\u001b[0m\u001b[2m\u2551\u001b[0m\u001b[1m \u2588\u2588\u001b[0m\u001b[2m\u2551\u001b[0m\u001b[1m  \u2588\u2588\u001b[0m\u001b[2m\u2551\u001b[0m'
        name_5 = '\u001b[2m\u255a\u2550\u2550\u2550\u2550\u2550\u2550\u255d\u001b[0m\u001b[1m \u001b[0m\u001b[2m\u255a\u2550\u255d\u001b[0m\u001b[1m \u001b[0m\u001b[2m\u255a\u2550\u2550\u2550\u2550\u2550\u2550\u255d\u001b[0m\u001b[1m \u001b[0m\u001b[2m\u255a\u2550\u255d\u001b[0m\u001b[1m  \u001b[0m\u001b[2m\u255a\u2550\u2550\u2550\u255d\u001b[0m\u001b[1m \u001b[0m\u001b[2m\u255a\u2550\u255d\u001b[0m\u001b[1m  \u001b[0m\u001b[2m\u255a\u2550\u255d\u001b[0m'
    }
    foreach ($k in @($banner.Keys)) { $banner[$k] = [regex]::Unescape($banner[$k]) }

    $E = [char]27
    $tui = (-not $env:SIENA_PLAIN) -and $Host.Name -eq 'ConsoleHost' -and -not [Console]::IsOutputRedirected
    # Windows Terminal (the console of Windows 11) and the terminal of VS Code
    # draw the escape sequences and have the glyphs; the console of Windows 10
    # draws the sequences when the host says so, and gets plain glyphs
    $wt = [bool]$env:WT_SESSION -or $env:TERM_PROGRAM -eq 'vscode'
    $vt = $tui -and -not $env:NO_COLOR -and ($wt -or [bool]$Host.UI.SupportsVirtualTerminal)
    $color = $tui -and -not $env:NO_COLOR
    $cols = 80
    try { $cols = [int]$Host.UI.RawUI.WindowSize.Width } catch { }
    if ($cols -lt 20) { $cols = 80 }
    if ($cols -gt 100) { $cols = 100 }

    $R = "$E[0m"; $B = "$E[1m"; $D = "$E[2m"
    $A = "$E[1;38;2;196;87;43m"; $OK = "$E[38;2;95;168;90m"; $BAD = "$E[1;38;2;208;75;62m"
    if ($wt) {
        $gDone = [string][char]0x2713; $gFail = [string][char]0x2717; $gArrow = [string][char]0x203A
        $spin = @(0x280B, 0x2819, 0x2839, 0x2838, 0x283C, 0x2834, 0x2826, 0x2827, 0x2807, 0x280F) | ForEach-Object { [string][char]$_ }
    } else {
        $gDone = 'v'; $gFail = 'x'; $gArrow = '>'
        $spin = @('|', '/', '-', '\')
    }
    $gPend = [string][char]0x00B7; $gRule = [string][char]0x2500; $gMore = [string][char]0x2026

    $tmp = Join-Path ([IO.Path]::GetTempPath()) ('siena-install-' + [guid]::NewGuid().ToString('N').Substring(0, 8))
    New-Item -ItemType Directory -Path $tmp | Out-Null

    function Get-Color([string]$Code) {    # an SGR code, as a colour of the console
        if ($Code -match '38;2;95;168;90') { return 'Green' }
        if ($Code -match '38;2') { return 'Red' }
        if ($Code -eq '1') { return 'White' }
        if ($Code -eq '2') { return 'DarkGray' }
        return $null
    }
    function Write-Styled([string]$Text, [switch]$NoNewline) {
        # where the console draws the sequences they go as they are; elsewhere
        # they become the colours of Write-Host, or nothing
        if ($vt) {
            Write-Host -NoNewline $Text
        } else {
            $parts = [regex]::Split($Text, "$E\[([0-9;]*)m")
            $fg = $null
            for ($i = 0; $i -lt $parts.Length; $i++) {
                if ($i % 2 -eq 1) { $fg = Get-Color $parts[$i]; continue }
                if ($parts[$i].Length -eq 0) { continue }
                if ($fg -and $color) { Write-Host -NoNewline $parts[$i] -ForegroundColor $fg }
                else { Write-Host -NoNewline $parts[$i] }
            }
        }
        if (-not $NoNewline) { Write-Host '' }
    }
    function Get-Visible([string]$Text) { ($Text -replace "$E\[[0-9;]*m", '').Length }
    function Write-Row([string]$Text, [switch]$NoNewline) {
        # a line the screen may draw again: from its start, and to its end
        if (-not $tui) { Write-Styled $Text -NoNewline:$NoNewline; return }
        $pad = [Math]::Max(0, $cols - 1 - (Get-Visible $Text))
        Write-Styled ("`r" + $Text + (' ' * $pad)) -NoNewline:$NoNewline
    }
    function Get-Fit([string]$Text, [int]$Max) {    # cut, so that a line drawn again never wraps
        if ($Max -lt 4) { $Max = 4 }
        if ($Text.Length -le $Max) { return $Text }
        return $Text.Substring(0, $Max - 1) + $gMore
    }
    function Get-Short([string]$Path) {     # a path with ~ for the home folder
        $home_ = $env:USERPROFILE
        if ($home_ -and $Path.StartsWith($home_ + '\', [StringComparison]::OrdinalIgnoreCase)) {
            return '~' + $Path.Substring($home_.Length)
        }
        return $Path
    }
    function Get-Clock([datetime]$Start) {
        $s = [int]((Get-Date) - $Start).TotalSeconds
        return ('{0}:{1:00}' -f [int][Math]::Floor($s / 60), ($s % 60))
    }
    function Write-Rule([string]$Label) {
        Write-Host ''
        if ($tui) {
            $w = [Math]::Min($cols, 76) - $Label.Length - 8
            Write-Styled ("$D  $gRule$gRule $Label " + ($gRule * [Math]::Max(0, $w)) + $R)
        } else {
            Write-Host $Label
        }
    }
    function Write-Step([string]$Mark, [string]$Name, [string]$Text) {
        Write-Row ("  $Mark $B" + $Name.PadRight(8) + "$R $Text")
    }
    function Write-Ok([string]$Name, [string]$Text) {
        if ($tui) { Write-Step "$OK$gDone$R" $Name $Text } else { Write-Styled "  ok    ${Name}: $Text" }
    }
    function Write-Note([string]$Name, [string]$Text) {
        if ($tui) { Write-Step "$D$gPend$R" $Name "$D$Text$R" } else { Write-Styled "  -     ${Name}: $Text" }
    }
    function Stop-Install([string]$Name, [string]$Text, [string[]]$Logs) {
        # a step that failed: its line, and the end of its output
        if ($tui) { Write-Step "$BAD$gFail$R" $Name "$BAD$Text$R" } else { Write-Host "  FAIL  ${Name}: $Text" }
        foreach ($log in $Logs) {
            if ($log -and (Test-Path $log) -and (Get-Item $log).Length -gt 0) {
                Write-Host ''
                Get-Content $log -Tail 15 | ForEach-Object { Write-Host "    $_" }
            }
        }
        if ($Logs) {
            Write-Host ''
            Write-Host '  (the last lines of its output; with $env:SIENA_PLAIN = "1" the installer shows all of it)'
        }
        throw 'siena-install-stop'
    }

    function Get-Quoted([string]$Arg) { if ($Arg -match '\s') { '"' + $Arg + '"' } else { $Arg } }

    # A command behind a spinner with its time, which stays in $state.took; its
    # output in a log, shown if it fails. With Done empty the line of the step
    # is left for the next Write-Ok to write
    # (a table, so that the functions change it in place, and not a copy of their scope)
    $state = @{ took = '' }
    function Invoke-Step([string]$Name, [string]$While, [string]$Done, [string]$File, [string[]]$Arguments) {
        $state.took = ''
        if ($File -like '*.ps1') {
            $Arguments = @('-NoProfile', '-ExecutionPolicy', 'ByPass', '-File', $File) + $Arguments
            $File = 'powershell'
        }
        if (-not $tui) {
            Write-Host "  ...   ${Name}: $While"
            & $File @Arguments
            if ($LASTEXITCODE -ne 0) { Stop-Install $Name "${While}: failed" @() }
            if ($Done) { Write-Ok $Name $Done }
            return
        }
        $out = Join-Path $tmp "$Name.log"
        $err = Join-Path $tmp "$Name.err.log"
        $line = ($Arguments | ForEach-Object { Get-Quoted $_ }) -join ' '
        $p = Start-Process -FilePath $File -ArgumentList $line -NoNewWindow -PassThru `
            -RedirectStandardOutput $out -RedirectStandardError $err
        $null = $p.Handle    # PowerShell 5.1 keeps the exit code only if the handle was taken
        $t0 = Get-Date
        $i = 0
        $text = Get-Fit $While ($cols - 22)
        while (-not $p.HasExited) {
            Write-Row ("  $A" + $spin[$i % $spin.Count] + "$R $B" + $Name.PadRight(8) + "$R $text  $D" + (Get-Clock $t0) + $R) -NoNewline
            $i++
            Start-Sleep -Milliseconds 100
        }
        $p.WaitForExit()
        if ($p.ExitCode -ne 0) { Stop-Install $Name "${While}: failed" @($out, $err) }
        $state.took = "$D  ($(Get-Clock $t0))$R"
        if ($Done) { Write-Ok $Name "$Done$($state.took)" }
    }

    # The number chosen among "label|hint" options, the first the default: with
    # a screen the arrows move and Enter chooses; without one, a number is asked
    function Select-Option([string[]]$Options) {
        $n = $Options.Count
        if (-not $tui) {
            for ($i = 0; $i -lt $n; $i++) {
                $o = $Options[$i] -split '\|', 2
                Write-Host ("  {0}) {1}: {2}" -f ($i + 1), $o[0], $o[1])
            }
            $answer = Read-Host '  Choice [1]'
            $k = 0
            if ([int]::TryParse($answer, [ref]$k) -and $k -ge 1 -and $k -le $n) { return $k - 1 }
            return 0
        }
        $w = ($Options | ForEach-Object { ($_ -split '\|', 2)[0].Length } | Measure-Object -Maximum).Maximum
        $pick = 0
        $top = -1
        while ($true) {
            if ($top -ge 0) { [Console]::SetCursorPosition(0, $top) }
            for ($i = 0; $i -lt $n; $i++) {
                $o = $Options[$i] -split '\|', 2
                $hint = Get-Fit $o[1] ($cols - $w - 8)
                if ($i -eq $pick) {
                    Write-Row ("  $A$gArrow$R $B" + $o[0].PadRight($w) + "$R   $A$hint$R")
                } else {
                    Write-Row ("    " + $o[0].PadRight($w) + "   $D$hint$R")
                }
            }
            Write-Row ''
            Write-Row "  ${D}the arrows (or j and k) move, Enter chooses$R"
            # counted after the drawing, which may have scrolled the console
            if ($top -lt 0) { $top = [Console]::CursorTop - ($n + 2) }
            $key = [Console]::ReadKey($true)
            if ($key.Key -eq 'Enter') { return $pick }
            if ($key.Key -eq 'UpArrow' -or $key.KeyChar -eq 'k') { if ($pick -gt 0) { $pick-- } }
            elseif ($key.Key -eq 'DownArrow' -or $key.KeyChar -eq 'j') { if ($pick -lt $n - 1) { $pick++ } }
            elseif ($key.KeyChar -ge '1' -and $key.KeyChar -le [char](48 + $n)) { $pick = [int]$key.KeyChar - 49 }
        }
    }

    function Write-Banner {
        if ($tui -and $cols -ge 45) {
            $motto = "${A}S$R${D}ynthesis of $R${A}I$R${D}nference $R${A}E$R${D}ngines for $R${A}N$R${D}eural $R${A}A$R${D}cceleration$R"
            $fan = $vt -and $cols -ge 64
            $need = if ($fan) { 77 } else { 60 }    # the motto, where it fits
            Write-Host ''
            for ($r = 0; $r -le 7; $r++) {
                $left = if ($fan) { $banner["fan_t_$r"] + '   ' } else { '' }
                $right = if ($r -le 5) { $banner["name_$r"] } elseif ($r -eq 7 -and $cols -ge $need) { " $motto" } else { '' }
                Write-Styled ("  " + $left + $right)
            }
        } else {
            Write-Host ''
            Write-Styled "  ${A}SIENA$R  ${D}Synthesis of Inference Engines for Neural Acceleration$R"
        }
        $from = if ($env:SIENA_SOURCE) { $env:SIENA_SOURCE } else { "github.com/$repo ($ref)" }
        Write-Host ''
        Write-Styled ("  $D" + (Get-Fit "the installer, siena from $from" ($cols - 3)) + $R)
        Write-Host ''
    }

    # ------------------------------------------------------------- the steps

    try {
        if ($tui) { try { [Console]::CursorVisible = $false } catch { } }
        Write-Banner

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
            Invoke-Step 'uv' 'installing uv (astral.sh), which installs siena and its Python' '' `
                'powershell' @('-NoProfile', '-ExecutionPolicy', 'ByPass', '-Command', 'irm https://astral.sh/uv/install.ps1 | iex')
            $uv = Find-Uv
            if (-not $uv) { Stop-Install 'uv' 'installed, but not found: open a new PowerShell and run this again' @() }
        }
        $uvVersion = ((& $uv --version | Out-String).Trim() -split ' ')[1]
        Write-Ok 'uv' "$uvVersion, in $(Get-Short $uv)$($state.took)"
        $state.took = ''

        # 2. siena
        $bin = (& $uv tool dir --bin | Out-String).Trim()
        $toolDir = (& $uv tool dir | Out-String).Trim()
        $receipt = Join-Path $toolDir 'siena\uv-receipt.toml'
        if ((Test-Path $receipt) -and (Select-String -Path $receipt -Pattern 'editable' -Quiet)) {
            $where = 'from a clone, left as it is: git pull in the clone updates it'
        } else {
            $source = if ($env:SIENA_SOURCE) { $env:SIENA_SOURCE } else { "https://github.com/$repo/archive/$ref.tar.gz" }
            $spec = if ($env:SIENA_PYTORCH -eq '1') { "siena[pytorch] @ $source" } else { $source }
            $what = if ($env:SIENA_PYTORCH -eq '1') { 'with numpy, h5py and torch' } else { 'with numpy and h5py' }
            Invoke-Step 'siena' "installing the command $what" '' `
                $uv @('tool', 'install', '--python', $range, '--reinstall', '--refresh', $spec)
            $where = "in $(Get-Short $bin)"
        }
        $siena = Join-Path $bin 'siena.exe'
        if (-not (Test-Path $siena)) { Stop-Install 'siena' "installed, but not found in $bin" @() }
        # Continue: in PowerShell 5.1 a line on stderr, redirected, would stop the script
        $ErrorActionPreference = 'Continue'
        $sienaVersion = ((& $siena --version 2>$null | Out-String).Trim() -split ' ')[-1]
        $python = Join-Path $toolDir 'siena\Scripts\python.exe'
        $pyVersion = if (Test-Path $python) { ((& $python --version 2>$null | Out-String).Trim() -split ' ')[-1] } else { '' }
        & $siena tools --check *> $null
        $missing = $LASTEXITCODE -ne 0
        $ErrorActionPreference = 'Stop'
        $pyText = if ($pyVersion) { ", Python $pyVersion" } else { '' }
        Write-Ok 'siena' "$sienaVersion$pyText, $where$($state.took)"

        # 3. Icarus Verilog and Yosys
        if (-not $missing -and -not $tools) {
            Write-Ok 'tools' 'Icarus Verilog and Yosys found'
        } else {
            if (-not $tools) {
                $options = @(
                    'AURORA|YANC, Icarus Verilog, Verilator and Yosys, with the g++, make and Perl of Verilator (recommended)',
                    'Nothing|I install them myself'
                )
                Write-Rule 'tools'
                Write-Host '  siena needs Icarus Verilog to test and Yosys to measure,'
                Write-Host '  and did not find them. What should be installed?'
                Write-Host ''
                $choice = Select-Option $options
                $tools = if ($choice -eq 0) { 'aurora' } else { 'none' }
                if ($tui) {
                    # the question goes, and the steps go on under the others
                    $lines = $options.Count + 7
                    $start = [Math]::Max(0, [Console]::CursorTop - $lines)
                    [Console]::SetCursorPosition(0, $start)
                    for ($i = 0; $i -lt $lines; $i++) { Write-Host (' ' * ($cols - 1)) }
                    [Console]::SetCursorPosition(0, $start)
                }
            }
            if ($tools -eq 'aurora') {
                $aurora = Get-Command aurora -ErrorAction SilentlyContinue
                if ($aurora) {
                    Invoke-Step 'tools' 'adding YANC, Icarus Verilog, Verilator and Yosys to AURORA' `
                        'AURORA, with YANC, Icarus Verilog, Verilator and Yosys' `
                        $aurora.Source @('install', 'yanc', 'icarus', 'verilator', 'yosys')
                } else {
                    $env:AURORA_SETUP_ARGS = '/VERYSILENT /SUPPRESSMSGBOXES /CURRENTUSER /TYPE=avancada /COMPONENTS="aurora,yanc,icarus,verilator,yosys" /TASKS=path'
                    try {
                        Invoke-Step 'tools' 'installing AURORA with YANC, Icarus Verilog, Verilator and Yosys' `
                            'AURORA, with YANC, Icarus Verilog, Verilator and Yosys' `
                            'powershell' @('-NoProfile', '-ExecutionPolicy', 'ByPass', '-Command',
                                'irm https://raw.githubusercontent.com/nipscernlab-sandbox/aurora/main/install.ps1 | iex')
                    } finally {
                        Remove-Item Env:AURORA_SETUP_ARGS -ErrorAction SilentlyContinue
                    }
                }
            } else {
                Write-Note 'tools' 'none installed: see Install in docs/guide.md'
            }
        }

        # 4. what siena finds
        Write-Rule 'what siena finds'
        $ErrorActionPreference = 'Continue'
        $found = & $siena tools 2>$null
        $ErrorActionPreference = 'Stop'
        foreach ($l in $found) {
            $l = "$l"
            if (-not $l.Trim()) { continue }
            $name = ($l -split '\s+', 2)[0]
            $where = $l.Substring($name.Length).Trim()
            if ($where -like 'missing*') {
                if (@('iverilog', 'vvp', 'yosys', 'yosys-abc') -contains $name) { $mark = "$BAD$gFail$R"; $text = "$BAD$where$R" }
                else { $mark = "$D$gPend$R"; $text = "$D$where$R" }
            } elseif ($where -like 'not installed*') {
                $mark = "$D$gPend$R"; $text = "$D$where$R"
            } else {
                $path = ($where -split ' \(', 2)[0]
                $mark = "$OK$gDone$R"; $text = (Get-Short $path) + $D + $where.Substring($path.Length) + $R
            }
            if ($tui) { Write-Styled ("  $mark " + $name.PadRight(10) + " $text") }
            else { Write-Host ("  " + $name.PadRight(10) + " $where") }
        }

        Write-Host ''
        $cmd = 'siena'
        if (($env:PATH -split ';') -notcontains $bin) {
            $cmd = Get-Short $siena
            Write-Styled "  $A!$R $(Get-Short $bin) is not on the PATH: run $(Get-Short $uv) tool update-shell, then open a new PowerShell"
            Write-Host ''
        }
        Write-Styled "  ${B}Done.$R Next, in a folder with the trained model and samples of its input:"
        Write-Host ''
        Write-Styled "    $A$cmd start my_net$R"
        Write-Host ''
        Write-Styled "  ${D}the guide: https://github.com/$repo/blob/main/docs/guide.md$R"
        Write-Host ''
    } catch {
        if ("$($_.Exception.Message)" -ne 'siena-install-stop') {
            Write-Host ''
            Write-Host "  siena-install: $($_.Exception.Message)" -ForegroundColor Red
        }
    } finally {
        if ($tui) { try { [Console]::CursorVisible = $true } catch { } }
        Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue
    }
}
