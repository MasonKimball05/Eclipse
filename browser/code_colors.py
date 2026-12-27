# Code in color: comments, strings, numbers and the words a language keeps for itself. Told by its file's ending, with rules
# simple enough to be right most of the time (it's to read by: nothing depends on it). An ending it doesn't know has none.

import re

_C = "break case const continue default do else enum extern false for goto if inline return sizeof static struct switch true typedef union void while"
_CPP = _C + " auto bool catch class delete explicit friend namespace new nullptr operator override private protected public template this throw try using virtual"
_JS = ("async await break case catch class const continue debugger default delete do else export extends false finally for from function get if import in "
       "instanceof let new null of return set static super switch this throw true try typeof undefined var void while yield")
_TS = _JS + " abstract any as declare enum implements interface keyof namespace never private protected public readonly type unknown"
_WORDS = {
    "Python": "False None True and as assert async await break case class continue def del elif else except finally for from global if import in is lambda "
              "match nonlocal not or pass raise return self try while with yield",
    "JavaScript": _JS, "TypeScript": _TS, "Vue": _TS, "C": _C, "C++": _CPP,
    "Objective-C": _C + " BOOL NO YES id nil self super", "C#": _CPP + " async await base foreach get in interface internal is null out params readonly ref sealed set string var where yield",
    "Java": "abstract boolean break case catch class continue default do double else enum extends false final finally float for if implements import instanceof "
            "int interface long new null package private protected public return static super switch this throw throws true try var void while",
    "Kotlin": "as break by class companion continue data do else false for fun if import in interface is null object open override package private return "
              "sealed super suspend this throw true try val var when while",
    "Swift": "actor any as associatedtype async await break case catch class continue default defer do else enum extension false fileprivate for func guard if "
             "import in init inout internal is let mutating nil private protocol public repeat rethrows return self some static struct super switch throw "
             "throws true try typealias var weak where while",
    "Go": "break case chan const continue default defer else fallthrough false for func go goto if import interface map nil package range return select struct "
          "switch true type var",
    "Rust": "Self as async await break const continue crate dyn else enum extern false fn for if impl in let loop match mod move mut pub ref return self static "
            "struct super trait true type unsafe use where while",
    "Ruby": "and begin break case class def do else elsif end ensure false for if in module next nil not or redo rescue retry return self super then true "
            "unless until when while yield",
    "PHP": "abstract array as break case catch class const continue default do echo else elseif extends false final fn for foreach function if implements "
           "interface match namespace new null private protected public return static switch this throw true try use while",
    "Shell": "case do done elif else esac export fi for function if in local return then until while",
    "SQL": "all and as asc between by case create delete desc distinct drop else end exists from group having in index inner insert into is join key left like "
           "limit not null on or order outer primary select set table then union update values view when where with",
    "R": "FALSE NA NULL TRUE break else for function if in next repeat return while",
    "Julia": "begin break const do else elseif end false for function if import let module nothing return struct true try using while",
    "Lua": "and break do else elseif end false for function if in local nil not or repeat return then true until while",
    "Scala": "abstract case catch class def do else extends false final finally for given if implicit import lazy match new null object override package private "
             "protected return sealed super this throw trait true try type val var while with yield",
    "Dart": _JS + " abstract bool double dynamic enum final int late mixin required String", "Haskell": "case class data deriving do else if import in instance let module newtype of then type where",
    "Elixir": "alias case cond def defmodule defp do else end false fn for if import nil quote raise receive require rescue true unless use when with",
    "Perl": "elsif else for foreach if last my next our package return sub unless until use while", "JSON": "false null true", "YAML": "false null true", "TOML": "false true",
    "CSS": "", "LaTeX": "", "Jupyter Notebook": "false null true"}
_HASH = {"Python", "Shell", "Ruby", "R", "Julia", "YAML", "TOML", "Perl", "Elixir"}
_DASHES = {"SQL", "Lua", "Haskell"}
_BLOCKS = {**dict.fromkeys(("C", "C++", "C#", "Objective-C", "Java", "Kotlin", "Swift", "JavaScript", "TypeScript", "Vue", "Go", "Rust", "PHP", "Scala",
                            "Dart", "CSS", "SQL"), [("/*", "*/", "comment")]), "Python": [('"""', '"""', "string"), ("'''", "'''", "string")]}
_BACKTICKS = {"JavaScript", "TypeScript", "Vue", "Go"}


def rules(language) -> re.Pattern | None:
    """What to look for on a line, in one go (so a # in a string isn't a comment, nor a quote in a comment a string)."""
    if language not in _WORDS:
        return None
    ends = "#" if language in _HASH else "--" if language in _DASHES else "%" if language == "LaTeX" else "" if language in ("JSON", "CSS", "Jupyter Notebook") \
        else "(?://|#)" if language == "PHP" else "//"
    # (the shell's $# and ${x#y} aren't comments: one starts a word)
    comment = rf"(?P<comment>{'(?<![^ ;(])' if language == 'Shell' else ''}{ends}.*)|" if ends else ""
    opens = "|".join(re.escape(o) for o, _c, _k in _BLOCKS.get(language, ()))
    single = "" if language in ("JSON", "Jupyter Notebook") else r"|'(?:[^'\\\n]|\\.)'" if language in ("Rust", "C", "C++", "Java", "Haskell", "Scala") else r"|'(?:[^'\\\n]|\\.)*'"
    ticks = "|`[^`]*`" if language in _BACKTICKS else ""
    words = "|".join(sorted(_WORDS[language].split(), key=len, reverse=True))
    return re.compile((rf"(?P<block>{opens})|" if opens else "") + comment + rf"(?P<string>\"(?:[^\"\\\n]|\\.)*\"{single}{ticks})"
                      r"|(?P<number>(?<![\w.])(?:0[xX][0-9a-fA-F_]+|\d[\d_]*(?:\.\d+)?(?:[eE][+-]?\d+)?)\b)"
                      + (rf"|(?P<word>(?<![\w$@.])(?:{words})\b)" if words else ""), re.IGNORECASE if language == "SQL" else 0)


LIGHT = {"comment": "#6e7781", "string": "#0a6b3d", "number": "#8a4600", "word": "#8a2be2"}
DARK = {"comment": "#9a9aa6", "string": "#8fd6a4", "number": "#f0b37e", "word": "#c5a3ff"}


def spans(text, language, inside=-1) -> tuple[list[tuple[int, int, str]], int]:
    """([(where, how long, what)] on this line, which block it ends inside of: -1 for none)."""
    look, blocks, out, at = rules_for(language), _BLOCKS.get(language, ()), [], 0
    if look is None:
        return [], -1
    while at <= len(text):
        if inside >= 0:
            _open, close, kind = blocks[inside]
            end = text.find(close, at)
            stop = len(text) if end < 0 else end + len(close)
            out.append((at, stop - at, kind))
            if end < 0:
                return out, inside
            at, inside = stop, -1
        found = look.search(text, at)
        if found is None:
            break
        kind = found.lastgroup
        if kind == "block":
            inside = next(i for i, b in enumerate(blocks) if b[0] == found[0])
            out.append((found.start(), len(found[0]), blocks[inside][2]))
        else:
            out.append((found.start(), len(found[0]), kind))
        at = found.end()
    return out, inside


_RULES = {}


def rules_for(language):
    if language not in _RULES:
        _RULES[language] = rules(language)
    return _RULES[language]
