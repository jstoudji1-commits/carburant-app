import os, secrets, json, sqlite3, hashlib, hmac, threading, re
from pathlib import Path
from datetime import datetime, timedelta
from flask import Flask, request, abort, render_template, redirect, send_from_directory
from prices import PARIS, TITLES, FUELS, collect, index, stories
from media import produce, caption
from social import NETWORKS, stats

app = Flask(__name__, static_folder=None)
app.config["MAX_CONTENT_LENGTH"] = 16384
STATE = Path(os.getenv("MARKETING_DATA", Path(__file__).parent / "state")).resolve()
DEFAULT = dict(
    mode="simulation",
    cities=["paris", "lyon", "toulouse", "marseille"],
    deps=[],
    fuels=["Gazole", "E10"],
    models=list(range(10)),
    routes=[],
    threshold=2,
    limit=3,
    nets=[],
    times=["06:30", "07:00", "12:00", "18:00"],
    cta="Comparez sur optiplein.fr",
    voice=False,
    custom={},
)


def db():
    STATE.mkdir(exist_ok=True, parents=True, mode=0o700)
    d = sqlite3.connect(STATE / "marketing.sqlite3", timeout=10)
    d.row_factory = sqlite3.Row
    d.executescript("""
 CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT);
 CREATE TABLE IF NOT EXISTS snapshots(day TEXT PRIMARY KEY,data TEXT);
 CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,day TEXT,slot INT,story TEXT,approved INT DEFAULT 0,topic TEXT,config TEXT);
 CREATE TABLE IF NOT EXISTS events(day TEXT,slot INT,net TEXT,job TEXT,status TEXT,remote TEXT,metrics TEXT,PRIMARY KEY(day,slot,net));
 """)
    return d


def get(key, default):
    with db() as d:
        r = d.execute("select value from settings where key=?", (key,)).fetchone()
    return json.loads(r[0]) if r else default


def put(key, v):
    with db() as d:
        d.execute("replace into settings values(?,?)", (key, json.dumps(v)))


def config():
    return get("config", DEFAULT)


def now():
    return datetime.now(PARIS)


def live():
    return os.getenv("MARKETING_LIVE") == "TECHNIQUE_VALIDEE"


def stopped():
    return get("stop", True)


def due(t, h):
    return (
        0
        <= t.timestamp()
        - datetime.fromisoformat(str(t.date()) + "T" + h)
        .replace(tzinfo=PARIS)
        .timestamp()
        < 2700
    )


def plan(t):
    return [None, 8 if t.weekday() == 4 else 0, 3, 9 if t.weekday() == 6 else None]


def fresh(s, rows, t):
    current = {
        r["id"]
        + r["f"]: [r["p"], r["date"], r["addr"] + ", " + r["cp"] + " " + r["city"]]
        for r in rows
    }
    return bool(s["proof"]) and all(
        current.get(k) == v
        and 0 <= t.timestamp() - datetime.fromisoformat(v[1]).timestamp() <= 86400
        for k, v in s["proof"].items()
    )


def generate(t, c, manual=False, only=None):
    day = str(t.date())
    rows = collect()
    if not rows:
        raise ValueError()
    with db() as d:
        if due(t, c["times"][0]):
            d.execute(
                "insert or ignore into snapshots values(?,?)",
                (day, json.dumps(index(rows))),
            )
        d.execute(
            "delete from snapshots where day<?", (str(t.date() - timedelta(days=8)),)
        )
        history = {
            (t.date() - datetime.fromisoformat(r[0]).date()).days: json.loads(r[1])
            for r in d.execute("select * from snapshots")
        }
        recent = {
            r[0]
            for r in d.execute(
                "select topic from jobs where day>=? and slot>0",
                (str(t.date() - timedelta(days=3)),),
            )
        }
        replaceable = {
            r[0]
            for r in d.execute(
                "select topic from jobs where day=? and slot=?", (day, only)
            )
        }
    options = stories(rows, c, history)
    if not options:
        raise ValueError()
    slots = [(-1, k) for k in c["models"]] if manual else list(enumerate(plan(t)))[1:]
    count = 0
    for slot, k in slots:
        if only is not None and slot != only:
            continue
        if not manual and not (due(t, c["times"][0]) or due(t, c["times"][slot])):
            continue
        for s in options:
            if k is not None and s["k"] != k:
                continue
            if k is None and s["k"] in (8, 9):
                continue
            topic = (
                json.dumps([s["f"], sorted(s["proof"])[:5]])
                if s["k"] in (0, 3, 8)
                else str((s["k"], s["zone"], s["f"]))
            )
            if not manual and topic in recent and not (only and topic in replaceable):
                continue
            if (
                slot == 3
                and k is None
                and s["k"] in (0, 3)
                and any(x["k"] not in (0, 3, 8, 9) for x in options)
            ):
                continue
            s["cta"] = c["custom"].get(str(s["k"]), c["cta"])
            encoded = json.dumps(s, sort_keys=True)
            uid = hashlib.sha256(
                (day + str(slot) + encoded + json.dumps(c)).encode()
            ).hexdigest()[:24]
            with db() as d:
                if d.execute("select 1 from jobs where id=?", (uid,)).fetchone():
                    break
            produce(s, STATE / uid, c["voice"])
            with db() as d:
                d.execute(
                    "insert into jobs values(?,?,?,?,0,?,?)",
                    (uid, day, slot, encoded, topic, json.dumps(c)),
                )
            recent.add(topic)
            count += 1
            break
    return count


