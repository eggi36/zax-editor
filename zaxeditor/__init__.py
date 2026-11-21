"""Zax level editor (PySide6) based on zaxtools.

zaxtools, the format library, is zax-formats (its own repository since the split of 2026-11-07): ZAX_FORMATS, else the
folder zax-formats next to this repository (or, in a git worktree, next to its main checkout), else an installed
zaxtools. Importing this package puts it on sys.path."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def _git_common_dir(here: Path) -> Path | None:
    """The repository's common git folder (the main checkout's .git, also from a linked worktree), or None. Plain
    ``--git-common-dir`` (git prints it relative to ``here`` or absolute): ``--path-format=absolute`` needs git 2.31,
    and an older git echoes the unknown option back as output."""
    try:
        r = subprocess.run(['git', '-C', str(here), 'rev-parse', '--git-common-dir'], capture_output=True, text=True,
                           timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    lines = r.stdout.strip().splitlines()
    if r.returncode != 0 or len(lines) != 1 or lines[0].startswith('-'):
        return None
    return (here / lines[0]).resolve()


def _checkout() -> Path:
    """The main checkout of this repository: this folder, or for a git worktree (e.g. ``.claude/worktrees/<name>``)
    the checkout it belongs to; its parent is the workspace."""
    here = Path(__file__).resolve().parent.parent
    if (here.parent / 'zax-formats').is_dir():
        return here
    common = _git_common_dir(here)
    return common.parent if common is not None else here


def _formats() -> Path:
    if os.environ.get('ZAX_FORMATS'):
        return Path(os.environ['ZAX_FORMATS'])
    here = Path(__file__).resolve().parent.parent
    if getattr(sys, 'frozen', False) or (here / 'zaxtools').is_dir():
        return here         # a package (tools/package/) ships zaxtools next to zaxeditor: no git call
    return _checkout().parent / 'zax-formats'


FORMATS = _formats()
# a package (tools/package/: the macOS app, the Windows folder) carries zaxtools itself and lies outside the workspace
PACKAGED = getattr(sys, 'frozen', False) or FORMATS == Path(__file__).resolve().parent.parent


def default_output() -> Path | None:
    """The output folder until one is chosen: the workspace's editor-output/ next to the repositories. None for a
    package: its user chooses one at the first start (``MainWindow.ask_output``, suggested
    ``zaxeditor.outputdir.suggestion``), and the editor never writes before that."""
    if PACKAGED:
        return None
    return _checkout().parent / 'editor-output'     # also from a git worktree: the workspace's folder


def package_root() -> Path | None:
    """The package's own folder, never an output folder: the macOS app bundle (``….app``) or the portable Windows
    folder (the starter, ``runtime\\``, ``app\\``); None in the development checkout."""
    if not PACKAGED:
        return None
    if getattr(sys, 'frozen', False):
        exe = Path(sys.executable).resolve()
        return next((p for p in exe.parents if p.suffix.lower() == '.app'), exe.parent)
    return FORMATS.resolve().parent     # app\ (zaxeditor, zaxtools) lies in the package folder


SETTINGS_ENV = 'ZAX_EDITOR_SETTINGS'


def settings(app: str = 'Zax-Editor'):
    """The editor's QSettings. Normally the platform's own store under ``app`` (macOS: the com.zax-editor.Zax-Editor
    preferences); with ``ZAX_EDITOR_SETTINGS`` set (the self-tests) an INI file at that path instead, so a test never
    reads or writes the user's settings (``QSettings.setDefaultFormat`` does not reach ``QSettings(org, app)``)."""
    from PySide6.QtCore import QSettings
    path = os.environ.get(SETTINGS_ENV)
    if path:
        return QSettings(path, QSettings.IniFormat)
    return QSettings(app, app)


if (FORMATS / 'zaxtools').is_dir() and str(FORMATS) not in sys.path:
    sys.path.insert(0, str(FORMATS))
