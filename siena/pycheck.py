"""Whether a PyTorch model file trains the network when it runs.

siena prepare runs MODEL.py to build the network: the weights file does not hold the architecture,
which is the code of forward. A file that trains at its top level, and not under
`if __name__ == "__main__":`, trains again then: slowly, and often failing, since its data are not
where it runs. This module reads the file without running it (with ast) and says where the training
would start, so that siena start can ask first and siena prepare can warn.

A statement trains when it calls .backward() or .fit(), or a function of the same file that does, at
any depth (main() that calls train() that calls loss.backward()). Only statements at the top level of
the file count, out of `if __name__ == "__main__":`: the bodies of functions and classes run only when
called. Only the standard library.
"""
import ast
import pathlib

TRAINS = ("backward", "fit")       # loss.backward() in PyTorch; trainer.fit() in Lightning, model.fit() in Keras


def calls(node):
    """the names a piece of code calls: f(...) gives f, a.b.f(...) gives f"""
    out = set()
    for n in ast.walk(node):
        if isinstance(n, ast.Call):
            f = n.func
            if isinstance(f, ast.Attribute):
                out.add(f.attr)
            elif isinstance(f, ast.Name):
                out.add(f.id)
    return out


def is_main_guard(stmt):
    """if __name__ == "__main__": (either side of the ==)"""
    if not isinstance(stmt, ast.If) or not isinstance(stmt.test, ast.Compare) or len(stmt.test.ops) != 1:
        return False
    sides = [stmt.test.left] + stmt.test.comparators
    names = [s for s in sides if isinstance(s, ast.Name) and s.id == "__name__"]
    texts = [s for s in sides if isinstance(s, ast.Constant) and s.value == "__main__"]
    return isinstance(stmt.test.ops[0], ast.Eq) and len(names) == 1 and len(texts) == 1


def training_at_top(path):
    """(line, text) of the first top-level statement that trains, or None; None too when the file cannot
    be read or parsed (running it will say what is wrong)"""
    try:
        source = pathlib.Path(path).read_text(encoding="utf-8", errors="replace")
        tree = ast.parse(source)
    except (OSError, SyntaxError, ValueError):
        return None
    defs = {s.name: calls(s) for s in tree.body if isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef))}
    trainers = set()
    while True:                                   # a function trains if it trains or calls one that does
        more = {name for name, called in defs.items()
                if name not in trainers and called & (set(TRAINS) | trainers)}
        if not more:
            break
        trainers |= more
    lines = source.splitlines()
    for stmt in tree.body:
        if isinstance(stmt, (ast.Import, ast.ImportFrom, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) \
                or is_main_guard(stmt):
            continue
        if calls(stmt) & (set(TRAINS) | trainers):
            return stmt.lineno, lines[stmt.lineno - 1].strip()
    return None
