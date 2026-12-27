"""Every name a function uses is there to be used: made in it, in its file, or taken in at the top. One that isn't shows
only when that line runs, which can be a page of Settings nobody's opened yet (code moved between files, mostly)."""
import ast
import builtins
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FINE = set(dir(builtins)) | {"__file__", "__class__", "__name__"}
# Made only on Windows, inside an `if` that names it another way
KNOWN = {("windows_vault.py", "_CREDENTIAL")}


def _imported(nodes):
    return {(a.asname or a.name).split(".")[0] for n in nodes if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names}


def _made(node):
    """The names made anywhere in a piece of code."""
    all_ = list(ast.walk(node))
    return (_imported(all_) | {n.arg for n in all_ if isinstance(n, ast.arg)}
            | {n.id for n in all_ if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load)}
            | {n.name for n in all_ if isinstance(n, (ast.FunctionDef, ast.ClassDef, ast.ExceptHandler, ast.MatchAs, ast.MatchStar))
               and n.name} | {n.rest for n in all_ if isinstance(n, ast.MatchMapping) and n.rest})


def _of_the_file(tree):
    made = set()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            made.add(node.name)
        else:
            made |= _made(node)
    return made | {name for n in ast.walk(tree) if isinstance(n, ast.Global) for name in n.names}


def missing(source: str) -> list[tuple[int, str]]:
    tree = ast.parse(source)
    known, out = FINE | _of_the_file(tree), []
    for top in tree.body:
        for function in top.body if isinstance(top, ast.ClassDef) else [top]:
            if isinstance(function, ast.FunctionDef):
                here = known | _made(function)
                # (a default or a decorator is worked out in the class, and can use the class's own names)
                early = {id(n) for part in (function.args, *function.decorator_list) for n in ast.walk(part)}
                in_class = _of_the_file(top) if isinstance(top, ast.ClassDef) else set()
                out += [(n.lineno, n.id) for n in ast.walk(function) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)
                        and n.id not in here and not (id(n) in early and n.id in in_class)]
    return out


def test_every_name_used_is_there():
    wrong = [f"{path.name}:{line} {name}" for folder in ("browser", "tools") for path in (ROOT / folder).rglob("*.py")
             for line, name in missing(path.read_text(encoding="utf-8")) if (path.name, name) not in KNOWN]
    assert not wrong


def test_it_would_say():
    assert missing("import os\ndef f(a):\n    from x import y\n    return os, a, y, z") == [(4, "z")]
