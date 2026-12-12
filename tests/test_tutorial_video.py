"""The tutorial-video recorder films a click with sound and captions.

Copyright (C) 2026 Gwilherm Kerherve

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.
"""
import os
import subprocess

import pytest
from PyQt5.QtWidgets import QApplication, QPushButton

from khervecad import tutorial_video as tv

_APP = QApplication.instance() or QApplication([])


@pytest.mark.skipif(tv.ffmpeg() is None, reason="no ffmpeg")
def test_a_click_is_filmed_with_voice_and_captions(tmp_path):
    w = QPushButton("Press me")
    w.resize(320, 200)
    hits = []
    w.clicked.connect(lambda: hits.append(1))
    w.show()
    out = str(tmp_path / "clip.mp4")
    rec = tv.Recorder(w, out, fps=10)
    rec.say("Press the button.")
    rec.click(w)
    info = rec.finish()
    assert hits == [1]
    assert os.path.getsize(out) > 1000 and info["lines"] == 1
    assert "Press the button." in open(str(tmp_path / "clip.srt")).read()
    probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                            "stream=codec_type", "-of", "csv=p=0", out],
                           capture_output=True, text=True).stdout
    assert "video" in probe and "audio" in probe


@pytest.mark.skipif(tv.ffmpeg() is None, reason="no ffmpeg")
def test_the_whole_window_is_filmed_with_title_bar_and_clear_status(tmp_path):
    """The user (2026-12-12): no title bar and no status bar in the films
    — the caption covered the status bar. The window now stands on a
    strip of desktop under its title bar, the captions below it."""
    from PyQt5.QtWidgets import QMainWindow
    w = QMainWindow()
    w.setWindowTitle("kCAD v1 — Part.kcad")
    w.setCentralWidget(QPushButton("Press me"))
    w.statusBar().setStyleSheet("background: rgb(0, 200, 0)")
    w.statusBar().showMessage("status")
    w.resize(400, 300)
    w.show()
    QApplication.processEvents()
    rec = tv.Recorder(w, str(tmp_path / "c.mp4"), fps=10)
    assert rec.w > rec.win_w + 20 and rec.h > rec.win_h + tv.TITLE_BAR
    rec.caption, rec.caption_until = "A long caption " * 6, 1e9
    img = rec._compose()
    sb = w.statusBar().geometry()
    at = img.pixelColor(tv.CHROME_MARGIN + sb.center().x(),
                        tv.CHROME_MARGIN + tv.TITLE_BAR + sb.center().y())
    assert at.green() > 150 and at.red() < 80, at.name()   # not covered
    rec.finish()


@pytest.mark.skipif(tv.ffmpeg() is None, reason="no ffmpeg")
def test_a_film_opens_with_the_solidworks_like_card(tmp_path, monkeypatch):
    w = QPushButton("x")
    w.resize(320, 200)
    w.show()
    rec = tv.Recorder(w, str(tmp_path / "b.mp4"), fps=10)
    seen = []
    monkeypatch.setattr(rec, "title",
                        lambda text, sub="", seconds=3.0: seen.append(
                            (text, sub)))
    rec.brand("A bracket")
    assert seen[0][0] == "kCAD" and "SolidWorks-like" in seen[0][1] \
        and "A bracket" in seen[0][1]
    rec.finish()
