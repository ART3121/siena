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
#      oss-cad-suite  the OSS CAD Suite of YosysHQ, about 650 MB (2.2 GB
#                     unpacked), into ~/.local/share/siena/oss-cad-suite,
#                     where siena looks
#      none           nothing: you install them yourself
# 4. what siena finds, as siena tools shows it.
#
# In a terminal it draws a screen, as siena start does: the steps with a
# spinner and their time, a bar for the download, and the choice of the tools
# with the arrows; the output of each step goes to a log, shown when the step
# fails. Out of a terminal, or with --plain, it prints lines.
#
# Options, after `sh -s --`: --tools aurora|oss-cad-suite|none, --pytorch,
# --yes (no questions: the tools default to aurora, or to oss-cad-suite where
# AURORA has no installer), --ref BRANCH|COMMIT (default main), --plain.
# SIENA_SOURCE, in the environment, installs from that path or address
# instead (to test a change before it is on GitHub). Running it again updates
# siena. A siena installed from a clone (uv tool install --editable) is left
# as it is: git pull updates that one.

set -eu

repo="${SIENA_REPO:-ART3121/siena}"
ref="${SIENA_REF:-main}"
tools=""
pytorch=0
yes=0
plain=0
python_range=">=3.11,<3.15"     # as requires-python in pyproject.toml

while [ $# -gt 0 ]; do
    case "$1" in
        --tools) [ $# -ge 2 ] || { echo "Error: --tools takes aurora, oss-cad-suite or none" >&2; exit 1; }
                 tools="$2"; shift 2 ;;
        --tools=*) tools="${1#--tools=}"; shift ;;
        --pytorch) pytorch=1; shift ;;
        --yes | -y) yes=1; shift ;;
        --ref) [ $# -ge 2 ] || { echo "Error: --ref takes a branch or a commit" >&2; exit 1; }
               ref="$2"; shift 2 ;;
        --ref=*) ref="${1#--ref=}"; shift ;;
        --plain) plain=1; shift ;;
        -h | --help)
            echo "install.sh [--tools aurora|oss-cad-suite|none] [--pytorch] [--yes] [--ref BRANCH|COMMIT] [--plain]"
            echo "installs uv if missing, the siena command, and Icarus Verilog and Yosys if siena does not find them"
            exit 0 ;;
        *) echo "Error: unknown option $1 (the options: --tools, --pytorch, --yes, --ref, --plain)" >&2; exit 1 ;;
    esac
done
case "$tools" in
    "" | aurora | oss-cad-suite | none) ;;
    *) echo "Error: --tools takes aurora, oss-cad-suite or none, not $tools" >&2; exit 1 ;;
esac

case "$(uname -s) $(uname -m)" in
    "Linux x86_64") oss=linux-x64; aurora_ok=1 ;;
    "Linux aarch64" | "Linux arm64") oss=linux-arm64; aurora_ok=0 ;;
    "Darwin arm64") oss=darwin-arm64; aurora_ok=1 ;;
    *) oss=""; aurora_ok=0 ;;
esac

# ---------------------------------------------------------------- the screen

