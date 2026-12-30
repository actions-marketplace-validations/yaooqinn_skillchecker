"""Parse a file into its lines and its YAML frontmatter, with the file line of every key; or,
for a JSON or TOML file, into its lines and its object."""
import json
import re
import sys
from bisect import bisect_left, bisect_right
from collections.abc import Callable, Hashable, Iterator
from dataclasses import dataclass, field
from itertools import islice
from typing import Any

import yaml

if sys.version_info >= (3, 11):
    import tomllib
else:  # Tomli, which tomllib was made from, is a dependency on Python 3.10 only
    import tomli as tomllib

KeyPath = tuple[Hashable, ...]  # mapping keys as built, and sequence item indexes
_MERGE, _VALUE = "tag:yaml.org,2002:merge", "tag:yaml.org,2002:value"

# Aliases let a few lines expand into a huge or endless tree; real frontmatter is far smaller.
MAX_NODES = 10_000
# Deeper nesting, in the text or through aliases, would exhaust Python's recursion limit.
MAX_DEPTH = 100
# The key paths of a TOML file's lines, each a tuple of its own, hold at most this many parts in
# all: a small file of deep arrays would otherwise take memory by its depth times its items.
MAX_PATH_PARTS = 1_000_000

# CR, LF and CRLF end a line, as in YAML 1.2, editors and CI annotations. str.splitlines()
# also splits on U+2028, NEL, form feed and others, which would move every later line.
_LINE_BREAK = re.compile(r"\r\n|\r|\n")


def split_lines(text: str) -> list[str]:
    lines = _LINE_BREAK.split(text)
    if lines[-1] == "":
        lines.pop()
    return lines


def line_numbers(text: str) -> Callable[[int], int]:
    """The 1-based line of the character at an index in `text`; finds the line breaks once."""
    ends = [match.end() for match in _LINE_BREAK.finditer(text)]
    return lambda index: bisect_right(ends, index) + 1


def position(text: str, index: int) -> tuple[int, int]:
    """The 1-based line and column of the character at an index in `text`."""
    ends = [match.end() for match in _LINE_BREAK.finditer(text)]
    above = bisect_right(ends, index)  # the lines that end at or before the index
    return above + 1, index - (ends[above - 1] if above else 0) + 1


@dataclass(frozen=True)
class Document:
    lines: list[str]
    frontmatter: dict  # {} when the file has no frontmatter or it does not parse; a JSON
    # file's object (parse_json)
    key_lines: dict[KeyPath, int] = field(default_factory=dict)
    error: tuple[str, int] | None = None  # (message, line) when the frontmatter is invalid
    # Repeats of a mapping key (PyYAML keeps the last value silently): (key path, line).
    duplicate_keys: tuple[tuple[KeyPath, int], ...] = ()
    present: bool = False  # line 1 is '---' (after an optional UTF-8 BOM)
    unclosed: bool = False  # present, but no closing '---'
    body_line: int = 1  # first line after the frontmatter (1 when there is none)
    # The parser's own message when `error` shows another: it may quote the file, so it only
    # tells findings apart (see model.Unmasked) and is never shown.
    error_text: str | None = None
    text: bool = True  # False for bytes that are not UTF-8 text, which have no lines

    def line_of(self, path: tuple) -> int:
        """Line of the key at `path`, else of its nearest parent key, else line 1 (the '---')."""
        keys = tuple(path)
        while keys:
            if keys in self.key_lines:
                return self.key_lines[keys]
            keys = keys[:-1]
        return 1


class Unwalkable(ValueError):
    """The node graph has a cycle, or exceeds MAX_NODES or MAX_DEPTH; `line` is the file line."""

    def __init__(self, message: str, line: int):
        super().__init__(message)
        self.line = line


def key_lines(node: yaml.Node | None, line_of: Callable[[yaml.Mark], int],
              repeats: list[tuple[KeyPath, int]] | None = None,
              key_of: Callable[[yaml.Node], Hashable] = lambda k: k.value) -> dict[KeyPath, int]:
    """Map each mapping key and sequence item index under `node` to its file line,
    `line_of(mark)`. `key_of` builds a key from its node, as the loader does, so the paths
    match the built value. A key seen twice in one mapping maps to its last line, the value
    YAML keeps; `repeats` collects every occurrence after the first, once, where the mapping
    is written rather than where an alias reuses it. The keys of a mapping merged with a '<<'
    merge key (tag:yaml.org,2002:merge) are keys of the mapping it is merged into; a quoted
    '<<' is an ordinary key. Which merged value wins differs between PyYAML versions, so the
    lines of merged keys are only right on nodes PyYAML has built: building replaces each '<<'
    with the pairs it keeps. Raises Unwalkable on a cycle, an alias bomb or too deep a
    nesting."""
    out: dict[KeyPath, int] = {}
    count = 0

    def walk(n: yaml.Node, path: KeyPath, ancestors: frozenset[int], at: int, report: bool) -> None:
        # `at`: file line of the key or item that leads to `n`. `report`: `n` is written here,
        # not reached through an alias (an alias node starts where its anchor is written).
        nonlocal count
        count += 1
        if count > MAX_NODES:
            raise Unwalkable(f"frontmatter expands to over {MAX_NODES:,} nodes through aliases", at)
        if id(n) in ancestors:
            raise Unwalkable("frontmatter has a recursive alias", at)
        if len(ancestors) > MAX_DEPTH:  # a merged mapping nests without extending the path
            raise Unwalkable(f"frontmatter nests deeper than {MAX_DEPTH} levels", at)
        inside = ancestors | {id(n)}
        if isinstance(n, yaml.MappingNode):
            merges = [(k, v) for k, v in n.value if k.tag == _MERGE]
            for k, v in merges:
                for merged in v.value if isinstance(v, yaml.SequenceNode) else [v]:
                    walk(merged, path, inside, line_of(k.start_mark),
                         report and merged.start_mark.index > k.start_mark.index)
            if report:
                repeats.extend((path + ("<<",), line_of(k.start_mark)) for k, _ in merges[1:])
            pairs = [(key_of(k), k, v) for k, v in n.value if k.tag != _MERGE]
            kept = {name: v for name, _, v in pairs}
            seen: set[Hashable] = set()
            for name, k, v in pairs:
                key, line = path + (name,), line_of(k.start_mark)
                if name in seen and report:
                    repeats.append((key, line))
                seen.add(name)
                if kept[name] is v:
                    out[key] = line
                    walk(v, key, inside, line, report and v.start_mark.index > k.start_mark.index)
        elif isinstance(n, yaml.SequenceNode):
            end = n.start_mark.index  # where the last item written here ends
            for i, item in enumerate(n.value):
                here = item.start_mark.index >= end
                if here:
                    end = item.end_mark.index
                line = line_of(item.start_mark)
                out[path + (i,)] = line
                walk(item, path + (i,), inside, line, report and here)

    if node is not None:
        walk(node, (), frozenset(), line_of(node.start_mark), repeats is not None)
    return out


def _built_key(loader: yaml.BaseLoader, node: yaml.Node) -> Hashable:
    """A mapping key as `loader` builds it: 1 and true are not '1' and 'true' to PyYAML."""
    if isinstance(node, yaml.ScalarNode):
        if node.tag == _VALUE:  # resolved while the mapping is built, not as a value
            return node.value
        key = loader.construct_object(node)
        if isinstance(key, Hashable):  # a tag can build a list from a scalar: !!seq abc
            return key
    raise yaml.constructor.ConstructorError(None, None, "found unhashable key", node.start_mark)


