"""Self-test of the tools ported from the port's in-game editor (batch EDZ-1: zaxeditor/scrapfile.py, scrapbook.py,
spray.py, spraytool.py, edittools.py, apptools.py, groundedit.pull; batch EDZ-2: aligndlg.py, Align's options,
Replace by a model, the spray can's Collision), offscreen, no window on the screen.

    python tools/selftest_edit_tools.py [--data <Data.dat>] [--compare ENTRY.txt ...] [--read DIR ...]
                                        [--keep DIR] [--shots DIR]

Without game data: the Scrap Book's file rules on synthetic parts (writing, reading, the header, renaming, deleting,
names and folders, unique names with references), Pull Ground's arithmetic, the spray can's random numbers and free
test, the Snap/Align/volume rules. With game data (``--data``, ``ZAX_DATA`` or zaxtools' resolver) also the main window
on shipped levels: every tool through the window's own methods, each change one undo step and only its own lines, the
saved levels checked by zaxtools' level check (no error beyond the shipped level's). ``--compare``: entries the port's
in-game editor wrote (read only): their parts found in their origin level, the entry written again by zax-editor and
compared byte for byte. ``--read``: folders of entries (read only) every entry of which must load. ``--keep``: the saved
levels and written entries are kept there; ``--shots``: screenshots of the window. The settings, the cache and the
Scrap Book live in a temporary folder (the user's settings and Scrap Book are never touched; the editor's catalogue
cache is copied from the user's cache when there is one).
"""
from __future__ import annotations

import argparse
import difflib
import glob
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import zaxeditor  # noqa: E402,F401  puts zax-formats (zaxtools) on the path

import numpy as np  # noqa: E402

from zaxtools import textformat as tf  # noqa: E402
from zaxtools.level import Level  # noqa: E402

from zaxeditor import edittools, groundedit, scrapfile, spray  # noqa: E402

failures = 0


def report(title, ok, total, extra=''):
    global failures
    failures += total - ok
    print(f'[{"OK " if ok == total else "FAIL"}] {title}: {ok}/{total} {extra}')


def checks(title, items):
    """items: list of (ok, label)."""
    bad = [lab for ok, lab in items if not ok]
    report(title, len(items) - len(bad), len(items), bad[:4] or '')


PART = ('\t\tLevel Part=CEntityAnimated\r\n\t\t{{\r\n\t\t\tName={name}\r\n\t\t\tModel=Environments/Test\r\n'
        '\t\t\tPosition X={x}\r\n\t\t\tPosition Y={y}\r\n\t\t\tActivity=Array\r\n\t\t\t{{\r\n\t\t\t\tItem Count=1\r\n'
        '\t\t\t\tActivity=CSwitchAI\r\n\t\t\t\t{{\r\n\t\t\t\t\tDoor Name={door}\r\n\t\t\t\t\tTarget= $Trigger , {door} ,'
        ' figure #1-3#\r\n\t\t\t\t}}\r\n\t\t\t}}\r\n\t\t}}\r\n')


def synth_nodes(*specs):
    text = 'CLayerSaveData\r\n{\r\n\tTree List=CSortList2D\r\n\t{\r\n' + ''.join(
        PART.format(name=n, x=x, y=y, door=d) for n, x, y, d in specs) + '\t}\r\n}\r\n'
    return Level.from_bytes(text.encode('latin-1'))


def test_files(tmp: Path):
    """The Scrap Book's files without game data."""
    root = tmp / 'sb-synth'
    lv = synth_nodes(('door1', 100, 200, 'door1'), ('Switch 1', 150, 210, 'DOOR1'))
    nodes = [p.node for p in lv.parts]
    items = []
    t = scrapfile.part_text(nodes[0])
    items.append((t.startswith('CEntityAnimated\r\n{\r\n\tName=door1\r\n') and t.endswith('\r\n}\r\n'), 'part text'))
    p = scrapfile.add(root, [], ' Door group ', 'Own/Doors/', nodes, (60, 40), 'Test/Level')
    data = p.read_bytes()
    items.append((data.startswith(b'Zax Scrap Book Entry=1\r\nName=Door group\r\nFolder=Own/Doors\r\nSize=60,40\r\n'
                                  b'Origin=Test/Level\r\nParts=2\r\nCEntityAnimated\r\n{\r\n'), 'header'))
    items.append((b'\n' not in data.replace(b'\r\n', b''), 'CR LF only'))
    items.append((p == root / 'Own/Doors/Door group.txt', 'file place'))
    es = scrapfile.scan(root)
    items.append((len(es) == 1 and es[0].name == 'Door group' and es[0].parts == 2 and (es[0].w, es[0].h) == (60, 40),
                  'scan'))
    back = scrapfile.parts_of(data)
    items.append(([tf.dumps(tf.Node(None, 'd', [n])) for n in back] ==
                  [tf.dumps(tf.Node(None, 'd', [n])) for n in nodes], 'read back as level parts'))
    for bad_name, why in (('a/b', scrapfile.R_NAME), ('', scrapfile.R_NAME), ('x' * 61, scrapfile.R_NAME),
                          ('a?', scrapfile.R_NAME)):
        try:
            scrapfile.add(root, es, bad_name, 'Own', nodes, (0, 0), '')
            items.append((False, f'refused {bad_name!r}'))
        except scrapfile.ScrapError as e:
            items.append((str(e) == why, f'refused {bad_name!r}'))
    for bad_folder in ('/x', 'a//b', 'a/../b', ''):
        try:
            scrapfile.add(root, es, 'n', bad_folder, nodes, (0, 0), '')
            items.append((False, f'refused folder {bad_folder!r}'))
        except scrapfile.ScrapError as e:
            items.append((str(e) == scrapfile.R_FOLDER, f'refused folder {bad_folder!r}'))
    try:
        scrapfile.add(root, es, 'door GROUP', 'own/doors', nodes, (0, 0), '')
        items.append((False, 'exists (any case)'))
    except scrapfile.ScrapError as e:
        items.append((str(e) == scrapfile.R_EXISTS, 'exists (any case)'))
    p2 = scrapfile.add(root, es, 'a.b', 'Own', nodes[:1], (1, 2), '')
    items.append((p2.name == 'a_b.txt', 'file name characters'))
    p3 = scrapfile.add(root, scrapfile.scan(root), 'a,b', 'Own', nodes[:1], (1, 2), '')
    items.append((p3.name == 'a,b (2).txt'.replace(',', '_'), 'a file of another entry\'s name'))
    e = scrapfile.find(scrapfile.scan(root), 'Door group', 'Own/Doors')
    newp = scrapfile.rename(root, scrapfile.scan(root), e, 'Renamed', 'Own/Other')
    rd = newp.read_bytes()
    items.append((not p.exists() and rd.split(b'Parts=2\r\n', 1)[1] == data.split(b'Parts=2\r\n', 1)[1]
                  and b'Name=Renamed\r\nFolder=Own/Other\r\nSize=60,40\r\nOrigin=Test/Level\r\n' in rd, 'rename'))
    scrapfile.delete(scrapfile.find(scrapfile.scan(root), 'Renamed', 'Own/Other'))
    items.append((not newp.exists() and len(scrapfile.scan(root)) == 2, 'delete'))
    # the game-data guard (review 2026-11-21, E2): add, rename and delete refused, nothing written or deleted
    deny = lambda _p: True      # noqa: E731
    before = sorted(q.name for q in root.rglob('*'))
    for what, call in (('add', lambda: scrapfile.add(root, scrapfile.scan(root), 'G', 'Own', nodes, (0, 0), '', deny)),
                       ('rename', lambda: scrapfile.rename(root, scrapfile.scan(root), scrapfile.scan(root)[0], 'G',
                                                          'Own', deny)),
                       ('delete', lambda: scrapfile.delete(scrapfile.scan(root)[0], deny))):
        try:
            call()
            items.append((False, f'guard refuses {what}'))
        except scrapfile.ScrapError as e:
            items.append((str(e) == scrapfile.R_GAME and sorted(q.name for q in root.rglob('*')) == before,
                          f'guard refuses {what}'))
    # a rename of the case only keeps one file (E8), on either kind of file system
    ce = scrapfile.find(scrapfile.scan(root), 'a.b', 'Own')
    cp = scrapfile.rename(root, scrapfile.scan(root), ce, 'A.B', 'Own')
    left = [q for q in (root / 'Own').iterdir() if q.name.lower() == 'a_b.txt']
    items.append((len(left) == 1 and cp.read_bytes().count(b'Name=A.B\r\n') == 1
                  and scrapfile.find(scrapfile.scan(root), 'A.B', 'Own') is not None, 'rename of the case only'))
    # every "(n)" taken: refused, never an existing file overwritten (E8)
    full = tmp / 'sb-full'
    (full / 'Own').mkdir(parents=True)
    keep = [full / 'Own' / 'x_y.txt'] + [full / 'Own' / f'x_y ({i}).txt' for i in range(2, 100)]
    for q in keep:
        q.write_bytes(b'other')
    try:
        scrapfile.add(full, [], 'x;y', 'Own', nodes, (0, 0), '')
        items.append((False, 'all names taken'))
    except scrapfile.ScrapError as e:
        items.append((str(e) == scrapfile.R_EXISTS and all(q.read_bytes() == b'other' for q in keep),
                      'all names taken'))
    items.append((not any(q.name.endswith('.tmp') for q in root.rglob('*')), 'no temporary file left'))
    lf = root / 'Own' / 'lf.txt'
    lf.write_bytes(data.replace(b'\r\n', b'\n'))
    items.append((scrapfile.read_entry(lf) is not None and scrapfile.read_entry(lf).parts == 2, 'LF alone read'))
    (root / 'Own' / 'other.txt').write_bytes(b'not an entry\r\n')
    items.append((scrapfile.read_entry(root / 'Own' / 'other.txt') is None, 'not an entry'))
    # unique names: the level carries "door1" and "switch 1" (folded)
    taken = {'door1', 'switch 1', 'door1_2'}
    group = [scrapfile.parts_of(data)[0], scrapfile.parts_of(data)[1]]
    ren, refs = scrapfile.unique_names(group, lambda n: n.strip().casefold() in taken)
    act = group[1].block('Activity').block('Activity')
    items.append((ren == {'door1': 'door1_3', 'Switch 1': 'Switch 1_2'}, f'names made unique {ren}'))
    items.append((group[0].get('Name') == 'door1_3' and act.get('Door Name') == 'door1_3', 'reference followed'))
    items.append((act.get('Target') == ' $Trigger , door1_3 , figure #1-3#' and refs == 4,
                  f'comma list item by item, $ and #a-b# kept ({refs})'))
    g2 = scrapfile.parts_of(data)
    ren2, _ = scrapfile.unique_names(g2, lambda n: False)
    items.append((ren2 == {}, 'no clash: unchanged'))
    g3 = scrapfile.parts_of(data)
    g3[1].set('Name', 'DOOR1')      # two names of the group folded the same
    ren3, _ = scrapfile.unique_names(g3, lambda n: False)
    items.append((ren3 == {'door1': 'door1_2'}, f'clash inside the group {ren3}'))
    g4 = scrapfile.parts_of(data)
    g4[0].set('Name', 'gate_7')
    ren4, _ = scrapfile.unique_names(g4, lambda n: n.strip().casefold() == 'gate_7')
    items.append((ren4 == {'gate_7': 'gate_8'}, 'a name ending in _<n> counts on'))
    checks('Scrap Book files: write, read, header, rename, delete, names, unique names', items)


