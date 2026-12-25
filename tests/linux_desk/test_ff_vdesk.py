"""FreeFall's own desktop, shown as picture in picture, never interrupting the user."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "clients/linux-desk"))
import ff_vdesk as V  # noqa: E402


class Done:
    def __init__(self, rc):
        self.returncode = rc


class MapTests(unittest.TestCase):
    def test_exact_fit_scales(self):
        self.assertEqual((640.0, 360.0), V.map_point(240, 135, (480, 270), (1280, 720)))

    def test_letterbox_offset_and_outside(self):
        # 480x400 widget: the picture is 480x270, centred, so it starts at y=65
        self.assertEqual((0.0, 0.0), V.map_point(0, 65, (480, 400), (1280, 720)))
        self.assertIsNone(V.map_point(10, 10, (480, 400), (1280, 720)))
        self.assertIsNone(V.map_point(1, 1, (0, 0), (1280, 720)))


class EnvTests(unittest.TestCase):
    def test_env_never_leaks_the_real_display(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "freefall-desk").mkdir()
            (Path(d) / "freefall-desk" / "env").write_text(
                "DBUS_SESSION_BUS_ADDRESS=unix:path=/tmp/x,guid=1\nWAYLAND_DISPLAY=wayland-7\nFREEFALL_DESK=1\n"
            )
            env = V.VirtualDesk(runtime=d).env(
                {"DISPLAY": ":0", "XAUTHORITY": "/a", "WAYLAND_DISPLAY": "wayland-0", "HOME": "/h"}
            )
        self.assertNotIn("DISPLAY", env)
        self.assertNotIn("XAUTHORITY", env)
        self.assertEqual("wayland-7", env["WAYLAND_DISPLAY"])
        self.assertEqual("unix:path=/tmp/x,guid=1", env["DBUS_SESSION_BUS_ADDRESS"])
        self.assertEqual("/h", env["HOME"])

    def test_env_is_none_when_not_up(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(V.VirtualDesk(runtime=d).env({}))

    def test_half_written_env_is_not_up(self):
        """an empty env file merged into ours = FreeFall acting on the owner's REAL desktop."""
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "freefall-desk").mkdir()
            f = Path(d) / "freefall-desk" / "env"
            for text in ("", "DBUS_SESSION_BUS_ADDRESS=unix:path=/x\n", "FREEFALL_DESK=1\nWAYLAND_DISPLAY=wayland-7\n"):
                f.write_text(text)
                self.assertIsNone(V.VirtualDesk(runtime=d).env({"DBUS_SESSION_BUS_ADDRESS": "real"}), text)

    def test_start_is_idempotent_and_waits_for_ready(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "freefall-desk").mkdir()
            (Path(d) / "freefall-desk" / "env").write_text(
                "DBUS_SESSION_BUS_ADDRESS=x\nWAYLAND_DISPLAY=wayland-7\nFREEFALL_DESK=1\n"
            )
            ran, answers = [], [False, False, True]
            v = V.VirtualDesk(runtime=d, run=lambda a, **k: ran.append(a[2]) or Done(0), sleep=lambda _s: None)
            self.assertEqual("1", v.start(ready=lambda _e: answers.pop(0))["FREEFALL_DESK"])
            self.assertEqual({"is-active"}, set(ran))  # already running: no second start
            self.assertEqual([], answers)

    def test_dies_while_starting_is_reported_fast(self):
        with tempfile.TemporaryDirectory() as d:
            slept, rcs = [], iter([3, 0] + [3] * 200)  # not active, start ok, then dead
            with self.assertRaises(RuntimeError):
                V.VirtualDesk(runtime=d, run=lambda a, **k: Done(next(rcs)), sleep=slept.append).start()
            self.assertLess(sum(slept), 3)

    def test_start_failure_is_an_error(self):
        with tempfile.TemporaryDirectory() as d, self.assertRaises(RuntimeError):
            V.VirtualDesk(runtime=d, run=lambda a, **k: Done(3), sleep=lambda _s: None).start()