class _Bounded:
    _depth = 0

    def compose_node(self, parent, index):
        # PyYAML composes nested nodes recursively; stop before Python's recursion limit.
        self._depth += 1
        try:
            if self._depth > MAX_DEPTH:
                raise yaml.composer.ComposerError(
                    None, None, f"nesting deeper than {MAX_DEPTH} levels",
                    self.peek_event().start_mark)
            return super().compose_node(parent, index)
        finally:
            self._depth -= 1

    def construct_object(self, node, deep=False):
        # Valid YAML can still fail to build (2024-02-31 as a date): report it with its mark.
        # PyYAML raises a LookupError or an AttributeError for some tagged values (!!bool x,
        # !!int 0x, !!timestamp x).
        try:
            return super().construct_object(node, deep)
        except yaml.YAMLError:
            raise
        except (ValueError, OverflowError, LookupError, AttributeError) as exc:
            raise yaml.constructor.ConstructorError(None, None, str(exc), node.start_mark) from exc

    def fetch_more_tokens(self):
        # The scanner converts some text with chr() or int() before any node is built: an
        # escape past U+10FFFF ("\U00110000") raises a ValueError, or an OverflowError past
        # 0x7FFFFFFF on Python 3.10, and a %YAML version number past Python's digit limit a
        # ValueError. Report each as the scanner reports a bad escape, where it stopped.
        try:
            return super().fetch_more_tokens()
        except (ValueError, OverflowError):
            raise yaml.scanner.ScannerError(
                None, None, "found a value the scanner cannot convert", self.get_mark()) from None


class _WrittenInt(int):
    """An int with more decimal digits than Python prints (sys.get_int_max_str_digits), such as
    a long 0x... scalar: it prints as written, so a finding or a schema message can name it."""

    text: str

    def __repr__(self) -> str:
        return self.text

    __str__ = __repr__


class _PyYAMLLoader(_Bounded, yaml.SafeLoader):
    """YAML 1.1 types, as PyYAML's safe_load builds them."""

    empty_value = None  # of a document without a node, as safe_load returns it

    def construct_yaml_int(self, node):
        value = super().construct_yaml_int(node)
        try:
            str(value)
        except ValueError:
            value = _WrittenInt(value)
            value.text = self.construct_scalar(node)  # node may be a mapping with a "=" entry
        return value


_PyYAMLLoader.add_constructor("tag:yaml.org,2002:int", _PyYAMLLoader.construct_yaml_int)


class _StrictYAMLLoader(_Bounded, yaml.BaseLoader):
    """A schema-less strictyaml 1.7.3 load: every scalar a string, and flow style, anchors,
    aliases, tags and sibling mappings indented differently are errors. A plain '<<' key is a
    merge key, as in the YAML parser strictyaml ships."""

    # strictyaml.load returns the text itself, a string, for a document without a node.
    empty_value = ""
    _root: yaml.Node | None = None

    def construct_document(self, node):
        self._root = node
        return super().construct_document(node)

    def construct_mapping(self, node, deep=False):
        own = [(k, v) for k, v in node.value if k.tag != _MERGE]
        merged = [m for k, v in node.value if k.tag == _MERGE
                  for m in (v.value if isinstance(v, yaml.SequenceNode) else [v])]
        for m in merged:
            if not isinstance(m, yaml.MappingNode):
                raise yaml.constructor.ConstructorError(
                    None, None, "strictyaml merges only a mapping or a list of mappings ('<<')",
                    m.start_mark)
            self.construct_object(m)  # replaces the '<<' entries of m with what m keeps
        # The values of one mapping that are mappings must start in the same column; what a
        # '<<' merges is not compared.
        mappings = [v for _, v in own if isinstance(v, yaml.MappingNode)]
        for v in mappings:
            if v.start_mark.column != mappings[0].start_mark.column:
                raise yaml.constructor.ConstructorError(
                    None, None, "strictyaml does not allow sibling mappings indented differently",
                    v.start_mark)
        # strictyaml builds the root mapping, then what it merges, so the root merges nothing.
        # Any other mapping keeps its own keys, then those of the first mapping merged. As
        # PyYAML's flatten_mapping, replace the '<<' entries with the pairs kept, last wins.
        node.value = ([] if node is self._root
                      else [pair for m in reversed(merged) for pair in m.value]) + own
        return super().construct_mapping(node, deep)

    def forward(self, length=1):
        # As the YAML 1.2 reader strictyaml ships (ruamel/reader.py Reader.forward): NEL, U+2028
        # and U+2029 do not start a line, so the scanner reads what follows them as the same
        # line. Otherwise PyYAML's Reader.forward.
        if self.pointer + length + 1 >= len(self.buffer):
            self.update(length + 1)
        while length:
            ch = self.buffer[self.pointer]
            self.pointer += 1
            self.index += 1
            if ch == "\n" or (ch == "\r" and self.buffer[self.pointer] != "\n"):
                self.line += 1
                self.column = 0
            elif ch != "\ufeff":
                self.column += 1
            length -= 1

    def parse_block_mapping_key(self):
        # As ruamel/parser.py parse_block_mapping_key: unless the document says %YAML 1.1, a
        # ':' where a key should be has an empty key.
        if self.yaml_version != (1, 1) and self.check_token(yaml.ValueToken):
            self.state = self.parse_block_mapping_value
            return self.process_empty_scalar(self.peek_token().start_mark)
        return super().parse_block_mapping_key()

    def parse_document_end(self):
        # As the parser strictyaml ships (ruamel/parser.py parse_document_end): unless the
        # document says %YAML 1.1, a document end marker '...' after another starts a document.
        event = super().parse_document_end()
        if self.yaml_version != (1, 1):
            self.state = self.parse_implicit_document_start
        return event

    def compose_node(self, parent, index):
        event = self.peek_event()
        problem = ("an alias" if isinstance(event, yaml.AliasEvent)
                   else "an anchor" if event.anchor is not None
                   else "a tag" if getattr(event, "tag", None) is not None
                   else "flow style ({...} or [...])" if getattr(event, "flow_style", False)
                   else None)
        if problem:
            raise yaml.composer.ComposerError(None, None, f"strictyaml does not allow {problem}",
                                              event.start_mark)
        return super().compose_node(parent, index)


_StrictYAMLLoader.add_implicit_resolver(_MERGE, re.compile(r"^(?:<<)$"), ["<"])


@dataclass(frozen=True)
class TaggedScalar:
    """A plain '<<' that is not a key, as strictyaml builds it: its tag has no constructor, so
    the value is a ruamel TaggedScalar, not a string (ruamel/constructor.py
    construct_undefined)."""
    value: str


_StrictYAMLLoader.add_constructor(_MERGE, lambda loader, node: TaggedScalar(node.value))


class _TextScalarLoader(_Bounded, yaml.BaseLoader):
    """Every scalar its text, tags ignored, as VS Code's YAML parser keeps the text of a scalar
    (https://github.com/microsoft/vscode/blob/a0a27bd31de88356f7d2987455c630a646d66462/src/vs/base/common/yaml.ts#L123-L125)."""

    # VS Code reads a header without a node as one with no fields
    # (https://github.com/microsoft/vscode/blob/a0a27bd31de88356f7d2987455c630a646d66462/src/vs/workbench/contrib/chat/common/promptSyntax/promptFileParser.ts#L139).
    empty_value = None


# A host profile's or kind's `yaml`: the parser whose behaviour its rules follow.
PARSERS = {"pyyaml": _PyYAMLLoader, "strictyaml": _StrictYAMLLoader, "text": _TextScalarLoader}


