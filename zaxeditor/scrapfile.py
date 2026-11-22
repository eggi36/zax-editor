"""The Scrap Book's files (without Qt, so it is testable): reusable groups of parts, the same files the port's in-game
editor reads and writes (zax-redone ``reimpl/src/edit_scrap.cpp``, batch ED-15; docs/STEP3_PLAN.md "Batch ED-15").

An entry is a text file in the engine's own text format (``zaxtools.textformat`` reads it as it is), version 1::

    Zax Scrap Book Entry=1       the first line: the format and its version
    Name=<name>                  at most 60 characters, none of / \\ : * ? " < > |
    Folder=<folder>              its folder in the tree, "/" between levels ("Decoration/Jungle"); never empty
    Size=<w>,<h>                 the group's rectangle in world pixels (information only)
    Origin=<level>               the level the parts came from, below Levels, no extension (information only)
    Parts=<n>                    the number of parts that follow
    <class>                      then each part as the game's writer writes one part alone: its class line, "{",
    {                            its fields one tab in, "}" at the line's start; the positions are where the parts
        ...                      were taken (a group's place is the middle of its parts' rectangles)
    }

Lines end with CR LF, Latin-1. Header lines before the first part are "key=value"; unknown keys are ignored. Folder and
name are the header's; the file's own place (``<root>/<Folder>/<Name>.txt``, the characters a file name cannot hold as
"_") is where the writer puts it and is not read. A level part written alone at depth 0 by ``part_text`` is byte for
byte the in-game writer's (``Object_WriteText`` 0x4168f0, mode 1) for a part read from a shipped level [verified:
``tools/selftest_edit_tools.py`` against entries the port wrote, 2026-11-20].

Placing (``unique_names``): every "Name" of the group that a part of the level carries already (exactly or folded, as
``zaxtools.links`` resolves a name) or another name of the group carries becomes "_2", "_3", ... (a name ending in "_<n>"
counts on from n), and every entry of a reference field of the group's parts (``zaxtools.links.REF_KEYS``, the same walk:
nested actions, not "New Location" of a map action with "New Map Name", not inside actions on another map) naming it,
exactly or folded, follows it; comma lists item by item with their spaces kept; names outside the group, ranges
``#a-b#`` and placeholders ``$...`` are kept.
"""
from __future__ import annotations

import copy
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from zaxtools import safepath, textformat as tf
from zaxtools.links import MAP_ACTIONS, OTHER_MAP_ACTIONS, REF_KEYS

MAGIC = 'Zax Scrap Book Entry'
VERSION = 1
FOLDER_NAME = 'ScrapBook'      # the port's [Port] ScrapBookFolder default, below its game folder
DEFAULT_FOLDER = 'Own'         # written into files: fixed English, as the port's
NAME_MAX, FOLDER_MAX = 60, 120
FILE_MAX = 4 << 20             # the port reads entries up to this size
MAX_DEPTH = 6                  # folders below the root the port scans
MAX_ENTRIES = 1024
_BAD = set(':*?"<>|')
_FILE_BAD = set('/\\.,;#%')


class ScrapError(Exception):
    """An entry not written; the text is the reason (one of the REASON_* keys)."""


# reasons (the panel shows them translated)
R_NOTHING, R_NAME, R_FOLDER, R_EXISTS, R_TOO_BIG, R_WRITE, R_READ, R_GAME = (
    'nothing selected', 'invalid name', 'invalid folder', 'exists', 'too large', 'not written', 'not read',
    'game data')

# ``guard(path) -> bool``: is ``path`` a file the editor never writes or deletes (the game data,
# ``outputdir.scrap_read_only``)? Every write, rename and delete below asks it first (review 2026-11-21, E2).
Guard = Optional[Callable[[Path], bool]]


def _check(guard: Guard, *paths: Path) -> None:
    if guard is not None and any(guard(p) for p in paths):
        raise ScrapError(R_GAME)


@dataclass
class Entry:
    name: str
    folder: str
    path: Path
    w: int
    h: int
    origin: str
    parts: int

    @property
    def key(self) -> str:
        return f'{self.folder}/{self.name}'