def test_rules():
    items = []
    # Pull Ground: half the way at the middle, nothing at the rim, at least one step, clamped
    g = np.full((10, 10), 200, np.uint8)
    box = groundedit.pull(g, 4 * 64, 4 * 64, 1, 0)
    items.append((g[4, 4] == 100 and box is not None, f'pull at the middle {g[4, 4]}'))
    g = np.full((10, 10), 10, np.uint8)
    groundedit.pull(g, 4 * 64 + 20, 4 * 64, 2, 11)
    items.append((g[4, 4] == 11, 'one step where the weight is above 0.1'))
    pts, last = groundedit.stroke_points((0, 0), (100, 0))
    items.append((pts == [(32, 0), (64, 0), (96, 0)] and last == (96, 0), 'pull dabs every half cell'))
    # the spray can's random numbers: the port's xorshift and seed sequence
    r = spray.Random()
    s = r.next_stroke()
    items.append((s == (spray.SEED * 1664525 + 1013904223) & 0xffffffff, 'seed sequence'))
    x = s
    x ^= (x << 13) & 0xffffffff
    x ^= x >> 17
    x ^= (x << 5) & 0xffffffff
    items.append((r.next() == x, 'xorshift'))
    sv = spray.Survey(1000, 1000, 64, rects=[(100, 100, 200, 200)], anchors=[(500, 500)],
                      ovals=[(800, 800, 50, 25)])
    items.append(([sv.fits(*p) for p in ((5, 500), (150, 150), (510, 510), (800, 820), (300, 300), (800, 830))] ==
                  [spray.R_OUT, spray.R_PART, spray.R_SPACE, spray.R_OVAL, -1, -1], 'free test'))
    items.append(([len(x) for x in spray.SETS] == [21, 21, 3, 4, 3, 8] and len(spray.SET_TITLES) == 6, 'sets'))
    # Snap, Align, the volumes
    items.append(([edittools.snap(v, 64) for v in (31, 32, 95, -1, -33)] == [0, 64, 64, 0, -64], 'snap'))
    row, mv = edittools.align_moves([(0, 10), (100, 30), (50, 25)], (50, 25))
    items.append((row and mv == [(0, 15), (0, -5), (0, 0)], 'align row'))
    lv = synth_nodes(('a', 0, 0, ''))
    p = lv.parts[0]
    act = p.node.block('Activity').block('Activity')
    act.children += [tf.Entry('Trigger Radius', '40'), tf.Entry('Max Distance', '300'),
                     tf.Entry('Radius Sqrd', '9'), tf.Entry('X Radius', '80'), tf.Entry('YX Ratio', '0.5')]
    vs = edittools.volumes(p)
    items.append(([(v.field, v.rx, v.ry, v.oval) for v in vs] ==
                  [('Trigger Radius', 40, 40, False), ('Max Distance', 300, 300, False),
                   ('X Radius / YX Ratio', 80, 40, True)], 'volumes'))
    found, exact = edittools.same_name(synth_nodes(('Beam', 0, 0, ''), (' beam ', 1, 1, ''), ('x', 2, 2, '')).parts,
                                       'Beam')
    items.append((len(found) == 2 and exact == 1, 'same name, folded'))
    checks('Rules: Pull Ground, spray random numbers and free test, snap, align, volumes, same name', items)
    test_rules_edz2()


class FakeCatalog:
    """A catalogue of two models for ``edittools.replace_by_model``: their default objects as text."""

    def __init__(self, defaults: dict[str, tuple[str, str, list[str]]]):
        from types import SimpleNamespace
        self.models = {m: SimpleNamespace(path=m, sequences=seqs, default_sequence=seqs[0], text=t)
                       for m, (t, _c, seqs) in defaults.items()}

    def make_node(self, m):
        return tf.loads(self.models[m].text).children[0]