def _load(block: str, parser: str) -> tuple[object, dict[KeyPath, int], list[tuple[KeyPath, int]]]:
    """(value, key lines, repeated keys). Repeats come from the nodes as written, lines from
    the nodes as built, where each '<<' merge key is replaced with the pairs PyYAML keeps."""
    loader = PARSERS[parser](block)
    line_in_block = line_numbers(block)  # counting from the start for each mark is quadratic

    def line_of(mark: yaml.Mark) -> int:
        return line_in_block(mark.index) + 1  # the block starts on file line 2

    def key_of(key: yaml.Node) -> Hashable:
        return _built_key(loader, key)

    try:
        node = loader.get_single_node()
        repeats: list[tuple[KeyPath, int]] = []
        # Raises before any value is built if the graph has a cycle or an alias bomb.
        key_lines(node, line_of, repeats, key_of)
        value = loader.construct_document(node) if node is not None else loader.empty_value
        return value, key_lines(node, line_of, key_of=key_of), repeats
    finally:
        loader.dispose()


def _file_line(block: str, index: int) -> int:
    """File line of a character in the YAML block, which starts on file line 2. From the
    index, not the mark's line: PyYAML also counts U+2028, U+2029 and NEL as line breaks."""
    return block.count("\n", 0, index) + 2


def _error_at(exc: Exception, block: str) -> tuple[int, int | None]:
    """The file line and 1-based column of a parse error; no column when it has no mark."""
    if isinstance(exc, Unwalkable):
        return exc.line, None
    mark = getattr(exc, "problem_mark", None) or getattr(exc, "context_mark", None)
    index = mark.index if mark is not None else getattr(exc, "position", None)
    if index is None:
        return 1, None
    return _file_line(block, index), index - block.rfind("\n", 0, index)


# The parse errors a finding quotes: each PyYAML and Python message that holds no text of the
# file but one character (%c), a token (%t) or node (%n) kind, a number (%d) or a character
# code (%x), and the ones this module raises. Any other message may quote the file, an alias,
# a tag or a value, in full or cut short, so a finding shows only where the error is.
_SLOTS = {"%c": r"""(?:'[^'\\]'|"'"|'\\(?:[\\tnr]|x[0-9a-f]{2}|u[0-9a-f]{4}|U[0-9a-f]{8})')""",
          "%t": "(?:" + "|".join(re.escape(repr(t.id)) for t in yaml.tokens.Token.__subclasses__())
                + ")",
          "%n": "(?:scalar|sequence|mapping)", "%d": "[0-9]+", "%x": "[0-9a-f]{4,}"}
_SAFE_ERRORS = [
    "could not find expected ':'", "sequence entries are not allowed here",
    "mapping keys are not allowed here", "mapping values are not allowed here",
    "found character %c that cannot start any token", "found unknown escape character %c",
    "expected alphabetic or numeric character, but found %c",
    "expected a digit or '.', but found %c", "expected a digit or ' ', but found %c",
    "expected a digit, but found %c", "expected ' ', but found %c", "expected '>', but found %c",
    "expected a comment or a line break, but found %c", "expected '!', but found %c",
    "expected chomping or indentation indicators, but found %c", "expected URI, but found %c",
    "expected indentation indicator in the range 1-9, but found 0",
    "expected escape sequence of %d hexadecimal numbers, but found %c",
    "expected URI escape sequence of 2 hexadecimal numbers, but found %c",
    "found unexpected end of stream", "found unexpected document separator",
    "found duplicate YAML directive", "found incompatible YAML document (version 1.* is required)",
    "expected '<document start>', but found %t", "expected the node content, but found %t",
    "expected <block end>, but found %t", "expected ',' or ']', but got %t",
    "expected ',' or '}', but got %t", "but found another document", "second occurrence",
    "expected a %n node, but found %n", "found unhashable key",
    "found unconstructable recursive node",
    "expected a mapping for merging, but found %n",
    "expected a mapping or list of mappings for merging, but found %n",
    "unacceptable character #x%x: special characters are not allowed\n"
    '  in "<unicode string>", position %d',
    f"nesting deeper than {MAX_DEPTH} levels", "strictyaml does not allow an alias",
    "strictyaml does not allow an anchor", "strictyaml does not allow a tag",
    "strictyaml does not allow flow style ({...} or [...])",
    "strictyaml does not allow sibling mappings indented differently",
    "strictyaml merges only a mapping or a list of mappings ('<<')",
]
_SAFE_ERROR = re.compile("|".join(
    "".join(_SLOTS.get(part, re.escape(part)) for part in re.split("(%[ctndx])", shape))
    for shape in _SAFE_ERRORS))


def _shown_error(exc: Exception, block: str) -> tuple[str, int, str]:
    """(the message a finding shows, file line, the parser's own message)."""
    problem = getattr(exc, "problem", None) or str(exc)
    line, column = _error_at(exc, block)
    if isinstance(exc, Unwalkable) or _SAFE_ERROR.fullmatch(problem):
        return problem, line, problem
    at = f"line {line}, column {column}" if column is not None else f"line {line}"
    return f"YAML error at {at}", line, problem


# What JavaScript's String.prototype.trim and parseInt skip as white space.
JS_SPACE = ("\t\n\v\f\r \u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008"
            "\u2009\u200a\u2028\u2029\u202f\u205f\u3000\ufeff")

# The kinds of token of VS Code's YAML scanner.
(_SCALAR, _COLON, _DASH, _COMMA, _FLOW_START, _FLOW_END, _NEWLINE, _INDENT, _COMMENT, _DOC_START,
 _DOC_END) = range(11)
_ENDS = ("", " ", "\t", "\n", "\r")  # what may follow a '-' entry indicator, a ':' or '---'


@dataclass(frozen=True)
class _Token:
    kind: int
    start: int
    end: int
    plain: bool = False  # a scalar without quotes or a block indicator


def _js_hex(digits: str) -> bool:
    """JavaScript's parseInt(digits, 16) is a number: it reads a hex digit after any space, a
    sign and a '0x'."""
    rest = digits.lstrip(JS_SPACE)
    rest = rest[1:] if rest[:1] in ("+", "-") else rest
    rest = rest[2:] if rest[:2] in ("0x", "0X") else rest
    return rest[:1] != "" and rest[0] in "0123456789abcdefABCDEF"


def _escape_width(text: str, at: int) -> int:
    """The units of the escape that VS Code reads at the '\\' at `at` in a double-quoted
    scalar: '\\x', '\\u' or '\\U' and its 2, 4 or 8 units where JavaScript reads them as a
    number, any quote or '#' among them included, or else the '\\' and the unit after it."""
    width = {"x": 2, "u": 4, "U": 8}.get(text[at + 1:at + 2], 0)
    digits = text[at + 2:at + 2 + width]
    return 2 + width if width and len(digits) == width and _js_hex(digits) else 2


def _last_significant(tokens: list[_Token], before: int) -> int | None:
    """The index of the last token before `before` that is no line break, indent or comment."""
    return next((i for i in range(before - 1, -1, -1)
                 if tokens[i].kind not in (_NEWLINE, _COMMENT, _INDENT)), None)


def _utf16(text: str) -> str:
    """`text` as JavaScript indexes it: a character past U+FFFF as its two UTF-16 surrogates."""
    if not _ASTRAL.search(text):
        return text
    return "".join(chr(0xD800 + ((ord(c) - 0x10000) >> 10)) + chr(0xDC00 + (ord(c) & 0x3FF))
                   if c > "\uffff" else c for c in text)


_ASTRAL = re.compile("[\U00010000-\U0010ffff]")


