from pathlib import Path
import subprocess, textwrap
from PIL import Image, ImageDraw, ImageFont
from prices import TITLES

ROOT = Path(__file__).resolve().parent
INK = "#293e47"
GREEN = "#548e22"


def caption(s, network):
    return "\n".join(
        [
            TITLES[s["k"]] + " • " + s["zone"] + " • " + s["f"],
            s["headline"],
            *s["lines"],
            "Prix filtrés de moins de 24 h au relevé · " + s["period"] + " (Paris)",
            "Source : prix-carburants.gouv.fr · disponibilité à vérifier",
            s["cta"],
            "https://www.optiplein.fr/?utm_source="
            + network
            + "&utm_medium=social&utm_campaign=modele_"
            + str(s["k"]),
            "#OptiPlein #Carburant #" + s["f"],
        ]
    )


def render(s, h, path, phase=0):
    im = Image.new("RGB", (1080, h), "#f3f6ef")
    d = ImageDraw.Draw(im)
    logo = Image.open(ROOT.parent / "static/logo.png").convert("RGBA")
    logo.thumbnail((330, 125))
    im.paste(logo, (55, 38), logo)

    def write(x, y, t, size, color=INK, width=940, bold=True):
        while size > 14:
            font = ImageFont.truetype(
                "DejaVuSans" + ("-Bold" if bold else "") + ".ttf", size
            )
            if d.textlength(t, font=font) <= width:
                break
            size -= 1
        if d.textlength(t, font=font) > width:
            raise ValueError("Texte trop long")
        d.text((x, y), t, font=font, fill=color, anchor="lt")

    d.rounded_rectangle((802, 59, 1014, 132), 36, INK)
    write(834, 78, s["f"], 34, "white", 148)
    y = 192 + (h - 1080) // 6
    write(65, y, TITLES[s["k"]].upper(), 38, GREEN)
    write(61, y + 66, s["zone"], 65)
    y += 165
    k = s["k"]
    background = GREEN if k in (1, 4, 8) else INK
    d.rounded_rectangle((48, y, 1032, y + 164), 38, background)
    d.rounded_rectangle((48, y + 42, 62, y + 122), 7, "#93d349")
    # Repères visuels propres à chaque rubrique.
    badge = ("", "N°1", "TOP 5", "A / B", "↓", "FR", "TOP 3", "A → B", "VEN", "7 J")[k]
    if badge:
        d.rounded_rectangle((794, y + 28, 1000, y + 136), 24, "#f3f6ef")
        write(820, y + 60, badge, 42, INK, 154)
    write(90, y + 46, s["headline"], 76, "white", 680 if badge else 900)
    y += 194
    step = (h - 221 - y) // len(s["lines"])
    for n, line in enumerate(s["lines"]):
        if k in [2, 6] and not line.startswith("Sur "):
            write(66, y + 6, str(n + 1).zfill(2), 30, GREEN)
            write(134, y + 6, line, 36, INK, 876)
        elif k in (3, 7) and n < 2:
            d.ellipse((66, y, 114, y + 48), fill=INK)
            write(79, y + 12, "AB"[n], 28, "white", 30)
            write(132, y + 6, line, 38, INK, 877)
        elif k == 8 and n == 2:
            for i, amount in enumerate(line.split("   •   ")):
                left = 66 + 318 * i
                d.rounded_rectangle((left, y - 3, left + 306, y + 51), 14, "#dcebd0")
                write(left + 12, y + 10, amount, 30, INK, 282)
        else:
            write(68, y + 6, line, 40, GREEN if n == 0 else INK)
        y += step
        d.line((66, y - 12, 1010, y - 12), "#d5dfd1", 2)
    if phase:
        sub = [s["headline"], s["lines"][0], s["cta"]][phase - 1]
        d.rounded_rectangle((48, h - 221, 1032, h - 136), 22, INK)
        write(76, h - 195, sub, 38, "white", 915)
    else:
        write(66, h - 194, s["cta"], 38, GREEN)
    write(66, h - 115, "Prix • " + s["period"] + " (Paris)", 29, INK, 940, False)
    write(
        66,
        h - 67,
        "prix-carburants.gouv.fr   /   sélection < 24 h   /   optiplein.fr",
        28,
        INK,
        946,
        False,
    )
    im.save(path)


def produce(s, folder, voice=False):
    folder.mkdir(parents=True, exist_ok=True)
    for h in (1080, 1350, 1920):
        render(s, h, folder / f"{h}.png")
    for i in range(1, 4):
        render(s, 1920, folder / f"frame{i}.png", i)
    cmd = [
        "ffmpeg",
        "-v",
        "error",
        "-y",
        "-framerate",
        "1/6",
        "-start_number",
        "1",
        "-i",
        str(folder / "frame%d.png"),
    ]
    if voice:
        subprocess.run(
            [
                "espeak",
                "-v",
                "fr",
                "-w",
                str(folder / "voix.wav"),
                " . ".join(
                    [TITLES[s["k"]], s["zone"], s["f"], s["headline"], s["cta"]]
                ),
            ],
            check=True,
        )
        cmd += ["-i", str(folder / "voix.wav"), "-af", "apad", "-c:a", "aac"]
    effects = "zoompan=z='1+mod(on,150)*0.00022':x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':d=150:s=1080x1920:fps=25"
    for at in (0, 6, 12):
        effects += f",fade=in:st={at}:d=0.28:enable='between(t,{at},{at+0.3})',fade=out:st={at+5.7}:d=0.3:enable='between(t,{at+5.7},{at+6})'"
    subprocess.run(
        cmd
        + [
            "-vf",
            effects,
            "-t",
            "18",
            "-threads",
            "3",
            "-preset",
            "veryfast",
            "-pix_fmt",
            "yuv420p",
            "-c:v",
            "libx264",
            "-movflags",
            "+faststart",
            str(folder / "short.mp4"),
        ],
        check=True,
        timeout=180,
    )
    for p in folder.glob("frame*.png"):
        p.unlink()