# The banner of siena start, drawn by siena/start.py itself (the fan of the
# identity and the name): t for a terminal of 24-bit colour, p for one of 256
fan_t_0='  \033[38;2;196;87;43m▄█▄\033[0m        '
fan_t_1=' \033[38;2;210;121;70m▄\033[0m \033[38;2;196;87;43m▀██▄\033[0m      '
fan_t_2=' \033[38;2;210;121;70m███▄▄\033[0m\033[38;2;196;87;43m▀█▄\033[0m    '
fan_t_3='\033[38;2;227;163;104m▄▄▄▄▄\033[0m\033[38;2;210;121;70;48;2;227;163;104m▀▀\033[0m\033[38;2;210;121;70m▀\033[0m\033[38;2;205;108;60m▀\033[0m ▄█▄'
fan_t_4='\033[38;2;227;163;104m▀▀▀▀▀\033[0m\033[38;2;227;163;104;48;2;210;121;70m▀▀\033[0m\033[38;2;210;121;70m▄\033[0m\033[38;2;205;108;60m▄\033[0m ▀█▀'
fan_t_5=' \033[38;2;210;121;70m███▀▀\033[0m\033[38;2;196;87;43m▄█▀\033[0m    '
fan_t_6=' \033[38;2;210;121;70m▀\033[0m \033[38;2;196;87;43m▄██▀\033[0m      '
fan_t_7='  \033[38;2;196;87;43m▀█▀\033[0m        '
fan_p_0='  \033[38;5;173m▄█▄\033[0m        '
fan_p_1=' \033[38;5;173m▄\033[0m \033[38;5;173m▀██▄\033[0m      '
fan_p_2=' \033[38;5;173m███▄▄▀█▄\033[0m    '
fan_p_3='\033[38;5;180m▄▄▄▄▄\033[0m\033[38;5;173;48;5;180m▀▀\033[0m\033[38;5;173m▀▀\033[0m ▄█▄'
fan_p_4='\033[38;5;180m▀▀▀▀▀\033[0m\033[38;5;180;48;5;173m▀▀\033[0m\033[38;5;173m▄▄\033[0m ▀█▀'
fan_p_5=' \033[38;5;173m███▀▀▄█▀\033[0m    '
fan_p_6=' \033[38;5;173m▀\033[0m \033[38;5;173m▄██▀\033[0m      '
fan_p_7='  \033[38;5;173m▀█▀\033[0m        '
name_0='\033[1m███████\033[0m\033[2m╗\033[0m\033[1m ██\033[0m\033[2m╗\033[0m\033[1m ███████\033[0m\033[2m╗\033[0m\033[1m ███\033[0m\033[2m╗\033[0m\033[1m   ██\033[0m\033[2m╗\033[0m\033[1m  █████\033[0m\033[2m╗\033[0m\033[1m \033[0m'
name_1='\033[1m██\033[0m\033[2m╔════╝\033[0m\033[1m ██\033[0m\033[2m║\033[0m\033[1m ██\033[0m\033[2m╔════╝\033[0m\033[1m ████\033[0m\033[2m╗\033[0m\033[1m  ██\033[0m\033[2m║\033[0m\033[1m ██\033[0m\033[2m╔══\033[0m\033[1m██\033[0m\033[2m╗\033[0m'
name_2='\033[1m███████\033[0m\033[2m╗\033[0m\033[1m ██\033[0m\033[2m║\033[0m\033[1m █████\033[0m\033[2m╗\033[0m\033[1m   ██\033[0m\033[2m╔\033[0m\033[1m██\033[0m\033[2m╗\033[0m\033[1m ██\033[0m\033[2m║\033[0m\033[1m ███████\033[0m\033[2m║\033[0m'
name_3='\033[2m╚════\033[0m\033[1m██\033[0m\033[2m║\033[0m\033[1m ██\033[0m\033[2m║\033[0m\033[1m ██\033[0m\033[2m╔══╝\033[0m\033[1m   ██\033[0m\033[2m║╚\033[0m\033[1m██\033[0m\033[2m╗\033[0m\033[1m██\033[0m\033[2m║\033[0m\033[1m ██\033[0m\033[2m╔══\033[0m\033[1m██\033[0m\033[2m║\033[0m'
name_4='\033[1m███████\033[0m\033[2m║\033[0m\033[1m ██\033[0m\033[2m║\033[0m\033[1m ███████\033[0m\033[2m╗\033[0m\033[1m ██\033[0m\033[2m║\033[0m\033[1m \033[0m\033[2m╚\033[0m\033[1m████\033[0m\033[2m║\033[0m\033[1m ██\033[0m\033[2m║\033[0m\033[1m  ██\033[0m\033[2m║\033[0m'
name_5='\033[2m╚══════╝\033[0m\033[1m \033[0m\033[2m╚═╝\033[0m\033[1m \033[0m\033[2m╚══════╝\033[0m\033[1m \033[0m\033[2m╚═╝\033[0m\033[1m  \033[0m\033[2m╚═══╝\033[0m\033[1m \033[0m\033[2m╚═╝\033[0m\033[1m  \033[0m\033[2m╚═╝\033[0m'

E=$(printf '\033')
tty_ok=0
if (: </dev/tty) 2>/dev/null; then tty_ok=1; fi
tui=0
if [ "$plain" -eq 0 ] && [ -t 1 ] && [ "${TERM:-dumb}" != dumb ]; then tui=1; fi
uni=0
case "${LC_ALL:-}${LC_CTYPE:-}${LANG:-}" in
    *UTF-8* | *utf-8* | *UTF8* | *utf8*) uni=1 ;;