class _VSCodeScanner:
    """The tokens of VS Code's YAML scanner (YamlScanner in
    https://github.com/microsoft/vscode/blob/a0a27bd31de88356f7d2987455c630a646d66462/src/vs/base/common/yaml.ts#L216-L945),
    where each starts and ends, without the values of the scalars, over `text` in UTF-16 units
    (_utf16). Its lines end at CR and LF only; it has no error: a directive line is skipped and
    any other text is a scalar."""

    def __init__(self, text: str):
        self.text, self.pos, self.tokens = text, 0, []
        self.flow, self.colon, self.documents = 0, False, 0
        self.directives: list[tuple[int, int]] = []  # (start, end) of each line it skips
        self.flowing: set[int] = set()  # the start of each of them in a flow collection
        self.starts = [0] + [m.end() for m in _LINE_BREAK.finditer(text)]  # of each line

    def scan(self) -> list[_Token]:
        while self.pos < len(self.text) and self.documents <= 1:
            self._line()
        return self.tokens

    def _emit(self, kind: int, start: int, end: int, **extra) -> None:
        self.tokens.append(_Token(kind, start, end, **extra))

    def _at(self, offset: int = 0) -> str:
        return self.text[self.pos + offset:self.pos + offset + 1]  # "" past the end

    def _line(self) -> None:  # scanLine
        self.colon = False
        start = self.pos
        while self._at() in (" ", "\t"):
            self.pos += 1
        if self.pos > start:
            self._emit(_INDENT, start, self.pos)
        if self._at() in ("", "\n", "\r"):
            self._newline()
            return
        marker = self.text[self.pos:self.pos + 3]
        if self.pos == start and marker in ("---", "...") and self._at(3) in _ENDS:
            self._emit(_DOC_START if marker == "---" else _DOC_END, self.pos, self.pos + 3)
            self.pos += 3
            self._content()
            self._newline()
            self.documents += marker == "---"
        elif self._at() == "#":
            self._comment()
            self._newline()
        elif self._at() == "%":  # a directive line
            self._to_line_end()
            self.directives.append((start, self.pos))
            if self.flow:
                self.flowing.add(start)
            self._newline()
        else:
            self._content()
            self._newline()

    def _content(self) -> None:  # scanLineContent
        while self._at() not in ("", "\n", "\r"):
            while self._at() in (" ", "\t"):
                self.pos += 1
            ch = self._at()
            if ch in ("", "\n", "\r"):
                break
            if ch == "#":
                self._comment()
                break
            if ch in ("{", "["):
                self.flow += 1
                self._single(_FLOW_START)
            elif ch in ("}", "]") and self.flow:
                self.flow -= 1
                self._single(_FLOW_END)
            elif ch == "," and self.flow:
                self._single(_COMMA)
            elif ch == "-" and self._at(1) in _ENDS:
                self._single(_DASH)
            elif ch == ":" and self._value_colon():
                self._single(_COLON)
                self.colon = self.colon or not self.flow
            elif ch == ":" and self.flow and self._after_json():
                self._single(_COLON)
            elif ch in ("'", '"'):
                self._quoted(ch)
            elif ch in ("|", ">") and not self.flow and self._block_header():
                self._block_scalar()
                break
            else:
                self._plain()

    def _single(self, kind: int) -> None:
        self._emit(kind, self.pos, self.pos + 1)
        self.pos += 1

    def _value_colon(self) -> bool:  # isBlockColon
        if self.colon and not self.flow:  # after the first ': ' of a line, one is text
            return False
        return self._at(1) in _ENDS or (self.flow > 0 and self._at(1) in (",", "}", "]"))

    def _after_json(self) -> bool:  # lastTokenIsJsonLike
        last = next((t for t in reversed(self.tokens)
                     if t.kind not in (_NEWLINE, _INDENT, _COMMENT)), None)
        return last is not None and ((last.kind == _SCALAR and not last.plain)
                                     or last.kind == _FLOW_END)

    def _quoted(self, quote: str) -> None:  # scanQuotedScalar
        start, self.pos = self.pos, self.pos + 1
        while self.pos < len(self.text):
            ch = self._at()
            if ch == quote and quote == "'" and self._at(1) == "'":
                self.pos += 2
            elif ch == quote:
                self.pos += 1
                break
            elif ch == "\\" and quote == '"' and self._at(1) in ("\n", "\r"):
                self.pos += 1
                self._consume_newline()
                while self._at() in (" ", "\t"):
                    self.pos += 1
            elif ch == "\\" and quote == '"':
                self.pos += _escape_width(self.text, self.pos)
            elif ch in ("\n", "\r"):
                self._consume_newline()
                while True:  # and every blank line after it
                    while self._at() in (" ", "\t"):
                        self.pos += 1
                    if not self._consume_newline():
                        break
            else:
                self.pos += 1
        self._emit(_SCALAR, start, self.pos)  # an unclosed one runs to the end

    def _plain(self) -> None:  # scanUnquotedScalar
        start = end = self.pos
        while self.pos < len(self.text):
            ch = self._at()
            if (ch in ("\n", "\r") or (self.flow and ch in (",", "}", "]", "{", "["))
                    or (ch == ":" and self._value_colon())
                    or (ch == "#" and self.pos > start and self.text[self.pos - 1] in (" ", "\t"))):
                break
            self.pos += 1
            if ch not in (" ", "\t"):
                end = self.pos
        self._emit(_SCALAR, start, end, plain=True)

    def _block_header(self) -> bool:  # isBlockScalarStart
        p = self.pos + 1
        while self.text[p:p + 1] in tuple("123456789+-"):
            p += 1
        while self.text[p:p + 1] in (" ", "\t"):
            p += 1
        return self.text[p:p + 1] in ("", "\n", "\r", "#")

    def _block_scalar(self) -> None:  # scanBlockScalar
        start, self.pos = self.pos, self.pos + 1
        explicit, chomping = 0, ""
        for _ in range(2):
            c = self._at()
            if c in tuple("123456789") and not explicit:
                explicit = int(c)
                self.pos += 1
            elif c in ("+", "-") and not chomping:
                chomping = c
                self.pos += 1
        while self._at() in (" ", "\t"):
            self.pos += 1
        if self._at() == "#":
            self._to_line_end()
        self._consume_newline()
        parent = self._parent_indent()
        content = parent + explicit if explicit else 0
        while self.pos < len(self.text):
            line_start = self.pos
            while self._at() == " ":
                self.pos += 1
            indent = self.pos - line_start
            if self._at() in ("", "\n", "\r"):
                self._consume_newline()
                continue
            if (not indent and self.text[self.pos:self.pos + 3] in ("---", "...")
                    and self._at(3) in _ENDS):
                self.pos = line_start
                break
            if not content:
                if indent <= parent:
                    self.pos = line_start
                    break
                content = indent
            if indent < content:
                self.pos = line_start
                break
            self._to_line_end()
            self._consume_newline()
        self._emit(_SCALAR, start, self.pos)

    def _parent_indent(self) -> int:  # getParentBlockIndent
        last = _last_significant(self.tokens, len(self.tokens))
        if last is None:
            return 0
        if self.tokens[last].kind == _COLON:
            key = _last_significant(self.tokens, last)
            return 0 if key is None else self._column(self.tokens[key].start)
        if self.tokens[last].kind == _DASH:
            return self._column(self.tokens[last].start)
        return -1 if self.tokens[last].kind == _DOC_START else 0

    def _column(self, offset: int) -> int:  # getColumnAt
        return offset - self.starts[bisect_right(self.starts, offset) - 1]

    def _comment(self) -> None:
        start = self.pos
        self._to_line_end()
        self._emit(_COMMENT, start, self.pos)

    def _to_line_end(self) -> None:
        while self._at() not in ("", "\n", "\r"):
            self.pos += 1

    def _newline(self) -> None:  # scanNewline
        start = self.pos
        if self._consume_newline():
            self._emit(_NEWLINE, start, self.pos)

    def _consume_newline(self) -> bool:
        width = 2 if self.text[self.pos:self.pos + 2] == "\r\n" else self._at() in ("\n", "\r")
        self.pos += width
        return bool(width)