def reserve(day, slot, net, uid, limit, simulation):
    with db() as d:
        d.execute("begin immediate")
        if (
            d.execute(
                "select count(*) from events where day=? and net=?", (day, net)
            ).fetchone()[0]
            >= limit
        ):
            return False
        return (
            d.execute(
                "insert or ignore into events values(?,?,?,?,?,NULL,NULL)",
                (day, slot, net, uid, "simulation" if simulation else "à vérifier"),
            ).rowcount
            == 1
        )


def dispatch(t, c, slot):
    day = str(t.date())
    with db() as d:
        job = d.execute(
            "select * from jobs where day=? and slot=? and config=? order by rowid desc limit 1",
            (day, slot, json.dumps(c)),
        ).fetchone()
    if not job:
        return
    s = json.loads(job["story"])
    sim = c["mode"] == "simulation"
    for net in c["nets"]:
        if not sim and (
            not live()
            or stopped()
            or ((c["mode"] == "manuel" or net == "tiktok") and not job["approved"])
        ):
            continue

        def guard():
            n = now()
            if (
                stopped()
                or config() != c
                or str(n.date()) != day
                or not due(n, c["times"][slot])
                or (not sim and not live())
            ):
                raise ValueError()
            rows = collect()
            if (
                stopped()
                or config() != c
                or not due(now(), c["times"][slot])
                or not fresh(s, rows, now())
            ):
                raise ValueError()
            if s["k"] in (1, 2, 6):
                if not any(
                    a["proof"] == s["proof"]
                    for a in stories(rows, c, {})
                    if a["k"] == s["k"]
                ):
                    raise ValueError()

        try:
            guard()
        except Exception:
            put(
                "notice",
                "Diffusion bloquée • vérifier la fraîcheur des prix et les réglages",
            )
            continue
        if not reserve(day, slot, net, job["id"], c["limit"], sim) or sim:
            continue
        video = slot == 3 or net != "facebook"
        file = STATE / job["id"] / ("short.mp4" if video else "1350.png")
        try:
            rid = NETWORKS[net](s, file, video, guard)
            with db() as d:
                d.execute(
                    "update events set status=?,remote=? where job=? and net=?",
                    (
                        "brouillon" if net == "tiktok" else "envoyé",
                        str(rid),
                        job["id"],
                        net,
                    ),
                )
        except Exception:
            continue


lock = threading.Lock()


def run(manual=False):
    if not lock.acquire(False):
        return
    try:
        t = now()
        c = config()
        put("notice", "Traitement en cours")
        if manual or due(t, c["times"][0]):
            if manual or get("collected", "") != [str(t.date()), c]:
                count = generate(t, c, manual)
                if not manual:
                    put("collected", [str(t.date()), c])
                put("notice", f"{count} nouveau(x) contenu(s)")
        if not manual and not stopped():
            for i in range(1, 4):
                if due(t, c["times"][i]):
                    with db() as d:
                        exists = d.execute(
                            "select story from jobs where day=? and slot=? and config=? order by rowid desc limit 1",
                            (str(t.date()), i, json.dumps(c)),
                        ).fetchone()
                    if not exists or (
                        c["mode"] == "automatique"
                        and not fresh(json.loads(exists[0]), collect(), now())
                    ):
                        generate(t, c, only=i)
                    dispatch(t, c, i)
        if get("notice", "") == "Traitement en cours":
            put("notice", "Dernier contrôle " + t.strftime("%d/%m %H:%M"))
    except Exception:
        put(
            "notice",
            "Opération bloquée • vérifier données, horaires, stockage et accès API",
        )
    finally:
        lock.release()


def secret(name):
    value = os.getenv(name, "")
    if len(value) < 32:
        abort(503)
    return value.encode()


def csrf():
    return hmac.digest(secret("MARKETING_ADMIN"), b"form", "sha256").hex()