# --- The text ------------------------------------------------------------------------------------------------------

def _plain(item) -> None:
    """Default indentation everywhere (the writer's tabs by depth)."""
    item.indent = None
    if isinstance(item, tf.Node):
        item.brace_indent = (None, None)
        for c in item.children:
            _plain(c)


def part_text(node: tf.Node) -> str:
    """A level part (``Level Part=<class>``) as the game's writer writes it alone: its class line, ``{``, the fields one
    tab in, ``}``; CR LF."""
    n = copy.deepcopy(node)
    _plain(n)
    n.key = None
    doc = tf.Node(None, '<document>', [n])
    return tf.dumps(doc)


def entry_text(name: str, folder: str, size: tuple[int, int], origin: str, nodes: list[tf.Node]) -> str:
    head = [f'{MAGIC}={VERSION}', f'Name={name}', f'Folder={folder}', f'Size={size[0]},{size[1]}',
            f'Origin={origin[:200]}', f'Parts={len(nodes)}']
    return tf.NL.join(head) + tf.NL + ''.join(part_text(n) for n in nodes)


def _text(data: bytes) -> str:
    t = data.decode('latin-1')
    if '\r\n' not in t and '\n' in t:      # the port's reader takes LF alone too
        t = t.replace('\n', '\r\n')
    return t


def _header_end(text: str) -> int:
    """Where the first part's class line starts (the port's split: a line without "=" at depth 0 followed by "{")."""
    lines = text.split('\r\n')
    pos = 0
    for i, line in enumerate(lines):
        s = line.lstrip('\t')
        if s and '=' not in s and s not in ('{', '}') and i + 1 < len(lines) and lines[i + 1].lstrip('\t') == '{':
            return pos
        pos += len(line) + 2
    return len(text)


def header(text: str) -> dict[str, str]:
    """The header's entries (the first of each key) before the first part."""
    out: dict[str, str] = {}
    for line in text[:_header_end(text)].split('\r\n'):
        k, sep, v = line.partition('=')
        if sep and k not in out:
            out[k] = v
    return out


def parts_of(data: bytes) -> list[tf.Node]:
    """The entry's parts as ``Level Part`` nodes, ready for a level (default indentation). ValueError for a text that
    is no entry (unbalanced braces, too long)."""
    if len(data) >= FILE_MAX:
        raise ValueError(f'the file is larger than {FILE_MAX} bytes')
    doc = tf.loads(_text(data))
    out = []
    for c in doc.children:
        if isinstance(c, tf.Node) and c.key is None:
            _plain(c)
            c.key = 'Level Part'
            out.append(c)
    return out


def _int(v: str) -> int:
    m = re.match(r'\s*([+-]?\d+)', v or '')
    return int(m.group(1)) if m else 0


def read_entry(path: Path) -> Entry | None:
    """The entry of a file, None when it is not one (no "Zax Scrap Book Entry" line) or unreadable."""
    try:
        if path.stat().st_size >= FILE_MAX:
            return None
        text = _text(path.read_bytes())
    except OSError:
        return None
    h = header(text)
    if MAGIC not in h:
        return None
    try:
        parts = sum(1 for c in tf.loads(text).children if isinstance(c, tf.Node) and c.key is None)
    except ValueError:      # a cut-off or hand-edited entry: skipped, never stops the scan (or the editor's start)
        return None
    name = (h.get('Name') or path.stem).replace('/', '_').replace('\\', '_')
    folder = h.get('Folder') or DEFAULT_FOLDER
    size = h.get('Size', '')
    w, _, hh = size.partition(',')
    return Entry(name, folder, path, _int(w), _int(hh) if hh else 0, h.get('Origin', ''), parts)


def scan(root: Path) -> list[Entry]:
    """The entries below ``root`` (*.txt up to MAX_DEPTH folders deep), sorted by folder, then name (any case)."""
    out: list[Entry] = []
    root = Path(root)

    def walk(d: Path, depth: int) -> None:
        if depth > MAX_DEPTH:
            return
        try:
            names = sorted(os.listdir(d))
        except OSError:
            return
        for n in names:
            if n in ('.', '..') or n.startswith('.'):
                continue
            p = d / n
            if p.is_dir() and not p.is_symlink():
                walk(p, depth + 1)
            elif n.lower().endswith('.txt') and len(n) >= 5 and len(out) < MAX_ENTRIES:
                e = read_entry(p)
                if e is not None:
                    out.append(e)
    walk(root, 0)
    out.sort(key=lambda e: (e.folder.lower(), e.name.lower()))
    return out


