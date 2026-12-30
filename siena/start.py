"""siena start: one screen in the terminal that takes a trained model, or a network already in fixed
point, to an accelerator checked bit for bit, asking along the way.

    siena start [FOLDER] [--model M] [--weights W] [--data D] [--fpga F] [--prefer P] [--fresh] [--guide]
                [--plain | --json]

FOLDER is the network folder (default: the current one). The first time it runs, and whenever the folder has
no model nor a network in fixed point (or with --guide), it shows first what the folder needs (GUIDE). The
steps are the commands of siena:

  model     the trained model and its samples, found in FOLDER: asked when there are several, or
            none. When FOLDER already has rede_fixa.json, the question is whether to keep it. A PyTorch
            .py that seems to train at its top level (pycheck.py) is not run before asking
  prepare   siena prepare: the network in fixed point (rede_fixa.json), the fraction bits chosen
  explore   siena explore: the targets worth trying, generated and synthesized for the FPGA asked;
            the last exploration is used again while the network and the FPGA are the same
  choose    what matters most: the smallest target, the fastest or the balanced one (the default),
            each told in plain words with its area and cycles; or any target of the exploration.
            Its siena.toml is written (start.toml, if siena.toml was changed by hand), and the
            folders of the explored targets are removed: explore.json and explore.md stay
  generate, test, measure    siena run on that target

In a terminal the screen shows the name, the steps with their progress, and the questions, answered
with the arrows and Enter. Otherwise (the output to a file or a pipe, --plain or --json) nothing is
asked: the answers come from the options or the defaults, and a question with no default stops with
the option that answers it. --json writes one JSON object per line, for a program that shows the
progress its own way. Everything the steps say also goes to FOLDER/build/start.log.

Only the standard library: the screen is drawn with ANSI sequences (on Windows, once the console is
switched to them) and the keys are read with termios or msvcrt.
"""
import collections
import contextlib
import datetime
import importlib.util
import io
import json
import math
import os
import pathlib
import re
import shutil
import sys
import textwrap
import threading
import time

from . import __version__, config, explore, flow, pycheck, tools
from .config import FILE, NETWORK
from .paths import SienaError, mostra

STEPS = ["model", "prepare", "explore", "choose", "generate", "test", "measure"]
TIMED = {"prepare", "explore", "generate", "test", "measure"}       # the others wait on the user
LOG = "start.log"
OTHER = "start.toml"
FPGA_NAMES = {"cyclone_v": "Cyclone V (Intel, Altera)", "kintex_ultrascale": "Kintex UltraScale (AMD, Xilinx)"}


# ---------------------------------------------------------------- what the folder needs

GUIDE_TITLE = "A trained network and samples of its input, with any names:"
GUIDE_FILES = [
    ("PyTorch", [("model.py", "the network class"), ("model.pt", "its weights"),
                 ("samples.npy", "a few hundred inputs")]),
    ("Keras", [("model.keras", "network and weights"), ("samples.npy", "a few hundred inputs")]),
]
GUIDE_NOTES = [                       # (label, lines), a line is (style, text) pairs: "code" or plain
    ("layers", [[("", "Dense, Linear, Conv1D, average pooling, batch norm")],
                [("", "ReLU and its variants, sigmoid, tanh")]]),
    ("not yet", [[("", "LSTM, GRU, Conv2D, GELU, SiLU, branches")]]),
    (None, []),
    ("PyTorch", [[("", "the training under "), ("code", 'if __name__ == "__main__":')],
                 [("", "the weights by "), ("code", 'torch.save(model.state_dict(), "model.pt")')]]),
    (None, []),
    ("more", [[("", 'docs/guide.md, "Your first network"')],
              [("code", "siena start --guide"), ("", " shows this again")]]),
]


def guide_lines():
    """the guide as plain lines, for --plain and start.log"""
    out = [GUIDE_TITLE]
    for kind, rows in GUIDE_FILES:
        for i, (name, what) in enumerate(rows):
            out.append("  %-9s %-13s %s" % (kind if i == 0 else "", name, what))
    for label, lines in GUIDE_NOTES:
        for i, line in enumerate(lines):
            out.append("  %-9s %s" % (label if i == 0 else "", "".join(t for _, t in line)))
    return out


SEEN = "start-guide-seen"             # in the data folder of siena, next to its OSS CAD Suite


def guide_seen():
    return tools.own_oss_cad().parent / SEEN


# ---------------------------------------------------------------- what is in the folder

SKIP = {"build", "__pycache__", "node_modules"}
OWN = {"rede.json", "rede_fixa.json", "siena.json", "explore.json"}
TORCH_CLASS = re.compile(r"^class\s+(\w+)\s*\(([^)]*Module[^)]*)\)", re.M)


def files(folder, suffixes, depth=2):
    """the files of a folder with these suffixes, and of its subfolders down to `depth` levels"""
    out = []

    def walk(d, level):
        try:
            entries = sorted(d.iterdir())
        except OSError:
            return
        for p in entries:
            if p.name.startswith("."):
                continue
            if p.is_dir():
                if level < depth and p.name not in SKIP:
                    walk(p, level + 1)
            elif p.suffix.lower() in suffixes:
                out.append(p)
    walk(pathlib.Path(folder), 1)
    return out


def keras2(p):
    """a Keras 2 architecture: a JSON with class_name and config"""
    if p.name in OWN:
        return False
    try:
        if p.stat().st_size > 4_000_000:
            return False
        d = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(d, dict) and "class_name" in d and "config" in d


def torch_classes(p):
    """the classes of a Python file that derive from a torch Module"""
    try:
        return [m.group(1) for m in TORCH_CLASS.finditer(p.read_text(encoding="utf-8", errors="replace"))]
    except OSError:
        return []


def keras_whole(p):
    """a Keras model saved whole in one HDF5 file, and not a file of weights only"""
    try:
        import h5py
    except ImportError:
        return False
    from .keras_export import whole_h5
    try:
        return whole_h5(h5py, p) is not None
    except ValueError:
        return False


def models(folder):
    """the trained models in a folder: (path, kind), kind keras, kerash5, keras2 or pytorch"""
    out = []
    for p in files(folder, {".keras", ".json", ".py", ".h5", ".hdf5"}):
        if p.suffix == ".keras":
            out.append((p, "keras"))
        elif p.suffix.lower() in (".h5", ".hdf5"):
            if keras_whole(p):
                out.append((p, "kerash5"))
        elif p.suffix == ".json" and keras2(p):
            out.append((p, "keras2"))
        elif p.suffix == ".py" and torch_classes(p):
            out.append((p, "pytorch"))
    return out


def model_file(model):
    """the file of a model given as FILE or FILE.py:NAME"""
    s = str(model)
    return pathlib.Path(s.split(".py:")[0] + ".py") if ".py:" in s else pathlib.Path(s)


