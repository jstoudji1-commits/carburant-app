import io, math, statistics, zipfile
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from defusedxml.ElementTree import fromstring
import requests

PARIS = ZoneInfo("Europe/Paris")
URL = "https://donnees.roulez-eco.fr/opendata/instantane"
FUELS = "Gazole E10 SP95 SP98 GPLc E85".split()
TITLES = [
    "Bon plan du jour",
    "Station la moins chère",
    "Top 5 des stations",
    "Duel à la pompe",
    "Alerte baisse",
    "Baromètre national",
    "Podium départemental",
    "Trajet optimisé",
    "Cap sur le week-end",
    "Bilan hebdomadaire",
]


def collect():
    r = requests.get(URL, timeout=35)
    r.raise_for_status()
    now = datetime.now(PARIS)
    rows = parse(r.content, now)
    if not any(
        datetime.fromisoformat(x["date"]) >= now - timedelta(hours=6) for x in rows
    ):
        raise ValueError("Flux périmé")
    return rows


def parse(raw, now):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        (info,) = z.infolist()
        if info.file_size > 50_000_000:
            raise ValueError()
        root = fromstring(z.read(info))
    counts = Counter(p.get("id") for p in root)
    rows = []
    for p in root:
        sid = p.get("id", "")
        if not sid.isdigit() or counts[sid] != 1 or p.find("fermeture") is not None:
            continue
        city = (p.findtext("ville") or "").strip().title()
        address = (p.findtext("adresse") or "").strip().title()
        cp = p.get("cp", "")
        if not city or not address or len(cp) != 5 or not cp.isdigit():
            continue
        fuels = Counter(x.get("nom") for x in p.findall("prix"))
        for x in p.findall("prix"):
            f = x.get("nom")
            if (
                f not in FUELS
                or fuels[f] != 1
                or any(
                    a.get("nom") == f
                    and (
                        not a.get("fin")
                        or a.get("fin") > now.strftime("%Y-%m-%d %H:%M:%S")
                    )
                    for a in p.findall("rupture")
                )
            ):
                continue
            try:
                date = datetime.fromisoformat(x.attrib["maj"]).replace(tzinfo=PARIS)
                price = round(float(x.attrib["valeur"]) * 1000)
                lat, lon = [
                    float(p.attrib[k]) / 100000 for k in ("latitude", "longitude")
                ]
            except (ValueError, KeyError, OverflowError):
                continue
            if (
                41 <= lat <= 52
                and -6 <= lon <= 10
                and 400 <= price <= 3500
                and 0 <= now.timestamp() - date.timestamp() <= 86400
            ):
                rows.append(
                    dict(
                        id=sid,
                        f=f,
                        p=price,
                        city=city,
                        cp=cp,
                        addr=address,
                        lat=lat,
                        lon=lon,
                        date=date.isoformat(),
                    )
                )
    groups = defaultdict(list)
    for r in rows:
        groups[r["f"]].append(r["p"])
    med = {f: statistics.median(v) for f, v in groups.items() if len(v) >= 100}
    return [
        r
        for r in rows
        if r["f"] in med and abs(r["p"] - med[r["f"]]) <= med[r["f"]] * 0.2
    ]


def distance(a, b):
    return (
        6371
        * 2
        * math.asin(
            math.sqrt(
                math.sin(math.radians(a["lat"] - b["lat"]) / 2) ** 2
                + math.cos(math.radians(a["lat"]))
                * math.cos(math.radians(b["lat"]))
                * math.sin(math.radians(a["lon"] - b["lon"]) / 2) ** 2
            )
        )
    )


def gain(a, b, litres, km=0, cons=0):
    return ((b - a) * litres - km * cons * b / 100) / 1000


def euros(x):
    return f"{x:.2f} €".replace(".", ",")


def rate(p):
    return f"{p/1000:.3f} €/L".replace(".", ",")


def label(r):
    return f"{r['addr']}, {r['cp']} {r['city']}"


def index(rows):
    return {r["id"] + r["f"]: r["p"] for r in rows}