def _load_without_directives(
        header: str) -> tuple[object, dict[KeyPath, int], list[tuple[KeyPath, int]]] | None:
    """What the text parser loads from `header`, the header's lines with their own line ends,
    once each directive line that VS Code's scanner skips is made blank (yaml.ts#L308-L315),
    for a header that YAML cannot load as written; None when it holds no such line, or does
    not load as a mapping without them either, so the error stays YAML's own."""
    units = _utf16(header)
    scanner = _VSCodeScanner(units)
    scanner.scan()
    if not scanner.directives:
        return None
    skipped = {bisect_right(scanner.starts, start) - 1 for start, _ in scanner.directives}
    lines = split_lines(header)
    block = "\n".join("" if i in skipped else line for i, line in enumerate(lines))
    try:
        loaded = _load(block, "text")
    except (yaml.YAMLError, Unwalkable):
        return None
    return loaded if loaded[0] is None or isinstance(loaded[0], dict) else None


_PROPERTIES = {yaml.AnchorToken: "an anchor", yaml.AliasToken: "an alias", yaml.TagToken: "a tag"}
# A character that PyYAML's reader refuses, which stops a scan before its first token; one
# half of a UTF-16 surrogate pair is one. It becomes U+FFFD, which no name holds either.
_UNREADABLE = re.compile("[^\t\n\r\x20-\x7e\x85\xa0-\ud7ff\ue000-\ufffd]")
_YAML_BREAKS = ("\r", "\n", "\x85", "\u2028", "\u2029")
# What a directive line that VS Code skips holds in the view: a tab or a break of YAML's own a
# space, and an indicator that starts a value, key, comment or flow node an 'x'.
_DIRECTIVE_TEXT = {**dict.fromkeys(("\t", "\x85", "\u2028", "\u2029"), " "),
                   **dict.fromkeys(":#,[]{}?", "x")}


def _yaml_view(header: str) -> tuple[str, list[tuple[int, int]], list[int]]:
    """`header` as PyYAML's scanner is to read it, the sorted (start, end) of each span where
    VS Code's scanner reads no text of a key or a value: a comment, a quoted or block scalar, a
    directive line, and what follows a second '---', and the sorted index of the second unit of
    each character past U+FFFF. All count UTF-16 units, as VS Code does.
    The view is the header as written, so YAML reads it as before, but where PyYAML would stop
    at an error that VS Code does not have or read on where VS Code does not: each escape in a
    double-quoted scalar becomes 'x', a character PyYAML's reader refuses U+FFFD, a line break
    other than CR or LF in a comment a space, and a directive line text, as YAML reads it
    within a plain, quoted or flow scalar that it reads on, or else as no token, from where it
    goes on at the next line: it is as written, but that each tab and line break of YAML's own
    in it is a space and each ':', '#', ',', '[', ']', '{', '}' and '?' an 'x', so that it
    starts no value, comment or flow node that would end a scalar. In a flow collection its
    '%' is an 'x' too, so that between two items YAML reads one more, of text; out of one, a
    '%' at the start of a line is a '#', a comment, as YAML would read a directive there,
    after which it reads no key."""
    units = _utf16(header)
    scanner = _VSCodeScanner(units)
    view, spans = list(units), []
    pairs = [i for i in range(1, len(units))
             if "\udc00" <= units[i] <= "\udfff" and "\ud800" <= units[i - 1] <= "\udbff"]
    for token in scanner.scan():
        if token.kind == _COMMENT:
            for i in range(token.start, token.end):
                if view[i] in _YAML_BREAKS:
                    view[i] = " "
        elif token.kind != _SCALAR or token.plain:
            continue
        elif units[token.start] == '"':
            i = token.start + 1
            while i < token.end - 1:  # an escape as VS Code reads it, but its line ends
                if units[i] == "\\":
                    width = _escape_width(units, i)
                    for j in range(i, min(i + width, token.end - 1)):
                        if units[j] not in ("\r", "\n"):
                            view[j] = "x"
                    i += width - 1
                i += 1
        spans.append((token.start, token.end))
    spans += scanner.directives + [(scanner.pos, len(units))]
    for start, end in scanner.directives:
        for i in range(start, end):
            if view[i] in _DIRECTIVE_TEXT:
                view[i] = _DIRECTIVE_TEXT[view[i]]
        at = units.index("%", start, end)
        if start in scanner.flowing:
            view[at] = "x"
        elif at == start:
            view[at] = "#"
    return _UNREADABLE.sub("\ufffd", "".join(view)), sorted(spans), pairs


class _MarkerScanner(_TextScalarLoader):
    """PyYAML's scanner over a header view (_yaml_view), which holds a character past U+FFFF
    as two UTF-16 units: it counts the length of a simple key in characters, as YAML does on
    the header as written."""

    pairs: list[int] = []  # the view's second units, as _yaml_view gives them

    def stale_possible_simple_keys(self) -> None:
        # yaml.scanner.Scanner's own, with its 1,024 counted in characters.
        for level in list(self.possible_simple_keys):
            key = self.possible_simple_keys[level]
            chars = self.index - key.index - (bisect_left(self.pairs, self.index)
                                              - bisect_right(self.pairs, key.index))
            if key.line != self.line or chars > 1024:
                if key.required:
                    raise yaml.scanner.ScannerError("while scanning a simple key", key.mark,
                                                    "could not find expected ':'",
                                                    self.get_mark())
                del self.possible_simple_keys[level]


def _yaml_markers(view: str, spans: list[tuple[int, int]],
                  pairs: list[int]) -> Iterator[tuple[int, str]]:
    """(index, "an anchor", "an alias" or "a tag") of each such token PyYAML's scanner reads in
    `view` outside the sorted `spans`, where `pairs` are the second units of the characters
    past U+FFFF. Where the scanner stops, at its error or past MAX_DEPTH open collections, a new
    one goes on from the next line."""
    starts = [span[0] for span in spans]

    def outside(index: int) -> bool:
        i = bisect_right(starts, index) - 1
        return i < 0 or index >= spans[i][1]

    buffer, start = view + "\0", 0
    while start < len(view):
        # Each scanner reads the one buffer from `start`, which begins a line, so a restart
        # copies no text. One after a stop reads as inside the header's mapping: a line at
        # column 0 goes on no scalar.
        scanner = _MarkerScanner("")
        scanner.pairs = pairs
        scanner.buffer, scanner.pointer, scanner.index = buffer, start, start
        if start:
            scanner.indents, scanner.indent = [-1], 0
        stop, retry = None, False
        try:
            while not scanner.check_token(yaml.StreamEndToken):
                # On a dedent the scanner queues one token per block level it ends and takes
                # each from the front of a list: past MAX_DEPTH levels that is too slow.
                if len(scanner.indents) + scanner.flow_level > MAX_DEPTH:
                    stop = scanner.get_mark().index
                    break
                token = scanner.get_token()
                if type(token) in _PROPERTIES and outside(token.start_mark.index):
                    yield token.start_mark.index, _PROPERTIES[type(token)]
        except yaml.YAMLError as exc:
            problem = getattr(exc, "problem_mark", None)
            context = getattr(exc, "context_mark", None)
            mark = problem or context
            stop = mark.index if mark is not None else len(view)
            # A key without ':' is found stale only at the first token of a later line, which
            # is not read yet: go on from that line.
            retry = (getattr(exc, "problem", None) == "could not find expected ':'"
                     and problem is not None and context is not None
                     and problem.line > context.line)
        finally:
            # The tokens the scanner holds back, until it knows whether a key starts at one of
            # them, come before where it stopped.
            held = list(scanner.tokens)
            scanner.dispose()
        if stop is None:
            return
        for token in held:
            if type(token) in _PROPERTIES and outside(token.start_mark.index):
                yield token.start_mark.index, _PROPERTIES[type(token)]
        line_start = stop
        while retry and line_start > start and view[line_start - 1] not in _YAML_BREAKS:
            line_start -= 1
        if retry and line_start > start:
            start = line_start
            continue
        after = _LINE_BREAK.search(view, stop)
        if after is None:
            return
        start = after.end()


