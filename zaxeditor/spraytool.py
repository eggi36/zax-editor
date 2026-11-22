"""Ground → Spray can (S): the spray can's panel and its tool on the map (``zaxeditor.spray``; zax-redone batch ED-14b).

The panel (left, where the Ground panel sits): the set (the port's six sets and an own set of models chosen in the
Models panel), the mode (Brush: hold the button; Area: drag a rectangle), radius, density, spacing, "Vary direction and
frame", "Collision" (batch EDZ-2, the alternative the owner chose on 2026-11-20 as zax-redone batch ED-16: on, the parts
keep their model's default Collideable; off, the default, Collideable=0 as the port's ED-14b), the buttons Add chosen model, Clear own set, Roll again, and the last result. Each stroke or fill is one undo
step; Roll again (R) undoes the last one while it is still the last undo step and fills it again with the next random
numbers. Keys while it is on: Shift+S brush or area, [ and ] the radius, R roll again, S or Esc off.
"""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPen
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFormLayout, QGraphicsEllipseItem, QGraphicsRectItem, QHBoxLayout,
                               QLabel, QListWidget, QPushButton, QVBoxLayout, QWidget)

from zaxtools.level import LevelPart

from . import spray
from .i18n import translate
from .parts import AddPartsCommand

OWN = len(spray.SETS)          # the row of the own set


class SprayPanel(QWidget):
    add_own_clicked = Signal()
    reroll_clicked = Signal()

    def __init__(self):
        super().__init__()
        self.own: list[str] = []
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        self.sets = QListWidget()
        for t in spray.SET_TITLES:
            self.sets.addItem(translate('spray', t))
        self.sets.addItem('')
        self._own_text()
        self.sets.setCurrentRow(0)
        self.sets.setMaximumHeight(170)
        form = QFormLayout()
        self.mode = QComboBox()
        self.mode.addItems([translate('spraytool', 'Brush (hold the button)'),
                            translate('spraytool', 'Area (drag a rectangle)')])
        self.radius, self.density, self.spacing = QComboBox(), QComboBox(), QComboBox()
        for box, values, start in ((self.radius, spray.RADII, 2), (self.density, spray.DENSITIES, 2),
                                   (self.spacing, spray.SPACINGS, 2)):
            for v in values:
                box.addItem(str(v), v)
            box.setCurrentIndex(start)
        form.addRow(translate('spraytool', 'Mode'), self.mode)
        form.addRow(translate('spraytool', 'Radius'), self.radius)
        form.addRow(translate('spraytool', 'Density (per 256 × 256)'), self.density)
        form.addRow(translate('spraytool', 'Spacing'), self.spacing)
        self.vary = QCheckBox(translate('spraytool', 'Vary direction and frame'))
        self.vary.setChecked(True)
        self.collision = QCheckBox(translate('spraytool', 'Collision'))
        self.collision.setToolTip(translate('spraytool', 'On: the sprayed parts keep the Collideable of their '
                                                         'model\'s default object (the player and the AI walk around '
                                                         'them; the way point map changes). Off: Collideable=0, '
                                                         'static decoration that changes no way.'))
        row = QHBoxLayout()
        b_add = QPushButton(translate('spraytool', 'Add chosen model'))
        b_add.setToolTip(translate('spraytool', 'The model chosen in the Models panel joins the own set'))
        b_add.clicked.connect(self.add_own_clicked.emit)
        b_clear = QPushButton(translate('spraytool', 'Clear own set'))
        b_clear.clicked.connect(self.clear_own)
        row.addWidget(b_add)
        row.addWidget(b_clear)
        self.b_reroll = QPushButton(translate('spraytool', 'Roll again'))
        self.b_reroll.setToolTip(translate('spraytool', 'Undo the last stroke or fill and spray it again with other '
                                                        'random numbers (R)'))
        self.b_reroll.clicked.connect(self.reroll_clicked.emit)
        self.result = QLabel()
        self.result.setWordWrap(True)
        hint = QLabel(translate('spraytool', 'Decoration without a name; without Collision Collideable=0.\nKept '
                                             'free: way points, polygons, triggers, other parts.\nShift+S: brush or '
                                             'area, [ and ]: radius,\nR: roll again, S or Esc: stop'))
        hint.setStyleSheet('color: gray')
        lay.addWidget(QLabel(translate('spraytool', 'Set')))
        lay.addWidget(self.sets)
        lay.addLayout(form)
        lay.addWidget(self.vary)
        lay.addWidget(self.collision)
        lay.addLayout(row)
        lay.addWidget(self.b_reroll)
        lay.addWidget(self.result)
        lay.addWidget(hint)
        lay.addStretch(1)

    def _own_text(self) -> None:
        self.sets.item(OWN).setText(translate('spraytool', 'Own set (%n model(s))', None, len(self.own)))

    def add_own(self, model: str) -> bool:
        if model in self.own or len(self.own) >= spray.OWN_MAX:
            return False
        self.own.append(model)
        self._own_text()
        self.sets.setCurrentRow(OWN)
        return True

    def clear_own(self) -> None:
        self.own = []
        self._own_text()

    def models(self) -> list[tuple[str, int]]:
        i = self.sets.currentRow()
        if i == OWN:
            return [(m, 1) for m in self.own]
        return list(spray.SETS[max(0, i)])

    def set_title(self) -> str:
        i = self.sets.currentRow()
        return self.sets.item(i).text() if i >= 0 else ''

    def area(self) -> bool:
        return self.mode.currentIndex() == 1

    def step_radius(self, d: int) -> None:
        self.radius.setCurrentIndex(max(0, min(self.radius.count() - 1, self.radius.currentIndex() + d)))


