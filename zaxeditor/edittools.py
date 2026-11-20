"""The in-game editor's tools that zax-editor lacked (zax-redone batches ED-8, ED-14a: ``reimpl/src/edit_tools.cpp``,
docs/STEP3_PLAN.md "Batch ED-8", "Batch ED-14a"), without Qt so they are testable: Select Same Name, the touching test,
Snap To, Align, the Item Counter and the volumes of Show Volumes. The meanings of the developers' icons are the port's
[assumption] from their names and pictures; the rules here follow the port's code.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

from zaxtools import textformat as tf
from zaxtools.level import Level, LevelPart

SNAPS = (64, 32, 16, 8)          # Snap To's grid sizes (the port's SNAPS)
POLY_CLASSES = ('CFreeRangePoly', 'CWayPointsPolygon', 'CRenderablePolygon')


def fold(name: str) -> str:
    """A name as ``zaxtools.links`` compares another spelling: stripped, case folded."""
    return name.strip().casefold()


def same_name(parts: list[LevelPart], name: str) -> tuple[list[LevelPart], int]:
    """Select Same Name: every part named ``name`` exactly or in another spelling (stripped and folded, as
    ``zaxtools.links`` resolves one); the parts and how many of them carry it exactly."""
    f = fold(name)
    if not f:
        return [], 0
    out = [p for p in parts if p.name and fold(p.name) == f]
    return out, sum(1 for p in out if p.name == name)


def meets(a, b) -> bool:
    """Do two rectangles (x0, y0, x1, y1) overlap or touch?"""
    return a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]


def snap(v: float, size: int) -> int:
    """The nearest multiple of ``size`` (the port's ``snap``: half way rounds up)."""
    v = int(round(v))
    lo = (v // size) * size
    return lo + size if v - lo >= size / 2 else lo


def anchor_point(part: LevelPart) -> tuple[float, float] | None:
    """A part's position as moving takes it: its position, a polygon's first point."""
    if part.position is not None:
        return part.position
    pts = part.polygon
    return pts[0] if pts else None


def align_moves(points: list[tuple[float, float]], anchor: tuple[float, float]) -> tuple[bool, list[tuple[int, int]]]:
    """Align on the anchor (the last picked part): a row (every y the anchor's) when the parts spread at least as far
    along x as along y, else a column (every x the anchor's). Returns (row, the whole-pixel move of each)."""
    xs = [int(x) for x, _ in points]
    ys = [int(y) for _, y in points]
    row = max(xs) - min(xs) >= max(ys) - min(ys)
    ax, ay = int(anchor[0]), int(anchor[1])
    return row, [(0, ay - y) if row else (ax - x, 0) for x, y in zip(xs, ys)]


# --- Item Counter ---------------------------------------------------------------------------------------------------

@dataclass
class Counts:
    parts: int
    named: int
    invisible: int
    hidden: int
    children: int
    models: int
    polygons: dict[str, int]
    classes: list[tuple[str, int]]
    ais: list[tuple[str, int]]


def _ais(node: tf.Node) -> list[str]:
    act = node.block('Activity')
    return [c.value for c in act.children if isinstance(c, tf.Node) and c.value] if act is not None else []


def count(level: Level, hidden: int = 0) -> Counts:
    """The level's statistics (the port's Item Counter page): parts, named, not drawn in the game, hidden in the view,
    child objects, models used, polygons by class, the classes and the AI classes by count."""
    parts = level.parts
    classes = Counter(p.cls for p in parts)
    ais = Counter(a for p in parts for a in _ais(p.node))
    models = {p.model.lower() for p in parts if p.model}
    kids = 0
    stack = list(parts)
    while stack:
        p = stack.pop()
        ch = p.children
        kids += len(ch)
        stack += ch
    return Counts(len(parts), sum(1 for p in parts if p.name), sum(1 for p in parts if not p.drawn_in_game), hidden,
                  kids, len(models), {c: classes.get(c, 0) for c in POLY_CLASSES},
                  classes.most_common(), ais.most_common())


# --- Show Volumes -------------------------------------------------------------------------------------------------

@dataclass
class Volume:
    x: float
    y: float
    rx: float
    ry: float
    owner: str          # the part's class or the AI's
    field: str          # "Trigger Radius", "X Radius / YX Ratio" ...
    oval: bool          # an "X Radius" with its "YX Ratio"


def _num(v: str | None) -> float | None:
    try:
        return float((v or '').strip())
    except ValueError:
        return None


def _radii(node: tf.Node, x: float, y: float, owner: str) -> list[Volume]:
    out, rx = [], 0
    for c in node.children:
        if not isinstance(c, tf.Entry):
            continue
        n = c.key
        if n == 'YX Ratio' and rx:            # CTouchingOvalTriggerAI: the oval's height is X Radius times its YX Ratio
            ratio = _num(c.value)
            ry = int(rx * ratio) if ratio is not None else 0
            out.append(Volume(x, y, rx, ry if ry > 0 else rx, owner, 'X Radius / YX Ratio', True))
            rx = 0
            continue
        if not ('Radius' in n or n == 'Max Distance') or 'Sqrd' in n or 'Use Animation' in n:
            continue
        v = _num(c.value)
        if v is None:
            continue
        r = int(v)
        if r <= 0 or r > 100000:
            continue
        if n == 'X Radius':                   # an oval with the next "YX Ratio"
            rx = r
            continue
        out.append(Volume(x, y, r, r, owner, n, False))
    if rx:
        out.append(Volume(x, y, rx, rx, owner, 'X Radius', True))
    return out


def volumes(part: LevelPart) -> list[Volume]:
    """Show Volumes: the radii of a part and of its AIs (its "Activity") around its position: fields named
    "...Radius" (not "...Sqrd", not "Use Animation...") and "Max Distance" as circles, an "X Radius" with its
    "YX Ratio" as an oval (the port's ``draw``: the fields in their order, each object's own fields)."""
    pos = anchor_point(part) if part.position is not None else None
    if pos is None:
        return []
    x, y = int(pos[0]), int(pos[1])
    out = _radii(part.node, x, y, part.cls)
    act = part.node.block('Activity')
    if act is not None:
        for c in act.children:
            if isinstance(c, tf.Node):
                out += _radii(c, x, y, c.value)
    return out



# --- Align with options (batch EDZ-2, the owner's "die Alternative" of 2026-11-20) -----------------------------------

ALIGN_MODES = ('row_column', 'left', 'hcentre', 'right', 'top', 'vcentre', 'bottom', 'hdistribute', 'vdistribute')
REF_LAST, REF_BOUNDS = 'last', 'bounds'


def align_offsets(rects: list[tuple[int, int, int, int]], mode: str, ref: str = REF_LAST, last: int = -1,
                  grid: int = 0) -> list[tuple[int, int]]:
    """The whole-pixel move of each rectangle (x0, y0, x1, y1; the parts' rectangles, ``scene.part_rect``):

    - left / hcentre / right: every rectangle's left edge, middle or right edge on the reference's; top / vcentre /
      bottom the same vertically. The reference: the last picked part's rectangle (``last``, its index; it stays) or
      the selection's bounds (REF_BOUNDS).
    - hdistribute / vdistribute: the middles spread evenly between the outermost two (they stay), in the order of the
      middles (the reference does not matter).
    - ``grid`` > 0: the reference line (each middle when distributing) rounded to the grid first (``snap``), so the
      aligned edges lie on it; the moves keep the alignment.
    'row_column' is EDZ-1's automatic Align on positions (``align_moves``), not here."""
    if not rects:
        return []
    horiz = mode in ('left', 'hcentre', 'right', 'hdistribute')
    lo, hi = (0, 2) if horiz else (1, 3)

    def coord(r, kind):
        return r[lo] if kind == 'min' else r[hi] if kind == 'max' else (r[lo] + r[hi]) / 2
    out = [(0, 0)] * len(rects)
    if mode in ('hdistribute', 'vdistribute'):
        order = sorted(range(len(rects)), key=lambda i: (coord(rects[i], 'mid'), i))
        if len(order) < 3:
            return out
        a, b = coord(rects[order[0]], 'mid'), coord(rects[order[-1]], 'mid')
        for k, i in enumerate(order[1:-1], 1):
            t = a + (b - a) * k / (len(order) - 1)
            if grid:
                t = snap(t, grid)
            d = int(round(t - coord(rects[i], 'mid')))
            out[i] = (d, 0) if horiz else (0, d)
        return out
    kind = {'left': 'min', 'top': 'min', 'right': 'max', 'bottom': 'max'}.get(mode, 'mid')
    if ref == REF_BOUNDS:
        box = (min(r[0] for r in rects), min(r[1] for r in rects), max(r[2] for r in rects),
               max(r[3] for r in rects))
        line = coord(box, kind)
    else:
        line = coord(rects[last], kind)
    if grid:
        line = snap(line, grid)
    for i, r in enumerate(rects):
        d = int(round(line - coord(r, kind)))
        out[i] = (d, 0) if horiz else (0, d)
    return out


# --- Replace by a model (batch EDZ-2) -------------------------------------------------------------------------------

MODEL_BOUND = ('Model', 'Cur Sequence', 'Current Frame', 'Child List')   # what the new model brings (same class)
CARRIED = ('Name', 'Position X', 'Position Y', 'Home Pos X', 'Home Pos Y', 'Movement Angle')   # another class


@dataclass
class Replacement:
    node: tf.Node
    same_class: bool
    kept: list[str]          # the old part's fields the new one keeps (same class: every field but MODEL_BOUND's)
    sequence: str | None     # the start sequence, when the new model lacks the old Cur Sequence


def replace_by_model(catalog, part: LevelPart, model: str) -> Replacement | None:
    """The part made anew with ``model`` (the model browser's choice), as the in-game editor's alternative Replace:

    - the new model's default object (``catalog.make_node``) is of the part's class: the part itself with the new
      Model, its Cur Sequence when the new model has it (else the new model's start sequence, ``children.model_edits``
      as zax-editor's Replace model of a child), Current Frame and the Child List from the new model's default object
      (a frame or an upper body of the old model would not fit); every other field kept (name, position, AIs,
      scripts, Collideable ...).
    - another class: the new model's default object with the old Name, Position X/Y, Home Pos X/Y (the old one's,
      else the position) and Movement Angle (where the new object has the field); the old fields of the other class
      are not carried (a rock's Hit Points on a monster would not fit).
    None for a part without a model (a polygon) or an unknown model."""
    from zaxtools import children
    import copy
    if catalog is None or model not in catalog.models or part.model is None or part.position is None:
        return None
    default = copy.deepcopy(catalog.make_node(model))
    old = part.node
    if default.value == old.value:
        node = copy.deepcopy(old)
        p = LevelPart(node)
        seq = None
        for (_e, v), key in zip(children.model_edits(catalog, p, model), ('Model', 'Cur Sequence')):
            if key == 'Cur Sequence':
                seq = v
            node.set(key, v)
        if node.item('Current Frame') is not None:
            node.set('Current Frame', default.get('Current Frame') or '0')
        new_kids = default.block('Child List')
        at = next((i for i, c in enumerate(node.children) if isinstance(c, tf.Node) and c.key == 'Child List'), None)
        if at is not None:
            if new_kids is not None:
                node.children[at] = copy.deepcopy(new_kids)
            else:
                del node.children[at]
        elif new_kids is not None:
            node.children.append(copy.deepcopy(new_kids))
        kept = list(dict.fromkeys(k for k in (getattr(c, 'key', None) for c in old.children)
                                  if k and k not in MODEL_BOUND))
        return Replacement(node, True, kept, seq)
    kept = []
    for k in CARRIED:
        if default.item(k) is None:
            continue
        v = old.get(k)
        if v is None and k.startswith('Home Pos'):
            v = old.get('Position ' + k[-1])
        if v is None:
            continue
        default.set(k, v)
        kept.append(k)
    if old.get('Name') and default.item('Name') is None:
        default.children.insert(0, tf.Entry('Name', old.get('Name')))
        kept.insert(0, 'Name')
    return Replacement(default, False, kept, None)
