# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for KherveCAD — one-folder (onedir) build.

Produces ``dist/KherveCAD/KherveCAD.exe`` alongside a folder of the
decompressed runtime (Python + Qt), so it launches instantly with
nothing to unpack — and so the bundled OpenSCAD can sit next to it in
``dist/KherveCAD/openscad/`` (see packaging/build_installer.py, which
puts it there). Build with:

    pyinstaller packaging/KherveCAD.spec --noconfirm

On macOS the same spec additionally wraps the collected folder into
``dist/KherveCAD.app`` — Finder will not treat a bare folder as an
application — and packaging/build_macos.py drops OpenSCAD into that
bundle's ``Contents/Resources/openscad/``.

The window/taskbar icon is baked in from ``packaging/khervecad.ico``
(regenerate with ``python packaging/make_icon.py``); macOS needs an
``.icns`` instead, generated on demand by ``packaging/make_icns.py``.
"""

import os
import subprocess
import sys

from PyInstaller.utils.hooks import collect_all, collect_submodules

_HERE = os.path.abspath(SPECPATH)                 # packaging/
_ROOT = os.path.dirname(_HERE)                    # project root

_IS_MAC = sys.platform == "darwin"

# The icon format is per-platform and .icns is built from the same PNG on
# demand, so a Mac checkout needs no committed binary the Windows build
# would never read.
if _IS_MAC:
    _ICON = os.path.join(_ROOT, "build", "KherveCAD.icns")
    if not os.path.isfile(_ICON):
        subprocess.run([sys.executable,
                        os.path.join(_HERE, "make_icns.py"), _ICON],
                       check=True)
else:
    _ICON = os.path.join(_HERE, "khervecad.ico")

datas, binaries, hiddenimports = [], [], []

# Bake the resolved version into the frozen build — a PyInstaller bundle
# never ships .git, so without this khervecad/_version.py would fall back
# to the placeholder "0.1.0". build_installer.py writes this file with the
# real git-derived version just before invoking PyInstaller.
_version_file = os.path.join(_ROOT, "khervecad", "VERSION")
if os.path.isfile(_version_file):
    datas.append((_version_file, "khervecad"))

# The start-up picture (splash.py): khervecad/splash.jpg.
datas.append((os.path.join(_ROOT, "khervecad", "splash.jpg"), "khervecad"))
datas.append((os.path.join(_ROOT, "khervecad", "buymeacoffee_qr.png"),
              "khervecad"))                    # Buy me a coffee (feedback.py)
# The User Guide's screenshots (packaging/make_help_screenshots.py).
# userguide.py finds them beside itself, as khervecad/help/*.png.
_help_dir = os.path.join(_ROOT, "khervecad", "help")
if os.path.isdir(_help_dir):
    datas.append((_help_dir, os.path.join("khervecad", "help")))
# The language tables (language.py): khervecad/i18n/*.json.
_i18n_dir = os.path.join(_ROOT, "khervecad", "i18n")
if os.path.isdir(_i18n_dir):
    datas.append((_i18n_dir, os.path.join("khervecad", "i18n")))
# The KCAD-file library (library_kcad.py): khervecad/parts/*.kcad.
_parts_dir = os.path.join(_ROOT, "khervecad", "parts")
if os.path.isdir(_parts_dir):
    datas.append((_parts_dir, os.path.join("khervecad", "parts")))
# The human figure's base mesh and targets (human.py): khervecad/human/.
_human_dir = os.path.join(_ROOT, "khervecad", "human")
if os.path.isdir(_human_dir):
    datas.append((_human_dir, os.path.join("khervecad", "human")))
# The Earth's coastlines (solar_earth.py): khervecad/solar/.
_solar_dir = os.path.join(_ROOT, "khervecad", "solar")
if os.path.isdir(_solar_dir):
    datas.append((_solar_dir, os.path.join("khervecad", "solar")))
# Characters' clothing colour maps (library_characters).
_chars_dir = os.path.join(_ROOT, "khervecad", "characters")
if os.path.isdir(_chars_dir):
    datas.append((_chars_dir, os.path.join("khervecad", "characters")))
# Finished labs saved from documents (house_designs.saved).
_saved_dir = os.path.join(_ROOT, "khervecad", "house_saved")
if os.path.isdir(_saved_dir):
    datas.append((_saved_dir, os.path.join("khervecad", "house_saved")))
# Finished models for Examples > Showcase (examples._showcase).
_showcase_dir = os.path.join(_ROOT, "khervecad", "showcase")
if os.path.isdir(_showcase_dir):
    datas.append((_showcase_dir, os.path.join("khervecad", "showcase")))

# The whole app package. Several modules are imported lazily inside
# functions or purely for their import side effects (examples_flowers /
# examples_trees extend examples.EXAMPLES on import, the library_* modules
# register parts into PARTS), so nothing static would pull them in.
#
# khervecad.tools.* are generators run by hand in a checkout (some pull
# in scikit-image, and through it torch, pyarrow, sphinx ... — 1 GB); the
# app never imports them, so they stay out of the freeze.
hiddenimports += collect_submodules(
    "khervecad", filter=lambda name: not name.startswith("khervecad.tools"))

# Dependencies that ship data files or dynamically-imported submodules.
# OCP (OpenCascade: STEP / IGES, surfaces from curves, exact parts) and
# rhino3dm are imported inside functions, so nothing static finds them;
# OCP is large (~300 MB of OCCT libraries) but without it a frozen build
# could only tell the user to "pip install" — which an installed app
# cannot do.
for _pkg in ("qtawesome", "manifold3d", "OCP", "rhino3dm"):
    try:
        d, b, h = collect_all(_pkg)
        datas += d
        binaries += b
        hiddenimports += h
    except Exception:
        pass   # optional dependency not installed — skip it

a = Analysis(
    [os.path.join(_ROOT, "KherveCAD.py")],
    pathex=[_ROOT],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    # Trim libraries the app never uses, to keep the folder smaller.
    # numpy stays: manifold3d (csg.py, the preview's exact booleans)
    # hands its meshes over as numpy arrays.
    excludes=["tkinter", "PyQt6", "PySide2", "PySide6", "PyQt5.QtQml",
              "PyQt5.QtQuick", "PyQt5.QtWebEngine", "scipy",
              "matplotlib", "pandas", "PIL", "skimage", "sklearn",
              "torch", "pyarrow", "wx", "sphinx", "IPython", "ipykernel",
              "sympy"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,                 # onedir: binaries live in COLLECT
    name="KherveCAD",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,                         # GUI app: no console window
    icon=_ICON,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="KherveCAD",                      # -> dist/KherveCAD/
)

# --------------------------------------------------------- macOS bundle

if _IS_MAC:
    # CFBundleShortVersionString has to be digits: the VERSION file's
    # first line (the commit count; the sha is on the second)
    _short_version = "0"
    if os.path.isfile(_version_file):
        with open(_version_file, encoding="utf-8") as _fh:
            _first = (_fh.read().strip().splitlines() or [""])[0]
            _short_version = _first.split("+")[0] or _short_version

    app = BUNDLE(
        coll,
        name="KherveCAD.app",
        icon=_ICON,
        bundle_identifier="com.kerherve.khervecad",
        version=_short_version,
        info_plist={
            # the short name in the menu bar and Dock (the user: "our big
            # name is KherveCAD but short for kCAD"); the bundle and the
            # updater keep KherveCAD.app
            "CFBundleName": "kCAD",
            "CFBundleDisplayName": "kCAD",
            "CFBundleShortVersionString": _short_version,
            "CFBundleVersion": _short_version,
            "LSMinimumSystemVersion": "11.0",
            # Without this the 2D sketch view and the software-rendered 3D
            # preview draw at 1x and get scaled up — every line reads soft
            # on a Retina display.
            "NSHighResolutionCapable": True,
            "NSRequiresAquaSystemAppearance": False,
            "CFBundleDocumentTypes": [
                {
                    "CFBundleTypeName": "KherveCAD Model",
                    "CFBundleTypeExtensions": ["kcad"],
                    "CFBundleTypeRole": "Editor",
                    "LSHandlerRank": "Owner",
                },
                {
                    "CFBundleTypeName": "OpenSCAD Program",
                    "CFBundleTypeExtensions": ["scad"],
                    "CFBundleTypeRole": "Editor",
                    "LSHandlerRank": "Alternate",
                },
                {
                    "CFBundleTypeName": "3D Mesh",
                    "CFBundleTypeExtensions": ["stl", "obj", "off", "3mf"],
                    "CFBundleTypeRole": "Viewer",
                    "LSHandlerRank": "Alternate",
                },
            ],
            "NSHumanReadableCopyright":
                "Copyright (C) 2026 Gwilherm Kerherve. GPL-3.0.",
        },
    )