def with_default_collision(node, default) -> None:
    """The spray template's Collideable as the model's default object has it (``spray.template`` writes 0): its value,
    or no line when the default object has none (the class's own default then, as for an object placed from the
    Models panel)."""
    v = default.get('Collideable')
    if v is not None:
        node.set('Collideable', v)
    else:
        node.children[:] = [c for c in node.children if getattr(c, 'key', None) != 'Collideable']


class SprayTool:
    """``MapView.tool``: a brush stroke or a dragged rectangle; one undo step each."""

    def __init__(self, panel: SprayPanel, win):
        self.panel, self.win = panel, win
        self.rng = spray.Random()
        self.cursor = None
        self.rect_item = None
        self.stroke = None        # (survey, nodes, last dab point) while the button is held
        self.start = None
        self.last = None          # (kind, data, command) of the last stroke or fill, for Roll again
        self._templates: dict[str, tuple | None] = {}
        self._templates_src = None  # (catalogue, assets) the templates were made from (held: identity stays valid)
        self._way = None          # (window's edit generation, waymap result)
        panel.reroll_clicked.connect(self.reroll)

    # --- the view ---------------------------------------------------------------------------------------------------
    def _scene(self):
        return self.win.scene

    def hover(self, x: float, y: float) -> None:
        sc = self._scene()
        if sc is None or self.panel.area():
            self._drop_cursor()
            return
        if self.cursor is None or self.cursor.scene() is not sc:
            self.cursor = QGraphicsEllipseItem()
            pen = QPen(QColor(120, 255, 120), 1.5)
            pen.setCosmetic(True)
            self.cursor.setPen(pen)
            self.cursor.setZValue(3e7)
            self.cursor.setAcceptedMouseButtons(Qt.NoButton)
            sc.addItem(self.cursor)
        r = self.panel.radius.currentData()
        self.cursor.setRect(-r, -r, 2 * r, 2 * r)
        self.cursor.setPos(QPointF(x, y))

    def _drop_cursor(self) -> None:
        for it in (self.cursor, self.rect_item):
            if it is not None and it.scene():
                it.scene().removeItem(it)
        self.cursor = self.rect_item = None

    def deactivate(self) -> None:
        self._drop_cursor()
        self._end_stroke()      # the live parts of a held stroke: one undo step, never left in the level without one

    def abandon(self) -> None:
        """Undo/Redo pressed during a brush stroke: its live parts are taken out again, nothing is pushed."""
        if self.stroke is not None:
            nodes = self.stroke[2]
            self.stroke = None
            self._take_live(nodes)

    # --- the stroke -------------------------------------------------------------------------------------------------
    def _way_result(self):
        """The level's way point map as the game builds it (cached while the level's way does not change: the spray's
        own steps add parts without collision)."""
        w = self.win
        key = w.edit_gen          # bumped by every undo stack change and level load (not id() + index: both repeat)
        if self._way is not None and self._way[0] == key:
            return self._way[1]
        res = None
        if w.ds is not None:
            try:
                res = w._check_context().way_map(w.level)
            except Exception:       # noqa: BLE001 - without the way tests rather than no spray
                res = None
        self._way = (key, res)
        return res

    def _template(self, model: str):
        collide = self.panel.collision.isChecked()
        key = (model, self.panel.vary.isChecked(), collide)
        w = self.win
        src = self._templates_src
        if src is None or src[0] is not w.catalog or src[1] is not w.assets:
            self._templates = {}            # other game data, language pack or catalogue: made anew
            self._templates_src = (w.catalog, w.assets)
        if key not in self._templates:
            md = w.assets.model(model) if w.assets is not None else None
            t = spray.template(w.catalog, model, md, self.panel.vary.isChecked())
            if t is not None and collide:
                with_default_collision(t[0], w.catalog.make_node(model))
            self._templates[key] = t
        return self._templates[key]

    def _begin(self):
        w = self.win
        models = [(m, k) for m, k in self.panel.models() if w.catalog is not None and m in w.catalog.models]
        if not models:
            self.panel.result.setText(translate('spraytool', 'The set has no model (choose one in the Models panel '
                                                             'and add it).'))
            return None
        self.rng.next_stroke()
        sv = spray.survey(w.level, lambda p: w.scene.part_rect(p), self.panel.spacing.currentData(),
                          self._way_result())
        return sv, models, []

    def _place_fn(self, nodes: list):
        def place(model: str, x: int, y: int) -> bool:
            t = self._template(model)
            if t is None:
                return False
            nodes.append(spray.make_part(t, x, y, self.rng))
            return True
        return place

    def _dab(self, x: int, y: int) -> None:
        sv, models, nodes = self.stroke[:3]
        r = self.panel.radius.currentData()
        n = spray.dab_count(r, self.panel.density.currentData())
        before = len(nodes)
        spray.scatter(sv, self.rng, models, (x - r, y - r, x + r + 1, y + r + 1), n, self._place_fn(nodes), (x, y), r,
                      spray.FILL_MAX - len(nodes))
        self.stroke[4] += [(x, y)]
        self._show_live(nodes[before:])

    def _show_live(self, nodes) -> None:
        """Parts of a brush stroke shown while it goes (taken out again before the undo step adds them)."""
        sc = self._scene()
        for n in nodes:
            p = self.win.level.insert_part(n)
            sc.add_part_item(p)

    def _take_live(self, nodes) -> None:
        sc = self._scene()
        for n in nodes:
            p = LevelPart(n)
            sc.remove_part_item(p)
            self.win.level.remove_part(p)

    def press(self, x: float, y: float, alt: bool) -> None:
        if self._scene() is None:
            return
        self.start = (int(x), int(y))
        if self.panel.area():
            sc = self._scene()
            self.rect_item = QGraphicsRectItem()
            pen = QPen(QColor(120, 255, 120), 1.5, Qt.DashLine)
            pen.setCosmetic(True)
            self.rect_item.setPen(pen)
            self.rect_item.setZValue(3e7)
            sc.addItem(self.rect_item)
            self.rect_item.setRect(QRectF(x, y, 0, 0))
            return
        b = self._begin()
        if b is None:
            return
        self.stroke = [*b, self.start, []]
        self._dab(*self.start)

    def move(self, x: float, y: float) -> None:
        if self.panel.area():
            if self.rect_item is not None and self.start is not None:
                self.rect_item.setRect(QRectF(QPointF(*self.start), QPointF(x, y)).normalized())
            return
        self.hover(x, y)
        if self.stroke is None:
            return
        pts, self.stroke[3] = spray.brush_dabs(self.stroke[3], (int(x), int(y)), self.panel.radius.currentData())
        for p in pts:
            self._dab(*p)

    def release(self) -> None:
        if self.panel.area():
            if self.rect_item is None:
                return
            r = self.rect_item.rect()
            if self.rect_item.scene():
                self.rect_item.scene().removeItem(self.rect_item)
            self.rect_item = None
            rect = (int(r.left()), int(r.top()), int(r.right()), int(r.bottom()))
            if rect[2] - rect[0] < 2 or rect[3] - rect[1] < 2:
                return
            self.fill(rect)
            return
        self._end_stroke()

    def _end_stroke(self) -> None:
        if self.stroke is None:
            return
        sv, _models, nodes, _last, dabs = self.stroke
        self.stroke = None
        self._take_live(nodes)
        self._finish('brush', dabs, sv, nodes)

    def fill(self, rect) -> int:
        b = self._begin()
        if b is None:
            return 0
        sv, models, nodes = b
        spray.scatter(sv, self.rng, models, rect, spray.fill_count(rect, self.panel.density.currentData()),
                      self._place_fn(nodes))
        self._finish('area', rect, sv, nodes)
        return len(nodes)

    def _finish(self, kind: str, data, sv: spray.Survey, nodes: list) -> None:
        w = self.win
        title = self.panel.set_title()
        if not nodes:
            self.last = None
            self.panel.result.setText(translate('spraytool', 'No free place found ({set})').format(set=title))
            w.statusBar().showMessage(self.panel.result.text(), 5000)
            return
        text = translate('spraytool', 'Spray %n part(s)', None, len(nodes))
        key = w.edit_gen
        cmd = AddPartsCommand(w.level, nodes, w._parts_changed, text)
        w.undo.push(cmd)
        if self._way is not None and self._way[0] == key and not any(n.get('Collideable', '1') != '0'
                                                                     for n in nodes):
            # no collision added: the way point map stays
            self._way = (w.edit_gen, self._way[1])
        self.last = (kind, data, cmd)
        rej = sv.rejected
        msg = translate('spraytool', '{kind}: %n part(s) ({set}); refused: way points {way}, polygons {poly}, '
                                     'triggers {oval}, parts {part}, spacing {space}, blocked {blocked}, outside '
                                     '{out}', None, len(nodes)).format(
            kind=translate('spraytool', 'Brush') if kind == 'brush' else translate('spraytool', 'Area'), set=title,
            way=rej[spray.R_WAY], poly=rej[spray.R_POLY], oval=rej[spray.R_OVAL], part=rej[spray.R_PART],
            space=rej[spray.R_SPACE], blocked=rej[spray.R_BLOCKED], out=rej[spray.R_OUT])
        self.panel.result.setText(msg)
        w.statusBar().showMessage(msg, 8000)

    def reroll(self) -> bool:
        """Roll again: the last stroke or fill, while it is the last undo step (done or undone), filled anew."""
        w = self.win
        w.view.end_stroke()     # R while the button is held: that stroke first becomes its own undo step
        if self.last is None:
            return False
        kind, data, cmd = self.last
        n = w.undo.count()
        if n == 0 or w.undo.command(n - 1) is not cmd:
            self.panel.result.setText(translate('spraytool', 'Roll again: the last spray is no longer the last step'))
            return False
        if w.undo.index() == n:
            w.undo.undo()
        if kind == 'area':
            self.fill(data)
            return True
        b = self._begin()
        if b is None:
            return False
        self.stroke = [*b, data[0], []]
        for p in data:
            self._dab(*p)
        sv, _m, nodes, _l, dabs = self.stroke
        self.stroke = None
        self._take_live(nodes)
        self._finish('brush', dabs, sv, nodes)
        return True
