"""The main window's share of the in-game editor's tools (zax-redone batches ED-7, ED-8, ED-14a, ED-14b, ED-15; batch
EDZ-1 of zax-editor): Select Same Name, Select Next/All Touching, Hide Selection, Snap To, Align, Replace, Paste Path,
Item Counter, Volumes, Pull Ground, the spray can and the Scrap Book; batch EDZ-2 (the alternatives the owner chose on
2026-11-20, as zax-redone batch ED-16): Align with a dialog of options, Replace by the model browser's model, the spray
can's Collision check box. A mixin of ``MainWindow`` (``zaxeditor.app``); the
rules without Qt are in ``edittools``, ``spray``, ``scrapfile`` and ``groundedit``.
"""
from __future__ import annotations

import copy

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QAction, QActionGroup, QUndoCommand
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QDockWidget, QTreeWidget, QTreeWidgetItem, QVBoxLayout

from zaxtools.level import LevelPart
from zaxtools.links import LinkIndex

from . import aligndlg, edittools, msgbox, outputdir, polyedit, scrapbook, scrapfile
from .i18n import QT_TRANSLATE_NOOP, translate
from .overlays import VolumeOverlay
from .parts import AddPartsCommand, RemovePartsCommand, anchor
from .scene import ChildItem, LowLayerItem, PartItem, PieceItem, PolyItem
from .spraytool import SprayPanel, SprayTool


class ShiftPartsCommand(QUndoCommand):
    """Move parts each by its own offset (Align); ``on_change`` updates the view."""

    def __init__(self, scene, moves: list[tuple[LevelPart, int, int]], text: str, on_change):
        super().__init__(text)
        self.scene, self.moves, self.on_change = scene, moves, on_change

    def _shift(self, sign: int) -> None:
        for p, dx, dy in self.moves:
            it = self.scene.item_for(p)
            if it is not None:
                it.shift_model(sign * dx, sign * dy)
            else:
                p.shift(sign * dx, sign * dy)
        self.on_change()

    def redo(self):
        self._shift(1)

    def undo(self):
        self._shift(-1)


class ReplacePartsCommand(QUndoCommand):
    """Put new nodes in the place of parts of the Tree List (each at its index), one undo step; ``on_change(added,
    removed)`` updates the view."""

    def __init__(self, level, pairs: list[tuple[LevelPart, object]], on_change, text: str):
        super().__init__(text)
        self.level, self.on_change = level, on_change
        self.pairs = [(p.node, n) for p, n in pairs]

    def _swap(self, frm: int) -> None:
        ch = self.level.tree_list.children
        gone, came = [], []
        for pair in self.pairs:
            old, new = pair[frm], pair[1 - frm]
            i = next(k for k, c in enumerate(ch) if c is old)
            ch[i] = new
            gone.append(LevelPart(old))
            came.append(LevelPart(new))
        self.on_change(came, gone)

    def redo(self):
        self._swap(0)

    def undo(self):
        self._swap(1)


ALIGN_TEXTS = {'left': QT_TRANSLATE_NOOP('apptools', 'left edges'),
               'hcentre': QT_TRANSLATE_NOOP('apptools', 'centres'),
               'right': QT_TRANSLATE_NOOP('apptools', 'right edges'),
               'top': QT_TRANSLATE_NOOP('apptools', 'top edges'),
               'vcentre': QT_TRANSLATE_NOOP('apptools', 'middles'),
               'bottom': QT_TRANSLATE_NOOP('apptools', 'bottom edges'),
               'hdistribute': QT_TRANSLATE_NOOP('apptools', 'distributed horizontally'),
               'vdistribute': QT_TRANSLATE_NOOP('apptools', 'distributed vertically')}
SPRAY_COLLISION = 'spray_collision'      # the spray can's Collision check box (default off: static decoration)