def test_rules_edz2():
    """Batch EDZ-2: Align with options and Replace by a model, without game data."""
    items = []
    r = [(0, 0, 10, 10), (20, 5, 40, 25), (50, 50, 60, 70)]
    A = edittools.align_offsets
    items.append((A(r, 'left', edittools.REF_LAST, 2) == [(50, 0), (30, 0), (0, 0)], 'left edges on the last'))
    items.append((A(r, 'left', edittools.REF_BOUNDS, 2) == [(0, 0), (-20, 0), (-50, 0)], 'left edges on the bounds'))
    items.append((A(r, 'right', edittools.REF_BOUNDS) == [(50, 0), (20, 0), (0, 0)], 'right edges on the bounds'))
    items.append((A(r, 'hcentre', edittools.REF_LAST, 0) == [(0, 0), (-25, 0), (-50, 0)], 'centres on the first'))
    items.append((A(r, 'vcentre', edittools.REF_BOUNDS) == [(0, 30), (0, 20), (0, -25)], 'middles on the bounds'))
    items.append((A(r, 'bottom', edittools.REF_LAST, 2, 32) == [(0, 54), (0, 39), (0, -6)],
                  'bottom edges on the grid line 64'))
    items.append((A(r, 'vdistribute') == [(0, 0), (0, 18), (0, 0)], 'distribute vertically (middles 5, 15+18, 60)'))
    items.append((A(r[:2], 'hdistribute') == [(0, 0), (0, 0)], 'distribute needs three'))
    items.append((A([(0, 0, 4, 4), (100, 0, 104, 4), (10, 0, 14, 4), (200, 0, 204, 4)], 'hdistribute', grid=8)
                  == [(0, 0), (34, 0), (60, 0), (0, 0)], 'distribute in the order of the middles, on the grid (72, 136)'))
    base = ('Level Part=CEntityBase\r\n{{\r\n\tName={name}\r\n\tCollideable={col}\r\n\tModel={model}\r\n'
            '\tPosition X={x}\r\n\tPosition Y={y}\r\n\tCur Sequence={seq}\r\n\tCurrent Frame={frame}\r\n}}\r\n')
    walker = ('Level Part=CEntityWalking\r\n{\r\n\tName=\r\n\tModel=Characters/Bug\r\n\tPosition X=0\r\n'
              '\tPosition Y=0\r\n\tHome Pos X=0\r\n\tHome Pos Y=0\r\n\tHit Points=50\r\n\tMovement Angle=0\r\n'
              '\tCur Sequence=Walk\r\n}\r\n')
    cat = FakeCatalog({'Env/Tree': (base.format(name='', col=1, model='Env/Tree', x=0, y=0, seq='Idle', frame=0),
                                    'CEntityBase', ['Idle', 'Sway']),
                       'Characters/Bug': (walker, 'CEntityWalking', ['Walk'])})
    old = Level.from_bytes(('CLayerSaveData\r\n{\r\n\tTree List=CSortList2D\r\n\t{\r\n' +
                            base.format(name='rock7', col=0, model='Env/Rock', x=310, y=-45.5, seq='Sway', frame=3)
                            .replace('Level Part', '\t\tLevel Part').replace('\r\n\t', '\r\n\t\t\t')
                            .replace('\r\n{', '\r\n\t\t{').replace('\r\n}', '\r\n\t\t}') +
                            '\t}\r\n}\r\n').encode('latin-1')).parts[0]
    rp = edittools.replace_by_model(cat, old, 'Env/Tree')
    n = rp.node
    items.append((rp.same_class and n.get('Model') == 'Env/Tree' and n.get('Cur Sequence') == 'Sway' and
                  n.get('Current Frame') == '0' and n.get('Name') == 'rock7' and n.get('Collideable') == '0' and
                  n.get('Position Y') == '-45.5' and rp.sequence is None and 'Collideable' in rp.kept,
                  f'same class: fields kept, model and frame new ({rp.kept})'))
    old.node.set('Cur Sequence', 'Roll')
    rp = edittools.replace_by_model(cat, old, 'Env/Tree')
    items.append((rp.node.get('Cur Sequence') == 'Idle' and rp.sequence == 'Idle', 'a missing sequence: the start one'))
    rp = edittools.replace_by_model(cat, old, 'Characters/Bug')
    n = rp.node
    items.append((not rp.same_class and n.value == 'CEntityWalking' and n.get('Name') == 'rock7' and
                  n.get('Position X') == '310' and n.get('Home Pos Y') == '-45.5' and n.get('Hit Points') == '50' and
                  n.get('Collideable') is None and rp.kept == ['Name', 'Position X', 'Position Y', 'Home Pos X',
                                                                'Home Pos Y'],
                  f'another class: the default object with name and position ({rp.kept})'))
    items.append((edittools.replace_by_model(cat, old, 'Nope') is None, 'unknown model: nothing'))
    from zaxeditor.spraytool import with_default_collision
    t = tf.loads('Level Part=CEntityBase\r\n{\r\n\tName=\r\n\tCollideable=0\r\n}\r\n').children[0]
    with_default_collision(t, cat.make_node('Env/Tree'))
    t2 = tf.loads('Level Part=CEntityBase\r\n{\r\n\tName=\r\n\tCollideable=0\r\n}\r\n').children[0]
    with_default_collision(t2, cat.make_node('Characters/Bug'))
    items.append((t.get('Collideable') == '1' and t2.item('Collideable') is None,
                  'spray Collision: the default object\'s Collideable, or none'))
    checks('Rules EDZ-2: Align with options, Replace by a model, the spray can\'s Collision', items)


# --- with game data ---------------------------------------------------------------------------------------------------

def find_data(arg):
    if arg:
        return arg
    if os.environ.get('ZAX_DATA'):
        return os.environ['ZAX_DATA']
    try:
        from zaxtools import game_paths
        return str(game_paths.data_dat())
    except Exception:       # noqa: BLE001 - no game data: the tests without it
        return None


def changed_only_added(before: bytes, after: bytes) -> tuple[int, int]:
    """(lines removed or changed, lines added) of a level's text."""
    a, b = before.decode('latin-1').split('\r\n'), after.decode('latin-1').split('\r\n')
    rem = add = 0
    for op in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op[0] in ('replace', 'delete'):
            rem += op[2] - op[1]
        if op[0] in ('replace', 'insert'):
            add += op[4] - op[3]
    return rem, add


def diff_lines(before: bytes, after: bytes) -> list[str]:
    a, b = before.decode('latin-1').split('\r\n'), after.decode('latin-1').split('\r\n')
    return [d for d in difflib.unified_diff(a, b, lineterm='', n=0) if d[:1] in '+-' and d[:3] not in ('+++', '---')]


# Lines of shipped levels the port's writer leaves out of a part it writes (fields the 1308 exe does not have)
# [verified: the in-game entries "Jungle plants" and "Robot test" of zax-redone runs/ed15 against their levels]
WRITER_DROPS = {'Occludes Sound', 'Targeting Point', 'Is Part Of Client Side Data', 'Updates On Client Side'}


def _without_drops(text: str) -> str:
    return '\r\n'.join(x for x in text.split('\r\n') if x.lstrip('\t').split('=')[0] not in WRITER_DROPS)


def port_split(data: bytes):
    """The port's reader (zax-redone edit_scrap.cpp ``split`` and ``header``, line for line): (Name, Folder, parts)."""
    t, n = data, len(data)
    lines, pos = [], 0
    while pos < n:
        i = t.find(b'\n', pos)
        i = n if i < 0 else i
        e = i - 1 if i > pos and t[i - 1:i] == b'\r' else i
        lines.append((pos, e))
        pos = i + 1 if i < n else n

    def is_line(s, e, c):
        while s < e and t[s:s + 1] == b'\t':
            s += 1
        return e == s + 1 and t[s:s + 1] == c
    k = depth = 0
    hend, in_part = n, False
    for j, (s, e) in enumerate(lines):
        if is_line(s, e, b'{'):
            depth += 1
            continue
        if is_line(s, e, b'}'):
            if depth > 0:
                depth -= 1
                if depth == 0 and in_part:
                    k += 1
                    in_part = False
            continue
        if depth == 0 and not in_part and e > s and b'=' not in t[s:e]:
            if j + 1 < len(lines) and is_line(*lines[j + 1], b'{'):
                if hend == n:
                    hend = s
                in_part = True

    def header(key):
        for s, e in lines:
            if s >= hend:
                break
            if t[s:e].startswith(key + b'='):
                return t[s + len(key) + 1:e].decode('latin-1')
        return None
    return header(b'Name'), header(b'Folder'), k


def grab(widget):
    """The widget drawn on its window colour (an offscreen window shown leaves the unfilled backgrounds black)."""
    from PySide6.QtGui import QPixmap
    pm = QPixmap(widget.size())
    pm.fill(widget.palette().window().color())
    widget.render(pm)
    return pm


def saved_ok(W, keep: Path, name: str, orig: bytes, changed) -> list:
    """The level as saved now: kept, checked by zaxtools' level check (no error, no warning beyond the shipped
    level's) and its lines against the shipped level: ``changed`` the field prefixes a changed line may have (() only
    added lines, None anything)."""
    data = W.w.level.to_bytes()
    (keep / f'{name}.zax').write_bytes(data)
    out = []
    if changed is not None:
        a, b = orig.decode('latin-1').split('\r\n'), data.decode('latin-1').split('\r\n')
        bad = 0
        for op in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
            if op[0] in ('replace', 'delete'):
                bad += sum(1 for x in a[op[1]:op[2]] if not x.lstrip('\t').startswith(tuple(changed)))
        out.append((bad == 0, f'{name}: changed lines only {changed or "(added lines only)"} ({bad} others)'))
    c0, c1 = W.check(Level.from_bytes(orig)), W.check(Level.from_bytes(data))
    out.append((c1['error'] == 0 and c1['warning'] <= c0['warning'] + 0, f'{name}: level check {c1} (shipped {c0})'))
    return out