esac
depth=0
if [ "$tui" -eq 1 ] && [ -z "${NO_COLOR:-}" ]; then
    case "${COLORTERM:-}" in truecolor | 24bit) depth=24 ;; esac
    case "${TERM_PROGRAM:-}" in vscode | iTerm.app | WezTerm | ghostty) depth=24 ;; esac
    if [ "$depth" -eq 0 ]; then
        case "${TERM:-}" in *256*) depth=8 ;; *) depth=4 ;; esac
    fi
fi
R="" B="" D="" A="" OK="" BAD=""
if [ "$tui" -eq 1 ]; then
    R="$E[0m" B="$E[1m" D="$E[2m"
    case "$depth" in
        24) A="$E[1;38;2;196;87;43m" OK="$E[38;2;95;168;90m" BAD="$E[1;38;2;208;75;62m" ;;
        8) A="$E[1;38;5;173m" OK="$E[38;5;108m" BAD="$E[1;38;5;167m" ;;
        4) A="$E[1;31m" OK="$E[32m" BAD="$E[1;31m" ;;
        *) A="$B" BAD="$B" ;;
    esac
fi
if [ "$uni" -eq 1 ]; then
    g_done="✓" g_fail="✗" g_pend="·" g_arrow="›" g_rule="─" g_full="█" g_empty="░" g_more="…"
    spin_0="⠋" spin_1="⠙" spin_2="⠹" spin_3="⠸" spin_4="⠼" spin_5="⠴" spin_6="⠦" spin_7="⠧" spin_8="⠇" spin_9="⠏"
else
    g_done="v" g_fail="x" g_pend="." g_arrow=">" g_rule="-" g_full="#" g_empty="-" g_more="~"
    spin_0="|" spin_1="/" spin_2="-" spin_3="\\" spin_4="|" spin_5="/" spin_6="-" spin_7="\\" spin_8="|" spin_9="/"
