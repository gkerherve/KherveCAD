"""Shared test setup: offscreen Qt, no background OpenSCAD renders.

Copyright (C) 2026 Gwilherm Kerherve

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.
"""

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# MainWindow fixtures must not spawn debounced OpenSCAD subprocesses:
# their finished-callbacks would fire inside later tests' event loops.
os.environ.setdefault("KHERVECAD_DISABLE_ENGINE", "1")
# windows start on the Main tab in the tests (the app starts on the
# Object tab's explorer: treepanel.show_overview)
os.environ.setdefault("KHERVECAD_START_MAIN", "1")
# My Library (user_library) must never read or write the user's real
# ~/Documents/KherveCAD Library from a test
import tempfile  # noqa: E402
os.environ["KHERVECAD_USER_LIBRARY"] = tempfile.mkdtemp(
    prefix="kcad-user-library-")

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def _slot_excepthook(kind, value, tb):
    """PyQt5 calls qFatal() (abort, no Python traceback) when an exception
    escapes a slot and sys.excepthook is the default. Print it instead, so
    a failing slot shows WHICH slot and why (a RecursionError from a
    signal feedback loop used to be a bare SIGABRT crash report)."""
    import traceback
    lines = traceback.format_exception(kind, value, tb)
    sys.stderr.write("\n[exception in a Qt slot]\n"
                     + "".join(lines[:6] + ["  ...\n"] + lines[-8:]
                               if len(lines) > 16 else lines))
    sys.stderr.flush()


sys.excepthook = _slot_excepthook

# The tests' OWN settings file. KherveCAD keeps its options in
# QSettings("Kherve", "KherveCAD") — on macOS the user's real
# com.kherve.KherveCAD.plist — and the suite used to write there: the
# scale bar switched off for the run, every style test leaving
# "KherveCAD" as the interface style. A KherveCAD opened during a run
# came up classic, without its scale bar (the user, 2026-10-20). Every
# QSettings(organisation, application) of the run now opens an INI file
# in a temporary folder instead, so the user's settings are never read
# or written by a test.
from PyQt5 import QtCore  # noqa: E402

_REAL_QSETTINGS = QtCore.QSettings
_REAL_QSETTINGS.setPath(_REAL_QSETTINGS.IniFormat, _REAL_QSETTINGS.UserScope,
                        tempfile.mkdtemp(prefix="kcad-test-settings-"))


class _TestSettings(_REAL_QSETTINGS):
    def __init__(self, *args, **kwargs):
        if len(args) >= 2 and isinstance(args[0], str) \
                and isinstance(args[1], str):
            super().__init__(_REAL_QSETTINGS.IniFormat,
                             _REAL_QSETTINGS.UserScope, args[0], args[1],
                             *args[2:], **kwargs)
        else:
            super().__init__(*args, **kwargs)


QtCore.QSettings = _TestSettings

# ONE QApplication for the whole run, held here. Each test module made
# its own in a fixture (`QApplication.instance() or QApplication([])`),
# so the only reference was pytest's fixture cache: when that module's
# fixture was torn down the application was freed while windows still
# lived, and sip crashed in dealloc_QApplication — a "Python quit
# unexpectedly" report on the user's Mac after test runs (2026-11-10).
from PyQt5.QtWidgets import QApplication  # noqa: E402

_QAPP = QApplication.instance() or QApplication([])
_EXIT_STATUS = [0]


def pytest_sessionfinish(session, exitstatus):
    _EXIT_STATUS[0] = int(exitstatus)


def pytest_unconfigure(config):
    """Leave without Python tearing the Qt objects down one by one (the
    same crash at interpreter exit): everything is reported by now."""
    import os
    import sys
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(_EXIT_STATUS[0])

import pytest

# SolidWorks is the only style (2026-12-13, the user: Fusion and the
# classic bars are hidden, never tested). Asked through the environment,
# NOT the settings: those are the user's own
os.environ.setdefault("KHERVECAD_INTERFACE_STYLE", "SolidWorks")  # noqa: E402

