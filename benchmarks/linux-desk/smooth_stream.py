"""Sandbox (fftest): how many frames of FreeFall's desktop does each stream setting deliver? No window. argv: <app dir> <anim json>"""

import os
import pwd
import subprocess
import sys
import time

if pwd.getpwuid(os.getuid()).pw_name != "fftest":
    raise SystemExit("sandbox account only")
APP, OUT = sys.argv[1:3]
sys.path.insert(0, APP)
import ff_desktop  # noqa: E402
import ff_vdesk  # noqa: E402
import gi  # noqa: E402

gi.require_version("Gst", "1.0")
from gi.repository import GLib, Gst  # noqa: E402
from smooth_metrics import cadence  # noqa: E402

Gst.init(None)
ctx = GLib.MainContext.default()


def spin(s):
    end = time.time() + s
    while time.time() < end:
        ctx.iteration(False) or time.sleep(0.002)


def ready(env):
    try:
        return ff_desktop.gio_bus_call(env)("Version")
    except ff_desktop.DesktopError:
        return False


desk = ff_vdesk.VirtualDesk()
env = desk.start(ready)
anim = subprocess.Popen(
    [
        sys.executable,
        f"{os.path.dirname(os.path.abspath(__file__))}/smooth_anim.py",
        OUT,
    ],
    env=env,
    stdout=-3,
    stderr=-3,
)
try:
    spin(3)
    for caps in [
        "",
        "max-framerate=60/1",
        "max-framerate=61/1",
        "max-framerate=120/1",
        "max-framerate=0/1",
    ]:
        node = []
        seat = ff_vdesk.DeskStream(env, node.append)
        while not node:
            spin(0.05)
        seen = []
        limit = f"! video/x-raw,{caps} " if caps else ""
        pipe = Gst.parse_launch(
            f"pipewiresrc path={node[0]} keepalive-time=1000 {limit}! fakesink name=s signal-handoffs=true sync=false"
        )
        pipe.get_by_name("s").connect("handoff", lambda *_, seen=seen: seen.append(time.monotonic()))
        pipe.set_state(Gst.State.PLAYING)
        spin(1.5)
        a = time.monotonic()
        spin(5)
        b = time.monotonic()
        got = pipe.get_by_name("s").get_static_pad("sink").get_current_caps()
        pipe.set_state(Gst.State.NULL)
        seat.close()
        print(
            f"{caps or 'as shipped':22}",
            "%5.1f/s p95 %3.0f max %3.0f ms" % cadence(seen, a, b) if len(seen) > 2 else "nothing",
            "|",
            got and got.to_string()[-120:],
        )
finally:
    anim.terminate()
    anim.wait(timeout=5)
    desk.stop()