fi
cols=80
if [ "$tty_ok" -eq 1 ]; then
    size=$(stty size </dev/tty 2>/dev/null || true)
    case "$size" in *" "*) cols=${size#* } ;; esac
fi
if [ "$cols" -gt 100 ]; then cols=100; fi

# Downloads and logs go to the cache, not to /tmp: some systems mount /tmp with no execution.
cache="${XDG_CACHE_HOME:-$HOME/.cache}"
mkdir -p "$cache"
tmp=$(mktemp -d "$cache/siena-install.XXXXXX")
bg=""            # the command running behind the spinner
saved_tty=""     # the terminal settings, while the arrows are read
cleanup() {
    if [ -n "$bg" ]; then kill "$bg" 2>/dev/null || true; fi
    if [ -n "$saved_tty" ]; then stty "$saved_tty" </dev/tty 2>/dev/null || true; fi
    if [ "$tui" -eq 1 ]; then printf '%s' "$E[?25h"; fi
    rm -rf "$tmp"
}
trap cleanup EXIT
trap 'exit 130' INT TERM

rep() {     # $2 repeated $1 times
    r_n=$1 r_s=""
    while [ "$r_n" -gt 0 ]; do r_s="$r_s$2"; r_n=$((r_n - 1)); done
    printf '%s' "$r_s"
}
fit() {     # $1 cut to $2 characters, so that a line the screen redraws never wraps
    if [ "${#1}" -le "$2" ]; then printf '%s' "$1"; return 0; fi
    printf '%s%s' "$(printf '%s' "$1" | cut -c1-$(($2 - 1)))" "$g_more"
}
short() {   # a path with ~ for the home folder
    case "$1" in "$HOME"/*) printf '~%s' "${1#"$HOME"}" ;; *) printf '%s' "$1" ;; esac
}
clock() {   # m:ss since $1
    c_s=$(( $(date +%s) - $1 ))
    printf '%d:%02d' $((c_s / 60)) $((c_s % 60))
}
rule() {    # ── label ─────
    if [ "$tui" -eq 1 ]; then
        w=$(( (cols > 76 ? 76 : cols) - ${#1} - 8 ))
        printf '\n%s  %s%s %s %s%s\n' "$D" "$g_rule" "$g_rule" "$1" "$(rep "$w" "$g_rule")" "$R"
    else
        printf '\n%s\n' "$1"
    fi
}

banner() {
    if [ "$tui" -eq 1 ] && [ "$uni" -eq 1 ] && [ "$cols" -ge 45 ]; then
        motto="${A}S${R}${D}ynthesis of ${R}${A}I${R}${D}nference ${R}${A}E${R}${D}ngines for ${R}${A}N${R}${D}eural ${R}${A}A${R}${D}cceleration${R}"
        fan=""
        if [ "$cols" -ge 64 ] && [ "$depth" -eq 24 ]; then fan=t; fi
        if [ "$cols" -ge 64 ] && [ "$depth" -eq 8 ]; then fan=p; fi
        m_need=60                                   # the motto, where it fits
        if [ -n "$fan" ]; then m_need=77; fi
        echo
        b_r=0
        while [ "$b_r" -le 7 ]; do
            left=""
            if [ -n "$fan" ]; then eval "left=\"\$fan_${fan}_$b_r   \""; fi
            case "$b_r" in
                [0-5]) eval "right=\"\$name_$b_r\"" ;;
                7) if [ "$cols" -ge "$m_need" ]; then right=" $motto"; else right=""; fi ;;
                *) right="" ;;
            esac
            if [ "$depth" -eq 0 ]; then
                printf '  %b%b\n' "$left" "$right" | sed "s/$E\[[0-9;]*m//g"
            else
                printf '  %b%b\n' "$left" "$right"
            fi
            b_r=$((b_r + 1))
        done
    elif [ "$cols" -ge 66 ]; then
        printf '\n  %sSIENA%s  %sSynthesis of Inference Engines for Neural Acceleration%s\n' "$A" "$R" "$D" "$R"
    else
        printf '\n  %sSIENA%s\n' "$A" "$R"
    fi
    if [ -n "${SIENA_SOURCE:-}" ]; then f_from=$SIENA_SOURCE; else f_from="github.com/$repo ($ref)"; fi
    printf '\n  %s%s%s\n\n' "$D" "$(fit "the installer, siena from $f_from" $((cols - 3)))" "$R"
}

line() {    # one step: its mark, its name and what it did
    printf '\r%s  %s %s%-8s%s %s\n' "$E[K" "$1" "$B" "$2" "$R" "$3"
}
ok() {
    if [ "$tui" -eq 1 ]; then line "$OK$g_done$R" "$1" "$2"; else echo "  ok    $1: $2"; fi
}

fail() {    # a step that failed: its line, and the end of its log
    if [ "$tui" -eq 1 ]; then line "$BAD$g_fail$R" "$1" "$BAD$2$R"; else echo "  FAIL  $1: $2" >&2; fi
    if [ -n "${3:-}" ] && [ -s "$3" ]; then
        echo >&2
        tail -n 15 "$3" | sed 's/^/    /' >&2
        echo >&2
        echo "  (the last lines of its output; with --plain the installer shows all of it)" >&2
    fi
    exit 1
}

# run NAME "while" "done" COMMAND...: the command, behind a spinner with the
# time, which stays in $took. With "done" empty the line of the step is left
# for the next ok to write
run() {
    r_name=$1 r_while=$2 r_done=$3
    shift 3
    r_log="$tmp/$r_name.log"
    took=""
    if [ "$tui" -eq 0 ]; then
        echo "  ...   $r_name: $r_while"
        if "$@" </dev/null; then
            if [ -n "$r_done" ]; then ok "$r_name" "$r_done"; fi
            return 0
        fi
        fail "$r_name" "$r_while: failed"
    fi
    "$@" >"$r_log" 2>&1 </dev/null &
    bg=$!
    r_t0=$(date +%s) r_i=0
    r_text=$(fit "$r_while" $((cols - 22)))
    printf '%s' "$E[?25l"
    while kill -0 "$bg" 2>/dev/null; do
        eval "r_f=\$spin_$((r_i % 10))"
        printf '\r  %s%s%s %s%-8s%s %s  %s%s%s%s' "$A" "$r_f" "$R" "$B" "$r_name" "$R" "$r_text" \
            "$D" "$(clock "$r_t0")" "$R" "$E[K"
        r_i=$((r_i + 1))
        sleep 0.1 2>/dev/null || sleep 1
    done
    if wait "$bg"; then
        bg=""
        took="$D  ($(clock "$r_t0"))$R"
        if [ -n "$r_done" ]; then ok "$r_name" "$r_done$took"; fi
    else
        bg=""
        fail "$r_name" "$r_while: failed" "$r_log"
    fi
}

fetch() {   # fetch NAME URL FILE BYTES: a download, with a bar where there is a screen
    f_name=$1 f_url=$2 f_file=$3 f_total=$4
    if [ "$tui" -eq 0 ] || [ "$f_total" -le 0 ]; then
        run "$f_name" "downloading ${f_url##*/}" "downloaded ${f_url##*/}" curl -fsSL -o "$f_file" "$f_url"
        return 0
    fi
    curl -fsSL -o "$f_file" "$f_url" >"$tmp/$f_name.log" 2>&1 </dev/null &
    bg=$!
    f_t0=$(date +%s) f_i=0 f_mb=$((f_total / 1048576))
    printf '%s' "$E[?25l"
    while kill -0 "$bg" 2>/dev/null; do
        f_have=0
        if [ -f "$f_file" ]; then f_have=$(wc -c 2>/dev/null <"$f_file" | tr -d ' '); fi
        [ -n "$f_have" ] || f_have=0
        f_full=$((20 * f_have / f_total))
        if [ "$f_full" -gt 20 ]; then f_full=20; fi
        eval "f_f=\$spin_$((f_i % 10))"
        printf '\r  %s%s%s %s%-8s%s %s%s%s%s%s%s  %d of %d MB  %s%s%s%s' "$A" "$f_f" "$R" "$B" "$f_name" "$R" \
            "$A" "$(rep "$f_full" "$g_full")" "$R" "$D" "$(rep $((20 - f_full)) "$g_empty")" "$R" \
            $((f_have / 1048576)) "$f_mb" "$D" "$(clock "$f_t0")" "$R" "$E[K"
        f_i=$((f_i + 1))
        sleep 0.2 2>/dev/null || sleep 1
    done
    if wait "$bg"; then
        bg=""
    else
        bg=""
        fail "$f_name" "could not download $f_url" "$tmp/$f_name.log"
    fi
}

key() {     # one key from the terminal: up, down, enter, a digit, or other
    k_c=$(dd bs=1 count=1 2>/dev/null </dev/tty)
    case "$k_c" in
        "") echo enter ;;
        "$E")
            # the rest of an arrow comes at once; Esc alone gives up after a tenth of a second
            stty min 0 time 1 </dev/tty
            k_s=$(dd bs=1 count=2 2>/dev/null </dev/tty)
            stty min 1 time 0 </dev/tty
            case "$k_s" in "[A" | "OA") echo up ;; "[B" | "OB") echo down ;; *) echo other ;; esac ;;
        k | K) echo up ;;
        j | J) echo down ;;
        [1-9]) echo "$k_c" ;;
        *) echo other ;;
    esac
}

