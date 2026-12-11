"""Application entry: QApplication setup, crash log, Fusion style.

Copyright (C) 2026 Gwilherm Kerherve

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.
"""

import datetime
import faulthandler
import os
import sys
import tempfile
import time
import traceback
from pathlib import Path

from PyQt5.QtWidgets import QApplication

CRASH_LOG = Path(tempfile.gettempdir()) / "khervecad_crash.log"
#: the log keeps earlier sessions (a crash is usually reported after a
#: restart, which used to wipe it) but not without end
CRASH_LOG_LIMIT = 512 * 1024


def _open_crash_log():
    """Append to the crash log, starting afresh once it grows too big,
    with a header per session."""
    try:
        if CRASH_LOG.exists() and CRASH_LOG.stat().st_size > CRASH_LOG_LIMIT:
            CRASH_LOG.replace(CRASH_LOG.with_suffix(".old.log"))
    except OSError:
        pass
    handle = open(CRASH_LOG, "a", encoding="utf-8")
    handle.write(f"\n=== KherveCAD session "
                 f"{datetime.datetime.now().isoformat(timespec='seconds')}"
                 f" ===\n")
    handle.flush()
    return handle


def install_excepthook(log=CRASH_LOG, notify=True):
    """Keep the app alive through a Python error.

    PyQt turns an exception escaping a Qt callback — a paint, a click,
    a menu action — into qFatal: the whole application aborted and took
    the unsaved document with it. Now the traceback goes to the crash
    log and stderr, the user is told once (not in the middle of a paint:
    the message waits for the event loop), and KherveCAD carries on so
    the work can be saved."""
    state = {"last": 0.0}

    def hook(kind, value, tb):
        text = "".join(traceback.format_exception(kind, value, tb))
        sys.stderr.write(text)
        try:
            with open(log, "a", encoding="utf-8") as fh:
                fh.write(f"--- "
                         f"{datetime.datetime.now().isoformat(timespec='seconds')}"
                         f" Python error\n{text}")
        except OSError:
            pass
        if issubclass(kind, KeyboardInterrupt) or not notify:
            return
        now = time.monotonic()
        if now - state["last"] < 5.0:
            return                      # one message for a burst of errors
        state["last"] = now
        from PyQt5.QtCore import QTimer
        QTimer.singleShot(0, lambda: _tell(value, log))

    sys.excepthook = hook
    return hook


def _tell(value, log):
    from PyQt5.QtWidgets import QMessageBox
    QMessageBox.warning(
        QApplication.activeWindow(), "KherveCAD",
        f"Something went wrong: {value}\n\nKherveCAD kept running and "
        f"your document is still open — save it. The details were "
        f"written to:\n{log}")


def startup_files(args):
    """The existing files among the command-line arguments (options and
    macOS's -psn_ process number are skipped)."""
    import os
    return [a for a in args if not a.startswith("-") and os.path.isfile(a)]


def main():
    # An MCP host launches us as a plain stdio subprocess it owns.  That
    # half must not build a QApplication (or a window), so it forks off
    # before anything Qt happens.
    if "--mcp-server" in sys.argv[1:]:
        from .mcp_server import main as mcp_main
        sys.exit(mcp_main([a for a in sys.argv[1:] if a != "--mcp-server"]))

    crash_file = _open_crash_log()
    faulthandler.enable(file=crash_file)
    install_excepthook()

    # Qt's Cocoa raise() also ACTIVATES the process unless this is 0, so
    # any panel or dialog raised while the user types in another app
    # (a mouse script pressing a tool) took their keyboard away
    # (2026-12-11, the user: typing in Outlook stopped).
    os.environ.setdefault("QT_MAC_SET_RAISE_PROCESS", "0")
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setApplicationName("KherveCAD")

    from .style import apply_style
    apply_style(app)

    from . import language
    language.install(app)

    # the start-up picture: the window's modules take seconds to load
    from .splash import Splash
    splash = Splash()
    splash.show()
    splash.step("Loading the modelling engine")
    from .mainwindow import MainWindow
    splash.step("Building the window")
    win = MainWindow()
    splash.step("Opening the workspace")
    win.show()
    win.start_mcp_if_enabled()
    splash.step("Ready")
    splash.finish(win)
    files = startup_files(sys.argv[1:])
    if files:
        # a file named on the command line (or by "Open With"): open it,
        # no Welcome window (2026-12-11 — it was silently ignored)
        for f in files:
            win.open_any(f)
    else:
        from . import welcome
        welcome.show_at_startup(win)      # New Part / Assembly / Drawing
    sys.exit(app.exec_())