class Win:
    """The main window in a temporary world."""

    def __init__(self, data: str, tmp: Path):
        from PySide6.QtWidgets import QApplication
        self.data = data
        # the editor's settings in a temporary INI file (zaxeditor.settings); QSettings.setDefaultFormat would not
        # reach QSettings(org, app) and the user's own settings would be written (review 5, P63-1)
        os.environ[zaxeditor.SETTINGS_ENV] = str(tmp / 'settings' / 'Zax-Editor.ini')
        self.app = QApplication.instance() or QApplication([])
        from zaxeditor import app as appmod
        from zaxeditor import msgbox
        self.msgs = []
        msgbox.warning = lambda *a, **k: self.msgs.append(a) or msgbox.QMessageBox.Ok
        msgbox.information = lambda *a, **k: self.msgs.append(a) or msgbox.QMessageBox.Ok
        msgbox.question = lambda *a, **k: msgbox.QMessageBox.Yes
        cache = tmp / 'cache'
        cache.mkdir(exist_ok=True)
        from PySide6.QtCore import QStandardPaths
        user_cache = Path(QStandardPaths.writableLocation(QStandardPaths.GenericCacheLocation)) / appmod.APP
        for f in glob.glob(str(user_cache / '*.json')):       # read only: copied
            shutil.copy(f, cache)
        appmod.MainWindow.cache_dir = lambda _self: cache
        s = zaxeditor.settings(appmod.APP)
        assert s.fileName() == os.environ[zaxeditor.SETTINGS_ENV], s.fileName()
        s.setValue('data', data)
        s.setValue('output', str(tmp / 'out'))
        s.setValue('scrapbook_folder', str(tmp / 'ScrapBook'))
        s.sync()
        self.w = appmod.MainWindow()
        self.w.resize(1500, 950)
        self.w.show()                     # offscreen: the layout gets its sizes
        self.ds = self.w.data_source()
        t = time.time()
        while self.w.catalog is None and time.time() - t < 300:
            self.app.processEvents()
            time.sleep(0.05)

    def load(self, rel: str) -> bytes:
        data = self.ds.read(rel)
        self.w.load(data, ('data', rel))
        self.app.processEvents()
        return data

    def select(self, parts, clear=True):
        """Select parts one after the other (as clicks with Ctrl), so the window keeps their order."""
        sc = self.w.scene
        if clear:
            sc.clearSelection()
        for p in parts:
            sc.item_for(p).setSelected(True)
        self.app.processEvents()

    def check(self, level: Level) -> dict:
        from zaxtools import levelcheck
        f = levelcheck.check(level, self.w._check_context())
        return levelcheck.counts(f)

    def shot(self, shots: Path | None, name: str, rect=None):
        if shots is None:
            return
        self.app.processEvents()
        if rect is not None:
            from PySide6.QtCore import QRectF
            from PySide6.QtCore import Qt
            x0, y0, x1, y1 = rect
            self.w.view.fitInView(QRectF(x0, y0, x1 - x0, y1 - y0), Qt.KeepAspectRatio)
            self.app.processEvents()
            time.sleep(0.6)
            self.app.processEvents()
            time.sleep(0.6)
            self.app.processEvents()
        shots.mkdir(parents=True, exist_ok=True)
        grab(self.w).save(str(shots / f'{name}.png'))