def anchors_aliases_tags(doc: Document, data: bytes) -> list[tuple[int, str]]:
    """(file line, "an anchor", "an alias" or "a tag") of each anchor, alias and tag that YAML
    reads in the frontmatter where VS Code's YAML parser reads text of a key or a value. `data`
    is the file that `doc` was parsed from. VS Code's scanner tells that text from its quoted
    and block scalars, comments and directive lines (_yaml_view); PyYAML's scanner finds the
    markers in it, and goes on from the next line where it stops."""
    if not doc.present or doc.unclosed or not doc.text:
        return []
    text = data.decode("utf-8")
    ends = [m.end() for m in islice(_LINE_BREAK.finditer(text), doc.body_line - 2)]
    # The header as VS Code takes it: its lines with their own line ends (promptFileParser.ts).
    view, spans, pairs = _yaml_view(text[ends[0]:ends[-1]])
    line_in_view = line_numbers(view)
    # The header starts on file line 2.
    return [(line_in_view(index) + 1, what) for index, what in _yaml_markers(view, spans, pairs)]


# What a header gives the Document: (frontmatter, key lines, error, error text, repeated keys).
Header = tuple[dict, dict[KeyPath, int], tuple[str, int] | None, str | None,
               tuple[tuple[KeyPath, int], ...]]


def parse_bytes(data: bytes, parser: str = "pyyaml",
                loaded: dict[tuple[str, str], Header] | None = None) -> Document:
    """A file's bytes as a Document; `parser` "json" reads the whole file as JSON (parse_json),
    "toml" as TOML (parse_toml).
    Bytes that are not UTF-8 (an invalid sequence) give no lines, so text rules skip the file,
    and an error at the bad byte's line, so a manifest that needs its frontmatter cannot pass.
    A NUL byte is UTF-8 text, as hosts read it: a character of its line to text rules, which
    only a parser that reads it refuses, as YAML does in the frontmatter. `loaded`: see
    parse."""
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        first = re.split(rb"\r\n|\r|\n", data, maxsplit=1)[0].removeprefix(b"\xef\xbb\xbf")
        line = len(re.findall(rb"\r\n|\r|\n", data[:exc.start])) + 1
        return Document([], {}, error=(f"not UTF-8: byte 0x{data[exc.start]:02x}", line),
                        present=first.rstrip() == b"---", text=False)
    if parser in ("json", "jsonc"):
        return parse_json(text, comments=parser == "jsonc")
    if parser == "toml":
        return parse_toml(text)
    return parse(text, parser, loaded)


def parse(text: str, parser: str = "pyyaml", loaded: dict[tuple[str, str], Header] | None = None
          ) -> Document:
    """`parser`: a key of PARSERS, the YAML parser to follow. `loaded`: the headers read so far,
    by (parser, header), which this fills: a tree often holds copies of one file, and a header
    gives the same frontmatter wherever it is. Its Documents share their frontmatter, which no
    check changes."""
    lines = split_lines(text)
    # A BOM is part of the text (rules may look for it) but does not hide the frontmatter.
    if not lines or lines[0].lstrip("\ufeff").rstrip() != "---":
        return Document(lines, {})
    end = next((i for i in range(1, len(lines)) if lines[i].rstrip() == "---"), None)
    if end is None:
        return Document(lines, {}, error=("frontmatter has no closing '---'", 1), present=True,
                        unclosed=True)
    # The header as VS Code's scanner reads it: its lines with their own line ends.
    ends = [m.end() for m in islice(_LINE_BREAK.finditer(text), end)]
    header = text[ends[0]:ends[-1]]
    if loaded is None:
        found = _header(lines[1:end], header, parser)
    elif (found := loaded.get((parser, header))) is None:
        found = loaded[parser, header] = _header(lines[1:end], header, parser)
    frontmatter, key_lines, error, error_text, repeats = found
    return Document(lines, frontmatter, key_lines, error, repeats, present=True,
                    body_line=end + 2, error_text=error_text)


def _header(lines: list[str], header: str, parser: str) -> Header:
    """What the header `lines`, written as `header`, gives a Document (see parse)."""
    block = "\n".join(lines)
    try:
        data, lines_of_keys, repeats = _load(block, parser)
    except (yaml.YAMLError, Unwalkable) as exc:
        loaded = _load_without_directives(header) if parser == "text" else None
        if loaded is None:
            shown, line, problem = _shown_error(exc, block)
            return {}, {}, (shown, line), problem, ()
        data, lines_of_keys, repeats = loaded
    if data is None:
        data = {}
    if not isinstance(data, dict):
        return {}, {}, ("frontmatter is not a mapping", 2), None, ()
    return data, lines_of_keys, None, None, tuple(repeats)


def not_json(constant: str) -> object:
    """A json.loads parse_constant: Python's decoder accepts NaN and Infinity, JSON does not."""
    raise ValueError(f"{constant} is not JSON")


def _digits_int(digits: str) -> int:
    """The int of a run of decimal digits of any length. int() refuses more digits than
    sys.get_int_max_str_digits, which is never set below 640; each half is converted alone."""
    if len(digits) <= 640:
        return int(digits)
    half = len(digits) // 2
    return _digits_int(digits[:half]) * 10 ** (len(digits) - half) + _digits_int(digits[half:])


def _json_int(text: str) -> int:
    """A JSON integer, of its exact value; one with more digits than Python converts prints as
    written (_WrittenInt), so a schema check still sees an integer and its message can name it."""
    try:
        return int(text)
    except ValueError:
        magnitude = _digits_int(text.removeprefix("-"))
        value = _WrittenInt(-magnitude if text.startswith("-") else magnitude)
        value.text = text
        return value


def _unique_object(pairs: list[tuple[str, Any]]) -> dict:
    """A json.loads object_pairs_hook that refuses an object whose names repeat."""
    value = dict(pairs)
    if len(value) < len(pairs):
        raise ValueError("a name repeats in an object")
    return value


def loads_json(text: str, unique: bool = False) -> Any:
    """The JSON value of `text`, as JSON.parse reads it: a repeated key keeps its last value.
    With `unique`, an object whose names repeat, after their escapes are read, raises
    ValueError instead: RFC 8259, section 4, leaves to each reader whether it keeps the last
    value, another, or refuses the object. Raises ValueError (json.JSONDecodeError for a syntax
    error) or RecursionError."""
    return json.loads(text, parse_constant=not_json, parse_int=_json_int,
                      object_pairs_hook=_unique_object if unique else None)


# The decoder's messages that a finding shows: each holds no text of the file. Others, such as
# the pure-Python decoder's "Invalid \\escape: 'q'", show only where the error is.
_SAFE_JSON_ERRORS = frozenset({
    "Expecting value", "Expecting property name enclosed in double quotes",
    "Expecting ':' delimiter", "Expecting ',' delimiter", "Unterminated string starting at",
    "Invalid control character at", "Invalid \\escape", "Invalid \\uXXXX escape", "Extra data",
    "Illegal trailing comma before end of object", "Illegal trailing comma before end of array",
    "Unexpected UTF-8 BOM (decode using utf-8-sig)"})
# A string, or one of the constants not_json refuses, outside a string.
_JSON_CONSTANT = re.compile(r'"(?:[^"\\]|\\.)*"|(NaN|-?Infinity)', re.DOTALL)
_JSON_SCALAR = re.compile(r'[^\s,\]}]+')  # a number, true, false or null
_JSON_STRING = json.JSONDecoder()  # its raw_decode reads one string at a quote