def find(entries: list[Entry], name: str, folder: str) -> Entry | None:
    return next((e for e in entries if e.name.lower() == name.lower() and e.folder.lower() == folder.lower()), None)


# --- Names and files ----------------------------------------------------------------------------------------------

def clean(text: str, folder: bool) -> str | None:
    """A name or a folder as the dialog gives it, trimmed and checked as the port does; None when it cannot be one."""
    out = text.lstrip(' ')
    out = out.rstrip(' /' if folder else ' ')
    if not out or len(out) > (FOLDER_MAX if folder else NAME_MAX):
        return None
    try:
        out.encode('latin-1')
    except UnicodeEncodeError:
        return None
    if folder:
        out = out.replace('\\', '/')
    for i, c in enumerate(out):
        if c in _BAD or ord(c) < 32 or (not folder and c in '/\\'):
            return None
        if folder and c == '/' and (i == 0 or out[i - 1] == '/'):
            return None
        if c == '.' and out[i + 1:i + 2] == '.':
            return None
    return out


def file_of(root: Path, name: str, folder: str) -> Path:
    """``<root>/<folder>/<name>.txt``, a character a file name cannot hold as "_"."""
    n = ''.join('_' if c in _FILE_BAD else c for c in name[:79])
    return Path(root) / folder[:120] / f'{n[:70]}.txt'


def _same(a: Path, b: Path | None) -> bool:
    """Are ``a`` and ``b`` the same file (on a file system without case: also when only the case differs)?"""
    if b is None:
        return False
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


def _free_file(root: Path, name: str, folder: str, keep: Path | None = None) -> Path:
    """The entry's file; when another entry's file has that name (the "_" of the characters), "<name> (2)" ... up to
    "(99)"; ScrapError(R_EXISTS) when all are taken (never an existing file of another entry)."""
    path = file_of(root, name, folder)
    i = 2
    while path.exists() and not _same(path, keep):
        if i >= 100:
            raise ScrapError(R_EXISTS)
        path = file_of(root, f'{name[:60]} ({i})', folder)
        i += 1
    return path