pad() {     # $1 padded with spaces to $2 characters
    printf '%s%s' "$1" "$(rep $(($2 - ${#1})) ' ')"
}

# choose "label|hint" ...: the number chosen, in $choice; the first is the
# default. With a screen, the arrows move and Enter chooses; without one, a
# number is asked; with --yes, or with no terminal at all, the default
choose() {
    c_pick=1 c_n=$#
    if [ "$yes" -eq 1 ] || [ "$tty_ok" -eq 0 ]; then
        choice=1
        return 0
    fi
    if [ "$tui" -eq 0 ]; then
        c_i=1
        for c_o in "$@"; do
            echo "  $c_i) ${c_o%%|*}: ${c_o#*|}"
            c_i=$((c_i + 1))
        done
        printf '  Choice [1]: ' >/dev/tty
        read -r c_a </dev/tty || c_a=""
        case "$c_a" in [1-9]) if [ "$c_a" -le "$c_n" ]; then c_pick=$c_a; fi ;; esac
        choice=$c_pick
        return 0
    fi
    c_w=0
    for c_o in "$@"; do
        c_l=${c_o%%|*}
        if [ ${#c_l} -gt "$c_w" ]; then c_w=${#c_l}; fi
    done
    saved_tty=$(stty -g </dev/tty)
    stty -icanon -echo min 1 time 0 </dev/tty
    printf '%s' "$E[?25l"
    c_first=1
    while :; do
        if [ "$c_first" -eq 0 ]; then printf '%s' "$E[$((c_n + 2))A"; fi
        c_first=0
        c_i=1
        for c_o in "$@"; do
            c_l=$(pad "${c_o%%|*}" "$c_w") c_h=$(fit "${c_o#*|}" $((cols - c_w - 8)))
            if [ "$c_i" -eq "$c_pick" ]; then
                printf '\r%s  %s%s%s %s%s%s   %s%s%s\n' "$E[K" "$A" "$g_arrow" "$R" "$B" "$c_l" "$R" "$A" "$c_h" "$R"
            else
                printf '\r%s    %s   %s%s%s\n' "$E[K" "$c_l" "$D" "$c_h" "$R"
            fi
            c_i=$((c_i + 1))
        done
        printf '\r%s\n\r%s  %sthe arrows (or j and k) move, Enter chooses%s\n' "$E[K" "$E[K" "$D" "$R"
        c_k=$(key)
        case "$c_k" in
            up) if [ "$c_pick" -gt 1 ]; then c_pick=$((c_pick - 1)); fi ;;
            down) if [ "$c_pick" -lt "$c_n" ]; then c_pick=$((c_pick + 1)); fi ;;
            enter) break ;;
            [1-9]) if [ "$c_k" -le "$c_n" ]; then c_pick=$c_k; fi ;;
        esac
    done
    stty "$saved_tty" </dev/tty
    saved_tty=""
    choice=$c_pick
}