def _json_key_lines(text: str, line_of: Callable[[int], int]
                    ) -> tuple[dict[KeyPath, int], list[tuple[KeyPath, int]]]:
    """(the line of each object key and array item of `text`, which loads_json has read; each
    repeat of a key in one object, with its line). A repeated key maps to its last line, the
    value JSON keeps. A loop, not recursion, so any depth is read."""
    out: dict[KeyPath, int] = {}
    repeats: list[tuple[KeyPath, int]] = []
    # Each open container: [its path, an object's keys so far or an array's next index, the
    # key whose value comes next (objects only)].
    stack: list[list[Any]] = []
    i = 0
    while i < len(text):
        c = text[i]
        if c in " \t\r\n:":
            i += 1
        elif c == ",":
            if isinstance(stack[-1][1], int):
                stack[-1][1] += 1
            i += 1
        elif c in "}]":
            stack.pop()
            i += 1
        elif stack and isinstance(stack[-1][1], set) and stack[-1][2] is None:
            top = stack[-1]
            key, end = _JSON_STRING.raw_decode(text, i)
            path = (*top[0], key)
            if key in top[1]:
                repeats.append((path, line_of(i)))
            top[1].add(key)
            out[path], top[2], i = line_of(i), key, end
        else:
            path: KeyPath = ()
            if stack and isinstance(stack[-1][1], set):
                path, stack[-1][2] = (*stack[-1][0], stack[-1][2]), None
            elif stack:
                path = (*stack[-1][0], stack[-1][1])
                out[path] = line_of(i)
            if c in "{[":
                stack.append([path, set() if c == "{" else 0, None])
                i += 1
            elif c == '"':
                i = _JSON_STRING.raw_decode(text, i)[1]
            else:
                scalar = _JSON_SCALAR.match(text, i)
                i = scalar.end() if scalar else i + 1
    return out, repeats


_STRING = r'"(?:[^"\\]|\\.)*"?'
# A string, a comment (an unclosed one as '/*' alone), or a run of other text.
_JSONC_COMMENTS = re.compile(_STRING + r'|//[^\r\n]*|/\*.*?\*/|/\*|[^"/]+|/', re.S)
_JSONC_COMMAS = re.compile(_STRING + r'|,|[^",]+', re.S)
_CLOSES = re.compile(r"[ \t\r\n]*[}\]]")


def jsonc_as_json(text: str) -> str:
    """JSON with comments as JSON: each comment, '//' to the line end or '/* */', and then each
    comma after a value and before a closing '}' or ']', which VS Code accepts in its
    configuration files, replaced with spaces, line ends kept, so each character stays at its
    position. Raises ValueError, with the position, on an unclosed block comment."""
    out: list[str] = []
    for token in _JSONC_COMMENTS.finditer(text):
        part = token.group()
        if part == "/*":
            raise ValueError("unclosed comment", token.start())
        out.append(re.sub(r"[^\r\n]", " ", part) if part.startswith(("//", "/*")) else part)
    text, out, last = "".join(out), [], ""
    for token in _JSONC_COMMAS.finditer(text):
        part = token.group()
        if part == "," and last not in ("", "[", "{", ",") and _CLOSES.match(text, token.end()):
            part = " "
        out.append(part)
        last = part.rstrip(" \t\r\n")[-1:] or last
    return "".join(out)


def parse_json(text: str, comments: bool = False) -> Document:
    """A JSON file as a Document whose mapping is the file's object (loads_json), with the line
    of each key and each repeat of one; with `comments`, read as JSON with comments
    (jsonc_as_json). Not JSON, or JSON that is not an object, is an error at its line, whose
    message names the decoder's problem only when that holds no text of the file."""
    lines, line_of = split_lines(text), line_numbers(text)
    if comments:
        try:
            text = jsonc_as_json(text)
        except ValueError as exc:
            return Document(lines, {}, error=("not JSON: unclosed comment", line_of(exc.args[1])))
    try:
        value = loads_json(text)
    except json.JSONDecodeError as exc:
        shown = f"not JSON: {exc.msg}" if exc.msg in _SAFE_JSON_ERRORS else "not JSON"
        return Document(lines, {}, error=(shown, line_of(exc.pos)), error_text=exc.msg)
    except ValueError as exc:  # NaN or Infinity: the first one outside a string stopped it
        found = next((m for m in _JSON_CONSTANT.finditer(text) if m[1]), None)
        if found is None:
            return Document(lines, {}, error=("not JSON", 1), error_text=str(exc))
        return Document(lines, {}, error=(f"not JSON: {found[1]} is not JSON",
                                          line_of(found.start())))
    except RecursionError:
        return Document(lines, {}, error=("not JSON: nests too deeply", 1))
    if not isinstance(value, dict):
        start = len(text) - len(text.lstrip(" \t\r\n"))
        return Document(lines, {}, error=("not a JSON object", line_of(start)))
    lines_of_keys, repeats = _json_key_lines(text, line_of)
    return Document(lines, value, lines_of_keys, duplicate_keys=tuple(repeats))


# What may come between two TOML tokens: whitespace, line breaks and comments.
_TOML_GAP = re.compile(r"(?:[ \t\r\n]|#[^\r\n]*)*")
_TOML_SPACE = re.compile(r"[ \t]*")
_TOML_KEY = re.compile(r"""[A-Za-z0-9_-]+|"(?:[^"\\]|\\.)*"|'[^']*'""")
_TOML_DOT = re.compile(r"[ \t]*\.[ \t]*")
_TOML_EQUALS = re.compile(r"[ \t]*=[ \t]*")
# A string, in each of its four forms (a multi-line one may end in one or two more quotes,
# which are its own).
_TOML_STRINGS = [r'"""(?:[^"\\]|\\[\s\S]|"(?!""))*"""(?:"{1,2})?',
                 r"'''(?:[^']|'(?!''))*'''(?:'{1,2})?", r'"(?:[^"\\]|\\.)*"', r"'[^']*'"]
# A string, else any other value up to what ends it: a date and time may hold a space.
_TOML_VALUE = re.compile("|".join([*_TOML_STRINGS, r"\d{4}-\d{2}-\d{2} \d{2}:[^\s,\]}#]*",
                                   r"[^\s,\]}#]+"]))
_TOML_ERROR_AT = re.compile(r"\(at line (\d+), column (\d+)\)$")
# A string or a comment, in which a dot is text, else a dot or a character that ends a key.
_TOML_KEY_END = re.compile("|".join([*_TOML_STRINGS, r"#[^\r\n]*", r"[.=,\r\n{}\[\]]"]))


def _toml_key_too_deep(text: str) -> bool:
    """Whether a key or a table header of `text` has more than MAX_DEPTH dotted parts: a run of
    dots outside strings and comments that nothing which ends a key breaks (a number or a time
    holds one). Checked before the reader reads the text: for a dotted key of n parts, the
    reader keeps each of its n prefixes, so its memory grows by n squared, and one key of a
    1 MiB file could exhaust it before a later check runs."""
    dots = 0
    for token in _TOML_KEY_END.finditer(text):
        if token[0] == ".":
            dots += 1
            if dots >= MAX_DEPTH:
                return True
        elif token[0][0] not in "\"'#":
            dots = 0
    return False


def _toml_key(text: str, i: int) -> tuple[tuple[str, ...], int]:
    """The parts of the dotted key at `i`, each as the reader builds it, and where it ends."""
    parts: list[str] = []
    while True:
        part = _TOML_KEY.match(text, i)
        # A quoted part is read by the reader itself, so its escapes give what the reader gives.
        parts.append(part[0] if part[0][0] not in "\"'" else tomllib.loads(f"k = {part[0]}")["k"])
        dot = _TOML_DOT.match(text, part.end())
        if dot is None:
            return tuple(parts), part.end()
        i = dot.end()


