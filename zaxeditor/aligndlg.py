"""Edit → Align …: the dialog of the options (batch EDZ-2, the alternative the owner chose on 2026-11-20 for the port's
Align icon, zax-redone batch ED-16): edges or middles on the last picked object or the selection's bounds, distribute
evenly, optionally on the snap grid; EDZ-1's automatic row or column stays as the first choice. The rules are
``edittools.align_offsets`` / ``align_moves``; the choice is remembered in the settings."""
from __future__ import annotations

from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QDialog, QDialogButtonBox, QGridLayout, QGroupBox, QLabel,
                               QRadioButton, QVBoxLayout)

from . import edittools
from .i18n import translate

SETTING_MODE, SETTING_REF, SETTING_SNAP = 'align_mode', 'align_ref', 'align_snap'


class AlignDialog(QDialog):
    def __init__(self, parent, settings, grid: int, count: int):
        super().__init__(parent)
        self.settings = settings
        self.setWindowTitle(translate('aligndlg', 'Align'))
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(translate('aligndlg', '%n object(s) selected; the rectangles of the objects are '
                                                   'aligned (as drawn).', None, count)))
        self.modes = QButtonGroup(self)
        self.mode_buttons: dict[str, QRadioButton] = {}

        def radio(mode, text):
            b = QRadioButton(text)
            self.modes.addButton(b)
            self.mode_buttons[mode] = b
            b.toggled.connect(self._enable)
            return b
        lay.addWidget(radio('row_column', translate('aligndlg', 'Row or column on the last picked object (the axis '
                                                                'the objects spread less on; their positions)')))
        box = QGroupBox(translate('aligndlg', 'Edges and middles'))
        grid_lay = QGridLayout(box)
        grid_lay.addWidget(QLabel(translate('aligndlg', 'Horizontally')), 0, 0)
        grid_lay.addWidget(QLabel(translate('aligndlg', 'Vertically')), 0, 1)
        for row, (h, v) in enumerate(((('left', translate('aligndlg', 'Left edges')),
                                       ('top', translate('aligndlg', 'Top edges'))),
                                      (('hcentre', translate('aligndlg', 'Centres')),
                                       ('vcentre', translate('aligndlg', 'Middles'))),
                                      (('right', translate('aligndlg', 'Right edges')),
                                       ('bottom', translate('aligndlg', 'Bottom edges'))),
                                      (('hdistribute', translate('aligndlg', 'Distribute evenly')),
                                       ('vdistribute', translate('aligndlg', 'Distribute evenly')))), 1):
            grid_lay.addWidget(radio(*h), row, 0)
            grid_lay.addWidget(radio(*v), row, 1)
        lay.addWidget(box)
        ref_box = QGroupBox(translate('aligndlg', 'Relative to'))
        rl = QVBoxLayout(ref_box)
        self.ref_last = QRadioButton(translate('aligndlg', 'the last picked object (it stays)'))
        self.ref_bounds = QRadioButton(translate('aligndlg', 'the bounds of the selection'))
        rl.addWidget(self.ref_last)
        rl.addWidget(self.ref_bounds)
        self.ref_note = QLabel(translate('aligndlg', 'Distributing keeps the outermost two objects where they are.'))
        self.ref_note.setStyleSheet('color: gray')
        rl.addWidget(self.ref_note)
        lay.addWidget(ref_box)
        self.snap = QCheckBox(translate('aligndlg', 'The aligned line on the snap grid ({size} pixels; Edit → Snap '
                                                    'grid)').format(size=grid))
        lay.addWidget(self.snap)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        mode = settings.value(SETTING_MODE, 'row_column')
        self.mode_buttons.get(mode, self.mode_buttons['row_column']).setChecked(True)
        (self.ref_bounds if settings.value(SETTING_REF, edittools.REF_LAST) == edittools.REF_BOUNDS
         else self.ref_last).setChecked(True)
        self.snap.setChecked(settings.value(SETTING_SNAP, False, type=bool))
        self._enable()

    def mode(self) -> str:
        return next((m for m, b in self.mode_buttons.items() if b.isChecked()), 'row_column')

    def _enable(self, *_a) -> None:
        m = self.mode()
        self.ref_last.setEnabled(m not in ('row_column', 'hdistribute', 'vdistribute'))
        self.ref_bounds.setEnabled(self.ref_last.isEnabled())
        self.snap.setEnabled(m != 'row_column')

    def choice(self) -> tuple[str, str, bool]:
        """(mode, reference, snap) as they apply to the mode: a disabled box counts as off, a disabled reference as
        the last picked object (review 5, P64-6). The boxes' own states are remembered as shown."""
        ref = edittools.REF_BOUNDS if self.ref_bounds.isChecked() else edittools.REF_LAST
        snap = self.snap.isChecked()
        self.settings.setValue(SETTING_MODE, self.mode())
        self.settings.setValue(SETTING_REF, ref)
        self.settings.setValue(SETTING_SNAP, snap)
        return (self.mode(), ref if self.ref_bounds.isEnabled() else edittools.REF_LAST,
                snap and self.snap.isEnabled())
