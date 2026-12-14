"""Colour themes for the Code tab, like OpenSCAD's editor themes
(2026-12-14, the user). "kCAD" follows the window's light / dark theme;
the others are fixed palettes. QSettings `code/theme`.

Copyright (C) 2026 Gwilherm Kerherve

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.
"""

from PyQt5.QtCore import QSettings

KEY = "code/theme"

#: name -> colours (bg, text, gutter, number_ink, var, shape, transform,
#: boolean, control, const, special, number, string, comment)
THEMES = {
    "Cornfield": dict(bg="#ffffe5", text="#1a1a1a", gutter="#f2f2d0",
                      gutter_text="#8a8a6a", var="#7a5c00", shape="#0b6b3a",
                      transform="#1f4fa0", boolean="#7b1fa2",
                      control="#a0300a", const="#986801", special="#7b1fa2",
                      number="#0b6b3a", string="#b3541e", comment="#8a8a8a"),
    "Tomorrow": dict(bg="#ffffff", text="#4d4d4c", gutter="#f4f4f4",
                     gutter_text="#a0a0a0", var="#c82829", shape="#4271ae",
                     transform="#8959a8", boolean="#3e999f",
                     control="#8959a8", const="#f5871f", special="#c82829",
                     number="#f5871f", string="#718c00", comment="#8e908c"),
    "Tomorrow Night": dict(bg="#1d1f21", text="#c5c8c6", gutter="#282a2e",
                           gutter_text="#707880", var="#cc6666",
                           shape="#81a2be", transform="#b294bb",
                           boolean="#8abeb7", control="#b294bb",
                           const="#de935f", special="#cc6666",
                           number="#de935f", string="#b5bd68",
                           comment="#969896"),
    "Monokai": dict(bg="#272822", text="#f8f8f2", gutter="#2f302a",
                    gutter_text="#75715e", var="#fd971f", shape="#a6e22e",
                    transform="#66d9ef", boolean="#ae81ff",
                    control="#f92672", const="#ae81ff", special="#fd971f",
                    number="#ae81ff", string="#e6db74", comment="#75715e"),
    "Solarized Light": dict(bg="#fdf6e3", text="#586e75", gutter="#eee8d5",
                            gutter_text="#93a1a1", var="#b58900",
                            shape="#268bd2", transform="#2aa198",
                            boolean="#6c71c4", control="#859900",
                            const="#cb4b16", special="#d33682",
                            number="#d33682", string="#2aa198",
                            comment="#93a1a1"),
    "Solarized Dark": dict(bg="#002b36", text="#93a1a1", gutter="#073642",
                           gutter_text="#586e75", var="#b58900",
                           shape="#268bd2", transform="#2aa198",
                           boolean="#6c71c4", control="#859900",
                           const="#cb4b16", special="#d33682",
                           number="#d33682", string="#2aa198",
                           comment="#586e75"),
    "Nord": dict(bg="#2e3440", text="#d8dee9", gutter="#3b4252",
                 gutter_text="#616e88", var="#ebcb8b", shape="#88c0d0",
                 transform="#81a1c1", boolean="#b48ead", control="#81a1c1",
                 const="#d08770", special="#b48ead", number="#b48ead",
                 string="#a3be8c", comment="#616e88"),
}
NAMES = ["kCAD"] + list(THEMES)


def current():
    name = QSettings("Kherve", "KherveCAD").value(KEY, "kCAD")
    return name if name in NAMES else "kCAD"


def colours():
    """The chosen theme's colours, or None for kCAD's own."""
    return THEMES.get(current())


def set_theme(name):
    QSettings("Kherve", "KherveCAD").setValue(KEY, name)
