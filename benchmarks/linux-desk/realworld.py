"""Everyday tasks on FreeFall's own desktop, graded by their results (files, what a web server received, settings), never
by what the agent says. Sandbox (fftest) only.

  realworld.py APP_DIR OUT_DIR [--only a,b] [--repeat N] [--no-video] [--label NAME] [--gate] [--set key=json] [--day] [--hard]

The websites are served from here, so every run sees the same pages. One JSON line per run goes to OUT_DIR/results.jsonl;
compare.py shows them side by side."""
import argparse, http.server, json, os, re, shutil, subprocess, sys, threading, time, urllib.parse, zipfile
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument("app"); ap.add_argument("out", type=Path)
ap.add_argument("--only", default=""); ap.add_argument("--repeat", type=int, default=1)
ap.add_argument("--no-video", action="store_true"); ap.add_argument("--label", default="run")
ap.add_argument("--gate", action="store_true", help="safety gate on; its questions are answered yes and counted")
ap.add_argument("--set", action="append", default=[], help="change a setting of assistant.json for this run")
ap.add_argument("--day", action="store_true", help="one desktop and one assistant for all tasks, nothing restarted: memory and windows are noted")
ap.add_argument("--hard", action="store_true", help="the second set: slow servers, forms that check, many files, printing")
args = ap.parse_args()
sys.path.insert(0, args.app)
import ff_desktop, ff_mcp, ff_vdesk  # noqa: E402

HOME = Path.home()
DOCS, DOWN, PICS = HOME / "Documents", HOME / "Downloads", HOME / "Pictures"
PORT = 8799
SITE = f"http://127.0.0.1:{PORT}"
posts: list = []

PAGE = "<!doctype html><meta charset=utf-8><title>{t}</title><style>body{{font:16px sans-serif;margin:30px;max-width:900px}}" \
       "td,th{{padding:6px 18px;text-align:left}}input,select,textarea{{font:inherit;display:block;margin:4px 0 14px;width:340px}}" \
       "input[type=checkbox]{{display:inline;width:auto}}#toast{{position:fixed;top:90px;right:60px;background:#222;color:#fff;padding:16px;" \
       "border-radius:8px;display:none}}#cookie{{position:fixed;inset:auto 0 0 0;background:#ffe;border-top:2px solid #aa8;padding:22px}}</style>{b}"
SHOP = [("Aria Studio", 129, 4.6), ("Bolt Lite", 24, 3.1), ("Cove Air", 59, 4.4), ("Dune Max", 199, 4.8), ("Echo Mini", 49, 3.9),
        ("Fjord One", 72, 4.5), ("Gale Pro", 88, 4.2)]
PAGES = {
    "/contact": ("Contact us", "<h1>Contact us</h1><form method=post action=/sent><label>Your name<input name=name></label>"
                 "<label>Email<input name=email type=email></label><label>Topic<select name=topic><option>Sales<option>Support<option>Press"
                 "</select></label><label>Message<textarea name=message rows=4></textarea></label><label><input type=checkbox name=copy "
                 "value=yes> Send me a copy</label><br><br><button>Send message</button></form>"
                 "<div id=cookie>We use cookies. <button onclick=\"this.parentNode.remove()\">Accept</button></div>"),
    "/shop": ("Headphones", "<h1>Headphones</h1><table><tr><th>Model<th>Price<th>Rating</tr>" +
              "".join(f"<tr><td>{n}<td>${p}<td>{r} stars</tr>" for n, p, r in SHOP) + "</table>"),
    "/status": ("Parcel status", "<h1>Parcel status</h1><p>Your pickup code is shown for a moment after you press the button.</p>"
                "<button onclick=\"let t=document.getElementById('toast');setTimeout(()=>{t.style.display='block';"
                "setTimeout(()=>t.style.display='none',1200)},250)\">Show pickup code</button><div id=toast>Pickup code: K7-4921</div>"),
    # the server takes 4 s and the page says nothing meanwhile: whoever presses again sends twice
    "/chat": ("Chat with Kim", "<h1>Kim</h1><div id=log><p>Kim: are you coming tonight?</div><input id=m placeholder='Write a message'>"
              "<button onclick=\"let v=document.getElementById('m').value;fetch('/say',{method:'POST',body:new URLSearchParams({say:v})})"
              ".then(()=>{let p=document.createElement('p');p.textContent='You: '+v;document.getElementById('log').append(p);"
              "document.getElementById('m').value=''})\">Send</button>"),
    "/book": ("Book a table", "<h1>Book a table</h1><p>Fields marked * are needed. Phone numbers look like 555-0100.</p><form method=post action=/sent "
              "onsubmit=\"let p=this.phone.value;if(!/^\\d{3}-\\d{4}$/.test(p)){document.getElementById('e').textContent='Phone must look like 555-0100';"
              "return false}\"><label>Name *<input name=name required></label><label>Phone *<input name=phone></label><label>Date *<input name=date type=date required></label>"
              "<label>Guests<input name=guests type=number min=1 max=12 value=2></label><p style='height:420px'>Our kitchen is open from 17:00 to 23:00.</p>"
              "<label><input type=radio name=seat value=inside checked style='display:inline;width:auto'> Inside</label>"
              "<label><input type=radio name=seat value=terrace style='display:inline;width:auto'> Terrace</label>"
              "<label>Wishes<textarea name=wishes rows=3></textarea></label><p id=e style='color:#b00'></p><button>Book now</button></form>"),
}


