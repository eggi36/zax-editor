"""The spray can (without Qt, so it is testable): decoration placed at random over an area, as the port's in-game editor
does it (zax-redone ``reimpl/src/edit_spray.cpp``, batch ED-14b; docs/STEP3_PLAN.md "Batch ED-14b").

- Brush: a dab at the press and one every radius of the way, each placing up to density * the circle's area /
  (256 * 256) / 2 parts at random points of the circle. Area: a dragged rectangle filled with density * its area /
  (256 * 256) parts (at most FILL_MAX). Each stroke or fill is one undo step; "Roll again" undoes the last one and
  fills it again with the next random numbers.
- The random numbers are the port's own xorshift; its seed starts fixed and moves on with every stroke (a linear
  congruential step), so the same steps give the same points.
- A part: the model's default object (the catalogue's), made a ``CEntityBase`` of the same model and start sequence
  when its default object is another class (a character with AI, a weapon), then ``Collideable=0``: static decoration,
  so the way point map and the player's way stay as they were. With "Vary direction and frame" a model whose start
  sequence has more than one frame or rotation becomes a ``CEntityAnimated`` with a random frame and direction. Names
  stay empty.
- A point is refused (``Survey.fits``): outside the level (16 pixels in); nearer than the spacing to the middle of
  any part's rectangle or to a part placed before in the stroke; inside the rectangle of any part; inside an oval
  trigger (``CTouchingOvalTriggerAI``: "X Radius", "YX Ratio" around its part); inside a polygon of any of the three
  classes; where a collidable part holds a circle of 16 around it (``zaxtools.waymap`` ``Builder.blocked``, the game's
  IsPointBlocked); within 48 of a way point (the map the game builds, ``zaxtools.waymap``).
- "Collision" (batch EDZ-2) differs from the port's ED-16/ED-19a rule (review 5, P68-2; docs/TODO.md): here the box only
  keeps the model's own Collideable; the port also picks the model before the point is tested and widens the
  free test by the model's shape (16 / 48 plus its half diagonal), has the box on by default and the "Keep way paths
  free" box of ED-19a. With Collision on, the same seed therefore gives other parts than the port.

The sets are a table of model NAMES with weights, the port's own table (mined by zax-redone ``runs/ed14b/mine1.py``,
``mine1cave.py`` from the shipped levels with zaxtools: the ``Environments/Jungle`` parts of the 16 single-player levels
holding more than 300 of them, ``Environments/Cave`` of the cave levels, each name with its count there as its weight,
so a set's mix is the developers' own). No level content.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from zaxtools import textformat as tf
from zaxtools import waymap
from zaxtools.level import Level, LevelPart

from .i18n import QT_TRANSLATE_NOOP

RADII = (64, 128, 192, 256, 384, 512)
DENSITIES = (1, 2, 3, 4, 6, 8, 12)
SPACINGS = (32, 48, 64, 96, 128, 192, 256)
MARGIN, BLOCK_R, WAY_CLEAR, FILL_MAX = 16, 16, 48, 2000
SEED = 0x2f6b9c51
OWN_MAX = 32
MASK = 0xffffffff

# shown translated: translate('spray', SET_TITLES[i])
SET_TITLES = (QT_TRANSLATE_NOOP('spray', 'Jungle vegetation'), QT_TRANSLATE_NOOP('spray', 'Jungle trees'),
              QT_TRANSLATE_NOOP('spray', 'Jungle bushes'), QT_TRANSLATE_NOOP('spray', 'Jungle water reeds'),
              QT_TRANSLATE_NOOP('spray', 'Jungle rocks'), QT_TRANSLATE_NOOP('spray', 'Cave stalagmites and rocks'))
_TREES = 'Environments/Jungle/Trees/'
_BUSHES = 'Environments/Jungle/Bushes/'
_VEG = [(_TREES + 'Jungle 1', 877), (_TREES + 'Jungle 2', 1192), (_TREES + 'Jungle 3', 1231),
        (_TREES + 'Jungle 4', 1169), (_TREES + 'Jungle 5', 988), (_TREES + 'Jungle 6', 118),
        (_TREES + 'Palm Tree 1', 270), (_TREES + 'Palm Tree 2', 258), (_TREES + 'Palm Tree 3', 305),
        (_TREES + 'Palm Tree 4', 213), (_TREES + 'Palm Tree 5', 237), (_TREES + 'Palm Tree Thin 1', 233),
        (_TREES + 'Palm Tree Thin 2', 210), (_TREES + 'Palm Tree Thin 3', 168), (_TREES + 'Leaf Tree 1', 200),
        (_TREES + 'Leaf Tree 2', 226), (_TREES + 'Leaf Tree 3', 280), (_TREES + 'Leaf Tree 4', 239)]
_LARGE_BUSHES = [(_BUSHES + 'Bush Large 1', 583), (_BUSHES + 'Bush Large 2', 608), (_BUSHES + 'Bush Large 3', 673)]
SETS: tuple[list[tuple[str, int]], ...] = (
    _VEG + _LARGE_BUSHES,
    _VEG + [(_TREES + 'Barrel Tree 1', 113), (_TREES + 'Barrel Tree 2', 74), (_TREES + 'Barrel Tree 3', 89)],
    list(_LARGE_BUSHES),
    [(_BUSHES + 'Water Reed 1', 456), (_BUSHES + 'Water Reed 2', 365), (_BUSHES + 'Water Reed 3', 340),
     (_BUSHES + 'Water Reed 4', 121)],
    [('Environments/Jungle/Rocks/Rock 1', 48), ('Environments/Jungle/Rocks/Rock 2', 32),
     ('Environments/Jungle/Rocks/Rock 3', 75)],
    [('Environments/Cave/Stalagtites/Cave Stalagtite 1', 62), ('Environments/Cave/Stalagtites/Cave Stalagtite 2', 570),
     ('Environments/Cave/Stalagtites/Cave Stalagtite 4', 847), ('Environments/Cave/Stalagtites/Cave Stalagtite 5', 348),
     ('Environments/Cave/Stalagtites/Cave Stalagtite 6', 95), ('Environments/Cave/Rocks/Cave Rock 1', 18),
     ('Environments/Cave/Rocks/Cave Rock 2', 32), ('Environments/Cave/Rocks/Cave Rock 3', 38)],
)

# refusal reasons (Survey.fits), in the port's log order
R_OUT, R_BLOCKED, R_WAY, R_POLY, R_OVAL, R_PART, R_SPACE, R_FAILED = range(8)


class Random:
    """The port's xorshift and its seed sequence."""

    def __init__(self, seed: int = SEED):
        self.seed = seed & MASK
        self.state = 1

    def next_stroke(self) -> int:
        """A new stroke: the seed moves on, the generator starts from it."""
        self.seed = (self.seed * 1664525 + 1013904223) & MASK
        self.state = self.seed or 1
        return self.seed

    def next(self) -> int:
        x = self.state
        x ^= (x << 13) & MASK
        x ^= x >> 17
        x ^= (x << 5) & MASK
        self.state = x
        return x

    def below(self, n: int) -> int:
        return self.next() % n if n > 0 else 0