#: persisted view options that change what a fresh View3D paints or how
#: fit() frames — a platform switched on in the real app made pixel and
#: framing tests fail on that machine only, and a saved Matte style
#: flattened the shading the contrast test measures. Neutral for the
#: session, then put back exactly as they were.
_NEUTRAL_SETTINGS = ("render_stage", "render_style", "render_bg",
                     "render_bg_style/KherveCAD", "render_bg_style/Fusion",
                     "render_bg_style/SolidWorks",
                     # Options ▸ Mouse / Colors / Backup ... (options_more)
                     "options/reverse_zoom", "options/zoom_to_cursor",
                     "options/orbit_speed", "options/mouse_scheme",
                     "options/scheme", "options/edge_width", "options/fov",
                     "options/aa_samples", "options/new_unit",
                     "options/new_material", "options/backup",
                     "options/backup_minutes", "options/backup_copies",
                     "options/draft_above", "options/dual_dimensions",
                     "options/standard", "options/stl_y_up",
                     "options/undo_limit",
                     "render_projection", "render_cavity", "render_edges",
                     "render_scale_bar", "render_scale_bar_v2", "render_grid", "render_axes",
                     "code_wrap",
                     # the Blueprint remembers the title block's material,
                     # company and author: a test choosing Aluminium once
                     # made every real sheet after it weigh aluminium
                     "blueprint/material", "blueprint/company",
                     "blueprint/drawn", "blueprint/dir",
                     # the developer's own chosen UI language: left as
                     # "zh"/"fr"/"es" it silently switched
                     # userguide._chapters_module()'s selection (which
                     # reads this key directly, unlike language.tr()'s
                     # calls, which need install() too) while no
                     # DictTranslator was installed, so a User Guide test
                     # compared an English search term against a Chinese
                     # manual and only passed by the accident of the Tool
                     # reference chapter staying English
                     "language",
                     # Fusion / SolidWorks toolbars and the ribbon tab
                     "interface_style", "ribbon/tab", "tree/history",
                     "browser/hidden", "ribbon/hidden_tabs",
                     "sketch/corner_views")

#: looks that default to on, held off for the session instead of removed
_NEUTRAL_OFF = ("render_stage", "render_edges", "render_scale_bar", "render_scale_bar_v2")


@pytest.fixture(autouse=True)
def _fresh_blueprint_settings():
    """The Blueprint remembers the title block's material, company and
    author as the next sheet's defaults: a test that chose Steel made the
    next test's sheet weigh steel. Each test starts without them (the
    session fixture below puts the user's own back at the end)."""
    from PyQt5.QtCore import QSettings
    settings = QSettings("Kherve", "KherveCAD")
    for key in ("blueprint/material", "blueprint/company",
                "blueprint/drawn", "blueprint/dir",
                # the Interface Style too, per test: the user's own
                # KherveCAD, running beside a long test run, shares these
                # settings, and switching it to Fusion mid-run opened
                # later test windows with Fusion's menus and toolbars
                "interface_style", "ribbon/tab", "tree/history",
                "sketch/inset_size", "sketch/mini2d_size", "show_sketch_dims",
                # the variant each ribbon flyout shows (the last used)
                "ribbon/flyout"):
        settings.remove(key)
    # every tab shown in tests (users start with Variables / Code hidden)
    settings.setValue("browser/hidden", "none")
    # ... and every ribbon tab (users start with the usual ones)
    settings.setValue("ribbon/hidden_tabs", "none")
    # ... and the corner views the older tests look at (off for users)
    settings.setValue("sketch/corner_views", True)
    # the Origin / planes rows over the tree: older tests read row 0
    settings.setValue("tree/planes", False)
    # Structure, not History: users start in History (SolidWorks), the
    # older tests read the structure rows
    settings.setValue("tree/history", False)
    settings.setValue("panel/properties_below", False)
    # the interface's NAMES (Boss-Extrude...) are a module global the
    # last SolidWorks window left set: a later History test read them
    from khervecad import interface_names
    interface_names.CURRENT = None
    yield


@pytest.fixture(autouse=True, scope="session")
def _neutral_view_settings():
    from PyQt5.QtCore import QSettings
    settings = QSettings("Kherve", "KherveCAD")
    saved = {key: settings.value(key) for key in _NEUTRAL_SETTINGS}
    for key in _NEUTRAL_SETTINGS:
        settings.remove(key)
    # the platform and edge lines are ON by default in the app; pixel and
    # framing tests were written for a bare view, so hold them off here
    for key in _NEUTRAL_OFF:
        settings.setValue(key, False)
    settings.sync()
    del settings
    yield
    # a fresh object: the one above would be gone if the module that
    # created the QApplication has been torn down by now
    settings = QSettings("Kherve", "KherveCAD")
    for key, value in saved.items():
        if value is None:
            settings.remove(key)
        else:
            settings.setValue(key, value)


@pytest.fixture(autouse=True)
def _cuts_sketch_in_2d(monkeypatch):
    """The mouse tests drive a cut's sketch in the 2D view, which Edit
    Sketch still opens (test_sketch3d_cut turns the 3D way back on)."""
    from khervecad import cut_feature
    monkeypatch.setattr(cut_feature, "IN_3D", False)


@pytest.fixture(autouse=True)
def _delete_asks_nothing(monkeypatch):
    """Deleting a container asks keep-or-all in a modal box, which would
    hang an offscreen test: answer 'delete everything', the old
    behaviour (tests of the question set their own answer)."""
    from khervecad import delete_ui
    monkeypatch.setattr(delete_ui, "ask_hook", lambda nodes: delete_ui.ALL)


@pytest.fixture(autouse=True)
def _boss_cut_asks_nothing(monkeypatch):
    """Extruded Boss / Cut ask where to sketch in a modal window, which
    would hang an offscreen test: no question, the old behaviour (tests
    of the question set their own answer)."""
    from khervecad import sketch_choice
    monkeypatch.setattr(sketch_choice, "ask_hook", lambda label, sel: None)