def stories(rows, c, history):
    out = []

    def add(k, zone, headline, lines, used, score):
        if k not in c["models"]:
            return
        dates = [datetime.fromisoformat(r["date"]) for r in used]
        period = f"{min(dates):%d/%m/%Y %H:%M} – {max(dates):%d/%m/%Y %H:%M}"
        out.append(
            dict(
                k=k,
                zone=zone,
                f=f,
                headline=headline,
                lines=lines,
                period=period,
                score=score,
                proof={r["id"] + f: [r["p"], r["date"], label(r)] for r in used},
            )
        )

    for f in c["fuels"]:
        pool = sorted([r for r in rows if r["f"] == f], key=lambda r: r["p"])
        cities = defaultdict(list)
        deps = defaultdict(list)
        for r in pool:
            d = r["cp"][:2]
            if d in c["deps"]:
                deps[d].append(r)
            if r["city"].casefold() in c["cities"] and (
                not c["deps"] or d in c["deps"]
            ):
                cities[r["city"], d].append(r)

        def listing(group):
            return [rate(r["p"]) + " · " + label(r) for r in group]

        for d, g in deps.items():
            if len(g) >= 3:
                add(
                    6,
                    "Dép. " + d,
                    "Les 3 prix les plus bas",
                    listing(g[:3]) + [f"Sur {len(g)} stations retenues"],
                    g,
                    1,
                )
        for (city, d), g in cities.items():
            if len(g) < 2:
                continue
            zone = city + " (" + d + ")"
            a = g[0]
            add(
                1,
                zone,
                rate(a["p"]),
                [label(a), f"Minimum sur {len(g)} stations retenues"],
                g,
                1,
            )
            if len(g) >= 5:
                add(2, zone, f"Sur {len(g)} stations", listing(g[:5]), g, 1)
            for x in g:
                b = next(
                    (
                        r
                        for r in reversed(g)
                        if r["p"] > x["p"]
                        and label(x) != label(r)
                        and 0.05 < distance(x, r) <= 5
                    ),
                    None,
                )
                if not b:
                    continue
                s = gain(x["p"], b["p"], 50)
                if s < c["threshold"]:
                    continue
                diff = "   •   ".join(
                    f"{n} L : {euros(gain(x['p'],b['p'],n))}" for n in (30, 50, 70)
                )
                for k in (0, 3, 8):
                    add(
                        k,
                        zone,
                        [
                            euros(s) + " sur 50 L",
                            rate(b["p"] - x["p"]) + " d’écart",
                            euros(s) + " de différence",
                        ][(0, 3, 8).index(k)],
                        listing([x, b])
                        + [
                            diff,
                            f"{distance(x,b):.1f} km à vol d’oiseau · hors détour",
                        ],
                        [x, b],
                        s,
                    )
            for days in (1, 7):
                old = history.get(days, {})
                drops = [
                    (old[r["id"] + f] - r["p"], r) for r in g if r["id"] + f in old
                ]
                if drops:
                    delta, r = max(drops, key=lambda t: t[0])
                    if delta > 0:
                        add(
                            4,
                            zone,
                            "− " + rate(delta),
                            [
                                label(r),
                                f"J−{days} : " + rate(r["p"] + delta),
                                "Dernier prix : " + rate(r["p"]),
                            ],
                            [r],
                            delta / 20,
                        )
        if len(pool) >= 500 and len({r["cp"][:2] for r in pool}) >= 70:
            avg = lambda g: statistics.mean(r["p"] for r in g)
            for days, k in [(1, 5), (7, 9)]:
                old = history.get(days, {})
                matched = [r for r in pool if r["id"] + f in old]
                if len(matched) >= 500:
                    before = statistics.mean(old[r["id"] + f] for r in matched)
                    add(
                        k,
                        "France métropolitaine",
                        rate(avg(matched)),
                        [
                            f"Moyenne simple • {len(matched)} stations communes",
                            f"J−{days} : " + rate(before),
                            f"Variation : {(avg(matched)-before)/10:+.2f} centimes/L",
                        ],
                        matched,
                        2,
                    )
                elif k == 5:
                    add(
                        k,
                        "France métropolitaine",
                        rate(avg(pool)),
                        [f"Moyenne simple • {len(pool)} stations retenues"],
                        pool,
                        1,
                    )
        byid = {r["id"]: r for r in pool}
        for name, base, alt, km, cons in c["routes"]:
            if base in byid and alt in byid:
                b, a = byid[base], byid[alt]
                s = gain(a["p"], b["p"], 50, km, cons)
                if s >= c["threshold"] and s > 0:
                    add(
                        7,
                        name,
                        euros(s) + " nets sur 50 L",
                        listing([b, a])
                        + [
                            f"Détour déclaré +{km:g} km à {cons:g} L/100 km",
                            "Coût au premier prix · hors péages et temps",
                        ],
                        [b, a],
                        s,
                    )
    return sorted(out, key=lambda a: -a["score"])