# ---------------------------------------------------------------- the steps

banner

command -v curl >/dev/null 2>&1 || fail "start" "curl is required"
command -v tar >/dev/null 2>&1 || fail "start" "tar is required"

# 1. uv
find_uv() {
    u=$(command -v uv 2>/dev/null || true)
    for candidate in "${XDG_BIN_HOME:-}/uv" "$HOME/.local/bin/uv" "$HOME/.cargo/bin/uv"; do
        if [ -z "$u" ] && [ -x "$candidate" ]; then u="$candidate"; fi
    done
    printf '%s' "$u"
}
uv=$(find_uv)
if [ -z "$uv" ]; then
    run "uv" "installing uv (astral.sh), which installs siena and its Python" "" \
        sh -c 'curl -LsSf https://astral.sh/uv/install.sh | sh'
    uv=$(find_uv)
    [ -n "$uv" ] || fail "uv" "installed, but not found: open a new terminal and run this again"
else
    took=""
fi
ok "uv" "$("$uv" --version 2>/dev/null | cut -d' ' -f2), in $(short "$uv")$took"

# 2. siena
bin=$("$uv" tool dir --bin)
receipt="$("$uv" tool dir)/siena/uv-receipt.toml"
if [ -f "$receipt" ] && grep -q 'editable' "$receipt"; then
    clone=$(sed -n 's/.*editable = "\([^"]*\)".*/\1/p' "$receipt" | head -n 1)
    where="from the clone in $(short "$clone"), left as it is: git pull there updates it"
    took=""
else
    source="${SIENA_SOURCE:-https://github.com/$repo/archive/$ref.tar.gz}"
    if [ "$pytorch" -eq 1 ]; then spec="siena[pytorch] @ $source"; else spec="$source"; fi
    what="with numpy and h5py"
    if [ "$pytorch" -eq 1 ]; then what="with numpy, h5py and torch"; fi
    run "siena" "installing the command $what" "" \
        "$uv" tool install --python "$python_range" --reinstall --refresh "$spec"
    where="in $(short "$bin")"
fi
siena="$bin/siena"
[ -x "$siena" ] || siena=$(command -v siena 2>/dev/null) || fail "siena" "installed, but not found in $bin"
pyv=$("$("$uv" tool dir)/siena/bin/python" --version 2>/dev/null | cut -d' ' -f2 || true)
ok "siena" "$("$siena" --version 2>/dev/null | cut -d' ' -f2)${pyv:+, Python $pyv}, $where$took"

# 3. Icarus Verilog and Yosys
data="${XDG_DATA_HOME:-$HOME/.local/share}/siena"

