#!/bin/sh
# Installs SIENA from the main branch of github.com/ART3121/siena (no release
# needed), on Linux and macOS:
#
#   curl -fsSL https://raw.githubusercontent.com/ART3121/siena/main/install.sh | sh
#   curl -fsSL https://raw.githubusercontent.com/ART3121/siena/main/install.sh | sh -s -- --yes --tools aurora
#
# 1. uv, from astral.sh, if it is not installed;
# 2. the siena command, with numpy and h5py (and torch with --pytorch), by uv,
#    in a Python from 3.11 to 3.14;
# 3. Icarus Verilog and Yosys, if siena does not find them, one of:
#      aurora         AURORA with YANC, Icarus Verilog, Verilator and Yosys
#                     (its own installer; Linux x64 and macOS Apple Silicon)
#      oss-cad-suite  the OSS CAD Suite of YosysHQ, about 650 MB (2.2 GB unpacked), into
#                     ~/.local/share/siena/oss-cad-suite, where siena looks
#      none           nothing: you install them yourself
# 4. siena tools: what was found.
#
# Options, after `sh -s --`: --tools aurora|oss-cad-suite|none, --pytorch,
# --yes (no questions: the tools default to aurora, or to oss-cad-suite where
# AURORA has no installer), --ref BRANCH|COMMIT (default main). SIENA_SOURCE,
# in the environment, installs from that path or address instead (to test a
# change before it is on GitHub). Running it again updates siena. A siena installed from a clone
# (uv tool install --editable) is left as it is: git pull updates that one.

set -eu

repo="${SIENA_REPO:-ART3121/siena}"
ref="${SIENA_REF:-main}"
tools=""
pytorch=0
yes=0
python_range=">=3.11,<3.15"     # as requires-python in pyproject.toml

die() {
    echo "Error: $*" >&2
    exit 1
}
say() {
    echo "siena-install: $*"
}

while [ $# -gt 0 ]; do
    case "$1" in
        --tools) [ $# -ge 2 ] || die "--tools takes aurora, oss-cad-suite or none"; tools="$2"; shift 2 ;;
        --tools=*) tools="${1#--tools=}"; shift ;;
        --pytorch) pytorch=1; shift ;;
        --yes | -y) yes=1; shift ;;
        --ref) [ $# -ge 2 ] || die "--ref takes a branch or a commit"; ref="$2"; shift 2 ;;
        --ref=*) ref="${1#--ref=}"; shift ;;
        -h | --help)
            echo "install.sh [--tools aurora|oss-cad-suite|none] [--pytorch] [--yes] [--ref BRANCH|COMMIT]"
            echo "installs uv if missing, the siena command, and Icarus Verilog and Yosys if siena does not find them"
            exit 0 ;;
        *) die "unknown option $1 (the options: --tools aurora|oss-cad-suite|none, --pytorch, --yes, --ref)" ;;
    esac
done
case "$tools" in
    "" | aurora | oss-cad-suite | none) ;;
    *) die "--tools takes aurora, oss-cad-suite or none, not $tools" ;;
esac

case "$(uname -s) $(uname -m)" in
    "Linux x86_64") oss=linux-x64; aurora_ok=1 ;;
    "Linux aarch64" | "Linux arm64") oss=linux-arm64; aurora_ok=0 ;;
    "Darwin arm64") oss=darwin-arm64; aurora_ok=1 ;;
    *) oss=""; aurora_ok=0 ;;
esac

command -v curl >/dev/null 2>&1 || die "curl is required"
command -v tar >/dev/null 2>&1 || die "tar is required"

# Questions go to the terminal: with `curl | sh` the standard input is the pipe.
ask() {
    if [ "$yes" -eq 1 ]; then
        answer=""
    elif [ -t 0 ]; then
        printf '%s' "$1"
        read -r answer || answer=""
    elif (: </dev/tty) 2>/dev/null; then
        printf '%s' "$1" >/dev/tty
        read -r answer </dev/tty || answer=""
    else
        answer=""
    fi
}

# Downloads go to the cache, not to /tmp: some systems mount /tmp with no execution.
cache="${XDG_CACHE_HOME:-$HOME/.cache}"
mkdir -p "$cache"
tmp=$(mktemp -d "$cache/siena-install.XXXXXX")
trap 'rm -rf "$tmp"' EXIT
trap 'exit 130' INT TERM