def test_window_edz2(W, rel: str, keep: Path, shots: Path | None):
    """Batch EDZ-2 in the window: Align with its dialog's options and Replace by the Models panel's model."""
    from zaxeditor import aligndlg
    w = W.w
    items = []
    orig = W.load(rel)
    vis = [p for p in w.level.parts if p.position and p.model and w.scene.item_for(p).isVisible()
           and w.scene.part_rect(p) is not None]
    four = vis[:4]
    # the dialog: every option, the choice remembered
    dlg = aligndlg.AlignDialog(w, w.settings, 32, len(four))
    dlg.mode_buttons['bottom'].setChecked(True)
    dlg.ref_bounds.setChecked(True)
    dlg.snap.setChecked(True)
    c = dlg.choice()
    items.append((c == ('bottom', edittools.REF_BOUNDS, True) and w.settings.value(aligndlg.SETTING_MODE) == 'bottom',
                  f'dialog choice {c} remembered'))
    dlg2 = aligndlg.AlignDialog(w, w.settings, 32, len(four))
    items.append((dlg2.mode() == 'bottom' and dlg2.ref_bounds.isChecked() and dlg2.snap.isChecked(), 'restored'))
    dlg2.mode_buttons['hdistribute'].setChecked(True)
    items.append((not dlg2.ref_last.isEnabled() and dlg2.snap.isEnabled(), 'distribute: no reference'))
    if shots:
        dlg2.mode_buttons['left'].setChecked(True)
        dlg2.resize(dlg2.sizeHint())
        dlg2.show()
        W.app.processEvents()
        grab(dlg2).save(str(shots / 'edz2_align_dialog.png'))
    dlg2.close()
    for mode, ref, snap in (('left', edittools.REF_LAST, False), ('vcentre', edittools.REF_BOUNDS, False),
                            ('bottom', edittools.REF_BOUNDS, True), ('hdistribute', edittools.REF_LAST, False)):
        W.select(four)
        before = [w.scene.part_rect(p) for p in four]
        moved = w.align_selection((mode, ref, snap))
        after = [w.scene.part_rect(p) for p in four]
        if mode == 'left':
            ok = len({r[0] for r in after}) == 1 and after[-1] == before[-1]
        elif mode == 'vcentre':
            ok = len({(r[1] + r[3]) // 2 for r in after}) <= 2       # whole pixels: a half may round either way
        elif mode == 'bottom':
            ok = len({r[3] for r in after}) == 1 and after[0][3] % w._snap_size == 0
        else:
            mids = sorted((r[0] + r[2]) / 2 for r in after)
            gaps = [b - a for a, b in zip(mids, mids[1:])]
            ok = max(gaps) - min(gaps) <= 2
        items.append((moved and ok and w.undo.count() == 1, f'{mode} ({ref}, snap {snap}): one step'))
        W.shot(shots, f'edz2_align_{mode}', (min(r[0] for r in before + after) - 200,
                                              min(r[1] for r in before + after) - 200,
                                              max(r[2] for r in before + after) + 200,
                                              max(r[3] for r in before + after) + 200))
        items += saved_ok(W, keep, f'EDZ2 Align {mode} Cave1', orig,
                          ('Position X=', 'Position Y=', 'Home Pos X=', 'Home Pos Y='))
        w.undo.undo()
        items.append((w.level.to_bytes() == orig, f'{mode} undone'))
    # Replace by the Models panel's model: one of the same class, one of another class
    cat = w.catalog
    target = next(m for m, _k in spray.SETS[2] if m in cat.models and cat.make_node(m).value == 'CEntityBase')
    same = next(p for p in vis if p.cls == 'CEntityBase' and p.model != target)
    other = next(p for p in vis if p.cls != 'CEntityBase' and p.name and p.cls == cat.make_node(p.model).value)
    w.models.select(target)                       # the model browser's choice
    items.append((w.models.current_model() == target, f'{target} chosen in the Models panel'))
    W.select([same, other])
    n0 = len(w.level.parts)
    idx = [w.level.part_index(p) for p in (same, other)]
    spos, opos, oname = same.position, other.position, other.name
    ok = w.replace_by_model()
    new = [w.level.parts[i] for i in idx]
    items.append((ok and len(w.level.parts) == n0 and w.undo.count() == 1 and all(p.model == target for p in new),
                  f'both replaced by {target} in their places, one step'))
    items.append((new[0].position == spos and new[1].position == opos and new[1].name == oname and
                  new[1].cls == 'CEntityBase', 'position and name kept, the other class became the default object'))
    keys_old, keys_new = [getattr(c, 'key', None) for c in same.node.children], \
        [getattr(c, 'key', None) for c in new[0].node.children]
    items.append((keys_old == keys_new or set(keys_old) - {'Child List'} <= set(keys_new),
                  'same class: the lines of the old part'))
    msg = w.statusBar().currentMessage()
    items.append(('same class' in msg and 'another class' in msg and 'Name' in msg, f'message: {msg[:110]}…'))
    W.shot(shots, 'edz2_replace_by_model', (spos[0] - 300, spos[1] - 300, spos[0] + 300, spos[1] + 300))
    w.undo.undo()
    items.append((w.level.to_bytes() == orig, 'replace undone: the level as it was'))
    w.undo.redo()
    data = w.level.to_bytes()
    (keep / 'EDZ2 Replace Cave1.zax').write_bytes(data)
    c0, c1 = W.check(Level.from_bytes(orig)), W.check(Level.from_bytes(data))
    items.append((c1['error'] == 0 and c1['warning'] <= c0['warning'], f'replaced: level check {c1} (shipped {c0})'))
    w.undo.undo()
    W.select([same])
    w.replace_by_model(target)
    items += saved_ok(W, keep, 'EDZ2 ReplaceSame Cave1', orig, ('Model=', 'Cur Sequence=', 'Current Frame='))
    w.undo.undo()
    W.select([])
    k = w.undo.index()
    items.append((not w.replace_by_model(target) and w.undo.index() == k, 'nothing selected: nothing replaced'))
    items.append((w.level.to_bytes() == orig, 'everything undone'))
    checks('Align with options and Replace by a model on Cave1 (EDZ-2)', items)


def test_window(data: str, tmp: Path, compare: list[str], reads: list[str], keep: Path | None, shots: Path | None):
    W = Win(data, tmp)
    w = W.w
    if w.catalog is None:
        report('Window: the catalogue', 0, 1, 'not ready')
        return
    keep = keep or tmp / 'keep'
    keep.mkdir(parents=True, exist_ok=True)

    # --- Scrap Book: entries of the in-game editor read and written again byte for byte ---------------------------
    items = []
    for d in reads:
        es = scrapfile.scan(Path(d))
        bad = [str(e.path) for e in es if len(scrapfile.parts_of(e.path.read_bytes())) != e.parts or e.parts < 1]
        n_files = len(list(Path(d).rglob('*.txt')))
        items.append((not bad and len(es) == n_files, f'{d}: {len(es)} of {n_files} entries loaded {bad[:2]}'))
        print(f'      read {len(es)} entries in {len({e.folder.lower() for e in es})} folders below {d}')
    checks('Scrap Book: entries written elsewhere load', items or [(True, 'none given')])
    items, same, kinds = [], 0, {}
    for k, c in enumerate(compare):
        src = Path(c).read_bytes()
        h = scrapfile.header(scrapfile._text(src))
        rel = f'Levels/{h["Origin"]}.zax'
        if not W.ds.exists(rel):
            items.append((False, f'{c}: origin level {rel} missing'))
            continue
        W.load(rel)
        texts = [_without_drops(scrapfile.part_text(n)) for n in scrapfile.parts_of(src)]
        by_text = {}
        for p in w.level.parts:
            by_text.setdefault(_without_drops(scrapfile.part_text(p.node)), []).append(p)
        parts = [by_text.get(t, [None])[0] for t in texts]
        if None in parts:
            items.append((False, f'{Path(c).name}: {parts.count(None)} parts not found in its origin level'))
            continue
        p = w.write_scrap(parts, h['Name'], h['Folder'], root=tmp / f'cmp{k}')
        mine = p.read_bytes() if p is not None else b''
        d = diff_lines(src, mine)
        sizes = [x for x in d if x[1:].startswith('Size=')]
        drops = [x for x in d if x[0] == '+' and x[1:].lstrip('\t').split('=')[0] in WRITER_DROPS]
        rest = [x for x in d if x not in sizes and x not in drops]
        kind = 'same' if mine == src else 'size' if not drops and not rest else 'drops' if not rest else 'other'
        kinds[kind] = kinds.get(kind, 0) + 1
        same += mine == src
        if mine != src:
            print(f'      {Path(c).name}: differing lines: {d[:6]}{" …" if len(d) > 6 else ""}')
        port = port_split(mine)
        items.append((not rest and port == (h['Name'], h['Folder'], len(texts)),
                      f'{Path(c).name}: {len(parts)} parts, port reader {port}'))
        if p is not None:
            (keep / 'entries').mkdir(exist_ok=True)
            shutil.copy(p, keep / 'entries' / f'{k:03d} {Path(c).name}')
    if compare:
        print(f'      {same} of {len(compare)} entries the same file byte for byte; by kind {kinds} (size: only the '
              f'Size line; drops: the level\'s lines the port\'s writer leaves out, kept by zax-editor)')
    checks('Scrap Book: entries of the port written again by zax-editor and read by the port\'s rules', items or
           [(True, 'none given')])

    # --- Scrap Book: add from a selection (in pick order), place twice with unique names, undo, save -------------
    items = []
    W.load('Levels/ACT 1/M5/05 Azah-Pan Cave3.zax')
    door = w.level.find('door1')
    switch = next(p for p in w.level.parts if any(
        e.key == 'Door Name' and e.value == 'door1' for e in scrapfile.ref_entries(p.node)))
    W.select([door, switch])
    items.append((w._sel_order[-1] == id(switch.node), 'pick order kept'))
    from zaxeditor import scrapbook
    real = scrapbook.EntryDialog

    class Auto(real):
        def exec(self):
            self.name.setText('Cave door and switch')
            self.folder.setText('Own/Doors')
            return 1
    scrapbook.EntryDialog = Auto
    try:
        w.add_to_scrapbook()
    finally:
        scrapbook.EntryDialog = real
    entry = scrapfile.find(w.scrap_panel.entries, 'Cave door and switch', 'Own/Doors')
    items.append((entry is not None and entry.parts == 2, 'added from the selection'))
    W.shot(shots, 'edz1_scrapbook_entry_added', (2000, 1500, 2700, 2050))
    rel = 'Levels/ACT 2/M9/09 Assimilate Cave1.zax'
    orig = W.load(rel)
    n0 = len(w.level.parts)
    w.scrap_panel.choose(entry.key)
    w.arm_scrap(entry)
    bx, by = next(p for p in w.level.parts if p.name.strip().casefold() == 'beam1g').position
    at1, at2 = (int(bx) + 150, int(by) + 120), (int(bx) + 350, int(by) + 120)
    new1 = w.place_scrap(entry, at1)
    new2 = w.place_scrap(entry, at2)
    names = sorted(p.name for p in new1 + new2 if p.name)
    sw2 = [p for p in new2 if not p.name][0]
    swref = [e.value for e in scrapfile.ref_entries(sw2.node) if e.key == 'Door Name']
    items.append((names == ['door1', 'door1_2'] and swref == ['door1_2'], f'unique names {names}, reference {swref}'))
    items.append((len(w.level.parts) == n0 + 4 and w.undo.count() == 2, 'two placings, two undo steps'))
    rects = [w.scene.part_rect(p) for p in new1]
    mx = (min(r[0] for r in rects) + max(r[2] for r in rects)) / 2
    items.append((abs(mx - at1[0]) <= 1, f'the group\'s middle at the click ({mx})'))
    W.shot(shots, 'edz1_scrapbook_placed_twice', (at1[0] - 350, at1[1] - 300, at2[0] + 350, at2[1] + 300))
    w.undo.undo()
    items.append((len(w.level.parts) == n0 + 2, 'undo'))
    w.undo.redo()
    saved = w.level.to_bytes()
    (keep / 'EDZ1 Scrap Cave1.zax').write_bytes(saved)
    rem, add = changed_only_added(orig, saved)
    c0, c1 = W.check(Level.from_bytes(orig)), W.check(Level.from_bytes(saved))
    items.append((rem == 0 and add > 0, f'only lines added ({add}), none changed ({rem})'))
    items.append((c1['error'] == c0['error'] == 0, f'level check {c1} (shipped {c0})'))
    # the placing tool: a click places, the tool stops; rename and delete through the window
    w.arm_scrap(entry)
    tool = w.view.tool
    n1 = len(w.level.parts)
    tool.press(float(at1[0]), float(at1[1] + 300), False)
    items.append((len(w.level.parts) == n1 + 2 and w.view.tool is None, 'a click with the armed entry places it'))
    w.undo.undo()

    class Ren(real):
        def exec(self):
            self.name.setText('Door pair')
            self.folder.setText('Own/Renamed')
            return 1
    scrapbook.EntryDialog = Ren
    try:
        w.rename_scrap(entry)
    finally:
        scrapbook.EntryDialog = real
    ren = scrapfile.find(w.scrap_panel.entries, 'Door pair', 'Own/Renamed')
    items.append((ren is not None and not entry.path.exists() and w.scrap_panel.chosen() is not None
                  and w.scrap_panel.chosen().path == ren.path, 'renamed through the window'))
    w.delete_scrap(ren)
    items.append((not ren.path.exists() and not w.scrap_panel.entries, 'deleted through the window'))
    checks('Scrap Book: add, place twice, unique names, references, undo, saved level', items)

    # --- the selection tools, hide, snap, align, replace, paste path, counter, volumes on Cave1 ------------------
    items = []
    W.load(rel)
    orig = W.load(rel)
    beams = [p for p in w.level.parts if p.name and p.name.strip().casefold() == 'beam1g']
    if beams:
        W.select([beams[0]])
        w.select_same_name()
        sel = w.scene.selected_parts()
        items.append((len(sel) == len(beams), f'same name: {len(sel)} of {len(beams)}'))
        W.shot(shots, 'edz1_select_same_name')
    p0 = next(p for p in w.level.parts if p.position and p.model and w.scene.item_for(p).isVisible())
    W.select([p0])
    w.select_all_touching()
    touch = w.scene.selected_parts()
    r0 = w.scene.part_rect(p0)
    items.append((all(edittools.meets(w.scene.part_rect(p), r0) for p in touch) and p0 in touch,
                  f'all touching: {len(touch)}'))
    from PySide6.QtCore import QPointF
    x, y = p0.position
    w.view.last_click = QPointF(x, y)
    under = [it for it in w.scene.items(QPointF(x, y)) if w._root_item(it) is not None]
    w.select_next_touching()
    first = w.scene.selected_parts()
    w.select_next_touching()
    second = w.scene.selected_parts()
    items.append((len(first) == 1 and (len({id(i) for i in under}) < 2 or first != second), 'next touching cycles'))
    W.select([p0])
    w.hide_selection()
    items.append((not w.scene.item_for(p0).isVisible() and id(p0.node) in w.scene.hidden, 'hidden'))
    w.hide_selection()
    items.append((w.scene.item_for(p0).isVisible() and not w.scene.hidden, 'shown again'))
    items.append((w.level.to_bytes() == orig and w.undo.count() == 0, 'hide changes nothing in the level'))
    # snap: a drag of 37, 23 pixels lands the anchor on the 64 grid
    w.snap_action.setChecked(True)
    w._set_snap_size(64)
    W.select([p0])
    it = w.scene.item_for(p0)
    it.setPos(it.pos() + QPointF(37, 23))
    w._commit_move()
    nx, ny = p0.position
    items.append((int(nx) % 64 == 0 and int(ny) % 64 == 0 and w.undo.count() == 1, f'snapped to {nx}, {ny}'))
    w.undo.undo()
    items.append((p0.position == (x, y), 'snap undone'))
    w.snap_action.setChecked(False)
    # align three parts
    three = [p for p in w.level.parts if p.position and w.scene.item_for(p).isVisible()][:3]
    W.select(three)
    w.align_selection(('row_column', edittools.REF_LAST, False))
    ys = {int(p.position[1]) for p in three}
    xs = {int(p.position[0]) for p in three}
    items.append((len(ys) == 1 or len(xs) == 1, f'aligned (x {len(xs)}, y {len(ys)})'))
    W.shot(shots, 'edz1_aligned')
    items += saved_ok(W, keep, 'EDZ1 Align Cave1', orig, ('Position X=', 'Position Y=', 'Home Pos X=', 'Home Pos Y='))
    w.undo.undo()
    # replace and paste path
    W.select([p0])
    w.copy_selection()
    victims = [p for p in w.level.parts if p.position and p is not p0 and p.model and not p.name][:2]
    W.select(victims)
    vpos = [p.position for p in victims]
    n0 = len(w.level.parts)
    w.replace_by_clipboard()
    items += saved_ok(W, keep, 'EDZ1 Replace Cave1', orig, None)
    newpos = sorted(p.position for p in w.scene.selected_parts())
    near = len(newpos) == len(vpos) and all(abs(a[0] - b[0]) < 1 and abs(a[1] - b[1]) < 1
                                            for a, b in zip(newpos, sorted(vpos)))
    items.append((len(w.level.parts) == n0 and near and w.undo.count() == 1,
                  'replaced by the clipboard, one step'))
    w.undo.undo()
    items.append((w.level.to_bytes() == orig, 'replace undone: the level as it was'))
    poly = next(p for p in w.level.parts if p.position is None and p.polygon and w.scene.item_for(p) is not None)
    from zaxeditor import polyedit
    pts, _ = polyedit.ring(poly.polygon)
    w.scene.clearSelection()
    w.scene.item_for(poly).setVisible(True)
    w.scene.item_for(poly).setSelected(True)
    W.app.processEvents()
    w.paste_path()
    items.append((len(w.level.parts) == n0 + len(pts) and w.undo.count() == 1, f'paste path: {len(pts)} copies'))
    W.shot(shots, 'edz1_paste_path')
    items += saved_ok(W, keep, 'EDZ1 PastePath Cave1', orig, ())
    w.undo.undo()
    c = edittools.count(w.level)
    items.append((c.parts == n0 and sum(n for _, n in c.classes) == n0, f'item counter {c.parts} parts, '
                  f'{len(c.classes)} classes, {c.models} models'))
    w.item_counter()
    W.app.processEvents()
    if shots:
        grab(w._counter_dialog).save(str(shots / 'edz1_item_counter.png'))
    w._counter_dialog.close()
    w.volumes_action.setChecked(True)
    nv = len(w.volume_overlay.items)
    items.append((nv > 0, f'volumes: {nv} drawn'))
    W.shot(shots, 'edz1_volumes')
    w.volumes_action.setChecked(False)
    items.append((w.level.to_bytes() == orig, 'everything undone: the level as it was'))
    checks('Selection and arrange tools on Cave1', items)
    test_window_edz2(W, rel, keep, shots)

    # --- Pull Ground ---------------------------------------------------------------------------------------------
    items = []
    orig = W.load(rel)
    w.pull_action.setChecked(True)
    tool = w.ground_tool
    items.append((w.view.tool is tool and tool.pull and not w.ground_action.isChecked(), 'pull tool on'))
    w.ground_panel.list.setCurrentRow(0)
    tool.press(1500, 1500, False)
    for k in range(1, 11):
        tool.move(1500 + 30 * k, 1500 + 10 * k)
    tool.release()
    after = w.level.to_bytes()
    dl = diff_lines(orig, after)
    items.append((dl and all(x[1:].startswith('\t\t\tElevations Row ') or x[1:].startswith('\t\tElevations Row ')
                             or 'Elevations Row' in x for x in dl), f'only Elevations rows changed ({len(dl) // 2})'))
    items.append((w.undo.count() == 1 and w.undo.text(0) == 'Pull ground', 'one undo step'))
    W.shot(shots, 'edz1_pull_ground', (1200, 1250, 2100, 1900))
    items += saved_ok(W, keep, 'EDZ1 Pull Cave1', orig, ('Elevations Row ',))
    w.undo.undo()
    items.append((w.level.to_bytes() == orig, 'undone'))
    w.escape()
    items.append((w.view.tool is None and not w.pull_action.isChecked(), 'Esc stops'))
    checks('Pull Ground', items)

    # --- the spray can -----------------------------------------------------------------------------------------
    items = []
    jrel = 'Levels/ACT 2/M12/12 WaterSecretJungle.zax'
    orig = W.load(jrel)
    n0 = len(w.level.parts)
    w.spray_action.setChecked(True)
    items.append((w.view.tool is w.spray_tool, 'spray tool on'))
    st = w.spray_tool
    t0 = time.time()
    rect = (1302, 2410, 4073, 4029)
    n = st.fill(rect)
    dt = time.time() - t0
    items.append((n > 0 and len(w.level.parts) == n0 + n and w.undo.count() == 1, f'area fill: {n} parts '
                  f'({dt:.1f} s)'))
    added = w.level.parts[n0:]
    items.append((all(p.get('Collideable') == '0' and not p.name for p in added), 'Collideable=0, no name'))
    sv = spray.survey(w.level, w.scene.part_rect, 0, w._check_context().way_map(Level.from_bytes(orig)))
    hits = [(p.position, sv.fits) for p in added]
    way_ok = all(sv.nodes.nearest(int(x), int(y), spray.WAY_CLEAR) is None and
                 not sv.builder.blocked(float(x), float(y), float(spray.BLOCK_R)) for (x, y), _ in hits)
    items.append((way_ok, 'way points and collision kept free'))
    W.shot(shots, 'edz1_spray_area_filled', rect)
    first = [p.position for p in added]
    st.reroll()
    again = [p.position for p in w.level.parts[n0:]]
    items.append((w.undo.count() == 1 and again != first and len(w.level.parts) > n0, f'roll again: {len(again)} parts'))
    w.undo.undo()
    items.append((w.level.to_bytes() == orig, 'undone'))
    w.undo.redo()
    w.spray_panel.mode.setCurrentIndex(0)
    st.press(2000, 3000, False)
    for k in range(1, 8):
        st.move(2000 + 60 * k, 3000 + 20 * k)
    st.release()
    items.append((w.undo.count() == 2, f'brush stroke: {len(w.level.parts) - n0 - len(again)} parts, one step'))
    saved = w.level.to_bytes()
    (keep / 'EDZ1 Spray WaterSecretJungle.zax').write_bytes(saved)
    rem, add = changed_only_added(orig, saved)
    c0, c1 = W.check(Level.from_bytes(orig)), W.check(Level.from_bytes(saved))
    items.append((rem == 0, f'only lines added ({add}), none changed ({rem})'))
    items.append((c1['error'] == c0['error'] == 0 and c1['warning'] == c0['warning'], f'level check {c1} (shipped {c0})'))
    # a sprayed tree against a shipped one of the same model: the same lines but Collideable and the position
    sprayed = next((p for p in w.level.parts[n0:] if p.cls == 'CEntityBase'), None)
    shipped = next((p for p in Level.from_bytes(orig).parts if sprayed is not None and p.model == sprayed.model
                    and p.cls == 'CEntityBase'), None)
    if sprayed is not None and shipped is not None:
        ka = [e.key for e in sprayed.node.children]
        kb = [e.key for e in shipped.node.children]
        diff = [e.key for e, f in zip(sprayed.node.children, shipped.node.children)
                if isinstance(e, tf.Entry) and isinstance(f, tf.Entry) and e.value != f.value]
        items.append(((ka == kb or set(ka) <= set(kb) | {'Collideable'}) and sprayed.get('Collideable') == '0',
                      f'{sprayed.model}: the fields of a shipped one ({len(ka)} of {len(kb)} lines; '
                      f'{"default object" if ka == kb else "minimal object"}), Collideable=0'))
    w.escape()
    checks('Spray can: fill, roll again, brush, undo, saved level', items)
    # batch EDZ-2: the Collision check box (off by default, remembered): on, the parts keep their default Collideable
    items = []
    from zaxeditor import apptools
    items.append((not w.spray_panel.collision.isChecked(), 'Collision off by default'))
    orig = W.load(jrel)
    n0 = len(w.level.parts)
    w.spray_panel.collision.setChecked(True)
    items.append((w.settings.value(apptools.SPRAY_COLLISION, False, type=bool), 'Collision remembered'))
    w.spray_action.setChecked(True)
    rect = (1302, 2410, 2600, 3300)
    n = st.fill(rect)
    added = w.level.parts[n0:]
    want = [w.catalog.make_node(p.model).get('Collideable') for p in added]
    got = [p.get('Collideable') for p in added]
    items.append((n > 0 and got == want, f'{n} parts with their default Collideable ({sorted(set(map(str, got)))})'))
    W.shot(shots, 'edz2_spray_collision_on', rect)
    saved = w.level.to_bytes()
    (keep / 'EDZ2 SprayCollision WaterSecretJungle.zax').write_bytes(saved)
    rem, add = changed_only_added(orig, saved)
    c0, c1 = W.check(Level.from_bytes(orig)), W.check(Level.from_bytes(saved))
    items.append((rem == 0 and c1['error'] == 0 and c1['warning'] == c0['warning'],
                  f'only lines added ({add}); level check {c1} (shipped {c0})'))
    w.undo.undo()
    w.spray_panel.collision.setChecked(False)
    n = st.fill(rect)
    items.append((n > 0 and all(p.get('Collideable') == '0' for p in w.level.parts[n0:]), 'off again: Collideable=0'))
    w.undo.undo()
    items.append((w.level.to_bytes() == orig, 'undone'))
    if shots:
        w.show_panel(w.spray_dock)
        W.app.processEvents()
        grab(w.spray_panel).save(str(shots / 'edz2_spray_panel.png'))
    w.escape()
    w.undo.clear()          # the undone steps go now, while the scene lives (not at the window's teardown)
    checks('Spray can: the Collision check box (EDZ-2)', items)
    test_rename_level_switch(W)
    test_review6(W, tmp)
    if shots:
        print(f'      shots in {shots}')


def test_rename_level_switch(W):
    """A label rename pending in the dialogue panel and a level change (RV-9 review 1, after the reviewer's repro
    runs/review3/rv9/scripts/ghost.py): leaving the level through File asks about the script while its Line fields can
    still be set back; a level loaded without that question drops the rename, and Discard later neither edits the old
    level nor draws its part into the new scene."""
    from PySide6.QtWidgets import QMessageBox
    from zaxeditor import msgbox
    from zaxeditor.dialogue import RenameLabelCommand, dialog_fields
    from zaxtools import rds
    w, items = W.w, []
    lv1 = 'Levels/ACT 1/M1M2/01 Main.zax'
    lv2 = next(f for f in W.ds.list('Levels/', '.zax') if f != lv1 and 'Cave' in f)
    ask = msgbox.ask_save
    asked = []
    msgbox.ask_save = lambda *a, **k: asked.append(a) or QMessageBox.Discard
    try:
        for through_file in (True, False):
            W.load(lv1)
            fields = [(p, ln, sc.value) for p, _n, sc, ln in dialog_fields(w.level) if (ln.value or '').strip()]
            p, ln, script = fields[0]
            old = ln.value
            panel = w.dialogue_panel
            panel.script_name, panel.script = script, rds.loads(f':{old}\r\nZax: hi\r\n\r\n'.encode('latin-1'))
            w.undo.push(RenameLabelCommand(panel, script, old, 'RenamedX', [(p, ln, 'RenamedX')], 'rename'))
            panel.dirty = True
            w.undo.setClean()                     # as after saving the level
            asked.clear()
            if through_file:
                left = w.maybe_discard()          # File → Open level asks this before loading
                items.append((left and asked and ln.value == old and not panel.pending,
                              f'leaving asks about the script and sets the Line back ({ln.value!r})'))
                W.load(lv2)
            else:
                W.load(lv2)
                items.append((not panel.pending, 'a level loaded directly drops the pending rename'))
                panel.dirty = True
                ok = panel.maybe_save()           # Discard
                ghost = id(p.node) in w.scene.items_by_node
                items.append((ok and not ghost and ln.value == 'RenamedX',
                              f'Discard after the switch: old part in the new scene {ghost}, old Line {ln.value!r}'))
            panel.dirty = False
            panel.pending = {}
            w.undo.clear()
    finally:
        msgbox.ask_save = ask
    checks('Dialogue: a pending label rename and a level change (RV-9 review)', items)


def _pending_rename(W, lv: str):
    """A label rename of the unsaved dialogue script pending in the level ``lv`` (as test_rename_level_switch)."""
    from zaxeditor.dialogue import RenameLabelCommand, dialog_fields
    from zaxtools import rds
    w = W.w
    W.load(lv)
    p, ln, script = next((p, ln, sc.value) for p, _n, sc, ln in dialog_fields(w.level) if (ln.value or '').strip())
    old = ln.value
    panel = w.dialogue_panel
    panel.script_name, panel.script = script, rds.loads(f':{old}\r\nZax: hi\r\n\r\n'.encode('latin-1'))
    w.undo.push(RenameLabelCommand(panel, script, old, 'RenamedX', [(p, ln, 'RenamedX')], 'rename'))
    panel.dirty = True
    return panel, ln, old


def test_review6(W, tmp: Path):
    """Review 6 (batch RV-16), the main window on shipped levels: (1) Cancel on the pending label renames before a data
    or language pack change leaves the data, the pack, the level and the script as they were; (2) a field outside
    Latin-1 when the level is read again with new data: a message, level, view and undo stay; (3) a .way that cannot
    be written: an older one is deleted, or the note says that it stays; (7) tf.Node.set's ValueError (a line end in a
    value) refused with a message before an undo command is pushed."""
    from PySide6.QtWidgets import QMessageBox
    from zaxeditor import app as appmod
    from zaxeditor import msgbox
    from zaxeditor.parts import NodeFieldsCommand
    w = W.w
    lv1 = 'Levels/ACT 1/M1M2/01 Main.zax'
    ask, answer = msgbox.ask_save, []
    msgbox.ask_save = lambda *a, **k: answer[0]
    items = []
    try:
        # (1) Cancel: nothing changes, through File → Choose game data and through the language pack
        for route in ('data', 'pack'):
            panel, ln, old = _pending_rename(W, lv1)
            ds, level, scene, n_undo = w.ds, w.level, w.scene, w.undo.count()
            pack = w.settings.value('language_pack')
            answer[:] = [QMessageBox.Cancel]
            if route == 'data':
                saved_ask = w._ask_data_path
                w._ask_data_path = lambda: str(W.data)
                try:
                    w.choose_data()
                finally:
                    w._ask_data_path = saved_ask
            else:
                w._apply_language_pack(str(tmp / 'none.red'))
            same = (w.ds is ds and w.level is level and w.scene is scene and w.undo.count() == n_undo
                    and ln.value == 'RenamedX' and bool(panel.pending) and panel.dirty
                    and w.settings.value('language_pack') == pack)
            items.append((same, f'Cancel ({route}): data, pack, level, Line and script stay ({ln.value!r})'))
            # Discard: the Line goes back first, then the level is read again with the data
            answer[:] = [QMessageBox.Discard]
            if route == 'data':
                w._ask_data_path = lambda: str(W.data)
                try:
                    w.choose_data()
                finally:
                    w._ask_data_path = saved_ask
            else:
                w._apply_language_pack(pack or None)
            from zaxeditor.dialogue import dialog_fields
            renamed = [x.value for _p, _n, _sc, x in dialog_fields(w.level) if x.value == 'RenamedX']
            items.append((w.level is not level and not panel.pending and ln.value == old and not renamed,
                          f'Discard ({route}): the Line set back ({ln.value!r}), the level read again'))
            panel.dirty = False
            panel.pending = {}
            w.undo.clear()
        # (2) a field outside Latin-1, then the level is read again: a message, nothing else changes
        W.load(lv1)
        from zaxeditor.props import EditCommand
        part = next(p for p in w.level.parts if p.node.item('Position X') is not None)
        entry = part.node.item('Position X')
        keep_value = entry.value
        w.undo.push(EditCommand(part, entry, keep_value, w._part_changed))      # one undo step: the level is unsaved
        entry.value = 'Ω'                                    # a field outside Latin-1 (as the review's scenario)
        level, scene, n_undo, n_msgs = w.level, w.scene, w.undo.count(), len(W.msgs)
        try:
            w._reopen_level()
            ok, err = True, ''
        except Exception as e:      # noqa: BLE001
            ok, err = False, f'{type(e).__name__}: {e}'
        said = W.msgs[n_msgs:]
        items.append((ok and w.level is level and w.scene is scene and w.undo.count() == n_undo
                      and not w.undo.isClean() and len(said) == 1 and 'Latin-1' in said[0][2],
                      f'not Latin-1: a message, level/view/undo stay {err} {[m[2][:60] for m in said]}'))
        # (A of the RV-16 review) the same level: a data or pack change is refused before anything switches
        ds, pack, n_msgs = w.ds, w.settings.value('language_pack'), len(W.msgs)
        w._apply_language_pack(str(tmp / 'none.red'))
        saved_ask = w._ask_data_path
        w._ask_data_path = lambda: str(W.data)
        try:
            w.choose_data()
        finally:
            w._ask_data_path = saved_ask
        said = W.msgs[n_msgs:]
        items.append((w.ds is ds and w.settings.value('language_pack') == pack and w.level is level
                      and w.scene is scene and len(said) == 2 and all('Latin-1' in m[2] for m in said),
                      f'not Latin-1: pack and data change refused before switching {[m[2][:50] for m in said]}'))
        entry.value = keep_value
        w.undo.clear()
        # (3) the .way: written / cannot be written (its older one deleted) / cannot be deleted either
        W.load('Levels/Cave1.zax' if W.ds.exists('Levels/Cave1.zax') else lv1)
        w.write_way_action.setChecked(True)
        exact = w._check_context().way_map(w.level).exact
        out = tmp / 'out' / 'Levels' / 'RV16' / 'Way.zax'
        out.parent.mkdir(parents=True, exist_ok=True)
        way = out.with_suffix('.way')
        n_msgs = len(W.msgs)
        written = w._write(out)
        items.append((written and exact and way.is_file(), f'.way written next to the level (exact {exact})'))
        real = appmod.safepath

        class Failing:
            def __getattr__(self, k):
                return getattr(real, k)

            @staticmethod
            def atomic_write(path, data):
                if Path(path).suffix == '.way':
                    raise PermissionError(13, 'locked by the running game', str(path))
                return real.atomic_write(path, data)

        appmod.safepath = Failing()
        try:
            way.write_bytes(b'stale')
            n_msgs = len(W.msgs)
            written = w._write(out)
            said = ' '.join(m[2] for m in W.msgs[n_msgs:])
            items.append((written and out.is_file() and not way.exists() and 'was deleted' in said,
                          f'.way not writable: the older one deleted and said ({said[-160:]!r})'))
        finally:
            appmod.safepath = real
        way.unlink(missing_ok=True)
        way.mkdir()                                     # neither replaceable nor deletable: a folder of that name
        (way / 'inside').write_bytes(b'')
        n_msgs = len(W.msgs)
        written = w._write(out)
        said = ' '.join(m[2] for m in W.msgs[n_msgs:])
        items.append((written and way.is_dir() and 'could not be deleted either' in said and 'stays' in said,
                      f'.way neither written nor deleted: said so ({said[-160:]!r})'))
        shutil.rmtree(way)
        w.write_way_action.setChecked(False)
        way.write_bytes(b'stale')
        w._write(out)
        items.append((not way.exists(), 'Write the way point map off: an older .way deleted (as before)'))
        # (B, C of the RV-16 review) saving into the port's game copy: the original level's .way named; the level
        # itself not writable: the .way as it was before, and the message says so
        w.write_way_action.setChecked(True)
        copy = tmp / 'portcopy'
        copy.mkdir(exist_ok=True)
        (copy / 'Zax-Data.bin').write_bytes(b'')
        (copy / 'DATA.dat').write_bytes(b'')
        rel = w.source[1]
        port_out = copy / 'Data' / rel
        port_out.parent.mkdir(parents=True, exist_ok=True)
        port_way = port_out.with_suffix('.way')
        orig_way = W.ds.exists(str(Path(rel).with_suffix('.way')))

        def failing(suffix):
            class F:
                def __getattr__(self, k):
                    return getattr(real, k)

                @staticmethod
                def atomic_write(path, data):
                    if Path(path).suffix == suffix:
                        raise PermissionError(13, 'locked', str(path))
                    return real.atomic_write(path, data)
            return F()
        appmod.safepath = failing('.way')
        try:
            port_way.write_bytes(b'stale')
            n_msgs = len(W.msgs)
            w._write(port_out)
            said = ' '.join(m[2] for m in W.msgs[n_msgs:])
            items.append((orig_way and not port_way.exists() and 'original level’s way points' in said
                          and 'File → Settings' not in said and 'builds the way points' not in said,
                          f'port, original level, .way not writable: the original .way named, no settings advice '
                          f'({said[-200:]!r})'))
        finally:
            appmod.safepath = real
        appmod.safepath = failing('.zax')
        try:
            port_out.write_bytes(b'former level')
            port_way.write_bytes(b'former way')
            n_msgs = len(W.msgs)
            r = w._write(port_out)
            said = ' '.join(m[2] for m in W.msgs[n_msgs:])
            items.append((r is False and port_way.read_bytes() == b'former way' and port_out.read_bytes() == b'former '
                          b'level' and 'Cannot be saved' in said and 'put back' in said,
                          f'port, level not writable: the former .way put back and said ({said[-160:]!r})'))
            port_way.unlink()
            n_msgs = len(W.msgs)
            r = w._write(port_out)
            said = ' '.join(m[2] for m in W.msgs[n_msgs:])
            items.append((r is False and not port_way.exists() and 'removed again' in said,
                          f'port, level not writable, no former .way: the new one removed and said ({said[-160:]!r})'))
        finally:
            appmod.safepath = real
        w.write_way_action.setChecked(False)
        # (7) a line end in a value: refused before an undo command is pushed
        part = next(p for p in w.level.parts if p.node.item('Name') is not None)
        entry = part.node.item('Name')
        before, n_undo, n_msgs = entry.value, w.undo.count(), len(W.msgs)
        w._edit(part, entry, 'two\nlines')
        items.append((entry.value == before and w.undo.count() == n_undo and len(W.msgs) == n_msgs + 1,
                      'a line break typed into a field: a message, no undo step'))
        try:
            NodeFieldsCommand(part, [('Model', 'a\r\nInjected=1')], lambda _p: None, 'x')
            refused = False
        except ValueError:
            refused = True
        items.append((refused and part.node.item('Injected') is None, 'NodeFieldsCommand refuses a line end first'))
        from zaxeditor import edittools
        saved_rbm = edittools.replace_by_model

        def raising(*_a, **_k):
            raise ValueError('line end')
        edittools.replace_by_model = raising
        try:
            W.select([part])
            w.models.current_model = lambda: next(iter(w.catalog.models))
            n_msgs = len(W.msgs)
            try:
                r = w.replace_by_model()
            except ValueError as e:
                r = f'raised {e}'
        finally:
            edittools.replace_by_model = saved_rbm
            del w.models.current_model
        items.append((r is False and w.undo.count() == n_undo and len(W.msgs) == n_msgs + 1,
                      'Replace by a model: a ValueError becomes a message, nothing pushed'))
        w.undo.clear()
    finally:
        msgbox.ask_save = ask
    checks('Review 6: data change Cancel, not Latin-1, .way write errors, line ends (RV-16)', items)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--data')
    ap.add_argument('--compare', nargs='*', default=[])
    ap.add_argument('--read', nargs='*', default=[])
    ap.add_argument('--keep')
    ap.add_argument('--shots')
    a = ap.parse_args()
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t)
        os.environ[zaxeditor.SETTINGS_ENV] = str(tmp / 'settings' / 'Zax-Editor.ini')   # never the user's settings
        test_files(tmp)
        test_rules()
        data = find_data(a.data)
        if data and Path(data).exists():
            test_window(data, tmp, a.compare, a.read, Path(a.keep) if a.keep else None,
                        Path(a.shots) if a.shots else None)
        else:
            print('(no game data: the window tests left out)')
    print(f'\nDone, {failures} failures.')
    raise SystemExit(1 if failures else 0)


if __name__ == '__main__':
    main()