def _write(path: Path, data: bytes) -> None:
    """Through a temporary file of its own and os.replace, flushed to the disk (``safepath.atomic_write``)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    safepath.atomic_write(path, data)


def add(root: Path, entries: list[Entry], name: str, folder: str, nodes: list[tf.Node], size: tuple[int, int],
        origin: str, guard: Guard = None) -> Path:
    """Write a new entry of ``nodes`` (in this order); ScrapError with the reason when refused."""
    if not nodes:
        raise ScrapError(R_NOTHING)
    n, f = clean(name, False), clean(folder, True)
    if n is None:
        raise ScrapError(R_NAME)
    if f is None:
        raise ScrapError(R_FOLDER)
    if find(entries, n, f) is not None:
        raise ScrapError(R_EXISTS)
    data = entry_text(n, f, size, origin, nodes).encode('latin-1')
    if len(data) >= FILE_MAX - 0x1000:
        raise ScrapError(R_TOO_BIG)
    path = _free_file(root, n, f)
    _check(guard, path)
    try:
        _write(path, data)
    except OSError as e:
        raise ScrapError(R_WRITE) from e
    return path


def rename(root: Path, entries: list[Entry], entry: Entry, name: str, folder: str, guard: Guard = None) -> Path:
    """Write the entry again under the new name and folder (the parts' text unchanged), then delete the old file
    (unless it is the same file: a rename of the case only on a file system without case)."""
    n, f = clean(name, False), clean(folder, True)
    if n is None:
        raise ScrapError(R_NAME)
    if f is None:
        raise ScrapError(R_FOLDER)
    other = find(entries, n, f)
    if other is not None and other.path != entry.path:
        raise ScrapError(R_EXISTS)
    try:
        text = _text(entry.path.read_bytes())
    except OSError as e:
        raise ScrapError(R_READ) from e
    end = _header_end(text)
    try:
        parts = sum(1 for c in tf.loads(text).children if isinstance(c, tf.Node) and c.key is None)
    except ValueError as e:
        raise ScrapError(R_READ) from e
    head = [f'{MAGIC}={VERSION}', f'Name={n}', f'Folder={f}', f'Size={entry.w},{entry.h}',
            f'Origin={entry.origin[:200]}', f'Parts={parts}']
    data = (tf.NL.join(head) + tf.NL + text[end:]).encode('latin-1')
    path = _free_file(root, n, f, keep=entry.path)
    _check(guard, path, entry.path)
    same = _same(path, entry.path)
    try:
        _write(path, data)
    except OSError as e:
        raise ScrapError(R_WRITE) from e
    if not same:
        entry.path.unlink(missing_ok=True)
    return path


def delete(entry: Entry, guard: Guard = None) -> None:
    _check(guard, entry.path)
    entry.path.unlink(missing_ok=True)


# --- Placing: unique names, references following ---------------------------------------------------------------------

def _fold(name: str) -> str:
    return name.strip().casefold()


def ref_entries(node: tf.Node, cls: str | None = None):
    """The reference fields of a part (``zaxtools.links``' walk): entries of REF_KEYS in the part and its nested
    objects, not inside actions on another map, not "New Location" of a map action that names "New Map Name"."""
    cls = cls or node.value
    other_map = cls in MAP_ACTIONS and bool(node.get('New Map Name'))
    for c in node.children:
        if isinstance(c, tf.Entry):
            if c.key in REF_KEYS and not (c.key == 'New Location' and other_map):
                yield c
        elif isinstance(c, tf.Node) and c.value not in OTHER_MAP_ACTIONS:
            yield from ref_entries(c, c.value or cls)


def unique_names(nodes: list[tf.Node], taken) -> tuple[dict[str, str], int]:
    """Make the group's names unique in the level before placing (in place). ``taken(name) -> bool``: does a part of
    the level carry it (exactly or folded)? Returns the renames {old: new} and the number of references followed."""
    olds: list[str] = []
    for n in nodes:
        nm = n.get('Name') or ''
        if _fold(nm) and nm not in olds:
            olds.append(nm)
    now = list(olds)
    changed = [False] * len(olds)

    def by_group(name: str, i: int) -> bool:
        f = _fold(name)
        return any(k != i and _fold(now[k]) == f for k in range(len(now)))

    for i, old in enumerate(olds):
        if not taken(old) and not by_group(old, i):
            continue
        base, k = old, 2
        m = re.search(r'_(\d{1,5})$', old)
        if m and m.start() > 0:
            base, k = old[:m.start()], int(m.group(1)) + 1
        cand = None
        while k < 100000:
            c = f'{base[:110]}_{k}'
            if not taken(c) and not by_group(c, i):
                cand = c
                break
            k += 1
        if cand is None:        # no free number below 100000 (e.g. "X_99999"): the old name stays, as the port does
            continue
        now[i], changed[i] = cand, True
    renames = {o: n for o, n, c in zip(olds, now, changed) if c}
    if not renames:
        return {}, 0
    folded = {_fold(o): n for o, n in renames.items()}
    refs = 0
    for node in nodes:
        e = node.item('Name')
        if isinstance(e, tf.Entry) and e.value in renames:
            e.value = renames[e.value]
        for e in ref_entries(node):
            items = e.value.split(',')
            hit = False
            for i, raw in enumerate(items):
                f = _fold(raw)
                if not f or f.startswith('$') or '#' in f:
                    continue
                v = raw.strip(' \t')
                new = renames.get(v) or folded.get(f)
                if new is None:
                    continue
                lead = raw[:len(raw) - len(raw.lstrip(' \t'))]
                trail = raw[len(raw.rstrip(' \t')):]
                items[i] = lead + new + trail
                hit = True
                refs += 1
            if hit:
                e.value = ','.join(items)
    return renames, refs