class _TomlWalk:
    """The line of each key, table and array item of a TOML text that the reader has read, by
    key path (`lines`); a table of an array of tables by its index, as the reader builds it,
    and a table a header or a dotted key makes on the line where it first comes. An inline
    table may hold line breaks and comments, as TOML 1.1 allows.

    Each path is a tuple of its own, so a small file of deep arrays would take memory by the
    product of its depth and its items: past MAX_PATH_PARTS parts in all, the walk keeps no more
    paths and goes on, so that a path deeper than MAX_DEPTH, which raises at once, takes
    precedence, as it does where a reader stops first on depth; the depth error is on line 1,
    where a reader's own limit puts it, so each Python gives one finding.

    It stops at the first integer outside 64 bits, in the order of the text, whatever int()
    converts; so it also runs on a text the reader stopped in at an integer int() refuses,
    which the reader has read up to there."""

    def __init__(self, text: str, line_of: Callable[[int], int]):
        self.text, self.line_of = text, line_of
        self.lines: dict[KeyPath, int] = {}
        self.parts_left = MAX_PATH_PARTS
        self.full_at: int | None = None  # the line where the parts ran out

    def run(self) -> dict[KeyPath, int]:
        """`lines`; raises Unwalkable past MAX_DEPTH or MAX_PATH_PARTS."""
        text = self.text
        arrays: dict[KeyPath, int] = {}  # each array of tables, by path: its last table's index
        table: KeyPath = ()
        i = _TOML_GAP.match(text).end()
        while i < len(text):
            if text[i] == "[":
                array = text.startswith("[[", i)
                keys, end = _toml_key(text, _TOML_SPACE.match(text, i + 1 + array).end())
                table = ()
                for n, key in enumerate(keys):
                    table = (*table, key)
                    if table in arrays and not (array and n == len(keys) - 1):
                        table = (*table, arrays[table])  # a header names an array's last table
                    self.record(table, i, first=True)
                if array:
                    arrays[table] = arrays.get(table, -1) + 1
                    table = (*table, arrays[table])
                    self.record(table, i)
                i = _TOML_SPACE.match(text, end).end() + 1 + array
            else:
                i = self.pair(i, table)
            i = _TOML_GAP.match(text, i).end()
        if self.full_at is not None:
            raise Unwalkable(f"TOML has over {MAX_PATH_PARTS:,} key path parts", self.full_at)
        return self.lines

    def record(self, path: KeyPath, i: int, first: bool = False) -> None:
        """Keep the line of the character at `i` for `path`; with `first`, unless it has one."""
        if len(path) > MAX_DEPTH:
            raise Unwalkable(f"TOML nests deeper than {MAX_DEPTH} levels", 1)
        if self.full_at is not None or first and path in self.lines:
            return
        self.parts_left -= len(path)
        if self.parts_left < 0:
            self.full_at = self.line_of(i)
            self.lines.clear()
        else:
            self.lines[path] = self.line_of(i)

    def pair(self, i: int, table: KeyPath) -> int:
        """Where the key and value at `i`, in the table at `table`, end."""
        keys, end = _toml_key(self.text, i)
        for n in range(1, len(keys) + 1):  # a dotted key also makes the tables it names
            self.record((*table, *keys[:n]), i, first=True)
        return self.value(_TOML_EQUALS.match(self.text, end).end(), (*table, *keys))

    def value(self, i: int, path: KeyPath) -> int:
        """Where the value at `i`, whose key path is `path`, ends."""
        text = self.text
        if text[i] == "[":
            i, n = _TOML_GAP.match(text, i + 1).end(), 0
            while text[i] != "]":
                self.record((*path, n), i)
                i = _TOML_GAP.match(text, self.value(i, (*path, n))).end()
                if text[i] == ",":
                    i, n = _TOML_GAP.match(text, i + 1).end(), n + 1
            return i + 1
        if text[i] == "{":
            i = _TOML_GAP.match(text, i + 1).end()
            while text[i] != "}":
                i = _TOML_GAP.match(text, self.pair(i, path)).end()
                if text[i] == ",":
                    i = _TOML_GAP.match(text, i + 1).end()
            return i + 1
        if _toml_integer_outside_64_bits(text, i):
            raise Unwalkable("not TOML: an integer outside 64 bits", self.line_of(i))
        return _TOML_VALUE.match(text, i).end()


# An integer as the reader reads one: in base 16, 8 or 2, or a decimal one up to the last digit
# of its run, unless a fraction or an exponent makes it a float. The reader converts those
# decimal digits before it reads what follows them, and stops there when int() cannot.
_TOML_INTEGER = re.compile(r"0x[0-9A-Fa-f](?:_?[0-9A-Fa-f])*|0o[0-7](?:_?[0-7])*|0b[01](?:_?[01])*"
                           r"|[+-]?(?:0|[1-9](?:_?[0-9])*)(?![0-9]|_[0-9]|\.[0-9]|[eE][+-]?[0-9])")


def _toml_integer_outside_64_bits(text: str, i: int) -> bool:
    """Whether the value at `i` is an integer outside the 64-bit range, which Codex's TOML
    reader refuses as TOML requires, and Python's does not. A date's year reads as an integer
    here, inside the range. A decimal one of over 19 digits is outside it without int(), which
    can refuse so many digits."""
    found = _TOML_INTEGER.match(text, i)
    if found is None:
        return False
    digits = found[0].replace("_", "")
    if digits[:2] in ("0x", "0o", "0b"):
        value = int(digits, 0)  # int() converts any number of digits in these bases
    elif len(digits.lstrip("+-")) > 19:
        return True
    else:
        value = int(digits)
    return not -2 ** 63 <= value < 2 ** 63


def parse_toml(text: str) -> Document:
    """A TOML file as a Document whose mapping is the file's table, as Python's TOML reader
    reads it (tomllib, or Tomli on Python 3.10), with the line of each key, table and array
    item. A BOM at the start is skipped, as Codex's TOML reader skips it. Not TOML is an error at
    its line that shows no text of the file: the reader's message can quote it, and differs
    between Python versions and Tomli releases, so a fingerprint would move with them."""
    lines = split_lines(text)
    text = text.removeprefix("\ufeff")  # one character of the first line: no line moves
    line_of = line_numbers(text)
    if _toml_key_too_deep(text):
        return Document(lines, {}, error=(f"TOML nests deeper than {MAX_DEPTH} levels", 1))
    try:
        value = tomllib.loads(text)
        lines_of_keys = _TomlWalk(text, line_of).run()
    except Unwalkable as exc:
        return Document(lines, {}, error=(str(exc), exc.line))
    except (RecursionError, ValueError) as exc:  # TOMLDecodeError among them
        if not isinstance(exc, tomllib.TOMLDecodeError):
            # The reader stopped without a position, past MAX_DEPTH where it recurses too deep
            # (Tomli 2.5 at 400 levels), or at an integer int() refuses, and has read the text up
            # to there: the walk stops at that depth, or at an integer outside 64 bits before it.
            try:
                _TomlWalk(text, line_of).run()
            except Unwalkable as stop:
                return Document(lines, {}, error=(str(stop), stop.line))
            if isinstance(exc, RecursionError):
                return Document(lines, {}, error=(f"TOML nests deeper than {MAX_DEPTH} levels", 1))
        # The reader counts lines by LF only; the index it names gives the line as counted here.
        at = _TOML_ERROR_AT.search(str(exc))  # else "(at end of document)", or no position
        index = len(text) if isinstance(exc, tomllib.TOMLDecodeError) else 0
        if at:
            starts = [0, *(m.end() for m in re.finditer("\n", text))]
            index = starts[int(at[1]) - 1] + int(at[2]) - 1
        return Document(lines, {}, error=("not TOML", line_of(index)), error_text=str(exc))
    return Document(lines, value, lines_of_keys)