# 1. uv
uv=$(command -v uv 2>/dev/null || true)
for candidate in "${XDG_BIN_HOME:-}/uv" "$HOME/.local/bin/uv" "$HOME/.cargo/bin/uv"; do
    [ -n "$uv" ] && break
    [ -x "$candidate" ] && uv="$candidate"
done
if [ -z "$uv" ]; then
    say "installing uv (astral.sh), which installs siena and its Python"
    curl -LsSf https://astral.sh/uv/install.sh | sh || die "Could not install uv: see https://docs.astral.sh/uv/"
    for candidate in "${XDG_BIN_HOME:-}/uv" "$HOME/.local/bin/uv" "$HOME/.cargo/bin/uv"; do
        [ -x "$candidate" ] && uv="$candidate" && break
    done
    [ -n "$uv" ] || die "uv was installed but not found: open a new terminal and run this again"
fi

# 2. siena
bin=$("$uv" tool dir --bin)
receipt="$("$uv" tool dir)/siena/uv-receipt.toml"
if [ -f "$receipt" ] && grep -q 'editable' "$receipt"; then
    say "siena is installed from a clone (editable), and stays as it is: git pull in the clone updates it"
else
    source="${SIENA_SOURCE:-https://github.com/$repo/archive/$ref.tar.gz}"
    if [ "$pytorch" -eq 1 ]; then
        spec="siena[pytorch] @ $source"
    else
        spec="$source"
    fi
    say "installing siena from $source"
    "$uv" tool install --python "$python_range" --reinstall --refresh "$spec" ||
        die "Could not install siena"
fi
siena="$bin/siena"
[ -x "$siena" ] || siena=$(command -v siena 2>/dev/null) || die "siena was installed but not found in $bin"

# 3. Icarus Verilog and Yosys
data="${XDG_DATA_HOME:-$HOME/.local/share}/siena"

install_aurora() {
    if command -v aurora >/dev/null 2>&1 || [ -x "$HOME/.local/bin/aurora" ]; then
        a=$(command -v aurora 2>/dev/null || echo "$HOME/.local/bin/aurora")
        say "AURORA is installed: adding YANC, Icarus Verilog, Verilator and Yosys to it"
        "$a" install yanc icarus verilator yosys || die "aurora install did not finish"
    else
        say "installing AURORA with YANC, Icarus Verilog, Verilator and Yosys (its installer, from its latest release)"
        curl -fsSL https://raw.githubusercontent.com/nipscernlab-sandbox/aurora/main/install.sh |
            sh -s -- --yes --components yanc,icarus,verilator,yosys || die "The AURORA installer did not finish"
    fi
}

install_oss_cad() {
    [ -n "$oss" ] || die "the OSS CAD Suite has no build for $(uname -s) $(uname -m)"
    if command -v sha256sum >/dev/null 2>&1; then
        sha256="sha256sum"
    elif command -v shasum >/dev/null 2>&1; then
        sha256="shasum -a 256"
    else
        die "sha256sum or shasum is required to verify the download"
    fi
    # the latest release: its file for this system and the SHA-256 GitHub keeps of it
    api="https://api.github.com/repos/YosysHQ/oss-cad-suite-build/releases/latest"
    curl -fsSL "$api" >"$tmp/release.json" || die "Could not read $api"
    # one "key": value per line, whatever the layout; after the name of the file
    # of this system come its digest and its address
    tr ',' '\n' <"$tmp/release.json" | awk -v oss="$oss" '
        $0 ~ "\"name\": *\"oss-cad-suite-" oss "-[0-9]+[.]tgz\"" { found = 1; next }
        found && /"digest":/ && digest == "" { digest = $0 }
        found && /"browser_download_url":/ { print digest; print $0; exit }
    ' >"$tmp/asset"
    url=$(sed -n 's/.*"browser_download_url": *"\([^"]*\)".*/\1/p' "$tmp/asset" | head -n 1)
    digest=$(sed -n 's/.*"digest": *"sha256:\([0-9a-f]*\)".*/\1/p' "$tmp/asset" | head -n 1)
    [ -n "$url" ] || die "The latest OSS CAD Suite release has no file for $oss"
    file="$tmp/${url##*/}"
    say "downloading ${url##*/} (about 650 MB; 2.2 GB unpacked)"
    curl -fL --progress-bar -o "$file" "$url" || die "Could not download $url"
    if [ -n "$digest" ]; then
        echo "$digest  $file" | $sha256 -c - >/dev/null 2>&1 ||
            die "The SHA-256 of ${url##*/} is not the one GitHub lists for it"
    else
        say "GitHub lists no SHA-256 for this file: not verified"
    fi
    say "unpacking into $data/oss-cad-suite"
    mkdir -p "$data"
    rm -rf "$data/oss-cad-suite.new"
    mkdir "$data/oss-cad-suite.new"
    tar xzf "$file" -C "$data/oss-cad-suite.new" || die "Could not unpack ${url##*/}"
    [ -d "$data/oss-cad-suite.new/oss-cad-suite/bin" ] || die "${url##*/} has no oss-cad-suite/bin"
    rm -rf "$data/oss-cad-suite"
    mv "$data/oss-cad-suite.new/oss-cad-suite" "$data/oss-cad-suite"
    rm -rf "$data/oss-cad-suite.new"
}