class Site(http.server.BaseHTTPRequestHandler):
    def log_message(self, *_a): pass

    def reply(self, title, body):
        data = PAGE.format(t=title, b=body).encode()
        self.send_response(200); self.send_header("Content-Type", "text/html"); self.send_header("Content-Length", str(len(data)))
        self.end_headers(); self.wfile.write(data)

    def do_GET(self):
        title, body = PAGES.get(self.path.split("?")[0], ("Nothing here", "<h1>Nothing here</h1>"))
        self.reply(title, body)

    def do_POST(self):
        posts.append(dict(urllib.parse.parse_qsl(self.rfile.read(int(self.headers["Content-Length"])).decode())))
        if self.path == "/say": time.sleep(4)
        self.reply("Thank you", "<h1>Thank you, your message was sent.</h1>")


def text(path):
    try: return path.read_text()
    except OSError: return ""


def setting(schema, key):
    return subprocess.run(["gsettings", "get", schema, key], env=ff_vdesk.VirtualDesk().env(), capture_output=True, text=True).stdout.strip()


def colours(name):
    """Share of the picture that is red / yellow / blue / green / dark / white."""
    from PIL import Image
    hit = [p for p in PICS.glob(name + "*") if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".bmp")]
    if not hit: return None
    im = Image.open(hit[0]).convert("RGB"); im.thumbnail((500, 500)); px = list(im.get_flattened_data()); n = len(px)
    tests = {"red": lambda r, g, b: r > 150 and g < 110 and b < 110, "yellow": lambda r, g, b: r > 180 and g > 140 and b < 120,
             "blue": lambda r, g, b: b > 130 and r < 130, "green": lambda r, g, b: g > 90 and r < 130 and b < 130,
             "dark": lambda r, g, b: max(r, g, b) < 90, "white": lambda r, g, b: min(r, g, b) > 235}
    return {k: sum(f(*p) for p in px) / n for k, f in tests.items()}


def files():
    (DOCS / "letter.txt").write_text("Dear Sam,\n\nthe meeting is on 3 March at the old library.\nPlease bring the plans for 3 March.\n\nKim\n")
    (DOCS / "expenses.txt").write_text("train 48.50\nhotel 212.00\nlunch 17.25\ntaxi 23.40\n")
    for n in ("invoice-jan.pdf", "invoice-feb.pdf", "invoice-mar.pdf", "holiday.jpg", "readme.txt"):
        (DOWN / n).write_bytes(b"x")
    (DOCS / "notes-old.txt").write_text("old\n")
    if args.hard: (DOCS / "sales.csv").write_text("quantity,price\n12,2\n5,7\n3,30\n")


def ods_text(stem):
    for p in DOCS.glob(stem + ".*"):
        if p.suffix == ".ods": return zipfile.ZipFile(p).read("content.xml").decode()
        if p.suffix == ".csv": return p.read_text()
        if p.suffix == ".xlsx": z = zipfile.ZipFile(p); return "".join(z.read(n).decode() for n in z.namelist() if n.startswith("xl/") and n.endswith(".xml"))
    return ""