@app.before_request
def protect():
    if request.path == "/tick":
        if not secrets.compare_digest(
            request.headers.get("Authorization", "").encode(),
            b"Bearer " + secret("MARKETING_CRON"),
        ):
            abort(403)
        return
    a = request.authorization
    if (
        not a
        or a.type != "basic"
        or a.username != "admin"
        or not secrets.compare_digest(
            (a.password or "").encode(), secret("MARKETING_ADMIN")
        )
    ):
        return "", 401, {"WWW-Authenticate": 'Basic realm="OptiPlein"'}
    if request.method == "POST" and not secrets.compare_digest(
        request.form.get("csrf", "").encode(), csrf().encode()
    ):
        abort(403)


@app.after_request
def headers(r):
    r.headers.update(
        {
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'self'; style-src 'unsafe-inline'; frame-ancestors 'none'; form-action 'self'; base-uri 'none'",
            "Referrer-Policy": "no-referrer",
        }
    )
    return r


@app.post("/tick")
def tick():
    run()
    return "", 204


@app.get("/media/<uid>/<name>")
def media(uid, name):
    if not re.fullmatch("[a-f0-9]{24}", uid) or name not in (
        "1080.png",
        "1350.png",
        "1920.png",
        "short.mp4",
    ):
        abort(404)
    return send_from_directory(STATE / uid, name, as_attachment="dl" in request.args)


@app.get("/logo")
def logo():
    return send_from_directory(
        Path(__file__).resolve().parents[1] / "static", "logo.png"
    )


@app.get("/")
def home():
    with db() as d:
        jobs = [
            (j, json.loads(j["story"]))
            for j in d.execute("select * from jobs order by rowid desc limit 24")
        ]
        events = d.execute(
            "select * from events order by rowid desc limit 60"
        ).fetchall()
    return render_template(
        "admin.html",
        jobs=jobs,
        events=events,
        c=config(),
        stop=stopped(),
        live=live(),
        csrf=csrf(),
        titles=TITLES,
        fuels=FUELS,
        nets=NETWORKS,
        caption=caption,
        notice=get("notice", "Prêt"),
        today=now().date(),
        plan=plan,
    )


def settings(f):
    split = lambda k: [x.strip().casefold() for x in f[k].split(",") if x.strip()]
    c = dict(
        cities=split("cities"),
        deps=split("deps"),
        threshold=float(f["threshold"]),
        limit=int(f["limit"]),
        mode=f["mode"],
        times=f.getlist("time"),
        cta=f["cta"].strip(),
        voice="voice" in f,
        routes=[],
        models=[i for i in range(10) if str(i) in f.getlist("models")],
    )
    c["custom"] = {
        str(i): f.get("cta" + str(i), "").strip()
        for i in c["models"]
        if f.get("cta" + str(i), "").strip()
    }
    if any(len(x) > 60 for x in c["custom"].values()):
        raise ValueError()
    for key, choices in [("nets", NETWORKS), ("fuels", FUELS)]:
        c[key] = [x for x in choices if x in f.getlist(key)]
    for line in f["routes"].strip().splitlines():
        name, a, b, km, cons = line.split("|")
        if not (
            a.isdigit()
            and b.isdigit()
            and a != b
            and 0 <= float(km) <= 200
            and 0 < float(cons) <= 50
        ):
            raise ValueError()
        c["routes"].append([name, a, b, float(km), float(cons)])
    if not (
        len(c["times"]) == 4
        and all(re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", v) for v in c["times"])
        and c["times"] == sorted(set(c["times"]))
        and c["mode"] in ("manuel", "simulation", "automatique")
        and 0 <= c["threshold"] <= 100
        and 1 <= c["limit"] <= 3
        and c["models"]
        and c["fuels"]
        and 0 < len(c["cta"]) <= 60
        and all(re.fullmatch("[0-9]{2}", v) for v in c["deps"])
    ):
        raise ValueError()
    return c


@app.post("/")
def action():
    f = request.form
    op = f["action"]
    try:
        if op == "save":
            put("config", settings(f))
        elif op == "stop":
            put("stop", True)
        elif op == "resume":
            put("stop", False)
        elif op == "generate":
            threading.Thread(target=run, args=(True,), daemon=True).start()
        elif op == "approve":
            with db() as d:
                d.execute(
                    "update jobs set approved=1 where id=? and slot>0", (f["id"],)
                )
        elif op == "stats":
            with db() as d:
                row = d.execute(
                    "select * from events where job=? and net=?", (f["id"], f["net"])
                ).fetchone()
                data = stats(row["net"], row["remote"])
                d.execute(
                    "update events set metrics=? where job=? and net=?",
                    (json.dumps(data), f["id"], f["net"]),
                )
        else:
            abort(400)
    except Exception:
        return "Paramètres ou accès invalides", 400
    return redirect("/", 303)