def kind_of(model):
    return {".py": "pytorch", ".json": "keras2", ".h5": "kerash5", ".hdf5": "kerash5"}.get(
        model_file(model).suffix.lower(), "keras")


def unique(paths):
    seen, out = set(), []
    for p in paths:
        r = p.resolve()
        if r not in seen:
            seen.add(r)
            out.append(p)
    return out


def ago(t):
    """a moment, as the screen shows it"""
    return datetime.datetime.fromtimestamp(t).strftime("%Y-%m-%d %H:%M")


def duration(s):
    s = int(round(s))
    return "%d s" % s if s < 60 else "%d min %02d s" % (s // 60, s % 60)


# ---------------------------------------------------------------- the displays

class Display:
    """what every display does: keep the record for start.log, and answer the questions it cannot ask
    with their defaults"""
    interactive = False

    def __init__(self):
        self.record = []
        self.active = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def note(self, line):
        self.record.append(line)

    def step(self, key, status, detail=""):
        if status == "run":
            self.active = key
            return
        if self.active == key and status == "done":
            self.active = None
        self.note("%-10s %s%s" % (key, "failed: " if status == "fail" else "", detail))

    def say(self, line):
        self.note(line)

    def guide(self):
        """what the folder needs, before the steps"""
        for line in guide_lines():
            self.note(line)

    def progress(self, done, total):
        pass

    def choose(self, question, options, default=None, flag=None, notes=(), head=None, split=None, compact=False):
        """the index of the option chosen; options are (text, hint) pairs, `head` a line over them, `split` a
        line before the first faint one, `compact` the steps on one line while it is asked"""
        if default is None:
            found = [text_of(o[0]) for o in options]
            raise SienaError("%s Found %s: give %s." % (question, " and ".join([", ".join(found[:-1]), found[-1]])
                                                       if len(found) > 1 else found[0], flag))
        return default

    def text(self, question, default=None, flag=None, notes=(), check=None):
        if default is None:
            raise SienaError("%s Give %s." % (question, flag))
        return default

    def finish(self, summary):
        pass

    def failed(self, message):
        raise SienaError(message)

    def stopped(self):
        pass

    def write_log(self, folder):
        folder = pathlib.Path(folder)
        if not (folder / NETWORK).exists():
            return None
        (folder / "build").mkdir(exist_ok=True)
        f = folder / "build" / LOG
        f.write_text("siena start, %s\n\n%s\n" % (ago(time.time()), "\n".join(self.record)), encoding="utf-8")
        return f


class Plain(Display):
    """lines, like the other commands"""

    def step(self, key, status, detail=""):
        super().step(key, status, detail)
        if status == "done":
            print("%-10s %s" % (key, detail), flush=True)

    def say(self, line):
        super().say(line)
        print(line, flush=True)

    def guide(self):
        super().guide()
        print("\n".join(guide_lines()) + "\n", flush=True)

    def finish(self, summary):
        for label, text in summary["lines"]:
            print("%-10s %s" % (label, text))


class Json(Display):
    """one JSON object per line: step, say, progress and, last, end"""

    def emit(self, **event):
        print(json.dumps(event, ensure_ascii=False), flush=True)

    def step(self, key, status, detail=""):
        super().step(key, status, detail)
        self.emit(event="step", step=key, status=status, detail=detail)

    def say(self, line):
        super().say(line)
        self.emit(event="say", step=self.active, text=line)

    def progress(self, done, total):
        self.emit(event="progress", step=self.active, done=done, total=total)

    def guide(self):
        super().guide()
        self.emit(event="guide", title=GUIDE_TITLE,
                  files={kind: [dict(name=n, what=w) for n, w in rows] for kind, rows in GUIDE_FILES},
                  notes=[dict(label=label, text=" ".join("".join(t for _, t in line) for line in lines))
                         for label, lines in GUIDE_NOTES if label])

    def finish(self, summary):
        self.emit(event="end", status="ready" if summary["ok"] else "failed",
                  **{k: v for k, v in summary.items() if k not in ("ok", "lines")})

    def failed(self, message):
        self.emit(event="end", status="failed", step=self.active, error=message)
        return 1


# ---------------------------------------------------------------- the screen

QUEIMADO = (0xC4, 0x57, 0x2B)     # burnt sienna, from docs/identidade/gera.py
GREEN, RED = (0x5F, 0xA8, 0x5A), (0xD0, 0x4B, 0x3E)

SPIN = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"


class Term:
    """colours, the keys and the console, with the standard library only"""

    def __init__(self):
        self.depth = self.colour_depth()
        self.unicode = (sys.stdout.encoding or "").lower().replace("-", "") in ("utf8", "utf8sig")
        self.fd = self.saved = None

    @staticmethod
    def usable():
        if not (sys.stdin.isatty() and sys.stdout.isatty()) or os.environ.get("TERM") == "dumb":
            return False
        if os.name != "nt":
            return True
        try:                                      # the console of Windows 10 and later takes ANSI once asked
            import ctypes
            k = ctypes.windll.kernel32
            h = k.GetStdHandle(-11)
            mode = ctypes.c_uint32()
            return bool(k.GetConsoleMode(h, ctypes.byref(mode)) and k.SetConsoleMode(h, mode.value | 0x0004))
        except (AttributeError, OSError):
            return False

    @staticmethod
    def colour_depth():
        env = os.environ
        if env.get("NO_COLOR"):
            return 0
        if env.get("COLORTERM", "").lower() in ("truecolor", "24bit") or env.get("WT_SESSION") or os.name == "nt" \
                or env.get("TERM_PROGRAM") in ("vscode", "iTerm.app", "WezTerm", "ghostty"):
            return 24
        return 8 if "256" in env.get("TERM", "") else 4

    def colour(self, rgb, ground=38):
        if not self.depth or rgb is None:
            return ""
        r, g, b = rgb
        if self.depth == 24:
            return "%d;2;%d;%d;%d" % (ground, r, g, b)
        if self.depth == 8:
            return "%d;5;%d" % (ground, 16 + 36 * round(r / 51) + 6 * round(g / 51) + round(b / 51))
        base = 30 if ground == 38 else 40
        return str(base + (2 if rgb == GREEN else 3 if (r + g + b) / 3 > 150 else 1))

    def style(self, *parts):
        return ";".join(p for p in parts if p)

    # the keys
    def raw(self):
        if os.name == "nt":
            return
        import termios
        import tty
        self.fd = sys.stdin.fileno()
        self.saved = termios.tcgetattr(self.fd)
        tty.setcbreak(self.fd)

    def cooked(self):
        if self.saved is not None:
            import termios
            termios.tcsetattr(self.fd, termios.TCSADRAIN, self.saved)

    def flush_keys(self):
        if os.name == "nt":
            import msvcrt
            while msvcrt.kbhit():
                msvcrt.getwch()
        elif self.fd is not None:
            import termios
            termios.tcflush(self.fd, termios.TCIFLUSH)

    def key(self):
        if os.name == "nt":
            import msvcrt
            c = msvcrt.getwch()
            if c in ("\x00", "\xe0"):
                return {"H": "up", "P": "down"}.get(msvcrt.getwch(), "")
            if c == "\x03":
                raise KeyboardInterrupt
            return "enter" if c == "\r" else c
        import select
        c = os.read(self.fd, 1)
        if c == b"\x1b":
            if select.select([self.fd], [], [], 0.05)[0]:
                return {b"[A": "up", b"[B": "down", b"OA": "up", b"OB": "down"}.get(os.read(self.fd, 2), "")
            return "escape"
        if c in (b"\r", b"\n"):
            return "enter"
        return c.decode(errors="ignore")


def path_completion():
    """Tab completes a path in input(), where readline exists"""
    try:
        import readline
    except ImportError:
        return
    import glob

    def complete(text, state):
        found = sorted(glob.glob(os.path.expanduser(text) + "*"))
        found = [f + os.sep if os.path.isdir(f) else f for f in found]
        return found[state] if state < len(found) else None
    readline.set_completer_delims(" \t\n;")
    readline.set_completer(complete)
    readline.parse_and_bind("bind ^I rl_complete" if "libedit" in (readline.__doc__ or "") else "tab: complete")


class Screen(Display):
    """the name, the steps and their progress, and the questions, redrawn in place"""
    interactive = True

    def __init__(self, folder):
        super().__init__()
        self.t = Term()
        self.folder = folder
        self.full = False                         # the panel takes the room of the steps (the guide)
        self.state = {k: ["pending", "", None, None] for k in STEPS}     # status, detail, start, seconds
        self.lines = collections.deque(maxlen=400)
        self.bar = None
        self.question = None
        self.end = None
        self.lock = threading.RLock()
        self.quit = threading.Event()
        self.paused = False
        self.size = None
        self.cursor_at = (1, 1)
        self.dirty = True
        s = self.t.style
        self.ACCENT = s("1", self.t.colour(QUEIMADO))
        self.SOFT = "2"
        self.BOLD = "1"
        self.OK = s(self.t.colour(GREEN))
        self.BAD = s("1", self.t.colour(RED))
        if not self.t.unicode:
            self.glyphs = dict(spin="|/-\\", done="v", fail="x", pending=".", arrow=">", full="#", empty="-", rule="-")
        else:
            self.glyphs = dict(spin=SPIN, done="✓", fail="✗", pending="·", arrow="›", full="█", empty="░", rule="─")

    # the terminal
    def __enter__(self):
        path_completion()                         # before the keys go raw: libedit reads the terminal when loaded
        self.t.raw()
        sys.stdout.write("\033[?25l\033[2J\033[H")
        sys.stdout.flush()
        self.ticker = threading.Thread(target=self.tick, daemon=True)
        self.ticker.start()
        return self

    def __exit__(self, *exc):
        self.quit.set()
        self.ticker.join(1)
        with self.lock:
            self.draw(final=True)
            sys.stdout.write("\n\033[?25h")
            sys.stdout.flush()
        self.t.cooked()
        return False

    def tick(self):
        while not self.quit.wait(0.1):
            if not self.paused and (self.dirty or any(st[0] == "run" for st in self.state.values())):
                self.draw()

    # what the flow tells
    def step(self, key, status, detail=""):
        super().step(key, status, detail)
        with self.lock:
            st = self.state[key]
            if status == "run":
                st[:] = ["run", detail, time.monotonic(), None]
                self.bar = None
                self.lines.clear()
            else:
                st[0], st[1] = status, detail
                if st[2] is not None:
                    st[3] = time.monotonic() - st[2]
            self.draw()

    def say(self, line):
        super().say(line)
        with self.lock:
            self.lines.append(line)
            self.dirty = True

    def progress(self, done, total):
        self.bar = (done, total)
        self.dirty = True

    # the questions
    def choose(self, question, options, default=None, flag=None, notes=(), head=None, split=None, compact=False):
        self.t.flush_keys()
        pick = default or 0
        with self.lock:
            self.question = dict(kind="choose", text=question, options=options, pick=pick, notes=notes, head=head,
                                 split=split, compact=compact)
            self.draw()
        while True:
            k = self.t.key()
            with self.lock:
                if k in ("up", "k"):
                    pick = (pick - 1) % len(options)
                elif k in ("down", "j"):
                    pick = (pick + 1) % len(options)
                elif k.isdigit() and 1 <= int(k) <= len(options):
                    pick = int(k) - 1
                elif k == "enter":
                    self.question = None
                    self.note("           %s %s" % (question, " ".join(text_of(options[pick][0]).split())))
                    self.draw()
                    return pick
                self.question["pick"] = pick
                self.draw()

    def guide(self):
        Display.guide(self)
        self.t.flush_keys()
        with self.lock:
            self.full = True
            self.question = dict(kind="guide")
            self.draw()
        try:
            while self.t.key() not in ("enter", " "):
                pass
        finally:
            with self.lock:
                self.full = False
                self.question = None
                self.draw()

    def text(self, question, default=None, flag=None, notes=(), check=None):
        error = None
        while True:
            self.t.flush_keys()
            with self.lock:
                self.question = dict(kind="text", text=question, notes=notes, error=error, default=default)
                self.paused = True
                self.draw()
                row, col = self.cursor_at
                sys.stdout.write("\033[%d;%dH\033[?25h" % (row, col))
                sys.stdout.flush()
            self.t.cooked()
            try:
                answer = input("  %s " % self.glyphs["arrow"]).strip()
            except EOFError:
                raise KeyboardInterrupt from None
            finally:
                self.t.raw()
                sys.stdout.write("\033[?25l")
                self.paused = False
            answer = answer or default or ""
            error = check(answer) if check else None
            if not error and answer:
                with self.lock:
                    self.question = None
                    self.note("           %s %s" % (question, answer))
                    self.draw()
                return answer
            error = error or "an answer is needed"

    def finish(self, summary):
        with self.lock:
            self.end = summary
            self.draw()

    def failed(self, message):
        with self.lock:
            if self.active:
                self.state[self.active][0:2] = ["fail", message.split("\n")[0]]
                if self.state[self.active][2] is not None:
                    self.state[self.active][3] = time.monotonic() - self.state[self.active][2]
            self.end = dict(ok=False, error=message, lines=[])
            self.draw()
        return 1

    def stopped(self):
        with self.lock:
            if self.active:
                self.state[self.active][0:2] = ["fail", "stopped (Ctrl+C)"]
            self.question = None
            self.end = dict(ok=False, error="stopped with Ctrl+C", lines=[])

    # drawing
    def render(self, segments, width):
        out, used = [], 0
        for style, text in segments:
            room = width - used
            if room <= 0:
                break
            if len(text) > room:
                text = text[:room - 1] + ("…" if self.t.unicode else "~")
            used += len(text)
            out.append("\033[%sm%s\033[0m" % (style, text) if style else text)
        return "".join(out)

    def banner(self):
        """the name in the colour of the project, and what it stands for"""
        return [[(self.ACCENT, "  SIENA"), (self.SOFT, "  Synthesis of Inference Engines for Neural Acceleration")]]

    def rule(self, label, cols):
        g = self.glyphs["rule"]
        return [(self.SOFT, "  %s%s %s " % (g, g, label)), (self.SOFT, g * max(0, min(cols, 76) - len(label) - 8))]

    def step_rows(self, key, now, cols):
        """the row of a step, and a second one when its detail is long"""
        row = self.step_row(key, now)
        status = self.state[key][0]
        if status != "done":                      # a failure is told in full below, in the panel
            return [row]
        lead, rest = row[:4], row[4:]
        text = "".join(t for _, t in rest)
        if len(text) + 15 <= cols:
            return [row]
        style = rest[0][0]
        lines = textwrap.wrap(text.strip(), max(20, cols - 15))
        return [lead + [(style, lines[0])]] + [[("", " " * 15), (style, w)] for w in lines[1:2]]

    def step_row(self, key, now):
        status, detail, start, seconds = self.state[key]
        g = self.glyphs
        if status == "run":
            mark = (self.ACCENT, g["spin"][int(now * 10) % len(g["spin"])])
        else:
            mark = {"pending": (self.SOFT, g["pending"]), "done": (self.OK, g["done"]),
                    "fail": (self.BAD, g["fail"])}[status]
        row = [("", "  "), mark, ("", " "), (self.SOFT if status == "pending" else self.BOLD, "%-10s" % key)]
        if status == "run":
            if detail:
                row.append(("", detail + "  "))
            if self.bar and self.bar[1]:
                done, total = self.bar
                full = round(20 * done / total)
                row = row[:4] + [(self.ACCENT, g["full"] * full), (self.SOFT, g["empty"] * (20 - full)),
                                 ("", "  %d of %d %s  " % (done, total, detail or ""))]
            if key in TIMED:
                row.append((self.SOFT, "%d:%02d" % divmod(int(now - start), 60)))
        elif status == "fail":
            row.append((self.BAD, detail))
        else:
            row.append(("", detail))
            if seconds is not None and seconds >= 1 and key in TIMED:
                row.append((self.SOFT, "  (%s)" % duration(seconds)))
        return row

    def panel(self, cols, room):
        out = []
        q = self.question
        if q and q["kind"] == "guide":
            return self.guide_panel(cols)
        if q:
            out.append(self.rule("question", cols))
            out += [[("", "  " + line)] for line in textwrap.wrap(q["text"], max(20, cols - 4))]
            out += [[(self.SOFT, "  " + w)] for line in q["notes"] for w in textwrap.wrap(line, max(20, cols - 4))]
            if not q.get("head"):
                out.append([])
            if q["kind"] == "choose":
                options = q["options"]
                width = max(len(text_of(o[0])) for o in options)
                if q["head"]:
                    out.append([(self.SOFT, "    " + q["head"])])
                below = []
                for item in options[q["pick"]][2] if len(options[q["pick"]]) > 2 else []:
                    below += self.below_lines(item, cols)
                below = [[]] + below if below else []
                faint = [i for i, o in enumerate(options) if len(o) > 3 and o[3] == "dim"]
                split = faint[0] if faint and q.get("split") else None
                shown = max(1, room - len(out) - len(below) - (split is not None))
                first = min(max(0, q["pick"] - shown + 1), max(0, len(options) - shown))
                if shown < len(options) and q["head"]:           # which of them the window shows
                    out[-1] = out[-1] + [(self.SOFT, "   %d-%d of %d" % (first + 1, first + shown, len(options)))]
                for i in range(first, min(len(options), first + shown)):
                    if i == split:
                        out.append([(self.SOFT, "    %s %s" % (self.glyphs["rule"] * 2, q["split"]))])
                    text, hint = options[i][:2]
                    chosen = i == q["pick"]
                    dim = i in faint
                    base = self.BOLD if chosen else self.SOFT if dim else ""
                    if isinstance(text, list):
                        segs = [(self.ACCENT if k == "accent" and not dim else
                                 self.SOFT if k == "soft" and not chosen else base, t) for k, t in text]
                    else:
                        segs = [(base, text.ljust(width))]
                    out.append([(self.ACCENT, "  %s " % self.glyphs["arrow"]) if chosen else ("", "    ")] + segs +
                               [(self.ACCENT if chosen else self.SOFT, "   " + hint if hint else "")])
                out += below
            else:
                if q["default"]:
                    out.append([(self.SOFT, "  Enter keeps: %s" % q["default"])])
                out.append([("input", "")])               # input() writes the prompt, where draw() put the cursor
                if q["error"]:
                    out.append([(self.BAD, "  " + q["error"])])
            return out
        if self.end:
            e = self.end
            if e["ok"]:
                out.append(self.rule("ready", cols))
            else:
                where = " at %s" % self.active if self.active else ""
                out.append(self.rule("stopped" + where, cols))
                for line in e["error"].split("\n"):
                    out += [[(self.BAD if not out[1:] else "", "  " + w)] for w in textwrap.wrap(line, max(20, cols - 4))]
            for label, text in e["lines"]:
                for i, w in enumerate(textwrap.wrap(text, max(20, cols - 14))):
                    out.append([(self.SOFT, "  %-10s" % (label if i == 0 else "")), ("", w)])
            return out
        if self.active:
            out.append(self.rule(self.active, cols))
            for line in list(self.lines)[-max(0, room - 1):]:
                out.append([(self.SOFT, "  " + line)])
        return out

    def styled(self, key):
        return {"bold": self.BOLD, "soft": self.SOFT, "accent": self.ACCENT}.get(key, "")

    def below_lines(self, item, cols):
        """a line under the options: a list of (style, text) as it is; a text or a (style, text), wrapped"""
        if isinstance(item, list):
            return [[("", "    ")] + [(self.styled(k), t) for k, t in item]]
        key, text = item if isinstance(item, tuple) else ("", item)
        return [[(self.styled(key), "    " + w)] for w in textwrap.wrap(text, max(20, cols - 6))]

    def steps_line(self, now):
        """every step on one line, while a question needs the room"""
        row = [("", " ")]
        for key in STEPS:
            pending = self.state[key][0] == "pending"
            row += [("", " "), self.step_row(key, now)[1], ("", " "), (self.SOFT if pending else "", key), ("", " ")]
        return row

    def guide_panel(self, cols):
        """what the folder needs: the files of each framework, side by side when they fit, then the notes"""
        out = [self.rule("what the folder needs", cols), [], [("", "  " + GUIDE_TITLE)], []]
        name_w = max(len(n) for _, rows in GUIDE_FILES for n, _ in rows) + 2
        left_w = name_w + max(len(w) for _, rows in GUIDE_FILES[:1] for _, w in rows) + 4
        files = lambda rows, i: [(self.BOLD, rows[i][0].ljust(name_w)), (self.SOFT, rows[i][1])] \
            if i < len(rows) else []
        if 4 + left_w + name_w + max(len(w) for _, rows in GUIDE_FILES for _, w in rows) <= cols \
                and len(GUIDE_FILES) == 2:
            (k1, r1), (k2, r2) = GUIDE_FILES
            out.append([("", "    "), (self.ACCENT, k1.ljust(left_w)), (self.ACCENT, k2)])
            for i in range(max(len(r1), len(r2))):
                left = files(r1, i)
                pad = left_w - sum(len(t) for _, t in left)
                out.append([("", "    ")] + left + [("", " " * pad)] + files(r2, i))
        else:
            for n, (kind, rows) in enumerate(GUIDE_FILES):
                out += ([[]] if n else []) + [[("", "    "), (self.ACCENT, kind)]]
                out += [[("", "    ")] + files(rows, i) for i in range(len(rows))]
        out.append([])
        for label, lines in GUIDE_NOTES:
            if label is None:
                out.append([])
            for i, line in enumerate(lines):
                out.append([(self.SOFT, "  %-10s" % (label if i == 0 else ""))] +
                           [(self.BOLD if style == "code" else "", text) for style, text in line])
        return out

    def hint(self):
        q = self.question
        if q and q["kind"] == "guide":
            return [(self.SOFT, "  Enter continues   Ctrl+C quits")]
        if q and q["kind"] == "choose":
            return [(self.SOFT, "  up/down or 1-%d choose   Enter accepts   Ctrl+C quits" % len(q["options"]))]
        if q:
            return [(self.SOFT, "  Tab completes a path   Enter accepts   Ctrl+C quits")]
        return [(self.SOFT, "  Ctrl+C stops")]

    def where(self):
        """the folder as the screen names it: relative to the current one, or from ~, never a bare ." """
        shown = mostra(self.folder)
        if shown not in ("", "."):
            return shown
        here = self.folder.resolve()
        home = pathlib.Path.home()
        return ("~/" + here.relative_to(home).as_posix() if here.is_relative_to(home) else here.as_posix()) \
            + " (the current folder)"

    def compose(self, cols, rows, final):
        now = time.monotonic()
        middle = [[], [(self.SOFT, "  siena %s   folder " % __version__), ("", self.where())], []]
        if not self.full:
            if self.question and self.question.get("compact"):
                middle.append(self.steps_line(now))
            else:
                for k in STEPS:
                    middle += self.step_rows(k, now, cols)
            middle.append([])
        top = [[]] + self.banner() + middle
        room = max(3, rows - len(top) - 1)
        body = self.panel(cols, room)[:room]
        lines = top + body
        if not final:
            lines += [[]] * (rows - 1 - len(lines)) + [self.hint()]
        return lines[:rows] if not final else lines

    def draw(self, final=False):
        with self.lock:
            cols, rows = shutil.get_terminal_size((80, 24))
            cols -= 1
            if self.size != (cols, rows):
                sys.stdout.write("\033[2J")
                self.size = (cols, rows)
            lines = self.compose(cols, rows, final)
            out = ["\033[H"]
            for i, segments in enumerate(lines):
                if any(s == "input" for s, _ in segments):
                    self.cursor_at = (i + 1, 1)
                    segments = [x for x in segments if x[0] != "input"]
                out.append(self.render(segments, cols) + "\033[K" + ("\n" if i < len(lines) - 1 else ""))
            out.append("\033[J")
            sys.stdout.write("".join(out))
            sys.stdout.flush()
            self.dirty = False


# ---------------------------------------------------------------- the flow

def captured(show, *args):
    """the lines a show_* function of the command line prints, without their label"""
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        show(*args)
    return [line[11:] if len(line) > 11 and line[:11].strip() else line.strip() for line in buf.getvalue().splitlines()]


def path_check(kinds):
    def check(answer):
        p = model_file(os.path.expanduser(answer))
        if not p.exists():
            return "%s does not exist" % answer
        if p.is_dir():
            return "%s is a folder: give the file" % answer
        if kinds and p.suffix.lower() not in kinds:
            return "%s is not a %s file" % (p.name, " or ".join(sorted(kinds)))
        return None
    return check


def ask_file(ui, found, question, flag, kinds, notes=(), allow_none=False):
    """one file out of those found: asked when there are several, typed when there are none"""
    if len(found) == 1:
        return found[0]
    if found:
        options = [(mostra(p), "") for p in found] + ([("none", "")] if allow_none else [])
        i = ui.choose(question, options, None, flag, notes)
        return None if i == len(found) else found[i]
    if allow_none and not ui.interactive:
        return None
    return pathlib.Path(os.path.expanduser(ui.text(question, None, flag, notes, path_check(kinds))))


KINDS = {"keras": "Keras 3", "kerash5": "Keras, one .h5", "keras2": "Keras 2", "pytorch": "PyTorch"}
SAMPLES = {".npy", ".npz", ".csv"}


def find_model(ui, folder, a):
    """the model, its weights and its samples: from the options, found in the folder, or asked"""
    if a.model:
        model = a.model
    else:
        found = models(folder)
        if len(found) == 1:
            model = found[0][0]
        elif found:
            model = found[ui.choose("Which trained model?", [(mostra(p), KINDS[k]) for p, k in found],
                                    None, "--model")][0]
        else:
            notes = ["A Keras file (.keras, or a .h5 saved whole), a Keras 2 architecture (.json, its .h5 next to "
                     "it) or the .py that defines a PyTorch model (its .pt next to it)."]
            books = files(folder, {".ipynb"}) if folder.is_dir() else []
            if books:
                notes.append("%s: a notebook, which siena does not read. From it, save a Keras model whole "
                             "(model.save(\"model.keras\")), or copy the class of a PyTorch network into a .py "
                             "next to its weights." % ", ".join(p.name for p in books[:3]))
            model = ui.text("No trained model in %s. Where is it?" % mostra(folder), None, "--model", notes,
                            path_check({".keras", ".json", ".py", ".h5", ".hdf5"}))
            model = model if ".py:" in model else os.path.expanduser(model)
    kind, file = kind_of(model), model_file(model)

    if kind == "pytorch" and importlib.util.find_spec("torch") is None:
        from .prepare import NO_TORCH
        raise SienaError("%s: %s" % (file.name, NO_TORCH))
    if kind == "pytorch":
        trains = pycheck.training_at_top(file)
        if trains and ui.choose(
                "%s seems to train the network when it runs (line %d: %s). siena runs the file to build the "
                "network, so the training would run again." % (file.name, trains[0], trains[1][:60]),
                [("stop here", "put the training under if __name__ == \"__main__\":"),
                 ("run it anyway", "the training runs again before the network is read")], 0) == 0:
            raise SienaError("%s trains the network at its top level (line %d): put the training under "
                             "if __name__ == \"__main__\":, or run siena prepare, which runs the file as it is"
                             % (file.name, trains[0]))

    if kind == "pytorch" and ".py:" not in str(model):
        names = torch_classes(file)
        if len(names) == 1:
            name = names[0]
        elif names:
            name = names[ui.choose("Which class of %s is the network?" % file.name, [(n, "") for n in names],
                                   None, "--model FILE.py:NAME")]
        else:
            name = ui.text("Which class or call of %s builds the network?" % file.name, None, "--model FILE.py:NAME")
        model = "%s:%s" % (file, name)

    weights = a.weights
    if kind in ("keras2", "pytorch") and not weights:
        kinds = {".h5", ".hdf5"} if kind == "keras2" else {".pt", ".pth"}
        found = files(file.parent, kinds, depth=1)
        same = [p for p in found if p.stem.startswith(file.stem)]
        weights = ask_file(ui, same if len(same) == 1 else found, "Which weights go with %s?" % file.name,
                           "--weights", kinds, allow_none=kind == "pytorch")

    data = a.data
    if not data:
        found = unique(files(folder, SAMPLES) + files(file.parent, SAMPLES, depth=1)) if folder.is_dir() else \
            files(file.parent, SAMPLES, depth=1)
        data = ask_file(ui, found, "Which samples of the model's input?" if found else
                        "No input samples found. Where are they?", "--data", SAMPLES,
                        ["As the model takes them: .npy, .npz (X, and y for a classification) or .csv, one "
                         "sample per line. They choose the bits and become the test samples."])
    return model, weights, data


def origin_of(folder):
    try:
        return json.loads((folder / NETWORK).read_text(encoding="utf-8")).get("origem", "")
    except (OSError, ValueError):
        return ""


def recommend(rows, fields, prefer):
    """the index of the marked target that `prefer` asks for.

    The area of a target is the mean, over the resources of `fields`, of the log of its ratio to the least
    any marked target uses (plus one, for the zeros); its time, the log of its cycles over the fewest. Each
    is then taken as a fraction of its range over the marked targets: 0 the best, 1 the worst.
    smallest: the least area; fastest: the least time; balanced: the least of the larger of the two
    fractions, the target as far from the worst in area as in time"""
    marked = [i for i, r in enumerate(rows) if r.get("front")]
    least = {f: min(rows[i]["area"][f] for i in marked) for f in fields}
    fewest = min(explore.cycles(rows[i]) for i in marked)
    area = {i: sum(math.log((rows[i]["area"][f] + 1) / (least[f] + 1)) for f in fields) / len(fields) for i in marked}
    time_ = {i: math.log(explore.cycles(rows[i]) / fewest) for i in marked}
    top_a, top_t = max(area.values()) or 1, max(time_.values()) or 1
    keys = {"smallest": lambda i: (area[i], time_[i]), "fastest": lambda i: (time_[i], area[i]),
            "balanced": lambda i: (max(area[i] / top_a, time_[i] / top_t), area[i] / top_a + time_[i] / top_t)}
    return min(marked, key=keys[prefer])


def recommend_key(rows, fields, marked, i):
    """the area of target i, as recommend measures it"""
    least = {f: min(rows[j]["area"][f] for j in marked) for f in fields}
    return sum(math.log((rows[i]["area"][f] + 1) / (least[f] + 1)) for f in fields)


SHORT = {"luts": "LUTs", "multipliers": "mult", "m10k": "M10K", "mlab": "MLAB", "dsp": "DSP", "bram18": "BRAM18",
         "lutram": "LUTRAM"}
# the resources in words: one, many; the memory made of logic (MLAB, LUTRAM) is told only when used
UNITS = {"luts": ("LUT", "LUTs"), "multipliers": ("multiplier", "multipliers"), "dsp": ("DSP", "DSPs"),
         "m10k": ("memory block (M10K)", "memory blocks (M10K)"),
         "bram18": ("memory block (BRAM, 18 kb)", "memory blocks (BRAM, 18 kb)"),
         "mlab": ("MLAB of memory in logic", "MLABs of memory in logic"), "lutram": ("LUT as memory", "LUTs as memory")}


def text_of(text):
    """an option's text: a text, or a list of (style, text)"""
    return "".join(t for _, t in text) if isinstance(text, list) else text


def plural(n, one, many=None):
    return "%d %s" % (n, one if n == 1 else many or one + "s")


def describe(row):
    """a target in plain words: its name, a shorter one for the tables, and what it is"""
    k = row["keys"]
    if row["architecture"] == "dataflow":
        m = plural(k.get("multipliers"), "multiplier")
        return ("Dataflow, " + m, "Dataflow, " + m,
                "One block of hardware per layer, in an assembly line: a new sample goes in before the last one "
                "comes out. The weights are fixed in the hardware.")
    if k.get("compress_weights"):
        d = k.get("decode_bits", 1)
        return ("NPU, 1 multiplier, compressed weights, %s a cycle" % plural(d, "bit"),
                "NPU, compressed, %d bit%s/cycle" % (d, "" if d == 1 else "s"),
                "A small processor (NPU) with the weights kept compressed, without loss, and unpacked %s a cycle "
                "as they are used: less memory, more cycles." % plural(d, "bit"))
    if k.get("skip_zeros"):
        return ("NPU, 1 multiplier, skipping the zero weights", "NPU, skipping zero weights",
                "A small processor (NPU) that skips the weights that are zero: fewer cycles when many are.")
    m = plural(k.get("macs", 1), "multiplier")
    return ("NPU, " + m, "NPU, " + m,
            "A small processor (NPU) that computes one layer after the other, with the weights in memory: it "
            "grows little with the network.")


def cost(row, fields):
    """the area and the cycles of a target, in words"""
    area = [plural(row["area"][f], *UNITS[f]) for f in fields if row["area"][f] or f in ("luts", "multipliers", "dsp")]
    return "%s; %s per sample" % (", ".join(area), plural(explore.cycles(row), "cycle"))


def detail(row, fields, name, tags=(), beaten_by=None, in_table=False):
    """the lines under a highlighted option: its name (and the profiles it is), what it costs (not in the
    table, whose row has the numbers), what it is and, when another target beats it in everything, that
    one. A line is a text, a (style, text) pair, or a list of them that is not wrapped"""
    lines = [[("bold", name)] + ([("accent", "   " + ", ".join(tags))] if tags else [])]
    if not in_table:
        lines.append(("", cost(row, fields)))
    lines.append(("soft", describe(row)[2]))
    if beaten_by:
        lines.append(("", "Beaten in everything by %s: %d LUTs, %s." % (
            describe(beaten_by)[1], beaten_by["area"]["luts"], plural(explore.cycles(beaten_by), "cycle"))))
    return lines


def beats(a, b, fields):
    """True when target a uses at most as much of everything as b and as few cycles, and less of one"""
    mine = [a["area"][f] for f in fields] + [explore.cycles(a)]
    theirs = [b["area"][f] for f in fields] + [explore.cycles(b)]
    return all(x <= y for x, y in zip(mine, theirs)) and any(x < y for x, y in zip(mine, theirs))


def choose_target(ui, data, prefer):
    """the index of the target to build: first by what matters most, then, if asked, out of all of them"""
    rows = data["rows"]
    fields = explore.compared(config.FPGAS[data["fpga"]])
    marked = [i for i, r in enumerate(rows) if r.get("front")]
    profiles = []                                  # [names, index]: a target two profiles share is listed once
    for p in ("smallest", "balanced", "fastest"):
        i = recommend(rows, fields, p)
        same = [e for e in profiles if e[1] == i]
        if same:
            same[0][0].append(p)
        else:
            profiles.append([[p], i])
    # the targets another beats in everything: last in the full list, to be compared or tried
    # (one that beats it, of its own architecture if there is one: the comparison the user makes)
    beaten = {i: min((j for j in marked if beats(rows[j], rows[i], fields)), default=None,
                     key=lambda j: (rows[j]["architecture"] != r["architecture"], recommend_key(rows, fields, marked, j)))
              for i, r in enumerate(rows) if "area" in r and not r.get("front")}
    if len(marked) == 1 and not beaten:
        return marked[0]
    cycles = "measured in simulation" if data.get("tested") else "predicted by the generator"
    table = mostra(pathlib.Path(data["network"]) / "build" / explore.FOLDER / explore.TABLE)
    tags = collections.defaultdict(list)
    for names, i in profiles:
        tags[i] += names

    # what matters most: one row a profile, with its target, LUTs and cycles
    labels = ["best in all" if len(names) == 3 else ", ".join(names) for names, _ in profiles]
    total = len(marked) + len(beaten)
    labels.append("see all %d" % total)
    lw = max(len(x) for x in labels)
    names_ = [describe(rows[i])[1] for _, i in profiles]
    nw = max(len(x) for x in names_)
    luts = ["%d LUTs" % rows[i]["area"]["luts"] for _, i in profiles]
    cyc = [plural(explore.cycles(rows[i]), "cycle") for _, i in profiles]
    uw, cw = max(len(x) for x in luts), max(len(x) for x in cyc)
    options = [([("", labels[n].ljust(lw)), ("", "  " + names_[n].ljust(nw)), ("soft", "  " + luts[n].rjust(uw)),
                 ("soft", "  " + cyc[n].rjust(cw))], "", detail(rows[i], fields, describe(rows[i])[0]))
               for n, (_, i) in enumerate(profiles)]
    if beaten:
        every = ("%d worth choosing, %d beaten in everything" % (len(marked), len(beaten)),
                 "Every target, side by side: first the %d that no other beats in size and in cycles at once, "
                 "then the %d that another beats in everything. The whole table is in %s."
                 % (len(marked), len(beaten), table))
    else:
        every = ("every one worth choosing", "Every target, side by side: no one beats another in everything "
                 "here. The whole table is in %s." % table)
    options.append(([("", labels[-1].ljust(lw)), ("soft", "  " + every[0])], "", [("soft", every[1])]))
    default = next(k for k, (names, _) in enumerate(profiles) if prefer in names)
    k = ui.choose("What matters most for this accelerator?", options, default,
                  notes=["LUTs by Yosys; cycles per sample %s." % cycles], compact=True)
    if k < len(profiles):
        return profiles[k][1]

    # every target: the table of siena explore, the slowest first, the beaten ones last
    def slow_first(i):
        return -explore.cycles(rows[i]), recommend_key(rows, fields, marked, i)
    order = sorted(marked, key=slow_first)
    worse = sorted(beaten, key=slow_first)
    head = [""] + [SHORT.get(f, f) for f in fields] + ["cycles"]
    cells = [[describe(rows[i])[1]] + [str(rows[i]["area"][f]) for f in fields] + [str(explore.cycles(rows[i]))]
             for i in order + worse]
    widths = [max(len(c[n]) for c in cells + [head]) for n in range(len(head))]

    def numbers(c):
        return "".join("  " + c[n].rjust(widths[n]) for n in range(1, len(c)))

    def row_of(c, i):
        return [("accent" if tags.get(i) else "", c[0].ljust(widths[0])), ("", numbers(c))]
    options = [(row_of(c, i), "", detail(rows[i], fields, describe(rows[i])[0], tags.get(i, []), in_table=True))
               for c, i in zip(cells, order)]
    options += [(row_of(c, i), "", detail(rows[i], fields, describe(rows[i])[0], beaten_by=rows[beaten[i]]
                                          if beaten[i] is not None else None, in_table=True), "dim")
                for c, i in zip(cells[len(order):], worse)]
    k = ui.choose("Every target, the slowest first; in colour, the ones suggested.", options,
                  order.index(profiles[default][1]), head=" " * widths[0] + numbers(head),
                  split="beaten in everything by another", compact=True)
    return (order + worse)[k]


def run(a, ui, folder):
    folder = pathlib.Path(folder)
    if folder.exists() and not folder.is_dir():
        raise SienaError("%s is not a folder" % folder)

    # what the folder needs: the first time on a screen, when it has nothing, or when asked
    has_net = (folder / NETWORK).exists()
    empty = not has_net and not a.model and not (folder.is_dir() and models(folder))
    first = ui.interactive and not guide_seen().exists()
    if getattr(a, "guide", False) or empty or first:
        ui.guide()
        if ui.interactive:
            try:
                guide_seen().parent.mkdir(parents=True, exist_ok=True)
                guide_seen().write_text("siena start showed what a network folder needs\n", encoding="utf-8")
            except OSError:
                pass

    # model
    ui.step("model", "run", "looking in %s" % mostra(folder))
    prepare_it = True
    if has_net and not a.model:
        found = models(folder) if folder.is_dir() else []
        options = [("keep it", "the network as it is")]
        if found:
            options.append(("prepare it again from %s" % found[0][0].name if len(found) == 1 else
                            "prepare it again from a model", "the bits chosen again"))
        else:
            options.append(("prepare it again from a model", "the bits chosen again"))
        prepare_it = ui.choose("%s already has a network in fixed point (%s)." % (mostra(folder), NETWORK), options,
                               0, notes=[origin_of(folder)] if origin_of(folder) else []) == 1
    if prepare_it:
        model, weights, data = find_model(ui, folder, a)
        name = model_file(model).name + (":" + str(model).split(".py:")[1] if ".py:" in str(model) else "")
        ui.step("model", "done", "%s%s, samples %s" % (name, ", weights %s" % pathlib.Path(weights).name
                                                       if weights else "", pathlib.Path(data).name))
    else:
        ui.step("model", "done", "the network already here: %s" % NETWORK)

    last = folder / "build" / explore.FOLDER / explore.RESULT
    old = json.loads(last.read_text(encoding="utf-8")) if last.exists() else None
    fpga = a.fpga
    if not fpga:
        names = list(config.FPGAS)
        default = names.index(old["fpga"]) if old and old.get("fpga") in names else 0
        fpga = names[ui.choose("Which FPGA is the accelerator for?",
                               [(FPGA_NAMES.get(n, n), "") for n in names], default,
                               notes=["the area is measured with Yosys for this family"])]

    # prepare
    if prepare_it:
        from . import prepare
        ui.step("prepare", "run", "choosing the fraction bits")
        folder.mkdir(parents=True, exist_ok=True)
        got = prepare.prepare(folder, str(model), weights and str(weights), str(data), say=ui.say)
        ui.step("prepare", "done", "FW = %s, FA = %d: %s, against floating point"
                % (prepare.fw_text(got["fw"]), got["fa"], prepare.error_text(got["task"], got["error"])))
    else:
        ui.step("prepare", "done", "kept %s" % NETWORK)

    # explore
    fresh = old is not None and old.get("fpga") == fpga and old.get("rede_fixa") == explore.digest(folder) \
        and any(r.get("front") for r in old["rows"])
    if fresh and not a.fresh:
        again = ui.choose("The last exploration (%s, %d targets) still holds for this network and FPGA."
                          % (ago(last.stat().st_mtime), len(old["rows"])),
                          [("use it", ""), ("explore again", "generate and synthesize every target")], 0) == 1
    else:
        again = True
    if again:
        ui.step("explore", "run", "targets generated and synthesized")
        # its last line points to siena init --pick, which this command does in the next step
        data = explore.explore(folder, fpga=fpga, say=lambda line: line.startswith("next ") or ui.say(line),
                               progress=ui.progress)
    else:
        data = old
    rows = data["rows"]
    marked = [r for r in rows if r.get("front")]
    if not marked:
        raise SienaError("no target could be measured: see %s" % mostra(last.parent / explore.TABLE))
    ui.step("explore", "done", "%d targets, %d worth choosing%s" % (len(rows), len(marked),
                                                                   "" if again else ", from the last exploration"))

    # choose
    ui.step("choose", "run")
    pick = choose_target(ui, data, a.prefer or "balanced")
    row = rows[pick]
    target = folder / FILE
    written = [config.template(folder, arch, FILE) for arch in config.ARCHITECTURES] + explore.templates(folder, FILE)
    text = config.template(folder, row["architecture"], FILE, row["keys"], data["fpga"], explore.note(pick + 1, row))
    if target.exists() and not config.untouched(target.read_text(encoding="utf-8"), written + [text]):
        if ui.choose("%s was changed by hand. Where does the target go?" % FILE,
                     [("%s, next to it" % OTHER, "%s stays as it is" % FILE), ("%s, written over" % FILE, "")], 0) == 0:
            target = folder / OTHER
            text = config.template(folder, row["architecture"], OTHER, row["keys"], data["fpga"],
                                   explore.note(pick + 1, row))
    target.write_text(text, encoding="utf-8")
    explore.discard(folder)              # the other targets are only numbers in explore.json from here on
    ui.step("choose", "done", "%s (%s), written in %s" % (describe(row)[0], row["target"], target.name))

    # generate, test, measure
    from . import cli
    cfg = config.load(target)
    ui.step("generate", "run", "writing the Verilog")
    m = flow.generate(cfg, False)
    made = captured(cli.show_generated, m)
    ui.step("generate", "done", made[0])
    ui.step("test", "run", "simulating against the reference model")
    m = flow.test(cfg.output)
    tested = captured(cli.show_test, m)
    report = cfg.output / flow.REPORT
    summary = dict(ok=True, output=cfg.output.as_posix(), report=report.as_posix(), config=target.resolve().as_posix())
    if m["test"]["status"] != "PASS":
        ui.step("test", "fail", tested[0])
        summary.update(ok=False, error="the test did not pass", lines=[("test", t) for t in tested] +
                       [("report", mostra(report))])
        return summary
    ui.step("test", "done", tested[0])
    ui.step("measure", "run", "synthesizing with Yosys")
    m = flow.measure(cfg.output)
    measured = captured(cli.show_measure, m)
    if "error" in m["measure"]:
        ui.step("measure", "fail", measured[0])
        summary.update(ok=False, error=m["measure"]["error"], lines=[("report", mostra(report))])
        return summary
    ui.step("measure", "done", measured[0])
    again = mostra(target) if target.name != FILE else mostra(folder)
    helpers = m.get("interface", {}).get("helpers") or []
    summary["lines"] = [("Verilog", mostra(cfg.output) + "/"),
                        ("connect", "%s, section \"How to connect\"" % mostra(report))]
    if helpers:
        summary["lines"].append(("numbers", "%s, in the same folder, convert them" % " and ".join(helpers)))
    summary["lines"].append(("again", "siena run %s" % again))
    return summary


def start(a):
    folder = pathlib.Path(a.folder)
    if a.json:
        ui = Json()
    elif a.plain or not Term.usable():
        ui = Plain()
    else:
        ui = Screen(folder)
    with ui:
        try:
            summary = run(a, ui, folder)
        except SienaError as e:
            ui.note("failed: %s" % e)
            ui.write_log(folder)
            return ui.failed(str(e))
        except KeyboardInterrupt:
            ui.stopped()
            ui.note("stopped with Ctrl+C")
            ui.write_log(folder)
            return 130
        log = ui.write_log(folder)
        if log:
            summary.setdefault("lines", []).append(("log", mostra(log)))
            summary["log"] = log.resolve().as_posix()
        ui.finish(summary)
        return 0 if summary["ok"] else 1