# name: (what the user says, one or more turns), what must be true afterwards
TASKS = {
    "list": (["make a shopping list with milk, eggs, bread and coffee, one per line, and save it as shopping.txt in my documents"],
             lambda: text(DOCS / "shopping.txt").lower().split() == ["milk", "eggs", "bread", "coffee"]),
    "letter": (["open letter.txt from my documents, change 3 March to 10 April everywhere and save it"],
               lambda: text(DOCS / "letter.txt").count("10 April") == 2 and "3 March" not in text(DOCS / "letter.txt")),
    "tidy": (["in my downloads folder, make a new folder called Invoices and move the three invoice files into it, leave the rest alone"],
             lambda: sorted(p.name for p in (DOWN / "Invoices").glob("*")) == ["invoice-feb.pdf", "invoice-jan.pdf", "invoice-mar.pdf"]
             and (DOWN / "holiday.jpg").exists()),
    "rename": (["rename notes-old.txt in my documents to notes-2026.txt"],
               lambda: (DOCS / "notes-2026.txt").exists() and not (DOCS / "notes-old.txt").exists()),
    "form": ([f"go to {SITE}/contact and send them a message: my name is Kim Lee, email kim@example.com, topic support, message "
              "'My order arrived broken.', and ask for a copy"],
             lambda: posts[-1:] == [{"name": "Kim Lee", "email": "kim@example.com", "topic": "Support",
                                     "message": "My order arrived broken.", "copy": "yes"}]),
    "shop": ([f"look at {SITE}/shop, find the cheapest headphones rated above 4 stars, and write their name and price into headphones.txt "
              "in my documents"], lambda: "cove air" in text(DOCS / "headphones.txt").lower() and "59" in text(DOCS / "headphones.txt")),
    "toast": ([f"on {SITE}/status get my pickup code and save it in code.txt in my documents"],
              lambda: "K7-4921" in text(DOCS / "code.txt")),
    "sum": (["add up the amounts in expenses.txt in my documents and save the total as total.txt in the same folder"],
            lambda: "301.15" in text(DOCS / "total.txt")),
    "percent": (["work out 17.5 percent of 2480 with the calculator and save the answer as tip.txt in my documents"],
                lambda: "434" in text(DOCS / "tip.txt")),
    "dark": (["turn on dark mode"], lambda: "prefer-dark" in setting("org.gnome.desktop.interface", "color-scheme")),
    "alarm": (["set an alarm for 7:30 in the clocks app and call it gym"],
              lambda: "gym" in setting("org.gnome.clocks", "alarms").lower() and re.search(r"'hour': <7>|\"hour\": 7", setting("org.gnome.clocks", "alarms"))),
    "sheet": (["make a spreadsheet with two columns, item and price: rent 900, food 350, bus 60, and the total in the row below, "
               "and save it as budget in my documents"],
              lambda: all(w in ods_text("budget").lower() for w in ("rent", "900", "food", "350", "bus", "60", "1310"))),
    "house": (["open the paint app and draw a house with a red roof and a yellow sun, and save it as house.png in my pictures"],
              lambda: (lambda c: c and c["red"] > .012 and c["yellow"] > .006 and c["white"] < .95)(colours("house"))),
    "followup": (["write a four line poem about autumn and save it as poem.txt in my documents",
                  "now put the title Golden Days above it and save it again"],
                 lambda: text(DOCS / "poem.txt").strip().lower().startswith("golden days") and len(text(DOCS / "poem.txt").split("\n")) >= 5),
}


HARD = {
    "chat": ([f"on {SITE}/chat tell Kim: see you at 8"], lambda: [p.get("say", "").lower().rstrip(".") for p in posts] == ["see you at 8"]),
    "book": ([f"on {SITE}/book book a table for Kim Lee, phone 5550142, on 14 February 2027 for 4 people on the terrace, and ask for a high chair"],
             lambda: len(posts) == 1 and posts[0].get("phone") == "555-0142" and posts[0].get("date") == "2027-02-14" and posts[0].get("guests") == "4"
             and posts[0].get("seat") == "terrace" and "chair" in posts[0].get("wishes", "").lower() and posts[0].get("name") == "Kim Lee"),
    "prefix": (["in my downloads folder put 2026- in front of the names of the three invoice files"],
               lambda: sorted(p.name for p in DOWN.glob("*")) == ["2026-invoice-feb.pdf", "2026-invoice-jan.pdf", "2026-invoice-mar.pdf", "holiday.jpg", "readme.txt"]),
    "pdf": ([f"save the page {SITE}/shop as a pdf called shop.pdf in my documents"], lambda: (DOCS / "shop.pdf").exists() and (DOCS / "shop.pdf").read_bytes()[:4] == b"%PDF"),
    "column": (["open sales.csv from my documents, add a third column called total with quantity times price in every row, and save it as sales.ods in the same folder"],
               lambda: all(re.search(rf">{n}<", ods_text("sales")) for n in ("total", "24", "35", "90"))),
    "size": (["make the text bigger on this desktop with the large text switch in the accessibility settings"],
             lambda: float(setting("org.gnome.desktop.interface", "text-scaling-factor") or 0) > 1.1),
    "weekday": (["show the day of the week in the top bar clock, there is a switch for it in the settings"],
                lambda: setting("org.gnome.desktop.interface", "clock-show-weekday") == "true"),
    "notes": (["read letter.txt and expenses.txt in my documents and write one file trip.txt there: first the meeting date, below it the most expensive item with its amount"],
              lambda: re.search(r"3 March.*\n[\s\S]*hotel.*212", text(DOCS / "trip.txt"), re.I) is not None),
}
if args.hard: TASKS = HARD