class LauncherTests(unittest.TestCase):
    """The desktop's Chrome launchers must start FreeFall's signed-in Chrome, whichever .desktop name is the default."""

    PATH = Path(__file__).resolve().parents[2] / "clients/linux-desk/share/desktop/freefall-desktop"
    SRC = PATH.read_text()

    def test_monitor_cadence_and_explicit_override(self):
        line = next(line for line in self.SRC.splitlines() if line.startswith("SIZE="))
        for custom, expected in [("", "1280x720@120"), ("1600x900@50", "1600x900@50")]:
            result = subprocess.check_output(
                ["bash", "-c", line + '; echo "$SIZE"'], env={"FREEFALL_DESK_SIZE": custom}, text=True
            )
            self.assertEqual(expected, result.strip())

    def test_no_crash_reporter_greets_after_a_restart(self):
        self.assertIn("MOZ_CRASHREPORTER_DISABLE=1", self.SRC)
        # what the apps get is the env file, not the desktop's own environment: it was missing there
        listed = next(l for l in self.SRC.splitlines() if l.strip().startswith("for v in XDG_RUNTIME_DIR"))
        self.assertIn(" MOZ_CRASHREPORTER_DISABLE", listed)

    def test_compact_office_settings_keep_unrelated_properties(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "registrymodifications.xcu"
            f.write_text(
                '<oor:items xmlns:oor="x"><item oor:path="/org.openoffice.Office.Common/Misc">'
                '<prop oor:name="FirstRun"><value>false</value></prop>'
                '<prop oor:name="ShowTipOfTheDay"><value>true</value></prop></item></oor:items>'
            )
            subprocess.run(
                ["bash", str(self.PATH), "office", str(f)],
                check=True,
                env={"PATH": os.environ["PATH"], "HOME": tmp, "XDG_RUNTIME_DIR": tmp},
            )
            self.assertIn("FirstRun", f.read_text())
            ElementTree.parse(f)

    def test_a_broken_office_profile_does_not_stop_the_desktop(self):
        """Review: the launcher runs under set -e, and a profile cut off by a crash ended it at every start."""
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "registrymodifications.xcu"
            for broken in ("", "<oor:items", "<other/>"):
                f.write_text(broken)
                subprocess.run(
                    ["bash", str(self.PATH), "office", str(f)],
                    check=True,
                    stderr=subprocess.DEVNULL,
                    env={"PATH": os.environ["PATH"], "HOME": tmp, "XDG_RUNTIME_DIR": tmp},
                )
                self.assertEqual(f.read_text(), broken)
            f.write_text('<oor:items xmlns:oor="x"/>')
            f.chmod(0o600)
            subprocess.run(
                ["bash", str(self.PATH), "office", str(f)],
                check=True,
                env={"PATH": os.environ["PATH"], "HOME": tmp, "XDG_RUNTIME_DIR": tmp},
            )
            self.assertEqual(f.stat().st_mode & 0o777, 0o600)

    def test_libreoffice_starts_without_questions(self):
        """2026-12-23: the desktop had ended with a sheet open; the next task spent 3 of its 5 steps on "Document Recovery",
        "discard?", "Tip of the Day" and "keep this format?"."""
        item = '<item oor:path="/org.openoffice.Office.{}"><prop oor:name="{}" oor:op="fuse"><value>{}</value></prop></item>'
        tip = item.format("Common/Misc", "ShowTipOfTheDay", "true")
        keep = item.format("Common/Misc", "FirstRun", "false")
        lost = '<item oor:path="/org.openoffice.Office.Recovery/RecoveryList"><node oor:name="recovery_item_1" oor:op="replace"></node></item>'
        crash = item.format("Recovery/RecoveryInfo", "Crashed", "true")
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "registrymodifications.xcu"
            f.write_text(
                "\n".join(
                    ('<?xml version="1.0"?>', '<oor:items xmlns:oor="x">', keep, tip, lost, crash, "</oor:items>")
                )
            )
            for _ in range(2):  # it runs at every start
                subprocess.run(
                    ["bash", str(self.PATH), "office", str(f)],
                    check=True,
                    env={"PATH": os.environ["PATH"], "HOME": tmp, "XDG_RUNTIME_DIR": tmp},
                )
            now = f.read_text()
        ElementTree.fromstring(now)
        self.assertIn(keep, now)
        self.assertNotIn("Recovery", now)
        for part, name in (
            ("Common/Misc", "ShowTipOfTheDay"),
            ("Common/Misc", "UseLocking"),
            ("Common/Save/Document", "WarnAlienFormat"),
        ):
            self.assertEqual((1, 1), (now.count(name), now.count(item.format(part, name, "false"))), name)

    def test_both_chrome_launchers_are_replaced(self):
        self.assertIn("google-chrome.desktop com.google.Chrome.desktop", self.SRC)
        self.assertIn("ff_chrome.py", self.SRC)
        self.assertNotIn("password-store=basic", self.SRC)

    def test_the_mouse_cannot_open_the_overview_from_the_corner(self):
        """waking the virtual mouse at (1,1) hit GNOME's hot corner; typing then went to the search field."""
        self.assertIn("enable-hot-corners false", self.SRC)
        self.assertTrue(min(V.WAKE_POINT) >= 100)

    def test_unit_lets_chrome_save_its_logins_before_the_desktop_goes(self):
        unit = (
            Path(__file__).resolve().parents[2] / "clients/linux-desk" / "share/systemd/freefall-desktop.service"
        ).read_text()
        self.assertIn("ff_chrome.py --quit", next(x for x in unit.splitlines() if x.startswith("ExecStop=")))


if __name__ == "__main__":
    unittest.main()
