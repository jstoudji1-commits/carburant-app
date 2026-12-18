import os, tempfile, unittest, subprocess, io, zipfile
from unittest.mock import patch, Mock
from pathlib import Path
from PIL import Image, ImageStat
import app as a
import prices as p
import social
from media import render


class Tests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.state = Path(tmp.name)
        patches = [
            patch.object(a, "STATE", self.state),
            patch.dict(
                os.environ,
                {
                    "MARKETING_ADMIN": "x" * 32,
                    "MARKETING_CRON": "y" * 32,
                    "MARKETING_LIVE": "",
                },
            ),
        ]
        for item in patches:
            item.start()
            self.addCleanup(item.stop)
        self.t = p.datetime(2026, 12, 18, 7, 5, tzinfo=p.PARIS)
        self.rows = [
            dict(
                id=str(i),
                city="Paris",
                cp="75001",
                addr=str(i),
                f="E10",
                lat=48 + i / 1000,
                lon=2,
                p=1700 + i * 15,
                date=self.t.isoformat(),
            )
            for i in range(6)
        ]
        self.c = dict(
            a.DEFAULT,
            deps=["75"],
            nets=["facebook"],
            routes=[["Paris–Nice", "5", "0", 2, 6]],
        )

    def test_math(self):
        self.assertEqual([p.gain(1700, 1800, x) for x in (30, 50, 70)], [3, 5, 7])
        self.assertAlmostEqual(p.gain(1700, 1800, 50, 10, 6), 3.92)
        self.assertLess(p.gain(1700, 1800, 50, 100, 6), 0)

    def test_xml(self):
        def station(i, x):
            return f'<pdv id="{i}" latitude="4800000" longitude="200000" cp="75001"><ville>Paris</ville><adresse>Rue {i}</adresse><prix nom="E10" valeur="1.7" maj="2026-12-18 07:00:00"/>{x}</pdv>'

        data = (
            "".join(station(i, "") for i in range(102))
            + station(101, "")
            + station(103, '<rupture nom="E10" fin=""/>')
            + station(104, "").replace("1.7", "3.3")
            + station(105, "").replace("12-18", "12-15")
            + station(106, "").replace("07:00", "08:00")
        )
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("x", "<pdv_liste>" + data + "</pdv_liste>")
        self.assertEqual(len(p.parse(buf.getvalue(), self.t)), 101)

    def test_models(self):
        rows = self.rows + [
            dict(self.rows[0], id=str(100 + i), cp=f"{1+i%90:02}000", city="Test")
            for i in range(600)
        ]
        old = {key: v + 30 for key, v in p.index(rows).items()}
        options = p.stories(rows, self.c, {1: old, 7: old})
        self.assertEqual({s["k"] for s in options}, set(range(10)))
        for k in range(10):
            s = next(x for x in options if x["k"] == k)
            for h in (1080, 1350, 1920):
                file = self.state / "check.png"
                render(dict(s, cta="Comparer"), h, file)
                with Image.open(file) as im:
                    self.assertEqual(im.size, (1080, h))

    def test_video(self):
        path = "examples/short.mp4"
        result = subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "v",
                "-show_entries",
                "stream=width,height,duration",
                "-of",
                "csv=p=0",
                path,
            ]
        )
        self.assertEqual(result.strip(), b"1080,1920,18.000000")
        for t in (3, 9, 15):
            frame = subprocess.check_output(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-ss",
                    str(t),
                    "-i",
                    path,
                    "-frames:v",
                    "1",
                    "-f",
                    "image2pipe",
                    "-vcodec",
                    "png",
                    "-",
                ]
            )
            self.assertGreater(
                ImageStat.Stat(Image.open(io.BytesIO(frame))).stddev[0], 30
            )

    def test_schedule(self):
        self.assertEqual(a.plan(self.t)[1], 8)
        self.assertEqual(a.plan(self.t + p.timedelta(days=2))[3], 9)
        for month in (1, 7):
            t = self.t.replace(month=month)
            self.assertTrue(a.due(t, "07:00"))
            self.assertFalse(a.due(t, "06:20"))
            self.assertFalse(a.due(t, "07:06"))

    def test_security(self):
        client = a.app.test_client()
        self.assertEqual(client.get("/").status_code, 401)
        self.assertEqual(
            client.get("/media/" + "b" * 24 + "/short.mp4").status_code, 401
        )
        self.assertEqual(client.post("/tick").status_code, 403)
        auth = ("admin", "x" * 32)
        self.assertEqual(client.post("/", auth=auth).status_code, 403)
        self.assertEqual(client.get("/", auth=auth).status_code, 200)
        self.assertTrue(a.stopped())
        self.assertFalse(a.live())

    def test_quota(self):
        self.assertTrue(a.reserve("d", 1, "x", "a", 1, False))
        self.assertFalse(a.reserve("d", 1, "x", "a", 3, False))
        self.assertFalse(a.reserve("d", 2, "x", "b", 1, False))

    def test_dispatch(self):
        a.put("stop", False)
        a.put("config", self.c)
        with patch.object(a, "collect", return_value=self.rows), patch.object(
            a, "now", return_value=self.t
        ), patch.object(a, "produce"), patch.dict(a.NETWORKS, facebook=Mock()) as nets:
            a.generate(self.t, self.c)
            a.dispatch(self.t, self.c, 1)
            nets["facebook"].assert_not_called()
            with a.db() as d:
                self.assertEqual(
                    d.execute("select status from events").fetchone()[0], "simulation"
                )
            self.assertEqual(
                a.app.test_client().get("/", auth=("admin", "x" * 32)).status_code, 200
            )

    def test_stale(self):
        s = p.stories(self.rows, self.c, {})[0]
        self.assertTrue(a.fresh(s, self.rows, self.t))
        self.assertFalse(a.fresh(s, [], self.t))
        self.assertFalse(a.fresh(s, self.rows, self.t + p.timedelta(days=2)))

    def test_api(self):
        with patch(
            "social.requests.request", return_value=Mock(status_code=429, headers={})
        ) as api, patch("social.time.sleep"):
            with self.assertRaises(RuntimeError):
                social.call("POST", "https://invalid")
            self.assertEqual(api.call_count, 1)
            with self.assertRaises(RuntimeError):
                social.call("GET", "https://invalid")
            self.assertEqual(api.call_count, 4)

    def test_real_gate_and_ambiguous_failure(self):
        c = dict(self.c, mode="manuel", nets=["tiktok", "facebook"])
        a.put("stop", False)
        a.put("config", c)
        failed = Mock(side_effect=TimeoutError)
        draft = Mock(return_value="draft")
        with patch.object(a, "collect", return_value=self.rows), patch.object(
            a, "now", return_value=self.t
        ), patch.object(a, "produce"), patch.dict(
            a.NETWORKS, facebook=failed, tiktok=draft
        ):
            a.generate(self.t, c)
            a.dispatch(self.t, c, 1)
            with patch.object(a, "live", return_value=True):
                a.dispatch(self.t, c, 1)
                draft.assert_not_called()
                failed.assert_not_called()
                with a.db() as d:
                    d.execute("update jobs set approved=1")
                a.put("stop", True)
                a.dispatch(self.t, c, 1)
                draft.assert_not_called()
                a.put("stop", False)
                for _ in range(2):
                    a.dispatch(self.t, c, 1)
                failed.assert_called_once()
                draft.assert_called_once()
                with a.db() as d:
                    self.assertEqual(
                        {e[0] for e in d.execute("select status from events")},
                        {"à vérifier", "brouillon"},
                    )
