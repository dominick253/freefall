"""Runs the FreeFall window with timing probes, without a change to the app. argv: <app dir> <out file>
Times (monotonic): picture = a frame of the live desktop reached the widget, paint = the window painted, loop = a 10 ms timer ran."""

import os
import pwd
import json
import runpy
import sys
import threading
import time

APP, OUT = sys.argv[1:3]
if pwd.getpwuid(os.getuid()).pw_name != "fftest":
    raise SystemExit("sandbox account only")

import gi  # noqa: E402

gi.require_version("Gst", "1.0")
gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gst, Gtk  # noqa: E402

seen = {"picture": [], "paint": [], "loop": []}
launch = Gst.parse_launch


def parse_launch(text):
    pipe = launch(text)
    if "gtk4paintablesink" in text:
        pipe.get_by_name("sink").get_property("paintable").connect(
            "invalidate-contents", lambda *_: seen["picture"].append(time.monotonic())
        )
    return pipe


Gst.parse_launch = parse_launch
known = set()


def windows():
    for w in Gtk.Window.get_toplevels():
        clock = w.get_frame_clock() if w.get_mapped() else None
        if clock and w not in known:
            known.add(w)
            clock.connect("after-paint", lambda *_: seen["paint"].append(time.monotonic()))
    return True


GLib.timeout_add(200, windows)
GLib.timeout_add(10, lambda: seen["loop"].append(time.monotonic()) or True)


def save():
    while True:
        time.sleep(1)
        with open(OUT + ".new", "w") as f:
            json.dump({k: list(v) for k, v in seen.items()}, f)

        os.replace(OUT + ".new", OUT)


threading.Thread(target=save, daemon=True).start()
sys.argv = [f"{APP}/freefall-assistant.py", "--config", f"{APP}/assistant.json"]
sys.path.insert(0, APP)
runpy.run_path(sys.argv[0], run_name="__main__")
