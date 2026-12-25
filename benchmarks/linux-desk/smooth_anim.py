"""An animation at the desktop's own frame rate, for smooth_window.py. argv: <file for its frame times>"""

import os
import pwd
import json
import sys
import time

if pwd.getpwuid(os.getuid()).pw_name != "fftest":
    raise SystemExit("sandbox account only")

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk  # noqa: E402

times = []
app = Gtk.Application(application_id="org.freefall.Smooth")


def save():

    with open(sys.argv[1] + ".new", "w") as f:
        json.dump(times, f)
    os.replace(sys.argv[1] + ".new", sys.argv[1])
    return True


def start(_a):
    w = Gtk.ApplicationWindow(application=app, title="Smooth")
    w.set_default_size(900, 500)
    area = Gtk.DrawingArea()

    def draw(_d, c, width, height):
        x = (time.monotonic() * 400) % width
        c.set_source_rgb(1, 1, 1)
        c.paint()
        c.set_source_rgb(0.1, 0.3, 0.9)
        c.rectangle(x - 40, 0, 80, height)
        c.fill()

    area.set_draw_func(draw)
    area.add_tick_callback(lambda d, _c: times.append(time.monotonic()) or d.queue_draw() or True)
    w.set_child(area)
    w.present()
    GLib.timeout_add(1000, save)


app.connect("activate", start)
app.run(None)