if "$siena" tools --check >/dev/null 2>&1 && [ -z "$tools" ]; then
    say "Icarus Verilog and Yosys found"
else
    if [ -z "$tools" ]; then
        if [ "$aurora_ok" -eq 1 ]; then default=aurora; elif [ -n "$oss" ]; then default=oss-cad-suite; else default=none; fi
        if [ "$yes" -eq 1 ]; then
            tools=$default
        else
            echo
            echo "siena needs Icarus Verilog to test and Yosys to measure, and did not find them. Install:"
            [ "$aurora_ok" -eq 1 ] && echo "  1) AURORA, with YANC, Icarus Verilog, Verilator and Yosys (recommended)"
            [ -n "$oss" ] && echo "  2) the OSS CAD Suite (Icarus Verilog, Verilator, Yosys), 650 MB to download, 2.2 GB in $data"
            echo "  3) nothing: I install them myself"
            case "$default" in aurora) d=1 ;; oss-cad-suite) d=2 ;; *) d=3 ;; esac
            ask "Choice [$d]: "
            case "${answer:-$d}" in
                1) tools=aurora ;;
                2) tools=oss-cad-suite ;;
                *) tools=none ;;
            esac
        fi
    fi
    case "$tools" in
        aurora)
            [ "$aurora_ok" -eq 1 ] || die "AURORA has no installer for $(uname -s) $(uname -m): use --tools oss-cad-suite"
            install_aurora ;;
        oss-cad-suite) install_oss_cad ;;
        none) say "no tools installed: see the section Install of docs/guide.md" ;;
    esac
fi

# Verilator compiles its model with the system's C++ compiler, make and Perl
if [ "$tools" = aurora ] || [ "$tools" = oss-cad-suite ] || "$siena" tools 2>/dev/null | grep -q '^verilator  */'; then
    lack=""
    command -v c++ >/dev/null 2>&1 || command -v g++ >/dev/null 2>&1 || command -v clang++ >/dev/null 2>&1 || lack="$lack a C++ compiler,"
    command -v make >/dev/null 2>&1 || lack="$lack make,"
    command -v perl >/dev/null 2>&1 || lack="$lack Perl,"
    if [ -n "$lack" ]; then
        echo
        say "Verilator needs${lack%,} from the system, and they are missing. Without them the stream and SAPHO"
        say "targets do not test: Debian and Ubuntu: sudo apt install build-essential perl;"
        say "Fedora: sudo dnf install gcc-c++ make perl; macOS: xcode-select --install"
    fi
fi

# 4. what was found
echo
"$siena" tools || true
echo
case ":$PATH:" in
    *":$bin:"*) run=siena ;;
    *) run="$siena"; say "$bin is not on the PATH: run $uv tool update-shell, then open a new terminal" ;;
esac
say "done. Next: $run start my_net (a folder with the trained model and samples of its input)"
say "the guide: https://github.com/$repo/blob/main/docs/guide.md"