def pick(models: list[tuple[str, int]], rng: Random) -> str:
    """A model at random by the weights."""
    total = sum(w for _, w in models)
    r = rng.below(total)
    acc = 0
    for m, w in models:
        acc += w
        if r < acc:
            return m
    return models[-1][0]


BUCKET = 256                # pixels per side of a bucket of Survey's index


@dataclass
class Survey:
    """The level as a stroke found it (the port's ``survey``)."""
    width: int
    height: int
    spacing: int
    rects: list[tuple[float, float, float, float]] = field(default_factory=list)
    anchors: list[tuple[float, float]] = field(default_factory=list)
    polys: list[tuple[tuple[float, float, float, float], waymap.Poly]] = field(default_factory=list)
    ovals: list[tuple[float, float, float, float]] = field(default_factory=list)
    builder: waymap.Builder | None = None
    nodes: waymap.NodeIndex | None = None
    rejected: list[int] = field(default_factory=lambda: [0] * 8)
    # buckets of BUCKET pixels over anchors and rects (filled from the lists as they grow): the same answers as
    # testing every anchor and rectangle, without a Python loop over all of them per point (review 5, P68-7)
    _anchor_cells: dict = field(default_factory=dict, repr=False)
    _rect_cells: dict = field(default_factory=dict, repr=False)
    _counted: list[int] = field(default_factory=lambda: [0, 0], repr=False)

    def _index(self) -> None:
        a, r = self._counted
        for ax, ay in self.anchors[a:]:
            self._anchor_cells.setdefault((math.floor(ax) // BUCKET, math.floor(ay) // BUCKET), []).append((ax, ay))
        cx_max, cy_max = self.width // BUCKET, self.height // BUCKET
        for rect in self.rects[r:]:
            x0, x1 = max(0, math.floor(rect[0]) // BUCKET), min(cx_max, math.floor(rect[2]) // BUCKET)
            y0, y1 = max(0, math.floor(rect[1]) // BUCKET), min(cy_max, math.floor(rect[3]) // BUCKET)
            for cy in range(y0, y1 + 1):
                for cx in range(x0, x1 + 1):
                    self._rect_cells.setdefault((cx, cy), []).append(rect)
        self._counted[:] = [len(self.anchors), len(self.rects)]

    def fits(self, x: int, y: int) -> int:
        """-1 when the point is free, else the reason (R_*)."""
        if x < MARGIN or y < MARGIN or x >= self.width - MARGIN or y >= self.height - MARGIN:
            return R_OUT
        self._index()
        sp = self.spacing
        sp2 = sp * sp
        for cy in range((y - sp) // BUCKET, (y + sp) // BUCKET + 1):
            for cx in range((x - sp) // BUCKET, (x + sp) // BUCKET + 1):
                for ax, ay in self._anchor_cells.get((cx, cy), ()):
                    if (ax - x) ** 2 + (ay - y) ** 2 < sp2:
                        return R_SPACE
        for r in self._rect_cells.get((x // BUCKET, y // BUCKET), ()):
            if r[0] <= x < r[2] and r[1] <= y < r[3]:
                return R_PART
        for ox, oy, rx, ry in self.ovals:
            if rx > 0 and ry > 0 and (x - ox) ** 2 * ry * ry + (y - oy) ** 2 * rx * rx <= rx * rx * ry * ry:
                return R_OVAL
        for r, poly in self.polys:
            if r[0] - 4 <= x <= r[2] + 4 and r[1] - 4 <= y <= r[3] + 4 and poly.contains(x, y):
                return R_POLY
        if self.builder is not None and self.builder.blocked(float(x), float(y), float(BLOCK_R)):
            return R_BLOCKED
        if self.nodes is not None and self.nodes.nearest(x, y, WAY_CLEAR) is not None:
            return R_WAY
        return -1


def oval_triggers(part: LevelPart) -> list[tuple[float, float, float, float]]:
    """The part's oval triggers (``CTouchingOvalTriggerAI``): (x, y, x radius, y radius)."""
    act = part.node.block('Activity')
    pos = part.position
    if act is None or pos is None:
        return []
    out = []
    for c in act.children:
        if isinstance(c, tf.Node) and c.value == 'CTouchingOvalTriggerAI':
            try:
                rx = abs(int(float(c.get('X Radius', '0') or 0)))
                ratio = float(c.get('YX Ratio', '1') or 1)
                out.append((int(pos[0]), int(pos[1]), rx, abs(int(rx * (ratio or 1)))))
            except (ValueError, OverflowError):     # not a number, or inf / nan in a hand-made level
                continue
    return out


def survey(level: Level, rect_of, spacing: int, way_result=None) -> Survey:
    """The free test's data. ``rect_of(part)`` -> (x0, y0, x1, y1) or None (the part's rectangle as the map draws it);
    ``way_result``: the level's ``waymap.Result`` (the game's way point map), None to leave the way tests out."""
    w, h = level.size
    s = Survey(w, h, spacing)
    for p in level.parts:
        try:
            if p.position is None and p.polygon:
                pts = p.polygon
                poly = waymap.poly_from_text(p.get('Polygon') or '')
                xs, ys = [x for x, _ in pts], [y for _, y in pts]
                s.polys.append(((min(xs), min(ys), max(xs), max(ys)), poly))
                continue
        except (ValueError, OverflowError):     # a field that is no number: the part is left out of the test
            continue
        r = rect_of(p)
        if r is None:
            continue
        s.rects.append(r)
        s.anchors.append(((r[0] + r[2]) // 2, (r[1] + r[3]) // 2))
        s.ovals += oval_triggers(p)
    if way_result is not None:
        s.builder = waymap.Builder(way_result.inputs)
        s.nodes = waymap.NodeIndex(way_result.way)
    return s


def scatter(s: Survey, rng: Random, models: list[tuple[str, int]], rect, n: int, place, centre=None, radius=0,
            limit: int = FILL_MAX) -> int:
    """Up to ``n`` parts at random points of ``rect`` (x0, y0, x1, y1; with ``radius`` only those within it of
    ``centre``), trying at most 4 n + 8 points; ``place(model, x, y) -> bool``. The parts placed (counted)."""
    placed = 0
    w, h = int(rect[2] - rect[0]), int(rect[3] - rect[1])
    if w <= 0 or h <= 0 or not models:
        return 0
    tries = 0
    while placed < n and tries < 4 * n + 8 and limit > 0:
        tries += 1
        x, y = int(rect[0]) + rng.below(w), int(rect[1]) + rng.below(h)
        if radius > 0 and (x - centre[0]) ** 2 + (y - centre[1]) ** 2 > radius * radius:
            continue
        why = s.fits(x, y)
        if why >= 0:
            s.rejected[why] += 1
            continue
        if place(pick(models, rng), x, y):
            placed += 1
            limit -= 1
            s.anchors.append((x, y))
        else:
            s.rejected[R_FAILED] += 1
    return placed


def dab_count(radius: int, density: int) -> int:
    """Parts one brush dab tries to place (about pi r^2 * density / 65536 / 2, at least one)."""
    return max(1, 3 * radius * radius * density // 65536 // 2)


def fill_count(rect, density: int) -> int:
    area = int(rect[2] - rect[0]) * int(rect[3] - rect[1])
    return max(1, min(FILL_MAX, area * density // 65536))


def brush_dabs(last: tuple[int, int], to: tuple[int, int], step: int):
    """The dabs from ``last`` toward ``to``, one every ``step`` of the way (the brush: one every radius), and the new
    last point."""
    lx, ly = last
    dx, dy = int(to[0]) - lx, int(to[1]) - ly
    d = math.isqrt(dx * dx + dy * dy)
    if d < step:
        return [], last
    k = d // step
    pts = [(lx + int(dx * i * step / d), ly + int(dy * i * step / d)) for i in range(1, k + 1)]
    return pts, pts[-1]


# --- The parts ------------------------------------------------------------------------------------------------------

def template(catalog, model: str, model_data=None, vary: bool = False) -> tuple[tf.Node, int, int, list] | None:
    """The model's template: its default object (``catalog.make_node``), a minimal ``CEntityBase`` of the same model and
    start sequence when that is another class, ``Collideable=0``; with ``vary`` a ``CEntityAnimated`` when the start
    sequence has more than one frame or rotation. ``model_data``: the ``mdl.Model`` (for frames and rotations). Returns
    (node, frames, rotations, the sequence's rotation (offset, range)) or None when the model is unknown."""
    if catalog is None or model not in catalog.models:
        return None
    node = catalog.make_node(model)
    info = catalog.models[model]
    seq_name = node.get('Cur Sequence') or info.default_sequence
    frames = dirs = 1
    rot = (0.0, 2 * math.pi)
    if model_data is not None:
        seq = model_data.sequence(seq_name or '')
        if seq is not None:
            frames, dirs = max(1, seq.frames_per_rotation), max(1, seq.rotations)
            rot = (seq.rot_offset, seq.rot_range)
    varied = vary and (frames > 1 or dirs > 1)
    if varied or node.value != 'CEntityBase':
        cls = 'CEntityAnimated' if varied else 'CEntityBase'
        node = tf.Node('Level Part', cls)
        for k, v in (('Name', ''), ('Model', model), ('Position X', '0'), ('Position Y', '0'),
                     ('Cur Sequence', seq_name or '')):
            node.children.append(tf.Entry(k, v))
    node.set('Name', '')
    node.set('Collideable', '0')
    return node, (frames if varied else 1), (dirs if varied else 1), rot


def make_part(tmpl, x: int, y: int, rng: Random) -> tf.Node:
    """A copy of the template at (x, y) (and "Home Pos X/Y" where it has them); varied: a random frame and rotation."""
    import copy
    node, frames, dirs, rot = tmpl
    n = copy.deepcopy(node)
    p = LevelPart(n)
    p.set('Position X', str(x))
    p.set('Position Y', str(y))
    for k, v in (('Home Pos X', x), ('Home Pos Y', y)):
        if n.item(k) is not None:
            n.set(k, str(v))
    if frames > 1 or dirs > 1:
        f, d = rng.below(frames), rng.below(dirs)
        if frames > 1:
            n.set('Current Frame', str(f))
        if dirs > 1:
            angle = rot[0] + d * rot[1] / dirs
            n.set('Movement Angle', repr(round(angle, 6)))
    return n
