from http.server import BaseHTTPRequestHandler, HTTPServer
import io
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

import posyfeed as pf


class PosyfeedTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def _cfg(self, half_life=14.0, min_score=6):
        c = pf.Config.with_overrides("{}")
        c.half_life_days = half_life
        c.min_score = min_score
        return c

    def _item(self, iid, title, score, **kw):
        base = {
            "id": iid,
            "title": title,
            "url": "https://e.com",
            "commentsUrl": "",
            "source": "hn",
            "score": score,
            "tag": "",
            "category": "",
            "why": "",
            "ts": 1_797_484_226_420,
            "posted": 0,
            "points": 100,
            "comments": 5,
            "group": "",
            "summary": "",
        }
        base.update(kw)
        return base

    def test_time_and_dates(self):
        self.assertEqual(pf.iso(0), "1970-01-01T00:00:00Z")
        self.assertEqual(pf.iso(1_797_484_226_420), "2026-12-17T05:10:26Z")
        self.assertEqual(pf.human(45_000), "45s")
        self.assertEqual(pf.human(750_000), "12m30s")
        self.assertEqual(pf.human(17_280_000), "4h48m")
        noon = 1_797_940_800_000
        for s in (
            "Tue, 22 Dec 2026 12:00:00 +0000",
            "22 Dec 2026 12:00:00 GMT",
            "Tue, 22 Dec 2026 07:00:00 EST",
            "2026-12-22T12:00:00Z",
            "2026-12-22T15:00:00.123+03:00",
            " 2026-12-22 12:00:00 ",
            "2026-12-22\nT12:00:00\nZ",
        ):
            self.assertEqual(pf.parse_date(s), noon, s)
        for bad in ("", "yesterday", "2026-13-01T00:00:00Z", "2026-12-22"):
            self.assertIsNone(pf.parse_date(bad), bad)

    def test_config_defaults_and_overrides(self):
        c = pf.Config.with_overrides("{}")
        self.assertEqual((c.runs_per_day, c.jitter_minutes, c.show_days, c.photo_min_points), (5.0, 10, 7.0, 3000))
        self.assertEqual((c.min_score_for("hn"), c.min_score_for("hn", 1, 0), c.min_score_for("hn", 15, 0), c.min_score_for("r/rust"), c.min_score_for("r/esp32")), (6, 8, 6, 7, 8))
        self.assertTrue(c.has_source("hn") and c.has_source("Quanta") and c.has_source("r/Baking"))
        self.assertTrue(c.has_traction("hn", 15, 0) and c.has_traction("hn", 0, 20) and not c.has_traction("hn", 14, 19))
        self.assertTrue(c.accepts_story("hn", 1, 0) and c.is_low_hn("hn", 1, 0) and not c.is_low_hn("hn", 15, 0))
        no_low = pf.Config.with_overrides('{"hn":{"lowMinScore":0}}')
        self.assertFalse(no_low.accepts_story("hn", 1, 0))
        self.assertTrue(c.has_traction("r/Baking", 30000, 0) and not c.has_traction("r/Baking", 29999, 9000))
        self.assertTrue(c.passes_photo_gate("space", 10) and not c.passes_photo_gate("photo", 2999) and c.passes_photo_gate("photo", 3000))
        ov = pf.Config.with_overrides('{"noSandbox":true,"reddit":{"subs":["rust"],"subMinPoints":{"rust":9}}}')
        self.assertTrue(ov.no_sandbox and ov.reddit_subs == ["rust"] and ov.has_traction("r/rust", 9, 0))
        self.assertEqual((c.ai_base_url, c.ai_model, c.ai_api_key_env, c.ai_command), ("https://api.openai.com/v1", "", "OPENAI_API_KEY", []))
        self.assertEqual(pf.ai_endpoint(c), "https://api.openai.com/v1/chat/completions")
        ai_ov = pf.Config.with_overrides('{"ai":{"baseUrl":"http://127.0.0.1:11434/v1/","model":"qwen3:8b"}}')
        self.assertEqual(pf.ai_endpoint(ai_ov), "http://127.0.0.1:11434/v1/chat/completions")
        cmd_ov = pf.Config.with_overrides(json.dumps({"ai": {"command": [sys.executable, "-c", "import sys; print(sys.stdin.read().upper())"]}}))
        self.assertEqual(pf.make_ai_runner(cmd_ov)("ok").strip(), "OK")
        with self.assertRaises(RuntimeError):
            pf.make_ai_runner(c)
        with self.assertRaises(RuntimeError):
            pf.Config.with_overrides('{"ai":{"baseUrl":"file:///etc/passwd"}}')
        with self.assertRaises(RuntimeError):
            pf.Config.with_overrides('{"ai":{"command":"not-a-list"}}')
        with self.assertRaises(RuntimeError):
            pf.Config.parse("{}")
        with self.assertRaises(RuntimeError):
            pf.Config.parse('{"schedule":{"runsPerDay":0},"hn":{"pages":["x"]}}')

    def test_state_dedupe_and_prune(self):
        self.assertEqual(pf.url_key("https://www.Example.COM/a/?utm_source=hn&id=7#top"), "example.com/a?id=7")
        st = pf.State(
            judged={"hn_1": 100},
            items=[self._item("hn_3", "Rust compiler gets faster parallel backend today", 8, url="https://e.com/3")],
        )
        scraped = [
            pf.make_story("hn_1", "Seen", "https://e.com/1"),
            pf.make_story("hn_2", "Fresh", "https://e.com/2"),
            pf.make_story("hn_4", "Dup URL", "https://www.e.com/3/?utm_medium=x"),
            pf.make_story("hn_5", "Rust compiler gets faster parallel backend now", "https://other.com/5"),
        ]
        self.assertEqual([s["id"] for s in pf.dedupe(scraped, st)], ["hn_2"])
        p = str(self.dir / "items.json")
        st.last_nominal = 42
        st.save(p)
        back = pf.State.load(p)
        self.assertEqual((back.last_nominal, len(back.items), back.judged), (42, 1, {"hn_1": 100}))
        now = 100 * pf.DAY_MS
        st2 = pf.State(judged={"old": now - 31 * pf.DAY_MS, "new": now - pf.DAY_MS}, items=[self._item("old", "O", 8, ts=now - 31 * pf.DAY_MS), self._item("new", "N", 8, ts=now - pf.DAY_MS)])
        st2.prune(30.0, now)
        self.assertEqual([i["id"] for i in st2.items], ["new"])
        self.assertEqual(list(st2.judged.keys()), ["new"])

    def test_cache(self):
        p = str(self.dir / "cache.json")
        t = 1_800_000_000_000
        c = pf.Cache.load(p, 30.0, False, t)
        c.put("hn:a", [pf.make_story("hn_1", "S1", "https://e.com/1", source="hn", points=42, comments=7)], t)
        c2 = pf.Cache.load(p, 30.0, False, t + 60_000)
        got = c2.get("hn:a", t + 60_000)
        self.assertIsNotNone(got)
        self.assertEqual(got[0][0]["id"], "hn_1")
        self.assertIsNone(c2.get("hn:a", t + 31 * 60_000))
        self.assertIsNone(pf.Cache.load(p, 30.0, True, t + 60_000).get("hn:a", t + 60_000))

    def test_feeds_and_algolia(self):
        rss = '<rss><item><title>El Ni&amp;ntilde;o &amp; Craft</title><link>https://a.example/1</link><pubDate>Tue, 22 Dec 2026 12:00:00 GMT</pubDate><description><![CDATA[<p>A <b>new</b> proof</p><p>The post X appeared first on S.</p>]]></description></item></rss>'
        out = pf.parse_feed(rss, "S")
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["title"], "El Niño & Craft")
        self.assertEqual(out[0]["summary"], "A new proof")
        atom = '<feed><entry><title>Atom</title><link rel="self" href="https://a.example/feed"/><link rel="alternate" href="https://a.example/post"/><updated>2026-12-22T12:00:00Z</updated></entry></feed>'
        self.assertEqual(pf.parse_feed(atom, "S")[0]["url"], "https://a.example/post")
        hf = json.dumps([{"paper": {"id": "2612.41450", "upvotes": 105, "ai_summary": "Short."}, "publishedAt": "2026-12-23T19:00:00.000Z", "title": "Paper", "numComments": 2}])
        hfo = pf.parse_feed(hf, "HF")
        self.assertEqual((hfo[0]["url"], hfo[0]["points"], hfo[0]["comments"]), ("https://huggingface.co/papers/2612.41450", 105, 2))
        alg = json.dumps({"hits": [{"objectID": "50901", "title": "T", "url": None, "created_at_i": 1797400000, "points": None, "num_comments": 42}]})
        ao = pf.parse_algolia_hn(alg)
        self.assertEqual((ao[0]["id"], ao[0]["url"], ao[0]["points"], ao[0]["comments"]), ("hn_50901", "https://news.ycombinator.com/item?id=50901", -1, 42))

    def test_open_url_and_websocket_frames(self):
        post = "https://www.reddit.com/r/LocalLLaMA/comments/1abc/x/"
        self.assertEqual(pf.open_url("https://v.redd.it/6rs5", post), post)
        self.assertEqual(pf.open_url("https://www.reddit.com/gallery/1abc", post), post)
        self.assertEqual(pf.open_url("https://github.com/a/b", post), "https://github.com/a/b")
        for n in (0, 1, 125, 126, 65_535, 65_536, 70_000):
            payload = bytes(i % 251 for i in range(n))
            wire = pf.encode_frame(0x1, payload, b"\x01\x02\x03\x04")
            bio = io.BytesIO(wire)
            fin, op, got = pf.decode_frame(bio.read)
            self.assertEqual((fin, op, got), (True, 1, payload))
        with self.assertRaises(RuntimeError):
            pf.decode_frame(io.BytesIO(b"\x81\x05h").read)

    def test_ranking_and_dupes(self):
        self.assertEqual(pf.gate("negative", 10), 1)
        self.assertEqual(pf.gate("junk", 10), 1)
        self.assertEqual(pf.gate("inspiring", 2), 6)
        self.assertEqual(pf.gate("neutral", 10), 4)
        self.assertEqual(pf.gate(None, None), 3)
        cfg = pf.Config.parse('{"interests":["AI"],"avoid":["politics"],"reddit":{"subs":["rust"],"handmade":{"Pottery":4000}}}')
        stories = [pf.make_story("1", "Clock", "https://e.com/1", source="r/Pottery"), pf.make_story("2", "Rust 2", "https://e.com/2", source="r/rust")]
        run = lambda p: '[{"i":0,"keep":true,"score":10,"why":"clock"}]' if "making section" in p else '[{"i":0,"vibe":"inspiring","score":9,"category":"tech"}]'
        ranked = pf.rank_all(stories, cfg, run, 5)
        self.assertEqual([(i["title"], i["score"], i["category"]) for i in ranked], [("Rust 2", 9, "tech"), ("Clock", 8, "making")])
        items = [self._item("hn_0", "Starship caught", 9, group="hn_0"), self._item("hn_1", "SpaceX catches booster", 8)]
        pf.find_duplicates(items, self._cfg(), False, lambda _: "[[1,0]]")
        self.assertEqual([i["group"] for i in items], ["hn_0", "hn_0"])

    def test_render_xss_photo_gate_and_handmade(self):
        cfg = self._cfg()
        cfg.site_url = "https://posyfeed.com"
        cfg.reddit_handmade = {"Pottery": 4000}
        items = [
            self._item("a", "</script><script>x=1</script>", 9, category="tech"),
            self._item("m", "Wood clock", 7, source="r/Pottery", category="art", points=5000),
            self._item("badcat", "Old", 8, category="art"),
            self._item("p1", "Launch photo", 8, source="r/robotics", tag="photo", points=120),
            self._item("p2", "Viral launch", 8, source="r/robotics", tag="photo", points=4500),
            self._item("low_ok", "Built a CPU for Doom", 8, source="hn", category="making", points=1, comments=0),
            self._item("low_hold", "Decent 1pt post", 7, source="hn", category="tech", points=2, comments=0),
        ]
        html_out = pf.render(items, cfg)
        self.assertEqual(html_out.count("</script>"), 1)
        self.assertIn("\\u003c/script\\u003e", html_out)
        self.assertIn("&lt;/script&gt;&lt;script&gt;x=1&lt;/script&gt;", html_out)
        self.assertIn('<link rel="canonical" href="https://posyfeed.com/">', html_out)
        self.assertIn('<meta property="og:url" content="https://posyfeed.com/">', html_out)
        self.assertIn('<main id="list"><div class="item"', html_out)
        self.assertIn('<nav id="nav" aria-label="View" hidden>', html_out)
        self.assertIn('<a data-cat="all" href="/" aria-current="page">all</a>', html_out)
        self.assertIn('data-cat="tech"', html_out)
        self.assertIn('removed (1)</a> | <a href="https://github.com/TalalMash/Posyfeed"', html_out)
        for token in ("%%HEAD%%", "%%CATS_ATTR%%", "%%CATS%%", "%%INITIAL%%", "%%INITIAL_REMOVED%%", "%%FOOTER%%"):
            self.assertNotIn(token, html_out)
        shown, removed = html_out.split("const REMOVED = ", 1)
        self.assertIn('"m"', shown)
        self.assertIn('"category":"making"', shown)
        self.assertNotIn('"badcat"', html_out)
        self.assertIn('"p2"', shown)
        self.assertNotIn('"p1"', shown)
        self.assertIn("photo needs 3000+ upvotes", removed)
        self.assertIn('"low_ok"', shown)
        self.assertNotIn('"low_hold"', shown)
        self.assertNotIn('"low_hold"', removed)

    def test_schedule_status_and_http_server(self):
        p = pf.period_ms(5.0)
        self.assertEqual(p, 17_280_000)
        self.assertEqual(pf.next_slot(None, 1000, p), 1000)
        self.assertEqual(pf.next_slot(1000, 1000 + 3 * p, p), 1000 + 3 * p)
        page = self.dir / "index.html"
        page.write_text("<html>one", encoding="utf-8")
        srv = pf.serve_start("127.0.0.1:0", str(page))
        try:
            port = srv.server_address[1]
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/") as r:
                etag = r.headers["ETag"]
                self.assertEqual(r.read(), b"<html>one")
            req = urllib.request.Request(f"http://127.0.0.1:{port}/", headers={"If-None-Match": f"W/{etag}"})
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(req)
            self.assertEqual(ctx.exception.code, 304)
            ctx.exception.close()
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/status") as r:
                self.assertIn(b"Posyfeed Status", r.read())
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/status.json") as r:
                self.assertIn("entries", json.loads(r.read()))
            st = pf.Status()
            (self.dir / "status.json").write_text(json.dumps({
                "runId": 2,
                "entries": [
                    {"seq": 1, "ts": 1000, "runId": 1, "level": "unknown", "msg": "routine note"},
                    {"seq": 2, "ts": 2000, "runId": 2, "level": "warn", "msg": "feed empty"},
                ],
            }), encoding="utf-8")
            st.enable_persistence(self.dir / "items.json")
            self.assertEqual([e["level"] for e in st.entries], ["info", "warn"])
            st.start_run()
            st.record("warn", "unparseable batch")
            st.finish_run(True, 2712, 606, 163, 163, 4169, "ok")
            self.assertEqual(st.last_run["skipped"], 606)
            self.assertEqual(st.last_run["warnings"], 1)
            self.assertEqual(st.last_run["errors"], 0)
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/robots.txt") as r:
                self.assertIn(b"Allow: /", r.read())
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/favicon.svg") as r:
                self.assertIn(b"<svg", r.read())
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/favicon.png") as r:
                self.assertTrue(r.read().startswith(b"\x89PNG"))
            code, hdrs, _ = pf.handle_http_request("GET", "/index.html?a=1", {}, b"x")
            self.assertEqual((code, hdrs.get("Location")), (301, "/?a=1"))
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/logs")
            self.assertEqual(ctx.exception.code, 404)
            ctx.exception.close()
        finally:
            srv.shutdown()
            srv.server_close()

    def test_publisher(self):
        seen = []

        class MockCF(BaseHTTPRequestHandler):
            def _reply(self, payload):
                length = int(self.headers.get("Content-Length", "0"))
                body = self.rfile.read(length).decode("utf-8", errors="replace") if length else ""
                seen.append((self.command, self.path, self.headers.get("Authorization"), body))
                raw = json.dumps(payload).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self):
                if self.path == "/accounts":
                    self._reply({"success": True, "result": [{"id": "0123456789abcdef0123456789abcdef"}]})
                else:
                    self._reply({"success": True, "result": [{"id": "other"}]})

            def do_PUT(self):
                self._reply({"success": True})

            def do_POST(self):
                self._reply({"success": True})

            def log_message(self, *_):
                pass

        srv = HTTPServer(("127.0.0.1", 0), MockCF)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            cf_dir = self.dir / "cf"
            cf_dir.mkdir()
            (cf_dir / "cf-auth").write_text("Authorization: Bearer SECRET\n", encoding="utf-8")
            page = self.dir / "index.html"
            page.write_text("<html>one", encoding="utf-8")
            pub = pf.Publisher(f"http://127.0.0.1:{srv.server_address[1]}", cf_dir)
            self.assertTrue(pub.publish(str(page)))
            self.assertFalse(pub.publish(str(page)))
            self.assertEqual(len(seen), 4)
            self.assertIn("<html>one", seen[2][3])
            page.write_text("<html>two", encoding="utf-8")
            self.assertTrue(pub.publish(str(page)))
            self.assertEqual(len(seen), 5)
        finally:
            srv.shutdown()
            srv.server_close()


if __name__ == "__main__":
    unittest.main()
