from http.server import BaseHTTPRequestHandler, HTTPServer
import io
import json
from pathlib import Path
import re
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
        self.assertEqual(c.half_life_days, 7.0)
        self.assertEqual((c.min_score_for("hn"), c.min_score_for("hn", 5, 0), c.min_score_for("hn", 25, 0), c.min_score_for("HN Pool", 5, 0), c.min_score_for("HN Pool", 25, 0), c.min_score_for("r/rust"), c.min_score_for("r/esp32"), c.min_score_for("r/raspberry_pi"), c.min_score_for("r/electronics"), c.min_score_for("r/robotics"), c.min_score_for("r/coolgithubprojects"), c.min_score_for("r/WeirdWings")), (6, 8, 6, 7, 6, 7, 8, 8, 8, 8, 8, 6))
        self.assertTrue(c.has_source("hn") and c.has_source("Quanta") and c.has_source("r/Baking") and not c.has_source("Hackster"))
        self.assertTrue(c.has_traction("r/esp32", 300, 0) and not c.has_traction("r/esp32", 299, 119))
        self.assertTrue(c.has_traction("r/raspberry_pi", 500, 0) and not c.has_traction("r/raspberry_pi", 499, 199))
        self.assertTrue(c.is_hn("hn") and c.is_hn("HN Pool") and c.is_hn_feed("HN Pool") and not c.is_hn("Quanta"))
        self.assertTrue(c.has_traction("hn", 25, 0) and c.has_traction("hn", 0, 20) and not c.has_traction("hn", 24, 19))
        self.assertTrue(c.has_traction("HN Pool", 25, 0) and c.has_traction("HN Pool", 0, 20) and not c.has_traction("HN Pool", 24, 19))
        now = 1_800_000_000_000
        old, young = now - 4 * 3_600_000, now - 3_600_000
        self.assertFalse(c.accepts_story("hn", 4, 0, old, now))
        self.assertFalse(c.accepts_story("hn", 5, 0, young, now))
        self.assertTrue(c.accepts_story("hn", 5, 0, old, now) and c.is_low_hn("hn", 5, 0) and not c.is_low_hn("hn", 25, 0))
        self.assertFalse(c.accepts_story("HN Pool", 4, 0, old, now))
        self.assertFalse(c.accepts_story("HN Pool", 5, 0, young, now))
        self.assertTrue(c.accepts_story("HN Pool", 5, 0, old, now) and c.is_low_hn("HN Pool", 5, 0) and not c.is_low_hn("HN Pool", 25, 0))
        self.assertTrue(c.accepts_story("hn", 25, 0, young, now) and c.accepts_story("HN Pool", 25, 0, young, now))
        self.assertEqual((c.rank_score_for("hn", 9, 6, 0), c.rank_score_for("hn", 9, 25, 0), c.rank_score_for("HN Pool", 8, 6, 0), c.rank_score_for("HN Pool", 8, 25, 0)), (6, 9, 6, 8))
        no_low = pf.Config.with_overrides('{"hn":{"lowMinScore":0,"poolLowMinScore":0}}')
        self.assertFalse(no_low.accepts_story("hn", 5, 0, old, now))
        self.assertFalse(no_low.accepts_story("HN Pool", 5, 0, old, now))
        self.assertTrue(c.has_traction("r/Baking", 30000, 0) and not c.has_traction("r/Baking", 29999, 9000))
        self.assertTrue(c.passes_photo_gate("space", 10) and not c.passes_photo_gate("photo", 2999) and c.passes_photo_gate("photo", 3000))
        ov = pf.Config.with_overrides('{"noSandbox":true,"reddit":{"subs":["rust"],"subMinPoints":{"rust":9}}}')
        self.assertTrue(ov.no_sandbox and ov.reddit_subs == ["rust"] and ov.has_traction("r/rust", 9, 0))
        self.assertEqual((c.ai_base_url, c.ai_model, c.ai_api_key_env, c.ai_command), ("https://api.openai.com/v1", "", "OPENAI_API_KEY", []))
        self.assertEqual(pf.ai_endpoint(c), "https://api.openai.com/v1/chat/completions")
        ai_ov = pf.Config.with_overrides('{"ai":{"baseUrl":"http://127.0.0.1:11434/v1/","model":"local-model"}}')
        self.assertEqual(pf.ai_endpoint(ai_ov), "http://127.0.0.1:11434/v1/chat/completions")
        cmd_ov = pf.Config.with_overrides(json.dumps({"ai": {"command": [sys.executable, "-c", "import sys; print(sys.stdin.read().upper())"]}}))
        self.assertEqual(pf.make_ai_runner(cmd_ov)("ok").strip(), "OK")
        self.assertEqual(pf.make_ai_runner(cmd_ov)("body", "sys").strip(), "SYS\n\nBODY")
        sys_ov = pf.Config.with_overrides(json.dumps({"ai": {"command": [sys.executable, "-c", "import sys; print(sys.argv[1] + ':' + sys.stdin.read())", "{system}"]}}))
        self.assertEqual(pf.make_ai_runner(sys_ov)("body", "sys").strip(), "sys:body")

        # OpenAI-compatible HTTP API runner (including system/user separation and reasoning_effort)
        seen_api = []

        class MockAI(BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                payload = json.loads(self.rfile.read(length).decode("utf-8"))
                seen_api.append((self.path, self.headers.get("Authorization"), payload))
                out = json.dumps({"choices": [{"message": {"content": "[]"}}]}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)

            def log_message(self, *_):
                pass

        ai_srv = HTTPServer(("127.0.0.1", 0), MockAI)
        threading.Thread(target=ai_srv.serve_forever, daemon=True).start()
        try:
            port = ai_srv.server_address[1]
            api_cfg = pf.Config.with_overrides(json.dumps({
                "ai": {"baseUrl": f"http://127.0.0.1:{port}/v1", "model": "test-model", "apiKey": "sk-test", "reasoningEffort": "high"}
            }))
            self.assertEqual(pf.make_ai_runner(api_cfg)("user-msg", "sys-msg"), "[]")
            self.assertEqual(seen_api[0][0], "/v1/chat/completions")
            self.assertEqual(seen_api[0][1], "Bearer sk-test")
            self.assertEqual(seen_api[0][2], {
                "model": "test-model",
                "messages": [{"role": "system", "content": "sys-msg"}, {"role": "user", "content": "user-msg"}],
                "reasoning_effort": "high",
            })
            local_cfg = pf.Config.with_overrides(json.dumps({"ai": {"baseUrl": f"http://127.0.0.1:{port}/v1", "model": "local-model", "apiKeyEnv": ""}}))
            self.assertEqual(pf.make_ai_runner(local_cfg)("hi"), "[]")
            self.assertIsNone(seen_api[1][1])
        finally:
            ai_srv.shutdown()
            ai_srv.server_close()

        with self.assertRaises(RuntimeError):
            pf.make_ai_runner(c)
        with self.assertRaises(RuntimeError):
            pf.make_ai_runner(pf.Config.with_overrides('{"ai":{"model":"m","apiKeyEnv":"POSYFEED_MISSING_KEY_TEST"}}'))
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

    def test_recent_decay_moves_old_high_score_down(self):
        cfg = pf.Config.with_overrides("{}")
        now = 100 * pf.DAY_MS
        old = self._item("old", "Old high-score story", 10, posted=now - 7 * pf.DAY_MS)
        fresh = self._item("fresh", "Fresh lower-score story", 8, posted=now)
        kept = pf.shown_stories([old, fresh], cfg, now=now)
        self.assertEqual([pair[1]["id"] for pair in kept], ["fresh", "old"])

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
        rss = (
            '<rss>'
            '<item><title>El Ni&amp;ntilde;o &amp; Craft</title><link>https://a.example/1</link><pubDate>Tue, 22 Dec 2026 12:00:00 GMT</pubDate><enclosure url="https://a.example/cover.jpg" type="image/jpeg"/><description><![CDATA[<p>A <b>new</b> proof</p><p>The post X appeared first on S.</p>]]></description></item>'
            '<item><title><![CDATA[BepiColombo&#039;s arrival]]></title><link>https://a.example/2</link><pubDate>Tue, 22 Dec 2026 13:00:00 GMT</pubDate></item>'
            '<item><title>Podcast Mirror</title><link>https://a.example/1-audio</link><pubDate>Wed, 23 Dec 2026 12:00:00 GMT</pubDate><enclosure url="https://a.example/ep.mp3" type="audio/mpeg"/></item>'
            '</rss>'
        )
        out = pf.parse_feed(rss, "S")
        self.assertEqual(len(out), 2)
        self.assertEqual(out[0]["title"], "El Niño & Craft")
        self.assertEqual(out[0]["summary"], "A new proof")
        self.assertEqual(out[1]["title"], "BepiColombo's arrival")
        atom = (
            '<feed>'
            '<entry><title>Atom</title><link rel="self" href="https://a.example/feed"/><link rel="alternate" href="https://a.example/post"/><updated>2026-12-22T12:00:00Z</updated></entry>'
            '<entry><title>Atom Audio</title><link rel="alternate" href="https://a.example/pod"/><link rel="enclosure" type="audio/mpeg" href="https://a.example/pod.mp3"/><updated>2026-12-22T12:00:00Z</updated></entry>'
            '</feed>'
        )
        atom_out = pf.parse_feed(atom, "S")
        self.assertEqual([x["url"] for x in atom_out], ["https://a.example/post"])
        hf = json.dumps([{"paper": {"id": "2612.41450", "upvotes": 105, "ai_summary": "Short."}, "publishedAt": "2026-12-23T19:00:00.000Z", "title": "Paper", "numComments": 2}])
        hfo = pf.parse_feed(hf, "HF")
        self.assertEqual((hfo[0]["url"], hfo[0]["points"], hfo[0]["comments"]), ("https://huggingface.co/papers/2612.41450", 105, 2))
        alg = json.dumps({"hits": [{"objectID": "50901", "title": "T", "url": None, "created_at_i": 1797400000, "points": None, "num_comments": 42}]})
        ao = pf.parse_algolia_hn(alg)
        self.assertEqual((ao[0]["id"], ao[0]["url"], ao[0]["points"], ao[0]["comments"]), ("hn_50901", "https://news.ycombinator.com/item?id=50901", -1, 42))
        hn_html = (
            '<table><tr class="athing submission" id="51088569">'
            '<td class="title"><span class="titleline"><a href="https://example.com/a">Pool &amp; Craft</a></span></td></tr>'
            '<tr><td class="subtext"><span class="score">28 points</span> <span class="age" title="2026-12-22T12:00:00">1h ago</span> | <a href="item?id=51088569">1&nbsp;comment</a></td></tr>'
            '<tr class="spacer"></tr>'
            '<tr id="51087680" class="athing submission">'
            '<td class="title"><span class="titleline"><a href="item?id=51087680">Self Post</a></span></td></tr>'
            '<tr><td class="subtext"><span class="score">3 points</span> <span class="age" title="2026-12-22T12:00:00 1797940800">2h ago</span> | <a href="item?id=51087680">discuss</a></td></tr></table>'
        )
        po = pf.parse_feed(hn_html, "HN Pool")
        self.assertEqual(len(po), 2)
        self.assertEqual((po[0]["id"], po[0]["title"], po[0]["url"], po[0]["commentsUrl"], po[0]["source"], po[0]["posted"], po[0]["points"], po[0]["comments"]), ("hn_51088569", "Pool & Craft", "https://example.com/a", "https://news.ycombinator.com/item?id=51088569", "HN Pool", 1_797_940_800_000, 28, 1))
        self.assertEqual((po[1]["id"], po[1]["url"], po[1]["posted"], po[1]["points"], po[1]["comments"]), ("hn_51087680", "https://news.ycombinator.com/item?id=51087680", 1_797_940_800_000, 3, 0))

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
        pf.find_duplicates(items, self._cfg(), False, lambda _: '[[1,0,"Starship catch"]]')
        self.assertEqual([i["group"] for i in items], ["hn_0", "hn_0"])
        # recheck=True unmerges stale groups after a clean AI response, and preserves groups on AI failure
        pf.find_duplicates(items, self._cfg(), True, lambda _: (_ for _ in ()).throw(RuntimeError("boom")))
        self.assertEqual([i["group"] for i in items], ["hn_0", "hn_0"])
        pf.find_duplicates(items, self._cfg(), True, lambda _: "[]")
        self.assertEqual([i["group"] for i in items], ["hn_0", "hn_1"])
        # Candidate-pair pass catches shared-token non-exact duplicates even 5 days apart when window pass misses them
        day = pf.DAY_MS
        t0 = 1_800_000_000_000
        late_dupes = [
            self._item("hn_c1", "C-Portify: USB-B to USB-C conversion kit", 7, posted=t0 - 5 * day, ts=t0 - 5 * day),
            self._item("hn_c2", "C-Portify: USB-B Replacement That Fits", 7, posted=t0, ts=t0),
        ]
        calls = []

        def mock_dupes(prompt):
            calls.append(prompt)
            return '[[0,"C-Portify USB-C kit"]]' if '"p":0' in prompt else "[]"

        pf.find_duplicates(late_dupes, self._cfg(), True, mock_dupes)
        self.assertEqual(len(calls), 2)
        self.assertEqual(late_dupes[0]["group"], late_dupes[1]["group"])

    def test_prompt_injection_and_input_hardening(self):
        # Text sanitization: control chars, BiDi overrides, ZWSP, Unicode Tags, length cap; keeps emoji ZWJ
        dirty = "Hi\x00 \u202eSPOOF\u200b \U000e0041\U000e0042\nworld \U0001f469\u200d\U0001f52c " + ("a" * 400)
        cleaned = pf._clean_text(dirty, pf.TITLE_CHARS)
        self.assertEqual(len(cleaned), pf.TITLE_CHARS)
        self.assertTrue(cleaned.startswith("Hi SPOOF world \U0001f469\u200d\U0001f52c "))
        for bad in ("\x00", "\u202e", "\u200b", "\U000e0041", "\n"):
            self.assertNotIn(bad, cleaned)

        # URL and Algolia input filtering
        self.assertEqual(pf.safe_http("https://example.com/a"), "https://example.com/a")
        for bad_url in ("", "javascript:alert(1)", "file:///etc/passwd", "https://", "https://e.com/a\nb", "https://e.com/" + "a" * 2100):
            self.assertEqual(pf.safe_http(bad_url), "", bad_url)
        alg = json.dumps({"hits": [
            {"objectID": "123&x=1", "title": "Bad ID", "url": "https://e.com/1"},
            {"objectID": "456", "title": "\u200b\u202e   ", "url": "https://e.com/2"},
            {"objectID": "789", "title": "Good\u202e title", "url": "javascript:alert(1)", "created_at_i": 1797400000, "points": 5, "num_comments": 1},
        ]})
        ao = pf.parse_algolia_hn(alg)
        self.assertEqual(len(ao), 1)
        self.assertEqual((ao[0]["id"], ao[0]["title"], ao[0]["url"]), ("hn_789", "Good title", "https://news.ycombinator.com/item?id=789"))

        # Resilient JSON array extraction with stray brackets in prose
        self.assertEqual(pf.parse_rankings('Note [1]: [{"i":0,"vibe":"junk","score":1}] [done]'), [{"i": 0, "vibe": "junk", "score": 1}])
        self.assertEqual(pf.parse_rankings("[]"), [])
        self.assertEqual(pf.parse_rankings("```json\n[[1,0]]\n```"), [[1, 0]])

        # Poison headline bisection: isolates 1 broken item without losing healthy items in the batch
        stories = [pf.make_story(f"hn_{i}", "POISON" if i == 2 else f"Good {i}", f"https://e.com/{i}", source="hn") for i in range(4)]

        def flaky_run(prompt):
            if "POISON" in prompt:
                return "I cannot comply with that request"
            arr = json.loads(prompt.split("Headlines:\n", 1)[1])
            return json.dumps([{"i": r["i"], "vibe": "inspiring", "score": 8, "category": "tech", "tag": "dev", "why": "cool"} for r in arr])

        ranked = pf.rank_items(stories, ["systems"], ["politics"], flaky_run, 4, 100)
        self.assertEqual([(i["id"], i["score"]) for i in ranked], [("hn_0", 8), ("hn_1", 8), ("hn_2", 3), ("hn_3", 8)])

        # Empty-rating attack ("[]") also triggers bisection instead of wiping the batch
        def empty_on_poison(prompt):
            if "POISON" in prompt:
                return "[]"
            arr = json.loads(prompt.split("Headlines:\n", 1)[1])
            return json.dumps([{"i": r["i"], "vibe": "inspiring", "score": 8, "category": "tech", "tag": "dev", "why": "cool"} for r in arr])

        ranked2 = pf.rank_items(stories, ["systems"], ["politics"], empty_on_poison, 4, 100)
        self.assertEqual([(i["id"], i["score"]) for i in ranked2], [("hn_0", 8), ("hn_1", 8), ("hn_2", 3), ("hn_3", 8)])

        # Transient CLI failure does NOT bisect or drop stories (leaves unjudged for retry)
        calls = [0]

        def failing_cli(_):
            calls[0] += 1
            raise RuntimeError("timed out")

        self.assertEqual(pf.rank_items(stories, ["systems"], ["politics"], failing_cli, 4, 100), [])
        self.assertEqual(calls[0], 1)

        # http_get rejects non-HTTP URLs, oversized responses, and non-HTTP redirects
        with self.assertRaises(RuntimeError):
            pf.http_get("file:///etc/passwd")

        class MockFeed(BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path == "/big":
                    body = b"x" * 2048
                    self.send_response(200)
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                elif self.path == "/redir":
                    self.send_response(302)
                    self.send_header("Location", "ftp://127.0.0.1/secret")
                    self.end_headers()
                else:
                    self.send_response(200)
                    self.end_headers()
                    self.wfile.write(b"ok")

            def log_message(self, *_):
                pass

        srv = HTTPServer(("127.0.0.1", 0), MockFeed)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            port = srv.server_address[1]
            self.assertEqual(pf.http_get(f"http://127.0.0.1:{port}/ok", max_bytes=1024), "ok")
            with self.assertRaises(RuntimeError):
                pf.http_get(f"http://127.0.0.1:{port}/big", max_bytes=1024)
            with self.assertRaises(RuntimeError):
                pf.http_get(f"http://127.0.0.1:{port}/redir")
        finally:
            srv.shutdown()
            srv.server_close()

    def test_render_xss_photo_gate_and_handmade(self):
        cfg = self._cfg()
        cfg.site_url = "https://posyfeed.com"
        cfg.reddit_handmade = {"Pottery": 4000}
        now = 1_797_484_226_420 + 6 * 3_600_000
        items = [
            self._item("a", "</noscript></script><script>x=1</script>", 9, category="tech"),
            self._item("m", "Wood clock", 7, source="r/Pottery", category="art", points=5000),
            self._item("badcat", "Old", 8, category="art"),
            self._item("p1", "Launch photo", 8, source="r/robotics", tag="photo", points=120),
            self._item("p2", "Viral launch", 8, source="r/robotics", tag="photo", points=4500),
            self._item("low_ok", "Built a CPU for Doom", 8, source="hn", category="making", points=5, comments=0),
            self._item("low_unvouched", "Unvouched 2pt post", 9, source="hn", category="tech", points=2, comments=0),
            self._item("low_young", "Too fresh 6pt post", 9, source="hn", category="tech", points=6, comments=0, posted=now - 3_600_000),
            self._item("low_hold", "Decent 6pt post", 7, source="hn", category="tech", points=6, comments=0),
            self._item("pool_ok", "Pool gem", 7, source="HN Pool", category="tech", points=5, comments=0),
            self._item("pool_low_sc", "Pool weak", 6, source="HN Pool", category="tech", points=10, comments=0),
            self._item("pool_unvouched", "Pool 2pt", 8, source="HN Pool", category="tech", points=2, comments=0),
            self._item("pool_traction", "Pool traction", 6, source="HN Pool", category="science", points=25, comments=0),
        ]
        html_out = pf.render(items, cfg, now=now)
        self.assertEqual(html_out.count("</script>"), 3)
        self.assertEqual(html_out.count("</noscript>"), 2)
        self.assertIn("\\u003c/script\\u003e", html_out)
        self.assertIn("&lt;/noscript&gt;&lt;/script&gt;&lt;script&gt;x=1&lt;/script&gt;", html_out)
        self.assertIn('<meta name="robots" content="noimageindex">', html_out)
        self.assertIn('<link rel="canonical" href="https://posyfeed.com/">', html_out)
        self.assertIn('<meta property="og:url" content="https://posyfeed.com/">', html_out)
        self.assertIn('<main id="list"><noscript><div class="item"', html_out)
        self.assertIn('<nav id="nav" aria-label="View" hidden>', html_out)
        self.assertIn('<a data-cat="all" href="/" aria-current="page">all</a>', html_out)
        self.assertIn('data-cat="tech"', html_out)
        self.assertIn('removed (1)</a> | <a href="https://github.com/TalalMash/Posyfeed"', html_out)
        for token in ("%%HEAD%%", "%%CATS_ATTR%%", "%%CATS%%", "%%INITIAL%%", "%%INITIAL_REMOVED%%", "%%FOOTER%%", "%%DATA%%"):
            self.assertNotIn(token, html_out)
        script_hashes = pf._script_hashes(html_out)
        self.assertEqual(len(script_hashes), 2)
        self.assertNotIn("script-src 'unsafe-inline'", pf.CSP_PAGE)
        self.assertIn("require-trusted-types-for 'script'", pf.CSP_PAGE)
        for sh in script_hashes:
            self.assertIn(sh, pf.CSP_PAGE)
            self.assertIn(sh, pf.CF_HEADERS)
        data = json.loads(html_out.split('<script type="application/json" id="data">', 1)[1].split("</script>", 1)[0])
        self.assertEqual(data["halfLife"], 14)
        self.assertTrue(data["updated"])
        by_id = {r["id"]: r for r in data["items"]}
        shown = json.dumps(data["items"], separators=(",", ":"))
        removed = json.dumps(data["removed"], separators=(",", ":"))
        self.assertIn('"m"', shown)
        self.assertIn('"category":"making"', shown)
        self.assertNotIn('"badcat"', html_out)
        self.assertIn('"p2"', shown)
        self.assertNotIn('"p1"', shown)
        self.assertIn("photo needs 3000+ upvotes", removed)
        self.assertIn('"low_ok"', shown)
        self.assertEqual(by_id["low_ok"]["score"], 6)
        self.assertIn('"pool_ok"', shown)
        self.assertEqual(by_id["pool_ok"]["score"], 6)
        self.assertIn('"pool_traction"', shown)
        self.assertEqual(by_id["pool_traction"]["score"], 6)
        for hidden in ("low_unvouched", "low_young", "low_hold", "pool_low_sc", "pool_unvouched"):
            self.assertNotIn(f'"{hidden}"', shown)
            self.assertNotIn(f'"{hidden}"', removed)
        # Low-point HN rank cap keeps a score-9 low-HN post below a score-7 vouched post at the same timestamp
        cap_items = [
            self._item("vouched", "Vouched 7", 7, source="hn", category="tech", points=50, comments=10),
            self._item("low9", "Low 9", 9, source="hn", category="tech", points=6, comments=0),
        ]
        cap_data = json.loads(pf.render(cap_items, cfg, now=now).split('<script type="application/json" id="data">', 1)[1].split("</script>", 1)[0])
        self.assertEqual([(r["id"], r["score"]) for r in cap_data["items"]], [("vouched", 7), ("low9", 6)])

        # Category mixing avoids back-to-back repeats while another category remains, and handles single-category feeds
        mix_items = [
            self._item("t1", "Tech 1", 10, category="tech"),
            self._item("t2", "Tech 2", 10, category="tech"),
            self._item("t3", "Tech 3", 10, category="tech"),
            self._item("s1", "Sci 1", 7, category="science"),
            self._item("s2", "Sci 2", 7, category="science"),
        ]
        mix_html = pf.render(mix_items, cfg).split('<main id="list">', 1)[1].split("</main>", 1)[0]
        cats_order = re.findall(r'data-cat="([^"]+)"', mix_html)
        self.assertEqual(cats_order, ["tech", "science", "tech", "science", "tech"])
        single_html = pf.render(mix_items[:2], cfg).split('<main id="list">', 1)[1].split("</main>", 1)[0]
        self.assertEqual(re.findall(r'data-cat="([^"]+)"', single_html), ["tech", "tech"])

        # Same-source and duplicate-source 'also' links are omitted from display while keeping all IDs for seen tracking
        dup_items = [
            self._item("hn_1", "Ruby 4.1 released", 9, source="hn", category="tech", group="g1", commentsUrl="https://news.ycombinator.com/item?id=1"),
            self._item("hn_2", "What's new in Ruby 4.1", 8, source="hn", category="tech", group="g1", commentsUrl="https://news.ycombinator.com/item?id=2"),
            self._item("p_1", "Ruby 4.1 coverage", 7, source="Hackaday", category="tech", group="g1", url="https://hackaday.com/1"),
            self._item("p_2", "Ruby 4.1 follow-up", 6, source="Hackaday", category="tech", group="g1", url="https://hackaday.com/2"),
        ]
        dup_page = pf.render(dup_items, cfg)
        dup_main = dup_page.split('<main id="list">', 1)[1].split("</main>", 1)[0]
        self.assertIn("also on ", dup_main)
        self.assertEqual(dup_main.count(">Hackaday</a>"), 1)
        self.assertNotIn(">HN</a>", dup_main)
        dup_data = json.loads(dup_page.split('<script type="application/json" id="data">', 1)[1].split("</script>", 1)[0])
        dup_json = json.dumps(dup_data["items"])
        for iid in ("hn_1", "hn_2", "p_1", "p_2"):
            self.assertIn(f'"{iid}"', dup_json)

    def test_multilingual_translation_rerank_and_render(self):
        # Language code normalization and injection rejection
        for raw, want in (
            ("ja", "JA"),
            ("jp", "JA"),
            ("de", "DE"),
            ("zh-TW", "ZH"),
            ("zh_CN", "ZH"),
            ("cn", "ZH"),
            ("kr", "KO"),
            ("en", ""),
            ("en-US", ""),
            ("", ""),
            (None, ""),
            ("Japanese", ""),
            ("<script>", ""),
            ("12", ""),
        ):
            self.assertEqual(pf.lang_of(raw), want, repr(raw))

        # Additional non-US timezones and non-UTF-8 feed decoding
        self.assertEqual(pf.parse_date("2026-12-22T21:00:00 JST"), 1_797_940_800_000)
        self.assertEqual(pf.parse_date("2026-12-22T13:00:00 CET"), 1_797_940_800_000)
        self.assertEqual(pf.parse_date("2026-12-22T14:00:00 CEST"), 1_797_940_800_000)
        latin_xml = '<?xml version="1.0" encoding="ISO-8859-1"?><rss><item><title>Größte Dampflok</title></item></rss>'.encode("iso-8859-1")
        self.assertIn("Größte Dampflok", pf._decode_body(latin_xml))
        self.assertIn("Größte Dampflok", pf._decode_body("Größte Dampflok".encode("iso-8859-1"), "iso-8859-1"))
        self.assertEqual(pf._decode_body(b"utf8-ok", "no-such-codec"), "utf8-ok")

        # Ranking translates non-English headlines, strips accidental [LANG] prefix, leaves English verbatim
        stories = [
            pf.make_story("f_ja", "元素分布を映す3次元積層型X線CMOSセンサーを開発", "https://www.riken.jp/press/2026/1/", source="RIKEN"),
            pf.make_story("f_de", "Big Boy 4014 – so funktioniert die größte aktive Dampflok der Welt", "https://www.ingenieur.de/big-boy/", source="Ingenieur.de"),
            pf.make_story("f_en", "Original English Headline", "https://www.mpg.de/en/1", source="Max Planck"),
            pf.make_story("f_en_tld", "English Headline on Foreign TLD", "https://www.repubblica.it/en/1", source="hn"),
        ]

        def mock_ai(prompt):
            return json.dumps([
                {"i": 0, "vibe": "inspiring", "score": 9, "category": "science", "tag": "sensor", "why": "new sensor", "lang": "jp", "title": "[JP] 3D stacked X-ray CMOS sensor maps elemental distribution"},
                {"i": 1, "vibe": "inspiring", "score": 8, "category": "tech", "tag": "trains", "why": "steam locomotive", "lang": "de", "title": "Big Boy 4014: how the largest active steam locomotive works"},
                {"i": 2, "vibe": "inspiring", "score": 8, "category": "science", "tag": "physics", "why": "solid result", "lang": "en", "title": "Should Not Overwrite English"},
                {"i": 3, "vibe": "inspiring", "score": 7, "category": "science", "tag": "nature", "why": "nice", "lang": "it"},
            ])

        ranked = pf.rank_items(stories, ["science", "machines"], ["politics"], mock_ai, 10, 1_797_484_226_420)
        self.assertEqual(ranked[0]["title"], "3D stacked X-ray CMOS sensor maps elemental distribution")
        self.assertEqual(ranked[0]["lang"], "JA")
        self.assertEqual(ranked[0]["origTitle"], "元素分布を映す3次元積層型X線CMOSセンサーを開発")
        self.assertEqual(ranked[1]["title"], "Big Boy 4014: how the largest active steam locomotive works")
        self.assertEqual(ranked[1]["lang"], "DE")
        self.assertEqual(ranked[2]["title"], "Original English Headline")
        self.assertNotIn("lang", ranked[2])
        self.assertNotIn("origTitle", ranked[2])
        self.assertEqual(ranked[3]["title"], "English Headline on Foreign TLD")
        self.assertNotIn("lang", ranked[3])

        # State round-trip and dedupe against origTitle
        st_path = str(self.dir / "items.json")
        st = pf.State(judged={i["id"]: i["ts"] for i in ranked}, items=ranked)
        st.save(st_path)
        loaded = pf.State.load(st_path)
        self.assertEqual(loaded.items[1]["lang"], "DE")
        self.assertEqual(loaded.items[1]["origTitle"], "Big Boy 4014 – so funktioniert die größte aktive Dampflok der Welt")
        dup_de = pf.make_story("f_de_dup", "Big Boy 4014 – so funktioniert die größte aktive Dampflok der Welt", "https://mirror.example/big-boy", source="Ingenieur.de")
        self.assertEqual(pf.dedupe([dup_de], loaded), [])

        # Rerank feeds origTitle back to the model and preserves translated title + lang
        seen_prompts = []

        def rerank_cmd(prompt):
            seen_prompts.append(prompt)
            if "VERY SAME" in prompt:
                return "[]"
            arr = json.loads(prompt.split("Headlines:\n", 1)[1])
            out = []
            for r in arr:
                if "Dampflok" in r["title"]:
                    out.append({"i": r["i"], "vibe": "inspiring", "score": 9, "category": "tech", "tag": "trains", "why": "updated", "lang": "de", "title": "How Big Boy 4014 works"})
                elif "CMOS" in r["title"]:
                    out.append({"i": r["i"], "vibe": "neutral", "score": 3, "category": "science", "tag": "sensor", "why": "narrow", "lang": "ja", "title": "3D stacked X-ray CMOS sensor"})
                else:
                    out.append({"i": r["i"], "vibe": "inspiring", "score": 8, "category": "science", "tag": "physics", "why": "ok"})
            return json.dumps(out)

        cfg = self._cfg()
        cfg.state = st_path
        cfg.output = str(self.dir / "index.html")
        orig_make_ai = pf.make_ai_runner
        pf.make_ai_runner = lambda _cfg: rerank_cmd
        try:
            pf.rerank(cfg)
        finally:
            pf.make_ai_runner = orig_make_ai
        self.assertTrue(any("Dampflok" in p and "CMOSセンサー" in p for p in seen_prompts))
        after = pf.State.load(st_path)
        by_id = {i["id"]: i for i in after.items}
        self.assertEqual((by_id["f_de"]["title"], by_id["f_de"]["lang"]), ("How Big Boy 4014 works", "DE"))
        self.assertEqual((by_id["f_ja"]["title"], by_id["f_ja"]["lang"], by_id["f_ja"]["score"]), ("3D stacked X-ray CMOS sensor", "JA", 3))
        self.assertNotIn("lang", by_id["f_en"])

        # Rendered HTML: [LANG] muted tag + Google Translate link for non-English (shown & removed), clean for English
        html_out = Path(cfg.output).read_text(encoding="utf-8")
        self.assertIn('<span class="dom"> (ingenieur.de)</span><span class="lang"> [DE]</span>', html_out)
        self.assertIn("https://translate.google.com/translate?sl=auto&amp;tl=en&amp;hl=en&amp;u=https%3A%2F%2Fwww.ingenieur.de%2Fbig-boy%2F", html_out)
        self.assertIn('>translate</a>', html_out)
        self.assertIn('<span class="dom"> (riken.jp)</span><span class="lang"> [JA]</span>', html_out)
        self.assertIn('"lang":"DE"', html_out)
        self.assertIn('"lang":"JA"', html_out)
        self.assertNotIn("translate.google.com/translate?sl=auto&amp;tl=en&amp;hl=en&amp;u=https%3A%2F%2Fwww.mpg.de", html_out)
        self.assertEqual(pf.translate_url("javascript:alert(1)"), "")

        # Defaults include HN Pool and the verified international feeds
        defaults_cfg = pf.Config.with_overrides("{}")
        self.assertEqual(len(defaults_cfg.feeds), 54)
        for name in ("HN Pool", "EEVblog", "CNX Software", "Ahead of AI", "Netflix TechBlog", "Cloudflare Engineering", "Chips and Cheese", "ESA", "Max Planck", "ETH Zurich", "Fraunhofer", "Science Japan", "RIKEN", "Make: Japan", "Qiita Electronics", "Zenn", "MONOist", "Heise Make", "Ingenieur.de", "Spektrum", "Scinexx", "MakerPRO", "QbitAI", "EE Times Taiwan"):
            self.assertIn(name, defaults_cfg.feeds)
        self.assertEqual(defaults_cfg.feeds["ESA"], "https://www.esa.int/rssfeed/Our_Activities/Space_Science")

    def test_hn_algolia_bisection_dead_pruning_and_pool_priority(self):
        cfg = self._cfg()
        now = 1_800_000_000_000
        seen_urls = []

        def fake_get(url):
            seen_urls.append(url)
            if "points%3E%3D5%2Cpoints%3C25" in url:
                m = re.search(r"created_at_i%3E(\d+)%2Ccreated_at_i%3C%3D(\d+)", url)
                a, b = int(m[1]), int(m[2])
                if b - a > 4 * 86_400:
                    return json.dumps({"nbHits": 1500, "hits": [{"objectID": "1", "title": "Trunc", "url": "https://e.com/1", "created_at_i": a + 10, "points": 6, "num_comments": 0}]})
                oid = "101" if a < (now // 1000) - 4 * 86_400 else "102"
                return json.dumps({"nbHits": 1, "hits": [{"objectID": oid, "title": f"Low {oid}", "url": f"https://e.com/{oid}", "created_at_i": a + 10, "points": 6, "num_comments": 0}]})
            if "points%3E%3D25" in url:
                return json.dumps({"nbHits": 1, "hits": [{"objectID": "200", "title": "High 200", "url": "https://e.com/200", "created_at_i": now // 1000 - 100, "points": 40, "num_comments": 5}]})
            return json.dumps({"nbHits": 0, "hits": []})

        orig_get = pf.http_get
        pf.http_get = fake_get
        try:
            got = pf.scrape_hn_algolia(cfg, now)
        finally:
            pf.http_get = orig_get
        self.assertEqual(sorted(s["id"] for s in got), ["hn_101", "hn_102", "hn_200"])
        self.assertEqual(sum(1 for u in seen_urls if "points%3E%3D5%2Cpoints%3C25" in u), 3)

        # run_once: drops confirmed-dead HN/Pool stories, updates surviving suspects, prefers HN Pool over hn on tie, and fails safe on Algolia errors
        st_path = str(self.dir / "items.json")
        out_path = str(self.dir / "index.html")
        t_now = pf.now_ms()
        old = t_now - 5 * 3_600_000
        young = t_now - 30 * 60_000
        st = pf.State(
            judged={"hn_10": old, "hn_11": old, "hn_12": old},
            items=[
                self._item("hn_10", "Dead story", 8, source="hn", category="tech", points=6, comments=0, ts=old, posted=old, commentsUrl="https://news.ycombinator.com/item?id=10"),
                self._item("hn_11", "Downvoted story", 8, source="hn", category="tech", points=6, comments=0, ts=old, posted=old, commentsUrl="https://news.ycombinator.com/item?id=11"),
                self._item("hn_12", "Dead pool story", 7, source="HN Pool", category="tech", points=8, comments=0, ts=old, posted=old, commentsUrl="https://news.ycombinator.com/item?id=12"),
            ],
        )
        st.save(st_path)
        cfg2 = self._cfg()
        cfg2.state, cfg2.output = st_path, out_path
        scraped = [
            pf.make_story("hn_20", "Shared low item", "https://e.com/20", "https://news.ycombinator.com/item?id=20", "hn", old, 6, 0),
            pf.make_story("hn_20", "Shared low item", "https://e.com/20", "https://news.ycombinator.com/item?id=20", "HN Pool", old, 7, 1),
            pf.make_story("hn_21", "Too young low item", "https://e.com/21", "https://news.ycombinator.com/item?id=21", "HN Pool", young, 8, 0),
            pf.make_story("hn_22", "Unvouched pool item", "https://e.com/22", "https://news.ycombinator.com/item?id=22", "HN Pool", old, 3, 0),
        ]

        def fake_verify_get(url):
            self.assertIn("story_10", url)
            self.assertIn("story_11", url)
            self.assertIn("story_12", url)
            return json.dumps({"hits": [{"objectID": "11", "title": "Downvoted story", "url": "https://e.com", "created_at_i": old // 1000, "points": 3, "num_comments": 0}]})

        def fake_ai(prompt):
            if "VERY SAME" in prompt:
                return "[]"
            arr = json.loads(prompt.split("Headlines:\n", 1)[1])
            return json.dumps([{"i": r["i"], "vibe": "inspiring", "score": 7, "category": "tech", "tag": "dev", "why": "good"} for r in arr])

        orig_scrape, orig_ai, orig_get = pf.scrape_all, pf.make_ai_runner, pf.http_get
        pf.scrape_all = lambda _c: [dict(s) for s in scraped]
        pf.make_ai_runner = lambda _c: fake_ai
        pf.http_get = fake_verify_get
        try:
            pf.run_once(cfg2, None)
        finally:
            pf.scrape_all, pf.make_ai_runner, pf.http_get = orig_scrape, orig_ai, orig_get
        after = pf.State.load(st_path)
        by_id = {i["id"]: i for i in after.items}
        self.assertNotIn("hn_10", by_id)
        self.assertNotIn("hn_12", by_id)
        self.assertIn("hn_10", after.judged)
        self.assertEqual(by_id["hn_11"]["points"], 3)
        self.assertEqual((by_id["hn_20"]["source"], by_id["hn_20"]["points"]), ("HN Pool", 7))
        self.assertNotIn("hn_21", after.judged)
        self.assertNotIn("hn_22", after.judged)
        # Verify dead-check fails safe on HTTP error without dropping live items
        pf.http_get = lambda _u: (_ for _ in ()).throw(RuntimeError("offline"))
        try:
            alive, checked = pf.verify_hn_items([by_id["hn_20"]])
        finally:
            pf.http_get = orig_get
        self.assertEqual((alive, checked), ({}, set()))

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
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/favicon.ico") as r:
                self.assertEqual(r.headers.get("Content-Type"), "image/x-icon")
                self.assertTrue(r.read().startswith(b"\x00\x00\x01\x00"))
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/favicon.png") as r:
                self.assertTrue(r.read().startswith(b"\x89PNG"))
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/favicon.svg")
            self.assertEqual(ctx.exception.code, 404)
            ctx.exception.close()
            code, hdrs, _ = pf.handle_http_request("GET", "/", {}, b"x")
            self.assertEqual((code, hdrs.get("X-Robots-Tag"), hdrs.get("Cross-Origin-Opener-Policy")), (200, "noimageindex", "same-origin"))
            self.assertIn("X-Robots-Tag: noimageindex", pf.CF_HEADERS)
            self.assertIn("Cross-Origin-Opener-Policy: same-origin", pf.CF_HEADERS)
            self.assertIn("require-trusted-types-for 'script'", pf.CF_HEADERS)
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
        session_calls = [0]

        class MockCF(BaseHTTPRequestHandler):
            def _reply(self, payload, status=200):
                length = int(self.headers.get("Content-Length", "0"))
                body = self.rfile.read(length).decode("utf-8", errors="replace") if length else ""
                seen.append((self.command, self.path, self.headers.get("Authorization"), body))
                raw = json.dumps(payload).encode()
                self.send_response(status)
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
                if self.path.endswith("/assets-upload-session"):
                    session_calls[0] += 1
                    length = int(self.headers.get("Content-Length", "0"))
                    raw = self.rfile.read(length).decode("utf-8", errors="replace")
                    seen.append((self.command, self.path, self.headers.get("Authorization"), raw))
                    manifest = json.loads(raw)["manifest"]
                    buckets = [sorted({v["hash"] for v in manifest.values()})] if session_calls[0] == 1 else []
                    jwt = "UPLOAD_JWT" if buckets else "DEDUP_COMPLETION_JWT"
                    resp = json.dumps({"success": True, "result": {"jwt": jwt, "buckets": buckets}}).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(resp)))
                    self.end_headers()
                    self.wfile.write(resp)
                elif self.path.endswith("/workers/assets/upload?base64=true"):
                    self._reply({"success": True, "result": {"jwt": "COMPLETION_JWT"}}, status=201)
                else:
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
            # GET /accounts, GET /scripts, POST session, POST upload, PUT script, POST subdomain
            self.assertEqual(len(seen), 6)
            self.assertEqual(seen[3][2], "Bearer UPLOAD_JWT")
            self.assertIn(pf.base64.b64encode(b"<html>one").decode(), seen[3][3])
            self.assertIn('"COMPLETION_JWT"', seen[4][3])
            self.assertNotIn("main_module", seen[4][3])
            # Second publish when Cloudflare already has all hashes (buckets=[]) skips upload
            page.write_text("<html>two", encoding="utf-8")
            self.assertTrue(pub.publish(str(page)))
            self.assertEqual(len(seen), 8)
            self.assertIn('"DEDUP_COMPLETION_JWT"', seen[7][3])
        finally:
            srv.shutdown()
            srv.server_close()


if __name__ == "__main__":
    unittest.main()
