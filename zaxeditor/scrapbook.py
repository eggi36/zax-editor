"""Window → Scrap Book (Ctrl+B): reusable groups of parts kept as files, the same files the port's in-game editor reads
and writes (``zaxeditor.scrapfile``; zax-redone batch ED-15). A tree of the entries by folder, the chosen entry's parts,
size and origin with a preview drawn from the models, and the buttons Place, Add selection, Rename, Delete.

Placing: Place (or a double click) arms it, the next click on the map places the entry with the middle of its parts'
rectangles at the pointer (Shift + click: stays armed; Esc stops), one undo step; the group's names are made unique in
the level and its references follow them (``scrapfile.unique_names``).

The folder: File → Settings → Scrap Book folder; by default the port's (``[Port] ScrapBookFolder``: ``ScrapBook`` below
the port's game folder, on the Mac ``~/Library/Application Support/Zax/ScrapBook``), so both editors share the entries.
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPointF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QApplication, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
                               QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from zaxtools import anim
from zaxtools.level import LevelPart

from . import outputdir, scrapfile
from .i18n import translate
from .scene import part_rect

SETTING = 'scrapbook_folder'
PREVIEW = QSize(240, 170)
ENTRY_ROLE = Qt.UserRole + 1

# the reasons of scrapfile.ScrapError, shown translated
REASONS = {scrapfile.R_NOTHING: lambda: translate('scrapbook', 'nothing selected'),
           scrapfile.R_NAME: lambda: translate('scrapbook', 'invalid name'),
           scrapfile.R_FOLDER: lambda: translate('scrapbook', 'invalid folder'),
           scrapfile.R_EXISTS: lambda: translate('scrapbook', 'an entry of that name exists in that folder'),
           scrapfile.R_TOO_BIG: lambda: translate('scrapbook', 'too large'),
           scrapfile.R_WRITE: lambda: translate('scrapbook', 'the file could not be written'),
           scrapfile.R_READ: lambda: translate('scrapbook', 'the entry could not be read'),
           scrapfile.R_GAME: lambda: translate('scrapbook', 'the folder belongs to the game data, which the editor '
                                                            'never changes')}


def reason(e: scrapfile.ScrapError) -> str:
    f = REASONS.get(str(e))
    return f() if f else str(e)


def default_folder() -> Path:
    """The port's Scrap Book: ``ScrapBook`` in the port's game folder (a copy found as the output folder's checks find
    it), else in the port's folder of the user's application data (macOS ~/Library/Application Support/Zax)."""
    cands = outputdir.port_candidates()
    for c in cands:
        if outputdir.is_port_copy(c):
            return c / scrapfile.FOLDER_NAME
    if cands:
        return cands[-1] / scrapfile.FOLDER_NAME
    return Path.home() / outputdir.PORT_FOLDER_NAME / scrapfile.FOLDER_NAME


def folder(settings) -> Path:
    v = settings.value(SETTING) if settings is not None else None
    return Path(v).expanduser() if v else default_folder()


def render_preview(nodes, assets, sprites, size: QSize = PREVIEW) -> QPixmap:
    """The entry's parts drawn from their models (the first frame of their start sequence), scaled into ``size``;
    polygons as outlines."""
    pm = QPixmap(size)
    pm.fill(QColor(24, 28, 32))
    parts = [LevelPart(n) for n in nodes]
    rects = [r for r in (part_rect(assets, sprites, p) for p in parts) if r is not None]
    if not rects or assets is None:
        return pm
    x0, y0 = min(r[0] for r in rects), min(r[1] for r in rects)
    x1, y1 = max(r[2] for r in rects), max(r[3] for r in rects)
    w, h = max(1, x1 - x0), max(1, y1 - y0)
    k = min((size.width() - 8) / w, (size.height() - 8) / h, 1.0)
    p = QPainter(pm)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    p.translate((size.width() - w * k) / 2, (size.height() - h * k) / 2)
    p.scale(k, k)
    p.translate(-x0, -y0)
    for part in sorted(parts, key=lambda q: (q.position or (0, 0))[1]):
        if part.position is None:
            pts = part.polygon or []
            if len(pts) > 1:
                pen = QPen(QColor(0, 230, 255), 0)
                p.setPen(pen)
                for a, b in zip(pts, pts[1:] + pts[:1]):
                    p.drawLine(QPointF(*a), QPointF(*b))
            continue
        m = assets.model(part.model) if part.model else None
        if m is None:
            continue
        a = anim.part_animation(part, m)
        sp = sprites.get(part.model, a.sequence, part.draw_angle, part.rendering_height)
        if not sp:
            continue
        p.save()
        p.translate(*part.position)
        for s in sp[0] + sp[1]:
            s.draw(p, s.index(a, 0))
        p.restore()
    p.end()
    return pm


class EntryDialog(QDialog):
    """Name and folder of an entry (Add selection, Rename)."""

    def __init__(self, parent, title: str, name: str, folder_: str):
        super().__init__(parent)
        self.setWindowTitle(title)
        form = QFormLayout(self)
        self.name = QLineEdit(name)
        self.folder = QLineEdit(folder_)
        self.folder.setPlaceholderText(translate('scrapbook', 'for example Decoration/Jungle'))
        form.addRow(translate('scrapbook', 'Name:'), self.name)
        form.addRow(translate('scrapbook', 'Folder:'), self.folder)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        form.addRow(bb)
        self.name.selectAll()


class ScrapBookPanel(QWidget):
    place_requested = Signal(object)        # scrapfile.Entry: arm the placing
    add_requested = Signal()
    rename_requested = Signal(object)
    delete_requested = Signal(object)

    def __init__(self):
        super().__init__()
        self.root: Path | None = None
        self.entries: list[scrapfile.Entry] = []
        self.assets = self.sprites = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        self.path = QLabel()
        self.path.setStyleSheet('color: gray')
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.currentItemChanged.connect(lambda *_: self._show())
        self.tree.itemDoubleClicked.connect(lambda it, _c: self._place(it))
        self.info = QLabel()
        self.info.setWordWrap(True)
        self.preview = QLabel()
        self.preview.setFixedSize(PREVIEW)
        self.preview.setAlignment(Qt.AlignCenter)
        row1, row2 = QHBoxLayout(), QHBoxLayout()
        self.b_place = QPushButton(translate('scrapbook', 'Place'))
        self.b_place.setToolTip(translate('scrapbook', 'Place the chosen entry: then click on the map (Shift + click: '
                                                        'place it again; Esc stops)'))
        self.b_place.clicked.connect(lambda: self._place(self.tree.currentItem()))
        self.b_add = QPushButton(translate('scrapbook', 'Add selection …'))
        self.b_add.clicked.connect(self.add_requested.emit)
        self.b_ren = QPushButton(translate('scrapbook', 'Rename …'))
        self.b_ren.clicked.connect(lambda: self.chosen() and self.rename_requested.emit(self.chosen()))
        self.b_del = QPushButton(translate('scrapbook', 'Delete'))
        self.b_del.clicked.connect(lambda: self.chosen() and self.delete_requested.emit(self.chosen()))
        self.b_scan = QPushButton(translate('scrapbook', 'Refresh'))
        self.b_scan.clicked.connect(lambda: self.rescan())
        for b in (self.b_place, self.b_add):
            row1.addWidget(b)
        for b in (self.b_ren, self.b_del, self.b_scan):
            row2.addWidget(b)
        for w in (self.path, self.tree, self.info, self.preview):
            lay.addWidget(w)
        lay.addLayout(row1)
        lay.addLayout(row2)
        self._show()

    def set_root(self, root: Path) -> None:
        self.root = Path(root)
        self.path.setText(self.path.fontMetrics().elidedText(str(self.root), Qt.ElideMiddle, 300))
        self.path.setToolTip(str(self.root))
        self.rescan()

    def set_assets(self, assets, sprites) -> None:
        self.assets, self.sprites = assets, sprites
        self._show()

    def rescan(self, choose: Path | None = None) -> None:
        """Read the folder anew; ``choose``: the file of the entry to choose afterwards."""
        cur = self.chosen()
        want = str(choose) if choose is not None else (str(cur.path) if cur else None)
        self.entries = scrapfile.scan(self.root) if self.root is not None and self.root.is_dir() else []
        self.tree.clear()
        folders: dict[str, QTreeWidgetItem] = {}

        def folder_item(path: str) -> QTreeWidgetItem:
            key = path.lower()
            if key in folders:
                return folders[key]
            head, _, last = path.rpartition('/')
            it = QTreeWidgetItem([last])
            (folder_item(head).addChild(it) if head else self.tree.addTopLevelItem(it))
            folders[key] = it
            return it

        pick = None
        for e in self.entries:
            it = QTreeWidgetItem([e.name])
            it.setData(0, ENTRY_ROLE, e)
            it.setToolTip(0, str(e.path))
            folder_item(e.folder).addChild(it)
            if want is not None and str(e.path) == want:
                pick = it
        if pick is not None:
            p = pick.parent()
            while p is not None:
                p.setExpanded(True)
                p = p.parent()
            self.tree.setCurrentItem(pick)
        self._show()

    def chosen(self) -> scrapfile.Entry | None:
        it = self.tree.currentItem()
        return it.data(0, ENTRY_ROLE) if it is not None else None

    def choose(self, key: str) -> bool:
        """Choose the entry "<folder>/<name>" (any case)."""
        for it in self._items():
            e = it.data(0, ENTRY_ROLE)
            if e is not None and e.key.lower() == key.lower():
                p = it.parent()
                while p is not None:
                    p.setExpanded(True)
                    p = p.parent()
                self.tree.setCurrentItem(it)
                return True
        return False

    def _items(self):
        def walk(it):
            yield it
            for k in range(it.childCount()):
                yield from walk(it.child(k))
        for i in range(self.tree.topLevelItemCount()):
            yield from walk(self.tree.topLevelItem(i))

    def _place(self, it) -> None:
        e = it.data(0, ENTRY_ROLE) if it is not None else None
        if e is not None:
            self.place_requested.emit(e)

    def _show(self) -> None:
        e = self.chosen()
        for b in (self.b_place, self.b_ren, self.b_del):
            b.setEnabled(e is not None)
        if e is None:
            n = len(self.entries)
            self.info.setText(translate('scrapbook', '%n entry(s) in this folder', None, n) if self.root and n else
                              translate('scrapbook', 'No entries yet: select parts on the map and add them.')
                              if self.root else '')
            self.preview.clear()
            return
        self.info.setText(translate('scrapbook', '{parts} parts, {w} × {h}, from {origin}').format(
            parts=e.parts, w=e.w, h=e.h, origin=e.origin or '–'))
        if self.assets is not None and self.sprites is not None:
            try:
                nodes = scrapfile.parts_of(e.path.read_bytes())
                pm = render_preview(nodes, self.assets, self.sprites)
            except Exception:       # noqa: BLE001 - a broken entry or model file: no preview, never an error
                pm = render_preview([], self.assets, self.sprites)
            self.preview.setPixmap(pm)
        else:
            self.preview.clear()


class PlaceTool:
    """``MapView.tool`` while an entry is armed: a press places it at the pointer (Shift: stays armed)."""

    def __init__(self, entry: scrapfile.Entry, place, done):
        self.entry, self.place, self.done = entry, place, done

    def hover(self, x: float, y: float) -> None:
        pass

    def press(self, x: float, y: float, alt: bool) -> None:
        keep = bool(QApplication.keyboardModifiers() & Qt.ShiftModifier)
        self.place(self.entry, (x, y))
        if not keep:
            self.done()

    def move(self, x: float, y: float) -> None:
        pass

    def release(self) -> None:
        pass

    def deactivate(self) -> None:
        pass