install_aurora() {
    if command -v aurora >/dev/null 2>&1 || [ -x "$HOME/.local/bin/aurora" ]; then
        a=$(command -v aurora 2>/dev/null || echo "$HOME/.local/bin/aurora")
        run "tools" "adding YANC, Icarus Verilog, Verilator and Yosys to AURORA" \
            "AURORA, with YANC, Icarus Verilog, Verilator and Yosys" \
            "$a" install yanc icarus verilator yosys
    else
        run "tools" "installing AURORA with YANC, Icarus Verilog, Verilator and Yosys" \
            "AURORA, with YANC, Icarus Verilog, Verilator and Yosys" \
            sh -c 'curl -fsSL https://raw.githubusercontent.com/nipscernlab-sandbox/aurora/main/install.sh | sh -s -- --yes --components yanc,icarus,verilator,yosys'
    fi
}

install_oss_cad() {
    [ -n "$oss" ] || fail "tools" "the OSS CAD Suite has no build for $(uname -s) $(uname -m)"
    if command -v sha256sum >/dev/null 2>&1; then
        sha256="sha256sum"
    elif command -v shasum >/dev/null 2>&1; then
        sha256="shasum -a 256"
    else
        fail "tools" "sha256sum or shasum is required to verify the download"
    fi
    # the latest release: its file for this system, its size and the SHA-256 GitHub keeps of it
    api="https://api.github.com/repos/YosysHQ/oss-cad-suite-build/releases/latest"
    curl -fsSL "$api" >"$tmp/release.json" 2>/dev/null || fail "tools" "could not read $api"
    # one "key": value per line, whatever the layout; after the name of the file
    # of this system come its size, its digest and its address
    tr ',' '\n' <"$tmp/release.json" | awk -v oss="$oss" '
        $0 ~ "\"name\": *\"oss-cad-suite-" oss "-[0-9]+[.]tgz\"" { found = 1; next }
        found && /"size":/ && size == "" { size = $0 }
        found && /"digest":/ && digest == "" { digest = $0 }
        found && /"browser_download_url":/ { print size; print digest; print $0; exit }
    ' >"$tmp/asset"
    url=$(sed -n 's/.*"browser_download_url": *"\([^"]*\)".*/\1/p' "$tmp/asset" | head -n 1)
    digest=$(sed -n 's/.*"digest": *"sha256:\([0-9a-f]*\)".*/\1/p' "$tmp/asset" | head -n 1)
    bytes=$(sed -n 's/.*"size": *\([0-9]*\).*/\1/p' "$tmp/asset" | head -n 1)
    [ -n "$url" ] || fail "tools" "the latest OSS CAD Suite release has no file for $oss"
    file="$tmp/${url##*/}"
    fetch "tools" "$url" "$file" "${bytes:-0}"
    if [ -n "$digest" ]; then
        echo "$digest  $file" | $sha256 -c - >/dev/null 2>&1 ||
            fail "tools" "the SHA-256 of ${url##*/} is not the one GitHub lists for it"
        checked="SHA-256 checked"
    else
        checked="GitHub lists no SHA-256 for it: not checked"
    fi
    mkdir -p "$data"
    rm -rf "$data/oss-cad-suite.new"
    mkdir "$data/oss-cad-suite.new"
    run "tools" "unpacking ${url##*/}, $checked" \
        "the OSS CAD Suite ${url##*/}, $checked, in $(short "$data/oss-cad-suite")" \
        tar xzf "$file" -C "$data/oss-cad-suite.new"
    [ -d "$data/oss-cad-suite.new/oss-cad-suite/bin" ] || fail "tools" "${url##*/} has no oss-cad-suite/bin"
    rm -rf "$data/oss-cad-suite"
    mv "$data/oss-cad-suite.new/oss-cad-suite" "$data/oss-cad-suite"
    rm -rf "$data/oss-cad-suite.new"
}

if [ -z "$tools" ] && "$siena" tools --check >/dev/null 2>&1; then
    ok "tools" "Icarus Verilog and Yosys found"