class ToolsMixin:
    """Needs the main window's scene, level, undo stack, catalogue, assets, settings, panels and status bar."""

    # --- set up ---------------------------------------------------------------------------------------------------
    def _build_tool_docks(self) -> None:
        self.spray_panel = SprayPanel()
        self.spray_dock = QDockWidget(translate('apptools', 'Spray can'), self)
        self.spray_dock.setObjectName('spray')
        self.spray_dock.setWidget(self.spray_panel)
        self.addDockWidget(Qt.LeftDockWidgetArea, self.spray_dock)
        self.scrap_panel = scrapbook.ScrapBookPanel()
        self.scrap_dock = QDockWidget(translate('apptools', 'Scrap Book'), self)
        self.scrap_dock.setObjectName('scrapbook')
        self.scrap_dock.setWidget(self.scrap_panel)
        self.addDockWidget(Qt.LeftDockWidgetArea, self.scrap_dock)
        self.scrap_panel.place_requested.connect(self.arm_scrap)
        self.scrap_panel.add_requested.connect(self.add_to_scrapbook)
        self.scrap_panel.rename_requested.connect(self.rename_scrap)
        self.scrap_panel.delete_requested.connect(self.delete_scrap)
        self.spray_panel.add_own_clicked.connect(self._spray_add_own)
        self.spray_panel.collision.setChecked(self.settings.value(SPRAY_COLLISION, False, type=bool))
        self.spray_panel.collision.toggled.connect(lambda on: self.settings.setValue(SPRAY_COLLISION, on))
        self.spray_tool = SprayTool(self.spray_panel, self)
        self.volume_overlay = VolumeOverlay()
        self._sel_order: list[int] = []        # the selected nodes in the order they were picked (the last: the anchor)
        self._snap_size = edittools.SNAPS[0]

    def _scrap_root_changed(self) -> None:
        self.scrap_panel.set_root(scrapbook.folder(self.settings))

    def _build_edit_tools_menu(self, m, act) -> None:
        m.addSeparator()
        act(m, translate('apptools', 'Select same name'), self.select_same_name, 'A')
        act(m, translate('apptools', 'Select next touching'), self.select_next_touching, 'Q')
        act(m, translate('apptools', 'Select all touching'), self.select_all_touching, 'Shift+Q')
        act(m, translate('apptools', 'Hide selection (nothing selected: show all again)'), self.hide_selection, 'H')
        m.addSeparator()
        act(m, translate('apptools', 'Align …'), lambda: self.align_selection())
        self.snap_action = act(m, translate('apptools', 'Snap to grid when moving'), self._set_snap, 'J',
                               checkable=True, checked=self.settings.value('snap', False, type=bool))
        sm = m.addMenu(translate('apptools', 'Snap grid'))
        group = QActionGroup(self)
        self.snap_size_actions = {}
        stored = int(self.settings.value('snap_size', edittools.SNAPS[0]) or edittools.SNAPS[0])
        self._snap_size = stored if stored in edittools.SNAPS else edittools.SNAPS[0]
        for s in edittools.SNAPS:
            a = QAction(translate('apptools', '{size} pixels').format(size=s), self)
            a.setCheckable(True)
            a.setChecked(s == self._snap_size)
            a.triggered.connect(lambda _on=False, v=s: self._set_snap_size(v))
            group.addAction(a)
            sm.addAction(a)
            self.snap_size_actions[s] = a
        act(sm, translate('apptools', 'Next grid size'), self.next_snap_size, 'Shift+J')
        m.addSeparator()
        act(m, translate('apptools', 'Replace selection by the chosen model (Models panel)'),
            lambda: self.replace_by_model())
        act(m, translate('apptools', 'Replace selection by the clipboard'), self.replace_by_clipboard)
        act(m, translate('apptools', 'Paste the clipboard at every point of the polygon'), self.paste_path)
        act(m, translate('apptools', 'Add selection to the Scrap Book …'), self.add_to_scrapbook, 'Ctrl+Shift+B')

    def _build_ground_tools_menu(self, m, act) -> None:
        self.pull_action = act(m, translate('apptools', 'Pull ground (soft brush toward the texture)'),
                               self.toggle_pull, 'Shift+B', checkable=True, icon='ground')
        m.addSeparator()
        self.spray_action = act(m, translate('apptools', 'Spray can (decoration at random)'), self.toggle_spray, 'S',
                                checkable=True, icon='spray')
        act(m, translate('apptools', 'Spray can: brush or area'), self._spray_mode, 'Shift+S')
        act(m, translate('apptools', 'Spray can: roll again'), lambda: self.spray_tool.reroll(), 'R')

    def _build_view_tools_menu(self, m, act) -> None:
        self.volumes_action = act(m, translate('apptools', 'Volumes (radii of the fields: …Radius, Max Distance, '
                                                           'ovals)'), lambda _on: self._update_volumes(),
                                  checkable=True, checked=self.settings.value('volumes', False, type=bool))

    def _build_level_tools_menu(self, m, act) -> None:
        act(m, translate('apptools', 'Item counter …'), self.item_counter)

    # --- tools on the map (exclusive) -------------------------------------------------------------------------------
    def _tool_actions(self):
        return [self.ground_action, self.pull_action, self.spray_action]

    def _tools_off(self) -> None:
        for a in self._tool_actions():
            a.blockSignals(True)
            a.setChecked(False)
            a.blockSignals(False)
        self.view.set_tool(None)

    def _only(self, action) -> None:
        for a in self._tool_actions():
            if a is not action:
                a.blockSignals(True)
                a.setChecked(False)
                a.blockSignals(False)

    def toggle_pull(self, on: bool) -> None:
        if on and self.scene is None:
            self.statusBar().showMessage(translate('app', 'Open a level first'), 4000)
            self.pull_action.setChecked(False)
            return
        if not on:
            if self.view.tool is self.ground_tool:
                self.view.set_tool(None)
            return
        self._only(self.pull_action)
        self.view.cancel_drawing()
        self.scene.clearSelection()
        self.ground_panel.set_level(self.level, self.assets)
        self.show_panel(self.ground_dock)
        self.view.set_tool(None)
        self.ground_tool.pull = True
        self.view.set_tool(self.ground_tool)
        self.statusBar().showMessage(translate('apptools', 'Pull ground: drag over the ground, it moves toward the '
                                                           'chosen texture (half the way at the middle, nothing at '
                                                           'the rim)'), 6000)

    def toggle_spray(self, on: bool) -> None:
        if on and (self.scene is None or self.catalog is None):
            self.statusBar().showMessage(translate('app', 'Open a level first'), 4000)
            self.spray_action.setChecked(False)
            return
        if not on:
            if self.view.tool is self.spray_tool:
                self.view.set_tool(None)
            return
        self._only(self.spray_action)
        self.view.cancel_drawing()
        self.scene.clearSelection()
        self.show_panel(self.spray_dock)
        self.view.set_tool(self.spray_tool)
        self.statusBar().showMessage(translate('apptools', 'Spray can: hold the left button (brush) or drag a '
                                                           'rectangle (area)'), 6000)

    def _spray_mode(self) -> None:
        box = self.spray_panel.mode
        box.setCurrentIndex(1 - box.currentIndex())
        self.statusBar().showMessage(box.currentText(), 3000)

    def _spray_add_own(self) -> None:
        m = self.models.current_model()
        if not m:
            self.statusBar().showMessage(translate('apptools', 'Choose a model in the Models panel first'), 4000)
            return
        if self.spray_panel.add_own(m):
            self.statusBar().showMessage(translate('apptools', 'Own set: {model} added').format(model=m), 4000)

    # --- selection ------------------------------------------------------------------------------------------------
    def _track_selection(self) -> None:
        sel = [id(p.node) for p in (self.scene.selected_parts() if self.scene else [])]
        keep = set(sel)
        order = [k for k in self._sel_order if k in keep]
        order += [k for k in sel if k not in order]
        self._sel_order = order

    def _last_picked(self, parts: list[LevelPart]) -> LevelPart | None:
        by = {id(p.node): p for p in parts}
        for k in reversed(self._sel_order):
            if k in by:
                return by[k]
        return parts[-1] if parts else None

    def _select(self, parts: list[LevelPart]) -> int:
        self._syncing = True
        self.scene.clearSelection()
        n = 0
        for p in parts:
            it = self.scene.item_for(p)
            if it is not None and it.isVisible():
                it.setSelected(True)
                n += 1
        self._syncing = False
        self._scene_selection_changed()
        return n

    def select_same_name(self) -> None:
        parts = self._selected_roots()
        p = self._last_picked(parts)
        if p is None or not p.name.strip():
            self.statusBar().showMessage(translate('apptools', 'Select an object with a name first'), 4000)
            return
        found, exact = edittools.same_name(self.level.parts, p.name)
        n = self._select(found)
        self.statusBar().showMessage(translate('apptools', '%n object(s) named “{name}” selected ({exact} in this '
                                                           'spelling)', None, n).format(name=p.name, exact=exact), 6000)

    def _root_item(self, it):
        if isinstance(it, (PieceItem, LowLayerItem)):
            it = it.owner
        if isinstance(it, ChildItem):
            return None
        return it if isinstance(it, (PartItem, PolyItem)) and it.isVisible() else None

    def select_next_touching(self) -> None:
        """The next of the parts under the last click (as a click again there that went one deeper)."""
        at = getattr(self.view, 'last_click', None)
        if self.scene is None or at is None:
            self.statusBar().showMessage(translate('apptools', 'Click on the map first'), 4000)
            return
        found = []
        for it in self.scene.items(at):
            r = self._root_item(it)
            if r is not None and r not in found:
                found.append(r)
        if not found:
            return
        sel = [i for i, r in enumerate(found) if r.isSelected()]
        nxt = found[(sel[-1] + 1) % len(found)] if sel else found[0]
        self._select([nxt.part])
        self.statusBar().showMessage(translate('apptools', 'Object {k} of {n} under the click').format(
            k=found.index(nxt) + 1, n=len(found)), 4000)

    def select_all_touching(self) -> None:
        parts = self._selected_roots()
        if not parts:
            self.statusBar().showMessage(translate('apptools', 'Select an object first'), 4000)
            return
        rects = [r for r in (self.scene.part_rect(p) for p in parts) if r is not None]
        have = {id(p.node) for p in parts}
        out = list(parts)
        for p in self.level.parts:
            if id(p.node) in have:
                continue
            it = self.scene.item_for(p)
            if it is None or not it.isVisible():
                continue
            r = self.scene.part_rect(p)
            if r is not None and any(edittools.meets(r, q) for q in rects):
                out.append(p)
        self._select(out)
        self.statusBar().showMessage(translate('apptools', '%n object(s) touch the selection', None,
                                               len(out) - len(parts)), 5000)

    def hide_selection(self) -> None:
        if self.scene is None:
            return
        parts = self._selected_roots()
        if not parts:
            n = len(self.scene.hidden)
            self.scene.hidden.clear()
            self.scene.apply_filters()
            self._update_ai_overlay()       # the shown objects' AI shapes too
            self._update_volumes()
            self.statusBar().showMessage(translate('apptools', '%n hidden object(s) shown again', None, n), 4000)
            return
        self.scene.clearSelection()
        self.scene.hidden.update(id(p.node) for p in parts)
        self.scene.apply_filters()
        self._update_ai_overlay()
        self._update_volumes()
        self.statusBar().showMessage(translate('apptools', '%n object(s) hidden in the view (until the level is '
                                                           'closed; H with nothing selected shows them)', None,
                                               len(parts)), 6000)

    # --- arrange --------------------------------------------------------------------------------------------------
    def _set_snap(self, on: bool) -> None:
        self.settings.setValue('snap', on)

    def _set_snap_size(self, s: int) -> None:
        self._snap_size = s
        self.settings.setValue('snap_size', s)
        self.snap_size_actions[s].setChecked(True)
        self.statusBar().showMessage(translate('apptools', 'Snap grid: {size} pixels').format(size=s), 3000)

    def next_snap_size(self) -> None:
        i = edittools.SNAPS.index(self._snap_size)
        self._set_snap_size(edittools.SNAPS[(i + 1) % len(edittools.SNAPS)])

    def _snap_moved(self, items) -> None:
        """Snap To: the moved selection shifted so that the last picked part's position lands on the grid."""
        if not items or not self.snap_action.isChecked():
            return
        parts = [it.part for it in items]
        a = self._last_picked(parts)
        it = next(i for i in items if i.part is a)
        pos = edittools.anchor_point(a)
        if pos is None:
            return
        d = it.pos() - it.model_pos()
        nx, ny = int(pos[0]) + round(d.x()), int(pos[1]) + round(d.y())     # whole pixels, as the port takes them
        s = self._snap_size
        fx, fy = edittools.snap(nx, s) - int(pos[0]), edittools.snap(ny, s) - int(pos[1])
        for i in items:
            i.setPos(i.model_pos() + QPointF(fx, fy))

    def align_selection(self, choice: tuple[str, str, bool] | None = None) -> bool:
        """Edit → Align …: the dialog (``aligndlg``), then one undo step. ``choice`` (mode, reference, snap) skips the
        dialog. True when something moved."""
        parts = [p for p in self._selected_roots() if edittools.anchor_point(p) is not None]
        if len(parts) < 2:
            self.statusBar().showMessage(translate('apptools', 'Align: select two objects or more'), 4000)
            return False
        if choice is None:
            dlg = aligndlg.AlignDialog(self, self.settings, self._snap_size, len(parts))
            if dlg.exec() != QDialog.Accepted:
                return False
            choice = dlg.choice()
        mode, ref, snap = choice
        a = self._last_picked(parts)
        if mode == 'row_column':
            row, moves = edittools.align_moves([edittools.anchor_point(p) for p in parts], edittools.anchor_point(a))
            text = (translate('apptools', 'Align %n object(s) in a row', None, len(parts)) if row else
                    translate('apptools', 'Align %n object(s) in a column', None, len(parts)))
        else:
            parts = [p for p in parts if self.scene.part_rect(p) is not None]
            if mode in ('hdistribute', 'vdistribute') and len(parts) < 3:
                self.statusBar().showMessage(translate('apptools', 'Distribute: select three objects or more'), 4000)
                return False
            rects = [self.scene.part_rect(p) for p in parts]
            last = parts.index(a) if a in parts else len(parts) - 1
            moves = edittools.align_offsets(rects, mode, ref, last, self._snap_size if snap else 0)
            text = translate('apptools', 'Align %n object(s): {how}', None, len(parts)).format(
                how=translate('apptools', ALIGN_TEXTS[mode]))
        todo = [(p, dx, dy) for p, (dx, dy) in zip(parts, moves) if dx or dy]
        if not todo:
            self.statusBar().showMessage(translate('apptools', 'Align: the objects are aligned already'), 4000)
            return False
        self.undo.push(ShiftPartsCommand(self.scene, todo, text, self._show_selection))
        self.statusBar().showMessage(text, 4000)
        return True

    # --- the clipboard --------------------------------------------------------------------------------------------
    def _clip_nodes(self) -> list | None:
        if not self.clipboard or self.clipboard_children:
            self.statusBar().showMessage(translate('apptools', 'The clipboard holds no objects (Ctrl+C copies)'), 4000)
            return None
        return self.clipboard

    def replace_by_clipboard(self) -> None:
        """Every selected object replaced by the clipboard (its reference point, as Paste uses it, at the object's
        position), one undo step."""
        clip = self._clip_nodes()
        parts = self._selected_roots()
        if clip is None or not parts:
            if clip is not None:
                self.statusBar().showMessage(translate('apptools', 'Select the objects to replace first'), 4000)
            return
        src = anchor([LevelPart(n) for n in clip])
        nodes = []
        for p in parts:
            target = edittools.anchor_point(p) or src
            dx, dy = round(target[0] - src[0]), round(target[1] - src[1])
            for n in clip:
                c = copy.deepcopy(n)
                LevelPart(c).shift(dx, dy)
                nodes.append(c)
        self.undo.beginMacro(translate('apptools', 'Replace %n object(s) by the clipboard', None, len(parts)))
        self.undo.push(RemovePartsCommand(self.level, parts, self._parts_changed))
        self.undo.push(AddPartsCommand(self.level, nodes, self._parts_changed, ''))
        self.undo.endMacro()
        self.statusBar().showMessage(translate('apptools', '%n object(s) replaced by the clipboard', None,
                                               len(parts)), 5000)

    def replace_by_model(self, model: str | None = None) -> bool:
        """Every selected object made anew with the model chosen in the Models panel (``edittools.replace_by_model``:
        the same class keeps every field but the model's own; another class gets the new model's default object with
        the old name, position and direction), each in its place in the Tree List, one undo step. The status bar says
        what was kept. True when something was replaced."""
        model = model or self.models.current_model()
        parts = [p for p in self._selected_roots() if p.model is not None and p.position is not None]
        if self.catalog is None or not model:
            self.show_panel(self.models_dock)
            self.statusBar().showMessage(translate('apptools', 'Choose a model in the Models panel first'), 4000)
            return False
        if not parts:
            self.statusBar().showMessage(translate('apptools', 'Select the objects to replace first (objects with a '
                                                               'model)'), 4000)
            return False
        try:        # tf.Node.set refuses a line end in a value (review 6, 7): nothing replaced, nothing pushed
            done = [(p, edittools.replace_by_model(self.catalog, p, model)) for p in parts]
        except ValueError as e:
            msgbox.warning(self, self.windowTitle(), translate('apptools', 'Nothing replaced: {error}').format(error=e))
            return False
        done = [(p, r) for p, r in done if r is not None]
        if not done:
            return False
        same = sum(1 for _p, r in done if r.same_class)
        seqs = sum(1 for _p, r in done if r.sequence)
        short = model.rsplit('/', 1)[-1]
        self.undo.push(ReplacePartsCommand(self.level, [(p, r.node) for p, r in done], self._parts_changed,
                                           translate('apptools', 'Replace %n object(s) by {model}', None,
                                                     len(done)).format(model=short)))
        other = [r for _p, r in done if not r.same_class]
        msg = translate('apptools', '%n object(s) replaced by {model}', None, len(done)).format(model=short)
        if same:
            msg += translate('apptools', '; %n of the same class: every field kept but Model, Cur Sequence, '
                                         'Current Frame and the Child List', None, same)
            if seqs:
                msg += translate('apptools', ' (%n with the start sequence: the model lacks the old one)', None, seqs)
        if other:
            kept = sorted({k for r in other for k in r.kept}, key=edittools.CARRIED.index)
            msg += translate('apptools', '; %n of another class: the model\'s default object, kept: {fields}', None,
                             len(other)).format(fields=', '.join(kept) or '–')
        self.statusBar().showMessage(msg, 10000)
        return True

    def paste_path(self) -> None:
        """The clipboard pasted with its reference point at every point of the selected polygon, one undo step."""
        clip = self._clip_nodes()
        parts = self._selected_roots()
        if clip is None:
            return
        if len(parts) != 1 or parts[0].position is not None or not parts[0].polygon:
            self.statusBar().showMessage(translate('apptools', 'Paste path: select one polygon'), 4000)
            return
        pts, _ = polyedit.ring(parts[0].polygon)
        src = anchor([LevelPart(n) for n in clip])
        nodes = []
        for x, y in pts:
            dx, dy = round(x - src[0]), round(y - src[1])
            for n in clip:
                c = copy.deepcopy(n)
                LevelPart(c).shift(dx, dy)
                nodes.append(c)
        self.undo.push(AddPartsCommand(self.level, nodes, self._parts_changed,
                                       translate('apptools', 'Paste at %n point(s)', None, len(pts))))

    # --- show -----------------------------------------------------------------------------------------------------
    def _update_volumes(self) -> None:
        on = self.volumes_action.isChecked()
        self.settings.setValue('volumes', on)
        if self.scene is None or not on:
            self.volume_overlay.clear()
            return
        self.volume_overlay.show(self.scene, self.level.parts)

    def item_counter(self) -> None:
        if self.level is None:
            return
        c = edittools.count(self.level, len(self.scene.hidden) if self.scene else 0)
        dlg = QDialog(self)
        dlg.setWindowTitle(translate('apptools', 'Item counter'))
        dlg.resize(460, 560)
        lay = QVBoxLayout(dlg)
        tree = QTreeWidget()
        tree.setHeaderLabels([translate('apptools', 'What'), translate('apptools', 'Count')])
        tree.setColumnWidth(0, 320)

        def row(parent, text, n):
            it = QTreeWidgetItem([text, str(n)])
            it.setTextAlignment(1, Qt.AlignRight)
            (parent.addChild(it) if parent is not None else tree.addTopLevelItem(it))
            return it
        for text, n in ((translate('apptools', 'Objects'), c.parts), (translate('apptools', 'Named'), c.named),
                        (translate('apptools', 'Not drawn in the game'), c.invisible),
                        (translate('apptools', 'Hidden in the view'), c.hidden),
                        (translate('apptools', 'Child objects'), c.children),
                        (translate('apptools', 'Models used'), c.models)):
            row(None, text, n)
        polys = row(None, translate('apptools', 'Polygons'), sum(c.polygons.values()))
        for k, n in c.polygons.items():
            row(polys, k, n)
        classes = row(None, translate('apptools', 'Classes'), len(c.classes))
        for k, n in c.classes:
            row(classes, k, n)
        ais = row(None, translate('apptools', 'AI classes'), sum(n for _, n in c.ais))
        for k, n in c.ais:
            row(ais, k, n)
        for it in (polys, classes, ais):
            it.setExpanded(True)
        lay.addWidget(tree)
        bb = QDialogButtonBox(QDialogButtonBox.Close)
        bb.rejected.connect(dlg.reject)
        lay.addWidget(bb)
        self._counter_dialog = dlg
        dlg.show()

    # --- the Scrap Book -------------------------------------------------------------------------------------------
    def _scrap_root(self):
        return scrapbook.folder(self.settings)

    def _scrap_guard(self, path) -> bool:
        """Is ``path`` a Scrap Book file the editor must not write or delete (game data; ``outputdir.scrap_read_only``)?"""
        ds = self.ds
        return outputdir.scrap_read_only(path, ds.root if ds else None, ds.language_pack if ds else None)

    def choose_scrap_folder(self) -> None:
        """File → Settings → Scrap Book folder: a folder of one's own (shared with the port only when it is the port's
        ``[Port] ScrapBookFolder``)."""
        from PySide6.QtWidgets import QFileDialog
        d = QFileDialog.getExistingDirectory(self, translate('apptools', 'Choose the Scrap Book folder'),
                                             str(self._scrap_root()))
        if d:
            self.settings.setValue(scrapbook.SETTING, d)
            self._scrap_root_changed()

    def default_scrap_folder(self) -> None:
        self.settings.remove(scrapbook.SETTING)
        self._scrap_root_changed()

    def add_to_scrapbook(self) -> None:
        parts = self._selected_roots()
        if self.level is None or not parts:
            self.statusBar().showMessage(translate('apptools', 'Scrap Book: select the objects to add first'), 4000)
            return
        by = {id(p.node): p for p in parts}
        order = [by[k] for k in self._sel_order if k in by] + [p for p in parts if id(p.node) not in self._sel_order]
        cur = self.scrap_panel.chosen()
        dlg = scrapbook.EntryDialog(self, translate('apptools', 'Add to Scrap Book'), 'New entry',
                                    cur.folder if cur else scrapfile.DEFAULT_FOLDER)
        if dlg.exec() != QDialog.Accepted:
            return
        self.write_scrap(order, dlg.name.text(), dlg.folder.text())

    def write_scrap(self, parts: list[LevelPart], name: str, folder: str, root=None):
        """Write the parts as a new entry (in this order) into the Scrap Book (or ``root``); the file, or None with a
        message."""
        root = root or self._scrap_root()
        rects = [r for r in (self.scene.part_rect(p) for p in parts) if r is not None]
        size = (max(r[2] for r in rects) - min(r[0] for r in rects), max(r[3] for r in rects) - min(r[1] for r in rects)) \
            if rects else (0, 0)
        entries = self.scrap_panel.entries if root == self._scrap_root() else scrapfile.scan(root)
        try:
            path = scrapfile.add(root, entries, name, folder, [p.node for p in parts], size, self._origin(),
                                 self._scrap_guard)
        except scrapfile.ScrapError as e:
            msgbox.warning(self, translate('apptools', 'Scrap Book'),
                           translate('apptools', 'Not added: {reason}').format(reason=scrapbook.reason(e)))
            return None
        if root == self._scrap_root():
            self.scrap_panel.rescan(path)
            self.show_panel(self.scrap_dock)
        self.statusBar().showMessage(translate('apptools', 'Scrap Book: “{name}” added (%n part(s))', None,
                                               len(parts)).format(name=name.strip()), 6000)
        return path

    def _origin(self) -> str:
        """Where the parts come from, as the port names the open map: the level's path below Levels without the
        extension (a file outside a Levels folder: its Partial File Name)."""
        if self.source:
            _kind, rel = self.source
            path = rel.replace('\\', '/')
            low = path.lower()
            i = 0 if low.startswith('levels/') else low.rfind('/levels/') + 1 if '/levels/' in low else -1
            if i >= 0:
                path = path[i + len('levels/'):]
                return path[:-4] if path.lower().endswith('.zax') else path
        return self.level.partial_file_name

    def rename_scrap(self, entry: scrapfile.Entry) -> None:
        dlg = scrapbook.EntryDialog(self, translate('apptools', 'Rename entry'), entry.name, entry.folder)
        if dlg.exec() != QDialog.Accepted:
            return
        try:
            path = scrapfile.rename(self._scrap_root(), self.scrap_panel.entries, entry, dlg.name.text(),
                                    dlg.folder.text(), self._scrap_guard)
        except scrapfile.ScrapError as e:
            msgbox.warning(self, translate('apptools', 'Scrap Book'),
                           translate('apptools', 'Not renamed: {reason}').format(reason=scrapbook.reason(e)))
            return
        self.scrap_panel.rescan(path)

    def delete_scrap(self, entry: scrapfile.Entry) -> None:
        r = msgbox.question(self, translate('apptools', 'Scrap Book'),
                            translate('apptools', 'Delete the entry “{name}”? Its file is deleted, there is no undo.\n\n'
                                                  '{file}').format(name=entry.key, file=entry.path))
        if r != msgbox.QMessageBox.Yes:
            return
        try:
            scrapfile.delete(entry, self._scrap_guard)
        except scrapfile.ScrapError as e:
            msgbox.warning(self, translate('apptools', 'Scrap Book'),
                           translate('apptools', 'Not deleted: {reason}').format(reason=scrapbook.reason(e)))
            return
        self.scrap_panel.rescan()

    def arm_scrap(self, entry: scrapfile.Entry) -> None:
        if self.scene is None:
            self.statusBar().showMessage(translate('app', 'Open a level first'), 4000)
            return
        self._tools_off()
        self.view.cancel_drawing()
        self.view.set_tool(scrapbook.PlaceTool(entry, self.place_scrap, lambda: self.view.set_tool(None)))
        self.statusBar().showMessage(translate('apptools', '“{name}”: click on the map to place it (Shift + click: '
                                                           'place it again, Esc: stop)').format(name=entry.name), 8000)

    def place_scrap(self, entry: scrapfile.Entry, at: tuple[float, float]) -> list[LevelPart]:
        """Place the entry with the middle of its parts' rectangles at ``at``; one undo step. The new parts."""
        try:
            nodes = scrapfile.parts_of(entry.path.read_bytes())
        except (OSError, ValueError):     # changed since the scan: cut off, unbalanced, too large
            nodes = []
        if not nodes:
            self.statusBar().showMessage(translate('apptools', 'Not placed: {name} ({reason})').format(
                name=entry.name, reason=scrapbook.reason(scrapfile.ScrapError(scrapfile.R_READ))), 5000)
            return []
        index = LinkIndex(self.level)
        renames, refs = scrapfile.unique_names(nodes, lambda n: bool(index.resolve(n.strip())[0]))
        rects = [r for r in (self.scene.part_rect(LevelPart(n)) for n in nodes) if r is not None]
        wx, wy = int(round(at[0])), int(round(at[1]))
        if rects:
            mx = int((min(r[0] for r in rects) + max(r[2] for r in rects)) / 2)
            my = int((min(r[1] for r in rects) + max(r[3] for r in rects)) / 2)
        else:
            mx, my = wx, wy
        for n in nodes:
            LevelPart(n).shift(wx - mx, wy - my)
        self.undo.push(AddPartsCommand(self.level, nodes, self._parts_changed,
                                       translate('apptools', 'Place {name}').format(name=entry.name)))
        msg = translate('apptools', 'Placed: {name} (%n part(s))', None, len(nodes)).format(name=entry.name)
        if renames:
            msg += translate('apptools', '; {names} name(s) made unique, {refs} reference(s) followed').format(
                names=len(renames), refs=refs)
        self.statusBar().showMessage(msg, 8000)
        return [LevelPart(n) for n in nodes]