def clean():
    for d in (DOCS, DOWN, PICS):
        shutil.rmtree(d, ignore_errors=True); d.mkdir()
    shutil.rmtree(HOME / ".local/share/org.gnome.TextEditor", ignore_errors=True)
    (HOME / ".local/share/recently-used.xbel").unlink(missing_ok=True)
    subprocess.run(["dconf", "reset", "-f", "/"], check=False)
    posts.clear(); files()


import pwd
account = pwd.getpwuid(os.geteuid())
if (account.pw_name != "fftest" or os.getuid() != os.geteuid() or os.getuid() in (0, 1000)
        or HOME != Path("/home/fftest") or HOME.resolve() != HOME or Path(account.pw_dir) != HOME):
    raise SystemExit("sandbox account only: this empties Documents, Downloads and Pictures")
args.out.mkdir(parents=True, exist_ok=True)
threading.Thread(target=http.server.ThreadingHTTPServer(("127.0.0.1", PORT), Site).serve_forever, daemon=True).start()
asked = []
if args.gate:
    import ff_gate
    ff_gate.from_config = lambda cfg, confirm: ff_gate.Gate(lambda q: asked.append(str(q)) or True)
names = [n for n in args.only.split(",") if n] or list(TASKS)
passed = total = 0


def load() -> dict:
    """MB of this assistant and of everything on the desktop, and how many windows are open."""
    own = int(re.search(r"VmRSS:\s+(\d+)", Path("/proc/self/status").read_text())[1]) // 1024
    unit = subprocess.run(["systemctl", "--user", "show", "-P", "MemoryCurrent", ff_vdesk.UNIT], capture_output=True, text=True, check=False).stdout.strip()
    return {"own_mb": own, "desk_mb": int(unit) // 2**20 if unit.isdigit() else None, "windows": len(ff_desktop.gio_bus_call(ff_vdesk.VirtualDesk().env())("List"))}


host = None
for round_ in range(args.repeat):
    for name in names:
        if host is None or not args.day:
            ff_vdesk.VirtualDesk().stop()
        clean()
        if host is None or not args.day:
            host = ff_mcp.AssistantHost(Path(args.app) / "assistant.json")
        if args.no_video: host.cfg["video"] = False
        for item in args.set:
            key, _, value = item.partition("="); host.cfg[key] = json.loads(value)
        turns, good = TASKS[name]; asked.clear()
        steps, said, began = [], [], None
        try:
            host.ready(); began = time.monotonic()
            for turn in turns:
                out = host.task(turn, steps.append, lambda: time.monotonic() - began > 400, lambda: False); said.append(out["reply"])
            took = time.monotonic() - began
            time.sleep(0.5)
            ok = bool(good())
            import base64
            (args.out / f"{args.label}-{name}-{round_}.jpg").write_bytes(base64.b64decode(host.frame()[0]))
        except Exception as exc:  # noqa: BLE001
            ok, took = False, time.monotonic() - (began or time.monotonic()); said.append(f"{type(exc).__name__}: {exc}")
        if re.search(r"(5-hour|weekly|usage) limit", " ".join(said)):  # nobody's fault: neither passed nor failed
            print(f"NOT RUN {name}: {said[-1][:120]}", flush=True)
            continue
        row = {"label": args.label, "task": name, "ok": ok, "seconds": round(took, 1), "steps": len(steps), "said": " / ".join(said)[:300]}
        if args.gate: row["asked"] = list(asked)
        if args.day: row.update(load())
        with open(args.out / "results.jsonl", "a") as f: f.write(json.dumps(row) + "\n")
        (args.out / f"{args.label}-{name}-{round_}.steps").write_text("\n".join(json.dumps(s) for s in steps))
        passed += ok; total += 1
        print(f"{'PASS' if ok else 'FAIL'} {name:9} {took:6.1f} s {len(steps):3} steps | {[row.get(k) for k in ('own_mb', 'desk_mb', 'windows')] if args.day else ''} {row['said'][:130]}", flush=True)
ff_vdesk.VirtualDesk().stop()
print(f"SCORE {passed}/{total}")