else
    if [ -z "$tools" ]; then
        set --
        if [ "$aurora_ok" -eq 1 ]; then
            set -- "$@" "AURORA|YANC, Icarus Verilog, Verilator and Yosys, by its installer (recommended)"
        fi
        if [ -n "$oss" ]; then
            set -- "$@" "OSS CAD Suite|Icarus Verilog, Verilator and Yosys: 650 MB, 2.2 GB in $(short "$data")"
        fi
        set -- "$@" "Nothing|I install them myself"
        rule "tools"
        echo "  siena needs Icarus Verilog to test and Yosys to measure,"
        echo "  and did not find them. What should be installed?"
        echo
        choose "$@"
        eval "picked=\${$choice}"
        case "${picked%%|*}" in
            AURORA) tools=aurora ;;
            "OSS CAD Suite") tools=oss-cad-suite ;;
            *) tools=none ;;
        esac
        # the question goes, and the steps go on under the others
        if [ "$tui" -eq 1 ] && [ "$yes" -eq 0 ] && [ "$tty_ok" -eq 1 ]; then
            printf '%s' "$E[$(($# + 7))A$E[J"
        fi
    fi
    case "$tools" in
        aurora)
            [ "$aurora_ok" -eq 1 ] || fail "tools" "AURORA has no installer for $(uname -s) $(uname -m): use --tools oss-cad-suite"
            install_aurora ;;
        oss-cad-suite) install_oss_cad ;;
        none)
            if [ "$tui" -eq 1 ]; then line "$D$g_pend$R" "tools" "${D}none installed: see Install in docs/guide.md$R"
            else echo "  -     tools: none installed: see Install in docs/guide.md"; fi ;;
    esac
fi

# 4. what siena finds
rule "what siena finds"
"$siena" tools >"$tmp/tools.txt" 2>/dev/null || true
verilator=0
while IFS= read -r t_line; do
    t_name=${t_line%% *}
    t_where=${t_line#"$t_name"}
    t_where=${t_where#"${t_where%%[! ]*}"}
    case "$t_where" in
        missing*)
            case "$t_name" in
                iverilog | vvp | yosys | yosys-abc) t_mark="$BAD$g_fail$R" t_text="$BAD$t_where$R" ;;
                *) t_mark="$D$g_pend$R" t_text="$D$t_where$R" ;;
            esac ;;
        "not installed"*) t_mark="$D$g_pend$R" t_text="$D$t_where$R" ;;
        *)
            t_mark="$OK$g_done$R"
            t_path=${t_where%% (*}
            t_text="$(short "$t_path")$D${t_where#"$t_path"}$R"
            if [ "$t_name" = verilator ]; then verilator=1; fi ;;
    esac
    if [ "$tui" -eq 1 ]; then
        printf '  %s %s %s\n' "$t_mark" "$(pad "$t_name" 10)" "$t_text"
    else
        printf '  %-10s %s\n' "$t_name" "$t_where"
    fi
done <"$tmp/tools.txt"

# Verilator compiles its model with the system's C++ compiler, make and Perl
if [ "$verilator" -eq 1 ]; then
    lack=""
    if ! command -v c++ >/dev/null 2>&1 && ! command -v g++ >/dev/null 2>&1 && ! command -v clang++ >/dev/null 2>&1; then
        lack="$lack a C++ compiler,"
    fi
    if ! command -v make >/dev/null 2>&1; then lack="$lack make,"; fi
    if ! command -v perl >/dev/null 2>&1; then lack="$lack Perl,"; fi
    if [ -n "$lack" ]; then
        echo
        printf '  %s!%s Verilator needs%s from the system, and they are missing: without them the\n' "$A" "$R" "${lack%,}"
        echo "    stream and SAPHO targets do not test. Debian and Ubuntu: sudo apt install build-essential perl;"
        echo "    Fedora: sudo dnf install gcc-c++ make perl; macOS: xcode-select --install"
    fi
fi

echo
case ":$PATH:" in
    *":$bin:"*) cmd=siena ;;
    *)
        cmd="$siena"
        printf '  %s!%s %s is not on the PATH: run %s tool update-shell, then open a new terminal\n\n' \
            "$A" "$R" "$(short "$bin")" "$(short "$uv")" ;;
esac
printf '  %sDone.%s Next, in a folder with the trained model and samples of its input:\n\n' "$B" "$R"
printf '    %s%s start my_net%s\n\n' "$A" "$(short "$cmd")" "$R"
printf '  %sthe guide: https://github.com/%s/blob/main/docs/guide.md%s\n\n' "$D" "$repo" "$R"
