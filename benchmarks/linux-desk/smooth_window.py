"""Sandbox (fftest): is the FreeFall window fluid? Real window, an animation on FreeFall's desktop inside it. argv: <app dir> <out dir>
No model. The sandbox has no graphics card (llvmpipe), so this is the slow end; compare builds with each other."""

import json
import os
import pwd
import subprocess
import sys
import time

from smooth_metrics import cadence, frame

if pwd.getpwuid(os.getuid()).pw_name != "fftest" or os.environ.get("WAYLAND_DISPLAY") != "wayland-9":
    raise SystemExit("sandbox account only")
APP, OUT = sys.argv[1:3]
sys.path.insert(0, APP)
import ff_desktop  # noqa: E402
import ff_vdesk  # noqa: E402
import gi  # noqa: E402

gi.require_version("Atspi", "2.0")
from gi.repository import Atspi, GLib  # noqa: E402

ctx = GLib.MainContext.default()
HERE = os.path.dirname(os.path.abspath(__file__))


def spin(s):
    end = time.time() + s
    while time.time() < end:
        ctx.iteration(False) or time.sleep(0.004)


def until(fn, s=30, poll=0.1):
    end = time.time() + s
    while time.time() < end:
        try:
            if v := fn():
                return v
        except Exception:
            pass
        spin(poll)
    raise SystemExit("TIMEOUT")


def nodes(n):
    yield n
    try:
        children = [n.get_child_at_index(i) for i in range(n.get_child_count())]
    except GLib.GError:
        return
    for c in children:
        if c:
            yield from nodes(c)


def button(*names):
    d = Atspi.get_desktop(0)
    return next(
        n
        for i in range(d.get_child_count())
        for n in nodes(d.get_child_at_index(i))
        if "button" in n.get_role_name() and {n.get_name(), n.get_description(), n.get_help_text()} & set(names)
    )


outer = ff_desktop.gio_bus_call(dict(os.environ))
node = []
seat = ff_vdesk.DeskStream(dict(os.environ), node.append)
app = subprocess.Popen(
    [sys.executable, f"{HERE}/smooth_probe.py", APP, f"{OUT}/smooth.json"],
    stdout=open(f"{OUT}/app.log", "w"),
    stderr=subprocess.STDOUT,
)
phases = []


def phase(name, seconds, step=None):
    began = time.monotonic()
    end = began + seconds
    i = 0
    while time.monotonic() < end:
        if step:
            step(i)
        i += 1
        spin(0.02 if step else 0.2)
    phases.append((name, began, time.monotonic()))


try:
    desk = ff_vdesk.VirtualDesk()
    until(lambda: ff_desktop.gio_bus_call(desk.env())("Version"))
    until(lambda: json.load(open(f"{OUT}/smooth.json"))["picture"])
    anim = subprocess.Popen(
        [sys.executable, f"{HERE}/smooth_anim.py", f"{OUT}/anim.json"],
        env=desk.env(),
        stdout=-3,
        stderr=-3,
    )
    until(lambda: ff_desktop.gio_bus_call(desk.env())("List"))
    spin(3)

    def window():
        return next(w for w in outer("List") if "FreeFall" in w["title"])

    x, y, w, h = frame(window())
    print("window", x, y, w, h)
    phase("watching", 10)
    phase(
        "mouse across",
        6,
        lambda i: seat.motion(x + w * (0.2 + 0.6 * abs((i % 100) / 50 - 1)), y + min(150, h / 2)),
    )
    names = sys.argv[3].split("|")
    grow = button(*names)
    changes = []
    for n in range(6):
        before = frame(window())[2]
        start = time.monotonic()
        grow.get_action_iface().do_action(0)
        until(lambda before=before: abs(frame(window())[2] - before) > 40, 3, 0.01)
        changes.append((start, time.monotonic()))
        spin(1.6)
        if n == 0:
            phase("watching, big", 6)
    phases.append(("bigger and smaller", changes[1][0], time.monotonic()))
    spin(1.5)
    # Record separately so encoding does not affect the measured phases.
    movie = subprocess.Popen(
        [
            "gst-launch-1.0",
            "-qe",
            "pipewiresrc",
            f"path={node[0]}",
            "keepalive-time=100",
            "!",
            "videoconvert",
            "!",
            "videorate",
            "!",
            "video/x-raw,framerate=25/1",
            "!",
            "jpegenc",
            "!",
            "avimux",
            "!",
            "filesink",
            f"location={OUT}/smooth.avi",
        ]
    )
    try:
        spin(2)
        for _ in range(2):
            grow.get_action_iface().do_action(0)
            spin(2)
    finally:
        import signal

        movie.send_signal(signal.SIGINT)
        movie.wait(timeout=5)
    if movie.returncode:
        raise RuntimeError("capture failed")
finally:
    app.terminate()
    app.wait(timeout=5)
    if "anim" in globals():
        anim.terminate()
        anim.wait(timeout=5)
    seat.close()
    desk.stop()
got = json.load(open(f"{OUT}/smooth.json"))
got["source"] = json.load(open(f"{OUT}/anim.json"))
for name, a, b in phases:
    row = [f"{name:20}"]
    for what in ("source", "picture", "paint", "loop"):
        hz, p95, worst = cadence(got[what], a, b)
        row.append(f"{what} {hz:5.1f}/s p95 {p95:4.0f} max {worst:4.0f} ms")
    print(" | ".join(row))
print(
    "click to observed width change, ms (10 ms polling):",
    [round(1000 * (b - a)) for a, b in changes],
)
