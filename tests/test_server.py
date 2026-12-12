"""Unit tests for the parts of the TubeHaus server that don't need the network.

    python3 -m unittest discover -s tests
"""
import base64
import importlib.util
import json
import os
import pathlib
import platform
import re
import shutil
import tempfile
import threading
import time
import unittest
import urllib.error

STATE = tempfile.mkdtemp(prefix="tubehaus-test-")
os.environ.update(HT_STATE=STATE, HT_YT_PROXY="", HT_WARP_ROTATE="0")
spec = importlib.util.spec_from_file_location(
    "tubehaus_server", pathlib.Path(__file__).resolve().parent.parent / "server" / "tubehaus_server.py")
ts = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ts)


class BotDetection(unittest.TestCase):
    def test_bot_wall(self):
        d = {"playabilityStatus": {"status": "LOGIN_REQUIRED",
                                   "reason": "Sign in to confirm you're not a bot"}}
        self.assertTrue(ts.yt_blocked(d))

    def test_login_required_without_reason_is_the_bot_wall(self):
        self.assertTrue(ts.yt_blocked({"playabilityStatus": {"status": "LOGIN_REQUIRED"}}))

    def test_age_gate_is_not_a_bot_wall(self):
        d = {"playabilityStatus": {"status": "LOGIN_REQUIRED",
                                   "reason": "Sign in to confirm your age"}}
        self.assertFalse(ts.yt_blocked(d))

    def test_unavailable_video_is_not_a_bot_wall(self):
        self.assertFalse(ts.yt_blocked({"playabilityStatus": {"status": "ERROR", "reason": "Video unavailable"}}))

    def test_html_body(self):
        self.assertTrue(ts.yt_blocked(body="Sign in to confirm you’re not a bot".encode()))
        self.assertFalse(ts.yt_blocked(body=b"<html>ok</html>"))


class AgeGateAndSabrFallback(unittest.TestCase):
    def test_age_gate_matches_the_word_only(self):
        self.assertTrue(ts.age_gated("Sign in to confirm your age"))
        self.assertTrue(ts.age_gated("This video is age-restricted"))
        for r in ("Please reload the page", "An error message", "Data usage", None, ""):
            self.assertFalse(ts.age_gated(r), r)

    def test_cut_off_stream_switches_the_video_to_sabr(self):
        url = "https://rr1---sn-x.googlevideo.com/videoplayback?id=o-abc&itag=140"
        ts.gv_remember("IltsOcCj1Ak", "VISIONOS", [{"url": url}])
        ts.vid_cache["/api/v1/videos/IltsOcCj1Ak"] = (time.time(), 200, b"{}")
        ts.vid_cache["/api/v1/videos/IltsOcCj1Ak?hl=en"] = (time.time(), 200, b"{}")
        ts.vid_cache["/api/v1/videos/jNQXAC9IVRw"] = (time.time(), 200, b"{}")
        self.assertIsNone(ts.gv_cut_off(url, "bytes=0-"))           # refused from the start: an expired URL
        self.assertFalse(ts.sabr_preferred("IltsOcCj1Ak"))
        self.assertIsNone(ts.gv_cut_off(url.replace("o-abc", "o-zzz"), "bytes=500-"))   # not one we gave out
        self.assertEqual(ts.gv_cut_off(url, "bytes=1400000-"), "IltsOcCj1Ak")
        self.assertTrue(ts.sabr_preferred("IltsOcCj1Ak"))
        self.assertNotIn("/api/v1/videos/IltsOcCj1Ak", ts.vid_cache)
        self.assertNotIn("/api/v1/videos/IltsOcCj1Ak?hl=en", ts.vid_cache)
        self.assertIn("/api/v1/videos/jNQXAC9IVRw", ts.vid_cache)
        ts._sabr_prefer["IltsOcCj1Ak"] = time.time() - 1             # expires
        self.assertFalse(ts.sabr_preferred("IltsOcCj1Ak"))

    def test_sabr_streams_are_not_switched(self):
        url = "https://rr1---sn-x.googlevideo.com/videoplayback?id=o-sabr"
        ts.gv_remember("GCvt9C4FLgA", "WEB_SABR", [{"url": url}])
        self.assertIsNone(ts.gv_cut_off(url, "bytes=9-"))


class Loudness(unittest.TestCase):
    def test_perceptual_over_target(self):
        d = {"playerConfig": {"audioConfig": {"perceptualLoudnessDb": -13.01, "loudnessTargetLkfs": -14}}}
        self.assertAlmostEqual(ts.eng_loudness(d), 0.99)

    def test_quiet_video_is_negative(self):
        d = {"playerConfig": {"audioConfig": {"perceptualLoudnessDb": -23.67}}}
        self.assertAlmostEqual(ts.eng_loudness(d), -9.67)

    def test_format_loudness_and_fallback_answer(self):
        web = {"streamingData": {"adaptiveFormats": [{"mimeType": "video/mp4"}, {"mimeType": "audio/mp4", "loudnessDb": 2.5}]}}
        self.assertEqual(ts.eng_loudness({}, web), 2.5)
        self.assertIsNone(ts.eng_loudness({}, None))


class LiveWindow(unittest.TestCase):
    def playlist(self, last):
        lines = ["#EXTM3U", "#EXT-X-MEDIA-SEQUENCE:%d" % (last - 2)]
        for sq in range(last - 2, last + 1):
            lines += ["#EXTINF:1.0,", "https://rr1.googlevideo.com/videoplayback/sq/%d/goap/x" % sq]
        return "\n".join(lines) + "\n"

    def decode(self, line):
        b64 = line[len(ts.LIVE_BASE):-len(".ts")]
        return base64.urlsafe_b64decode(b64 + "=" * (-len(b64) % 4)).decode()

    def test_window_is_rebuilt_ending_at_the_newest_segment(self):
        out = ts.live_window(self.playlist(500))
        segs = [l for l in out.splitlines() if l.startswith(ts.LIVE_BASE)]
        self.assertEqual(len(segs), ts.LIVE_WINDOW)
        first = 500 - ts.LIVE_WINDOW + 1
        self.assertIn("#EXT-X-MEDIA-SEQUENCE:%d" % first, out)
        self.assertEqual([ts._sq(self.decode(s)) for s in segs], list(range(first, 501)))

    def test_window_never_goes_below_zero(self):
        out = ts.live_window(self.playlist(5))
        self.assertIn("#EXT-X-MEDIA-SEQUENCE:0", out)
        self.assertEqual(sum(1 for l in out.splitlines() if l.startswith(ts.LIVE_BASE)), 6)

    def test_playlist_without_sq_is_only_proxied(self):
        text = "#EXTM3U\n#EXTINF:1.0,\nhttps://example.com/seg1.ts\n"
        out = ts.live_window(text)
        seg = [l for l in out.splitlines() if l.startswith(ts.LIVE_BASE)]
        self.assertEqual([self.decode(s) for s in seg], ["https://example.com/seg1.ts"])


class TransportStream(unittest.TestCase):
    @staticmethod
    def packet(pts):
        b = bytes([0x21 | ((pts >> 29) & 0x0E), (pts >> 22) & 0xFF, 0x01 | ((pts >> 14) & 0xFE),
                   (pts >> 7) & 0xFF, 0x01 | ((pts << 1) & 0xFE)])
        pes = b"\x00\x00\x01\xe0\x00\x00\x80\x80\x05" + b
        pk = bytes([0x47, 0x40, 0x100 >> 8 & 0x1F, 0x10]) + pes
        return pk + b"\xff" * (188 - len(pk))

    def test_first_video_pts(self):
        for pts in (0, 90000, 2**32 + 12345):
            self.assertEqual(ts.ts_first_pts(self.packet(pts)), pts)

    def test_no_video_packet(self):
        self.assertIsNone(ts.ts_first_pts(b"\x47" + b"\x00" * 187))


class Subtitles(unittest.TestCase):
    def test_vtt_cues(self):
        vtt = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\nHello\nworld\n\n00:00:03.000 --> 00:00:04.000\nBye\n"
        self.assertEqual(ts._vtt_cues(vtt), [("00:00:01.000 --> 00:00:02.000", ["Hello", "world"]),
                                             ("00:00:03.000 --> 00:00:04.000", ["Bye"])])

    def test_subtitle_cache_path_cannot_escape(self):
        for vid, tl in (("../../etc/x", "en"), ("jNQXAC9IVRw", "../../x"), ("jNQXAC9IVRw", "en/../..")):
            with self.assertRaises(ValueError):
                ts.sub_vtt(vid, tl)

    def test_cc_time(self):
        self.assertAlmostEqual(ts._cc_time("01:02:03.500"), 3723.5)


class Library(unittest.TestCase):
    def setUp(self):
        if os.path.exists(ts.YTLIB):
            os.remove(ts.YTLIB)

    def test_resume_position_and_history(self):
        meta = {"id": "jNQXAC9IVRw", "title": "Me at the zoo", "author": "jawed", "len": 19}
        code, _ = ts.ytlib_post("/api/p/yt/pos", {"id": "jNQXAC9IVRw", "t": 7, "len": 19, "meta": meta})
        self.assertEqual(code, 200)
        self.assertEqual(ts.ytlib_query("/api/p/yt/pos", {"ids": "jNQXAC9IVRw"}), {"jNQXAC9IVRw": [7, 19]})
        hist = ts.ytlib_query("/api/p/yt/hist", {})
        self.assertEqual(hist["total"], 1)
        self.assertEqual(hist["items"][0]["title"], "Me at the zoo")

    def test_bad_ids_are_rejected(self):
        self.assertEqual(ts.ytlib_post("/api/p/yt/pos", {"id": "../../etc", "t": 1})[0], 400)
        self.assertEqual(ts.ytlib_post("/api/p/yt/sub", {"id": "not-a-channel", "on": True})[0], 400)
        self.assertEqual(ts.ytlib_query("/api/p/yt/pos", {"ids": "bad,also bad"}), {})

    def test_app_playlists_keep_their_id_and_reorder(self):
        pid = "HP" + "1" * 16
        code, r = ts.ytlib_post("/api/p/yt/pl/new", {"title": "Mix", "id": pid, "video": {"id": "aaaaaaaaaaa"}})
        self.assertEqual((code, r["id"]), (200, pid))
        code, r = ts.ytlib_post("/api/p/yt/pl/new", {"title": "Again", "id": pid})    # taken: the server picks one
        self.assertNotEqual(r["id"], pid)
        ts.ytlib_post("/api/p/yt/list", {"list": pid, "on": True, "video": {"id": "bbbbbbbbbbb"}})
        ts.ytlib_post("/api/p/yt/list", {"list": pid, "on": True, "video": {"id": "ccccccccccc"}})
        self.assertEqual(ts.ytlib_post("/api/p/yt/pl/move", {"id": pid, "from": 2, "to": 0})[0], 200)
        self.assertEqual(ts.ytlib_query("/api/p/yt/pl", {"id": pid})["items"][0]["id"], "ccccccccccc")
        self.assertEqual(ts.ytlib_post("/api/p/yt/pl/move", {"id": pid, "from": 9, "to": 0})[0], 400)

    def test_history_search_and_delete(self):
        for vid, title in (("aaaaaaaaaaa", "Cooking pasta"), ("bbbbbbbbbbb", "Live news")):
            ts.ytlib_post("/api/p/yt/pos", {"id": vid, "t": 1, "len": 60, "meta": {"id": vid, "title": title}})
        self.assertEqual(ts.ytlib_query("/api/p/yt/hist", {"q": "pasta"})["total"], 1)
        ts.ytlib_post("/api/p/yt/hist/del", {"id": "aaaaaaaaaaa"})
        self.assertEqual([x["id"] for x in ts.ytlib_query("/api/p/yt/hist", {})["items"]], ["bbbbbbbbbbb"])

    def test_resume_points_clear_without_the_history(self):
        for vid in ("aaaaaaaaaaa", "bbbbbbbbbbb", "ccccccccccc"):
            ts.ytlib_post("/api/p/yt/pos", {"id": vid, "t": 90, "len": 600, "meta": {"id": vid, "title": vid}})
        ids = "aaaaaaaaaaa,bbbbbbbbbbb,ccccccccccc"
        self.assertEqual(ts.ytlib_post("/api/p/yt/pos/del", {"ids": ["aaaaaaaaaaa"]})[0], 200)
        self.assertEqual(sorted(ts.ytlib_query("/api/p/yt/pos", {"ids": ids})), ["bbbbbbbbbbb", "ccccccccccc"])
        self.assertEqual(ts.ytlib_post("/api/p/yt/pos/del", {"ids": "aaaaaaaaaaa"})[0], 400)
        ts.ytlib_post("/api/p/yt/pos/del", {"all": True})
        self.assertEqual(ts.ytlib_query("/api/p/yt/pos", {"ids": ids}), {})
        self.assertEqual(ts.ytlib_query("/api/p/yt/hist", {})["total"], 3)


    def test_music_state(self):
        song = {"id": "aaaaaaaaaaa", "title": "Song", "artist": "Band", "len": 200}
        self.assertEqual(ts.ytlib_post("/api/p/yt/mstate", {"k": "recent", "item": song})[0], 200)
        ts.ytlib_post("/api/p/yt/mstate", {"k": "recent", "item": dict(song, id="bbbbbbbbbbb")})
        ts.ytlib_post("/api/p/yt/mstate", {"k": "recent", "item": song})          # played again: first again
        ts.ytlib_post("/api/p/yt/mstate", {"k": "searches", "item": {"id": "iu blueming"}})
        m = ts.ytlib_query("/api/p/yt/mstate", {})
        self.assertEqual([x["id"] for x in m["recent"]], ["aaaaaaaaaaa", "bbbbbbbbbbb"])
        self.assertEqual(m["searches"], [{"id": "iu blueming"}])
        ts.ytlib_post("/api/p/yt/mstate", {"k": "recent", "drop": "aaaaaaaaaaa"})
        # a device's whole lists: the server's stay first
        ts.ytlib_post("/api/p/yt/mstate", {"lists": {"recent": [{"id": "ccccccccccc"}, {"id": "bbbbbbbbbbb"}]}})
        self.assertEqual([x["id"] for x in ts.ytlib_query("/api/p/yt/mstate", {})["recent"]], ["bbbbbbbbbbb", "ccccccccccc"])
        self.assertEqual(ts.ytlib_post("/api/p/yt/mstate", {"k": "recent", "item": {"id": "../x"}})[0], 400)
        self.assertEqual(ts.ytlib_post("/api/p/yt/mstate", {"k": "nope", "item": song})[0], 400)

class ShortsRecommender(unittest.TestCase):
    CAT, DOG = "UC" + "c" * 22, "UC" + "d" * 22

    def setUp(self):
        if os.path.exists(ts.SHORTS):
            os.remove(ts.SHORTS)

    def watch(self, vid, ch, watched, length=30, **kw):
        body = {"id": vid, "authorId": ch, "author": ch[-1], "title": kw.pop("title", ""), "watched": watched, "len": length}
        body.update(kw)
        return ts.shorts_signal(body)

    def test_engagement_order(self):
        e = ts._sh_engagement
        self.assertLess(e(1, 30), 0)                      # swiped away
        self.assertLess(e(10, 30), e(30, 30))             # partial < full
        self.assertLess(e(30, 30), e(90, 30))             # watched < looped
        self.assertLess(e(30, 30), e(30, 30, liked=True))
        self.assertLess(e(30, 30, disliked=True), e(1, 30))

    def test_tokens(self):
        t = ts._sh_tokens("Funny cat #CatsOfInstagram #shorts", ["Cat", "kitten", "viral"], "Pets & Animals")
        self.assertEqual(t, ["cat", "kitten", "catsofinstagram", "genre:pets & animals"])

    def test_signals_build_channel_and_keyword_taste(self):
        self.watch("aaaaaaaaaaa", self.CAT, 60, keywords=["cat"])
        self.watch("bbbbbbbbbbb", self.DOG, 1, keywords=["dog"])
        d = ts._sh_load()
        self.assertGreater(d["ch"][self.CAT], 0)
        self.assertLess(d["ch"][self.DOG], 0)
        self.assertGreater(d["kw"]["cat"], 0)
        self.assertIn("aaaaaaaaaaa", d["seen"])
        self.assertEqual(self.watch("../etc/pass", self.CAT, 1)[0], 400)

    def test_ranking_prefers_taste_skips_seen_and_diversifies(self):
        import random
        for i, vid in enumerate(("aaaaaaaaaaa", "aaaaaaaaaab")):
            self.watch(vid, self.CAT, 90, liked=True)
        for vid in ("ddddddddddd", "dddddddddde", "ddddddddddf"):
            self.watch(vid, self.DOG, 0.5, disliked=True)
        d = ts._sh_load()
        items = [{"id": "c%010d" % i, "title": "", "authorId": self.CAT, "views": 10, "src": "kw"} for i in range(5)]
        items += [{"id": "d%010d" % i, "title": "", "authorId": self.DOG, "views": 10**7, "src": "kw"} for i in range(5)]
        items += [{"id": "aaaaaaaaaaa", "title": "", "authorId": self.CAT, "views": 1, "src": "kw"}]
        out = ts.shorts_rank(d, items, 5, rnd=random.Random(1))
        ids = [v["id"] for v in out]
        self.assertNotIn("aaaaaaaaaaa", ids)                               # already seen
        self.assertTrue(all(v["authorId"] != self.DOG for v in out))       # swiped away + disliked
        self.assertLessEqual(sum(v["authorId"] == self.CAT for v in out), 2)  # at most 2 per channel

    def test_reset(self):
        self.watch("aaaaaaaaaaa", self.CAT, 60)
        ts.shorts_reset()
        self.assertEqual(ts._sh_load()["ch"], {})


class ImportExport(unittest.TestCase):
    A, B = "UC" + "a" * 22, "UC" + "b" * 22

    def setUp(self):
        for f in (ts.YTLIB, ts.SHORTS):
            if os.path.exists(f):
                os.remove(f)
        ts._yt_import_fill = lambda *a: None          # no network in tests

    def parse(self, text, name=""):
        return ts.ytlib_parse_import(text, name)

    def test_takeout_csv(self):
        p = self.parse("﻿Channel Id,Channel Url,Channel Title\n"
                       f"{self.A},http://www.youtube.com/channel/{self.A},Cat Channel\n"
                       f"{self.B},http://www.youtube.com/channel/{self.B},\"Dogs, Inc\"\n")
        self.assertEqual(p["format"], "csv")
        self.assertEqual(p["subs"][self.A]["name"], "Cat Channel")
        self.assertEqual(p["subs"][self.B]["name"], "Dogs, Inc")

    def test_invidious_export(self):
        import json
        p = self.parse(json.dumps({"subscriptions": [self.A, self.B], "watch_history": ["jNQXAC9IVRw"],
                                   "playlists": [{"title": "Mix", "videos": ["jNQXAC9IVRw", "bad"]}]}))
        self.assertEqual(p["format"], "invidious")
        self.assertEqual(set(p["subs"]), {self.A, self.B})
        self.assertEqual([h["id"] for h in p["hist"]], ["jNQXAC9IVRw"])
        self.assertEqual([x["id"] for x in p["playlists"][0]["items"]], ["jNQXAC9IVRw"])

    def test_newpipe(self):
        import json
        p = self.parse(json.dumps({"app_version": "0.27", "subscriptions": [
            {"service_id": 0, "url": f"https://www.youtube.com/channel/{self.A}", "name": "Cat Channel"},
            {"service_id": 1, "url": "https://soundcloud.com/x", "name": "Not YouTube"}]}))
        self.assertEqual(p["format"], "newpipe")
        self.assertEqual(p["subs"], {self.A: {"name": "Cat Channel", "thumb": ""}})

    def test_freetube_profiles(self):
        import json
        lines = [json.dumps({"name": "All Channels", "subscriptions": [{"id": self.A, "name": "Cat", "thumbnail": "t"}]}),
                 json.dumps({"name": "Music", "subscriptions": [{"id": self.B, "name": "Dog", "thumbnail": ""}]})]
        p = self.parse("\n".join(lines))
        self.assertEqual(p["format"], "freetube")
        self.assertEqual(set(p["subs"]), {self.A, self.B})

    def test_freetube_playlists(self):
        import json
        v = {"videoId": "dQw4w9WgXcQ", "title": "Never", "author": "Rick", "authorId": self.A,
             "lengthSeconds": 213, "timeAdded": 1700000000000, "published": 1256000000000}
        lines = [json.dumps({"playlistName": "Favorites", "videos": [v], "_id": "f"}),
                 json.dumps({"playlistName": "Empty", "videos": [], "_id": "e"}),
                 json.dumps({"$deleted": True, "_id": "x"})]
        p = self.parse("\n".join(lines) + "\n")
        self.assertEqual(p["format"], "freetube")
        self.assertEqual([pl["title"] for pl in p["playlists"]], ["Favorites", "Empty"])
        it = p["playlists"][0]["items"][0]
        self.assertEqual((it["id"], it["at"], it["published"], it["authorId"]), ("dQw4w9WgXcQ", 1700000000, 1256000000, self.A))
        # one playlist alone is one line without a newline; before 0.20 the file was a JSON array
        self.assertEqual(self.parse(lines[0])["playlists"][0]["title"], "Favorites")
        self.assertEqual(self.parse("[" + lines[0] + "]")["playlists"][0]["title"], "Favorites")

    def test_freetube_history(self):
        import json
        lines = [json.dumps({"videoId": "dQw4w9WgXcQ", "title": "Never", "timeWatched": 1700000000000, "_id": "a"}),
                 json.dumps({"videoId": "9bZkp7q19f0", "title": "Gangnam", "timeWatched": 1700000500000, "_id": "b"})]
        p = self.parse("\n".join(lines))
        self.assertEqual(p["format"], "freetube")
        self.assertEqual([h["id"] for h in p["hist"]], ["9bZkp7q19f0", "dQw4w9WgXcQ"])
        self.assertEqual(p["hist"][0]["at"], 1700000500)

    def test_takeout_history_html(self):
        cell = ('<div class="content-cell mdl-cell mdl-cell--6-col mdl-typography--body-1">Watched'
                '<a href="https://www.youtube.com/watch?v={v}">{t}</a><br>{c}2024. 1. 2.<br></div>')
        ch = f'<a href="https://www.youtube.com/channel/{self.A}">Rick &amp; Co</a><br>'
        p = self.parse("<html><body>" + cell.format(v="dQw4w9WgXcQ", t="Never &amp; Gonna", c=ch)
                       + cell.format(v="9bZkp7q19f0", t="Gangnam", c="") + "</body></html>")
        self.assertEqual(p["format"], "takeout-history")
        self.assertEqual([(h["id"], h["title"], h["author"]) for h in p["hist"]],
                         [("dQw4w9WgXcQ", "Never & Gonna", "Rick & Co"), ("9bZkp7q19f0", "Gangnam", "")])
        self.assertGreater(p["hist"][0]["at"], p["hist"][1]["at"])

    def test_takeout_playlists(self):
        new = "Video ID,Playlist Video Creation Timestamp\ndQw4w9WgXcQ,2024-01-02T03:04:05+00:00\n"
        p = self.parse(new, "Cats-videos.csv")
        self.assertEqual(p["format"], "takeout-playlist")
        self.assertEqual(p["playlists"][0]["title"], "Cats")
        self.assertEqual(p["playlists"][0]["items"][0]["at"], 1704164645)
        self.assertEqual(len(self.parse(new, "좋아요 표시한 동영상-동영상.csv")["likes"]), 1)
        self.assertEqual(len(self.parse(new, "Watch later-videos.csv")["wl"]), 1)
        old = ("Playlist Id,Channel Id,Time Created,Time Updated,Title,Description,Visibility\n"
               "PLabc,UCx,2020-01-01 00:00:00 UTC,2020-01-01 00:00:00 UTC,Road trip,,Private\n\n"
               "Video Id,Time Added\ndQw4w9WgXcQ,2020-07-15 12:34:56 UTC\n")
        p = self.parse(old, "whatever.csv")
        self.assertEqual(p["playlists"][0]["title"], "Road trip")
        self.assertEqual(p["playlists"][0]["items"][0]["at"], 1594816496)

    def test_opml(self):
        p = self.parse('<?xml version="1.0"?><opml version="1.1"><body><outline text="YouTube">'
                       f'<outline text="Cats &amp; Co" title="Cats &amp; Co" type="rss" '
                       f'xmlUrl="https://www.youtube.com/feeds/videos.xml?channel_id={self.A}"/></outline></body></opml>')
        self.assertEqual(p["format"], "opml")
        self.assertEqual(p["subs"][self.A]["name"], "Cats & Co")

    def test_takeout_watch_history(self):
        import json
        p = self.parse(json.dumps([{"header": "YouTube", "title": "Watched Me at the zoo",
                                    "titleUrl": "https://www.youtube.com/watch?v=jNQXAC9IVRw",
                                    "subtitles": [{"name": "jawed", "url": f"https://www.youtube.com/channel/{self.A}"}],
                                    "time": "2024-05-01T10:00:00.000Z"}]))
        self.assertEqual(p["format"], "takeout-history")
        h = p["hist"][0]
        self.assertEqual((h["id"], h["title"], h["author"], h["authorId"]), ("jNQXAC9IVRw", "Me at the zoo", "jawed", self.A))
        self.assertGreater(h["at"], 1700000000)

    def test_garbage_is_rejected(self):
        self.assertEqual(ts.ytlib_import({"text": "hello world"})[0], 400)
        self.assertEqual(ts.ytlib_import({"text": "{\"a\": 1}"})[0], 400)

    def test_backup_round_trip(self):
        ts.ytlib_post("/api/p/yt/sub", {"id": self.A, "name": "Cat Channel", "on": True})
        ts.ytlib_post("/api/p/yt/pos", {"id": "jNQXAC9IVRw", "t": 7, "len": 19,
                                         "meta": {"id": "jNQXAC9IVRw", "title": "Me at the zoo"}})
        ts.ytlib_post("/api/p/yt/pl/new", {"title": "Mix", "video": {"id": "jNQXAC9IVRw", "title": "Me at the zoo"}})
        name, ctype, data = ts.ytlib_export("tubehaus")
        self.assertTrue(name.startswith("tubehaus-backup-"))
        os.remove(ts.YTLIB)
        code, n = ts.ytlib_import({"text": data.decode()})
        self.assertEqual((code, n["format"], n["subs"], n["hist"], n["playlists"]), (200, "tubehaus", 1, 1, 1))
        lib = ts.ytlib_get()
        self.assertEqual(lib["subs"][self.A]["name"], "Cat Channel")
        self.assertEqual(ts.ytlib_query("/api/p/yt/pos", {"ids": "jNQXAC9IVRw"}), {"jNQXAC9IVRw": [7, 19]})
        # importing the same file again adds nothing
        self.assertEqual(ts.ytlib_import({"text": data.decode()})[1]["playlists"], 0)

    def test_other_export_formats(self):
        ts.ytlib_post("/api/p/yt/sub", {"id": self.A, "name": "Cats & \"Co\"", "on": True})
        for fmt in ("invidious", "csv", "opml"):
            _, _, data = ts.ytlib_export(fmt)
            p = self.parse(data.decode())
            self.assertIn(self.A, p["subs"], fmt)
            if fmt != "invidious":
                self.assertEqual(p["subs"][self.A]["name"], "Cats & \"Co\"", fmt)


class PublicMode(unittest.TestCase):
    def setUp(self):
        ts.PUBLIC_MODE = True
        for f in (ts.YTLIB, ts.SHORTS):
            if os.path.exists(f):
                os.remove(f)

    def tearDown(self):
        ts.PUBLIC_MODE = False

    def test_only_stateless_endpoints_are_open(self):
        b = ts.public_blocked
        for m, p in (("GET", "/api/p/yt/lib"), ("POST", "/api/p/yt/sub"), ("POST", "/api/p/yt/pos"),
                     ("GET", "/api/p/yt/hist"), ("GET", "/api/p/yt/cast/devices"), ("POST", "/api/p/yt/cast/send"),
                     ("POST", "/api/p/yt/dl"), ("GET", "/api/p/yt/export"), ("POST", "/api/p/yt/shorts/sig"),
                     ("GET", "/latest_version")):
            self.assertTrue(b(m, p), (m, p))
        for m, p in (("GET", "/api/p/yt/feed"), ("GET", "/api/p/yt/shorts/next"), ("POST", "/api/p/yt/import"),
                     ("POST", "/api/p/yt/export"), ("GET", "/api/v1/videos/jNQXAC9IVRw"), ("GET", "/api/p/health"),
                     ("GET", "/api/p/live/abc/cc.json")):
            self.assertFalse(b(m, p), (m, p))
        ts.PUBLIC_MODE = False
        self.assertFalse(b("GET", "/api/p/yt/lib"))

    def test_import_is_only_parsed_never_stored(self):
        code, p = ts.ytlib_import({"text": "Channel Id,Channel Url,Channel Title\nUC" + "a" * 22 + ",x,Cats\n"})
        self.assertEqual((code, p["dry"], p["format"]), (200, True, "csv"))
        self.assertIn("UC" + "a" * 22, p["subs"])
        self.assertFalse(os.path.exists(ts.YTLIB))

    def test_export_converts_the_visitors_library(self):
        lib = {"subs": {"UC" + "a" * 22: {"name": "Cats"}}, "hist": [], "playlists": {}}
        name, _, data = ts.ytlib_export("csv", lib)
        self.assertIn(b"Cats", data)
        _, _, data = ts.ytlib_export("tubehaus", lib)
        import json
        self.assertEqual(json.loads(data)["shorts"], {})

    def test_health_says_public(self):
        self.assertTrue(ts.health()["public"])


class LoadLimits(unittest.TestCase):
    def setUp(self):
        self.saved = (ts.MAX_VIEWERS, ts.RATE_PER_MIN, ts.vid_fetch)
        ts.viewers.clear()
        ts.rate.clear()

    def tearDown(self):
        ts.MAX_VIEWERS, ts.RATE_PER_MIN, ts.vid_fetch = self.saved
        ts.viewers.clear()
        ts.rate.clear()

    def test_empty_env_means_default(self):
        for v, want in (("", 7), ("  ", 7), ("abc", 7), ("12", 12)):
            os.environ["HT_TEST_INT"] = v
            self.assertEqual(ts.env_int("HT_TEST_INT", 7), want)
        del os.environ["HT_TEST_INT"]
        self.assertEqual(ts.env_int("HT_TEST_INT", 7), 7)

    def test_viewer_cap_lets_current_viewers_stay(self):
        ts.MAX_VIEWERS = 2
        self.assertTrue(ts.viewer_admit("1.1.1.1"))
        self.assertTrue(ts.viewer_admit("2.2.2.2"))
        self.assertFalse(ts.viewer_admit("3.3.3.3"))      # full
        self.assertTrue(ts.viewer_admit("1.1.1.1"))       # already watching
        ts.viewers["1.1.1.1"] -= 600                      # left a while ago
        self.assertTrue(ts.viewer_admit("3.3.3.3"))

    def test_rate_limit_per_ip(self):
        ts.RATE_PER_MIN = 5
        self.assertEqual([ts.rate_ok("9.9.9.9") for _ in range(7)], [True] * 5 + [False] * 2)
        self.assertTrue(ts.rate_ok("8.8.8.8"))            # someone else is unaffected

    def test_same_cold_video_is_fetched_once(self):
        import threading
        calls = []

        def slow_fetch(key):
            calls.append(key)
            time.sleep(0.3)
            body = b'{"videoId": "jNQXAC9IVRw"}'
            ts.vid_store(key, 200, body)
            return 200, body
        ts.vid_fetch = slow_fetch
        key = "/api/v1/videos/jNQXAC9IVRw?test=once"
        out = []
        threads = [threading.Thread(target=lambda: out.append(ts.vid_fetch_once(key))) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(len(calls), 1)
        self.assertEqual(len(out), 8)
        self.assertTrue(all(code == 200 for code, _ in out))


class Accounts(unittest.TestCase):
    def setUp(self):
        for f in (ts.USERS, ts.SESSION_KEY):
            if os.path.exists(f):
                os.remove(f)
        ts.auth_tries.clear()

    def test_signup_then_session(self):
        code, d = ts.auth_signup({"username": "Alice_1", "password": "correct horse"}, "1.1.1.1")
        self.assertEqual((code, d["user"]), (200, "alice_1"))
        self.assertEqual(ts.session_user(d["cookie"]), "alice_1")
        self.assertNotIn("correct horse", open(ts.USERS).read())          # only a hash is stored

    def test_bad_input_and_duplicates(self):
        sign = lambda u, p, **kw: ts.auth_signup(dict(username=u, password=p, **kw), "2.2.2.2")[0]
        self.assertEqual(sign("ab", "password123"), 400)                    # too short a name
        self.assertEqual(sign("bad name!", "password123"), 400)
        self.assertEqual(sign("bob", "short"), 400)
        self.assertEqual(sign("bob", "12345678"), 400)                      # too guessable
        self.assertEqual(sign("bob", "a fine password", website="spam"), 400)   # honeypot
        self.assertEqual(sign("bob", "a fine password"), 200)
        ts.auth_tries.clear()
        self.assertEqual(sign("bob", "another password"), 409)

    def test_login_and_wrong_password(self):
        ts.auth_signup({"username": "carol", "password": "carol's secret"}, "3.3.3.3")
        self.assertEqual(ts.auth_login({"username": "carol", "password": "nope nope"}, "3.3.3.3")[0], 401)
        self.assertEqual(ts.auth_login({"username": "nobody", "password": "nope nope"}, "3.3.3.3")[0], 401)
        code, d = ts.auth_login({"username": "Carol", "password": "carol's secret"}, "3.3.3.3")
        self.assertEqual((code, ts.session_user(d["cookie"])), (200, "carol"))

    def test_signup_rate_limit_per_network(self):
        codes = [ts.auth_signup({"username": f"user{i}", "password": "a fine password"}, "4.4.4.4")[0] for i in range(4)]
        self.assertEqual(codes, [200, 200, 200, 429])
        self.assertEqual(ts.auth_signup({"username": "user9", "password": "a fine password"}, "5.5.5.5")[0], 200)

    def test_tampered_or_expired_sessions_are_rejected(self):
        _, d = ts.auth_signup({"username": "dave", "password": "dave's secret"}, "6.6.6.6")
        user, exp, gen, sig = d["cookie"].split(".")
        self.assertIsNone(ts.session_user(f"mallory.{exp}.{gen}.{sig}"))      # other user, same signature
        self.assertIsNone(ts.session_user(f"{user}.{int(exp) + 999}.{gen}.{sig}"))
        self.assertIsNone(ts.session_user(f"{user}.1.{gen}.{sig}"))
        self.assertIsNone(ts.session_user("garbage"))
        old = ts.session_make("dave", 1)
        import json
        users = json.load(open(ts.USERS))
        users["dave"]["gen"] = 2                                            # password changed / sessions revoked
        json.dump(users, open(ts.USERS, "w"))
        self.assertIsNone(ts.session_user(old))


class Guests(unittest.TestCase):
    """#132: HT_GUESTS=1 lets people watch without an account; their library stays in the browser."""

    class Fake:
        def __init__(self, command="GET"):
            self.command, self.sent = command, None

        def send(self, code, obj):
            self.sent = code

    def setUp(self):
        self.saved = (ts.ACCOUNTS, ts.GUESTS, ts.PUBLIC_MODE)
        ts.ACCOUNTS, ts.GUESTS, ts.PUBLIC_MODE = True, True, False
        ts._req.user = None
        if os.path.exists(ts.YTLIB):
            os.remove(ts.YTLIB)

    def tearDown(self):
        ts.ACCOUNTS, ts.GUESTS, ts.PUBLIC_MODE = self.saved
        ts._req.user = None

    def needs(self, path, command="GET"):
        f = self.Fake(command)
        return ts.H.needs_sign_in(f, path), f.sent

    def test_guests_get_what_public_visitors_get(self):
        self.assertTrue(ts.guest())
        for m, p in (("GET", "/api/p/yt/feed"), ("GET", "/api/p/yt/shorts/next"), ("POST", "/api/p/yt/import"),
                     ("POST", "/api/p/yt/export"), ("GET", "/api/p/yt/topic")):
            self.assertEqual(self.needs(p, m), (False, None), (m, p))
        # the server's own library, downloads and casting still need an account
        for m, p in (("GET", "/api/p/yt/lib"), ("POST", "/api/p/yt/sub"), ("POST", "/api/p/yt/dl"),
                     ("GET", "/api/p/yt/cast/devices")):
            self.assertEqual(self.needs(p, m), (True, 401), (m, p))
            self.assertTrue(ts.public_blocked(m, p), (m, p))

    def test_import_is_only_parsed_for_guests(self):
        code, p = ts.ytlib_import({"text": "Channel Id,Channel Url,Channel Title\nUC" + "b" * 22 + ",x,Dogs\n"})
        self.assertEqual((code, p["dry"]), (200, True))
        self.assertFalse(os.path.exists(ts.YTLIB))

    def test_signed_in_people_keep_their_library(self):
        ts._req.user = "alice"
        self.assertFalse(ts.guest())
        self.assertFalse(ts.public_blocked("GET", "/api/p/yt/lib"))
        self.assertEqual(self.needs("/api/p/yt/lib"), (False, None))

    def test_without_the_setting_everyone_signs_in(self):
        ts.GUESTS = False
        self.assertFalse(ts.guest())
        self.assertEqual(self.needs("/api/p/yt/feed"), (True, 401))
        self.assertFalse(ts.health()["guests"])


class ServerSettings(unittest.TestCase):
    """The first-start page and the settings page: config.json under the environment, applied at once."""

    def setUp(self):
        self.saved = (ts.ACCOUNTS, ts.GUESTS, ts.PUBLIC_MODE, ts.MAX_ACCOUNTS, ts.NAME, ts.MAX_HEIGHT, dict(ts._CFG))
        self.env = {k: os.environ.get(k) for k in ts.SETTING_KEYS + ("TUBEHAUS_AUTH",)}
        for k in self.env:
            os.environ.pop(k, None)
        for p in (ts.CONFIG, ts.USERS, ts.YTLIB, ts.SHORTS, ts.SETUP_CODE_FILE):
            if os.path.exists(p):
                os.remove(p)
        ts.apply_settings()
        ts.auth_tries.clear()

    def tearDown(self):
        for k, v in self.env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        for p in (ts.CONFIG, ts.USERS, ts.SETUP_CODE_FILE):
            if os.path.exists(p):
                os.remove(p)
        ts.setup.update(needed=False, code="")
        ts._CFG = self.saved[6]
        ts.ACCOUNTS, ts.GUESTS, ts.PUBLIC_MODE, ts.MAX_ACCOUNTS, ts.NAME, ts.MAX_HEIGHT = self.saved[:6]
        ts._read_oidc()
        ts.auth_tries.clear()

    def test_a_new_server_asks_for_its_code_first(self):
        ts.setup_init()
        self.assertTrue(ts.setup["needed"])
        self.assertTrue(ts.health()["setup"])
        code = ts.setup["code"]
        with open(ts.SETUP_CODE_FILE) as fh:
            self.assertEqual(fh.read().strip(), code)
        wrong = "000000" if code != "000000" else "111111"
        self.assertEqual(ts.setup_finish({"code": wrong, "mode": "open"}, "1.2.3.4")[0], 403)
        st, d = ts.setup_finish({"code": code, "mode": "family", "username": "mom", "password": "a long secret",
                                 "max_accounts": "4", "guests": True, "name": "Our tube"}, "1.2.3.4")
        self.assertEqual(st, 200, d)
        self.assertIn("cookie", d)
        self.assertFalse(ts.setup["needed"])
        self.assertFalse(os.path.exists(ts.SETUP_CODE_FILE))
        # applied at once
        self.assertTrue(ts.ACCOUNTS)
        self.assertTrue(ts.GUESTS)
        self.assertEqual(ts.MAX_ACCOUNTS, 4)
        self.assertEqual(ts.NAME, "Our tube")
        self.assertEqual(ts.settings_owner(), "mom")
        self.assertEqual(ts.setup_finish({"code": code, "mode": "open"}, "1.2.3.4")[0], 409)
        # a restart reads the same
        ts.setup_init()
        self.assertFalse(ts.setup["needed"])

    def test_an_existing_server_is_not_asked(self):
        os.environ["TUBEHAUS_AUTH"] = "none"
        ts.setup_init()
        self.assertFalse(ts.setup["needed"])

    def test_the_environment_wins_and_is_fixed(self):
        ts._cfg_save({"HT_MAX_HEIGHT": "720"})
        ts.apply_settings()
        self.assertEqual(ts.MAX_HEIGHT, 720)
        os.environ["HT_MAX_HEIGHT"] = "1080"
        ts.apply_settings()
        self.assertEqual(ts.MAX_HEIGHT, 1080)
        st, d = ts.settings_save({"values": {"HT_MAX_HEIGHT": "480", "HT_SAVED_MAX_GB": "7"}})
        self.assertEqual(st, 200)
        self.assertIn("HT_MAX_HEIGHT", d["fixed"])
        self.assertEqual((ts.MAX_HEIGHT, ts.SAVED_MAX_GB), (1080, 7))
        # docker compose passes an unset variable as "": that's the page's value, not a fixed one
        os.environ["HT_MAX_HEIGHT"] = ""
        ts.apply_settings()
        self.assertEqual(ts.MAX_HEIGHT, 720)

    def test_bad_values_are_refused(self):
        self.assertEqual(ts.settings_save({"values": {"HT_MAX_HEIGHT": "9999"}})[0], 400)
        self.assertEqual(ts.settings_save({"values": {"HT_OIDC_ISSUER": "javascript:x"}})[0], 400)
        self.assertEqual(ts.settings_save({"values": {"HT_SUB_LANG": "<b>"}})[0], 400)
        self.assertFalse(os.path.exists(ts.CONFIG))

    def test_turning_accounts_on_makes_the_owner_first(self):
        self.assertEqual(ts.settings_save({"values": {"HT_ACCOUNTS": True}})[0], 400)
        self.assertFalse(ts.ACCOUNTS)
        st, d = ts.settings_save({"values": {"HT_ACCOUNTS": True}, "owner": {"username": "dad", "password": "another secret"}})
        self.assertEqual(st, 200, d)
        self.assertTrue(ts.ACCOUNTS)
        self.assertEqual(ts.settings_owner(), "dad")
        self.assertEqual(ts.settings_access("dad", None, "1.1.1.1"), "ok")
        self.assertEqual(ts.settings_access("kid", None, "1.1.1.1"), "owner")
        self.assertEqual(ts.settings_access(None, None, "1.1.1.1"), "sign-in")

    def test_settings_password_without_accounts(self):
        self.assertEqual(ts.settings_access(None, None, "1.1.1.1"), "ok")     # no sign-in at all: as before
        ts.settings_save({"admin_password": "settings pass"})
        self.assertEqual(ts.settings_access(None, None, "1.1.1.1"), "password")
        self.assertEqual(ts.settings_access(None, "nope", "1.1.1.1"), "wrong")
        self.assertEqual(ts.settings_access(None, "settings pass", "1.1.1.1"), "ok")
        # a public server never opens its settings without one
        ts.settings_save({"admin_password": "", "values": {"HT_PUBLIC_MODE": True}})
        self.assertTrue(ts.PUBLIC_MODE)
        self.assertEqual(ts.settings_access(None, None, "1.1.1.1"), "password")

    def test_secrets_are_never_sent_back(self):
        ts.settings_save({"values": {"HT_OIDC_CLIENT_SECRET": "s3cret"}})
        v = ts.settings_view()
        self.assertEqual(v["values"]["HT_OIDC_CLIENT_SECRET"], "")
        self.assertTrue(v["secrets"]["HT_OIDC_CLIENT_SECRET"])
        ts.settings_save({"values": {"HT_OIDC_CLIENT_SECRET": ""}})      # left empty: kept
        self.assertEqual(ts._CFG["HT_OIDC_CLIENT_SECRET"], "s3cret")


class KeptOnServer(unittest.TestCase):
    """#126: a downloaded video kept on the server plays from there next time."""

    def setUp(self):
        import shutil
        shutil.rmtree(ts._saved_dir(), ignore_errors=True)
        self.tmp = tempfile.mkdtemp()
        self.saved_jobs = dict(ts.ytdl_jobs)
        ts.ytdl_jobs.clear()

    def tearDown(self):
        ts.ytdl_jobs.clear()
        ts.ytdl_jobs.update(self.saved_jobs)

    def file(self, data=b"0123456789"):
        p = os.path.join(self.tmp, "out.mp4")
        with open(p, "wb") as f:
            f.write(data)
        return p

    def test_keep_list_play_delete(self):
        ts.saved_add("aaaaaaaaaaa", self.file(), "mp4", {"title": "Concert", "author": "Band", "len": 300, "height": 1080, "by": "me"})
        lst = ts.saved_list()
        self.assertEqual([v["id"] for v in lst["items"]], ["aaaaaaaaaaa"])
        self.assertEqual((lst["items"][0]["title"], lst["used"]), ("Concert", 10))
        path, ctype = ts.saved_file("aaaaaaaaaaa")
        self.assertEqual((open(path, "rb").read(), ctype), (b"0123456789", "video/mp4"))
        self.assertIsNone(ts.saved_file("bbbbbbbbbbb"))
        self.assertIsNone(ts.saved_file("../../etc/pa"))
        self.assertEqual(ts.saved_del({"id": "aaaaaaaaaaa"})[0], 200)
        self.assertFalse(os.path.exists(path))
        self.assertEqual(ts.saved_del({"id": "aaaaaaaaaaa"})[0], 404)
        self.assertEqual(ts.saved_del({"id": "../x"})[0], 400)

    def test_keeping_a_download_that_is_already_done(self):
        p = self.file(b"x" * 100)
        ts.ytdl_jobs["j1"] = {"key": ("ccccccccccc", "137", "140", "", ""), "status": "done", "prog": {}, "name": "c.mp4",
                              "t": time.time(), "path": p, "size": 100}
        code, d = ts.ytdl_start({"id": "ccccccccccc", "v": "137", "a": "140", "keep": True,
                                 "meta": {"title": "Skit", "authorId": "UC" + "a" * 22, "len": "61"}})
        self.assertEqual((code, d["job"]), (200, "j1"))
        v = ts._saved_index()["ccccccccccc"]
        self.assertEqual((v["title"], v["authorId"], v["len"], v["size"]), ("Skit", "UC" + "a" * 22, 61, 100))

    def test_ranges(self):
        ts.saved_add("ddddddddddd", self.file(), "webm", {})
        path, ctype = ts.saved_file("ddddddddddd")
        self.assertEqual(ctype, "video/webm")

        class Fake:
            command = "GET"

            def __init__(s, rng):
                import io
                s.headers, s.wfile, s.out = {"Range": rng} if rng else {}, io.BytesIO(), {}
                s.code = None

            def send_response(s, c):
                s.code = c

            def send_header(s, k, v):
                s.out[k] = v

            def end_headers(s):
                pass
        for rng, code, body, cr in ((None, 200, b"0123456789", None), ("bytes=2-4", 206, b"234", "bytes 2-4/10"),
                                    ("bytes=7-", 206, b"789", "bytes 7-9/10"), ("bytes=-2", 206, b"89", "bytes 8-9/10"),
                                    ("bytes=20-", 416, b"", "bytes */10")):
            f = Fake(rng)
            ts.H.send_file_range(f, path, ctype)
            self.assertEqual((f.code, f.wfile.getvalue(), f.out.get("Content-Range")), (code, body, cr), rng)

    def test_public_instances_keep_nothing(self):
        ts.PUBLIC_MODE = True
        try:
            self.assertTrue(ts.public_blocked("GET", "/api/p/yt/saved"))
            self.assertTrue(ts.public_blocked("GET", "/api/p/yt/saved/file"))
            self.assertTrue(ts.public_blocked("POST", "/api/p/yt/saved/del"))
            self.assertFalse(ts.health()["keep_on_server"])
        finally:
            ts.PUBLIC_MODE = False


class ExactPublished(unittest.TestCase):
    """Recent videos Invidious dates at 00:00 UTC get their real time from the channel's RSS feed."""
    CID = "UC" + "a" * 22

    def setUp(self):
        self.old_get = ts.get
        self.calls = []
        ts.PUB_RSS.clear()
        ts.yt_feed["items"].clear()
        ts.RSS_DOWN["until"] = 0
        self.midnight = int(time.time()) // 86400 * 86400      # today 00:00 UTC, so within the 3 day window

    def tearDown(self):
        ts.get = self.old_get
        ts.PUB_RSS.clear()
        ts.yt_feed["items"].clear()

    def feed(self, vid, iso):
        return ('<feed xmlns="http://www.w3.org/2005/Atom" xmlns:yt="http://www.youtube.com/xml/schemas/2015">'
                "<entry><yt:videoId>%s</yt:videoId><published>%s</published></entry></feed>" % (vid, iso))

    def fake_get(self, body):
        def get(url, *a, **k):
            self.calls.append(url)
            return body
        ts.get = get

    def video(self, pub):
        return {"videoId": "vid00000001", "authorId": self.CID, "published": pub}

    def iso(self, ts_):
        return time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(ts_))

    def test_not_midnight_is_left_alone(self):
        self.fake_get(self.feed("vid00000001", self.iso(self.midnight + 3600)))
        self.assertIsNone(ts.exact_published(self.video(self.midnight + 3600)))
        self.assertEqual(self.calls, [])

    def test_old_video_is_left_alone(self):
        old = self.midnight - 4 * 86400
        self.fake_get(self.feed("vid00000001", self.iso(old + 3600)))
        self.assertIsNone(ts.exact_published(self.video(old)))
        self.assertEqual(self.calls, [])

    def test_recent_midnight_gets_time_from_feed(self):
        exact = self.midnight + 5 * 3600 + 17 * 60
        self.fake_get(self.feed("vid00000001", self.iso(exact)))
        self.assertEqual(ts.exact_published(self.video(self.midnight)), exact)
        self.assertEqual(len(self.calls), 1)

    def test_subscription_feed_cache_is_used_before_fetching(self):
        exact = self.midnight + 7 * 3600
        ts.yt_feed["items"][self.CID] = [{"id": "other", "published": 1},
                                         {"id": "vid00000001", "published": exact}]
        self.fake_get("not xml")
        self.assertEqual(ts.exact_published(self.video(self.midnight)), exact)
        self.assertEqual(self.calls, [])

    def test_feed_time_too_far_from_the_date_is_ignored(self):
        self.fake_get(self.feed("vid00000001", self.iso(self.midnight + 2 * 86400 + 60)))
        self.assertIsNone(ts.exact_published(self.video(self.midnight)))


class UsageStats(unittest.TestCase):
    """Public instances count people and plays per hour, and nothing else."""

    def setUp(self):
        self.was = ts.PUBLIC_MODE
        ts.PUBLIC_MODE = True
        ts.stats.clear()
        ts.stats_seen.update(hour="", visitors=set(), watchers=set())

    def tearDown(self):
        ts.PUBLIC_MODE = self.was
        ts.stats.clear()

    def test_people_once_an_hour_events_each_time(self):
        for ip in ("1.2.3.4", "1.2.3.4", "5.6.7.8"):
            ts.stat("visitors", ip)
        ts.stat("watchers", "1.2.3.4"); ts.stat("watchers", "1.2.3.4")
        for _ in range(3):
            ts.stat("plays")
        ts.stat("signups")
        (row,) = ts.stats.values()
        self.assertEqual(row, {"visitors": 2, "watchers": 1, "plays": 3, "signups": 1})
        # nothing that identifies anyone is kept in the counts
        self.assertNotIn("1.2.3.4", json.dumps(ts.stats))

    def test_admin_page_sums_signups_by_day(self):
        ts.stat("plays")
        d = ts.admin_stats()
        self.assertEqual(sum(r.get("plays", 0) for r in d["hours"].values()), 1)
        self.assertIn("watching", d)
        self.assertIn("signups_by_day", d)

    def test_private_servers_count_nothing(self):
        ts.PUBLIC_MODE = False
        ts.stat("visitors", "1.2.3.4")
        self.assertEqual(ts.stats, {})


class FeedFallback(unittest.TestCase):
    """YouTube's RSS feeds go down now and then (404 for every channel): the subscription feed falls back to the
    channel's Videos tab (the built-in engine)."""
    CID = "UC" + "b" * 22

    def setUp(self):
        self.old_get, self.old_inv = ts.get, ts._inv
        self.calls = []
        ts.RSS_DOWN.update(until=0, fails=0)
        ts.yt_feed["items"].clear()

    def tearDown(self):
        ts.get, ts._inv = self.old_get, self.old_inv
        ts.RSS_DOWN.update(until=0, fails=0)
        ts.yt_feed["items"].clear()

    def fake(self, rss=None, rss_error=None, videos=None):
        inv = json.dumps({"videos": videos or [{"videoId": "inv00000001", "title": "From Invidious", "author": "Chan",
                                                "published": 1790000000, "viewCount": 5}]}).encode()
        def get(url, *a, **k):
            self.calls.append(url)
            if "feeds/videos.xml" in url:
                if rss_error:
                    raise urllib.error.HTTPError(url, rss_error, "Not Found", None, None)
                return rss
            raise AssertionError("only the RSS feed is fetched directly: " + url)

        def channel_page(path, *a, **k):
            self.calls.append(path)
            self.assertTrue(path.startswith("/api/v1/channels/%s/videos" % self.CID), path)
            return inv
        ts.get, ts._inv = get, channel_page

    def test_rss_404_uses_invidious_and_skips_rss_for_a_while(self):
        self.fake(rss_error=404)
        ts.yt_feed_one(self.CID)
        self.assertEqual([v["id"] for v in ts.yt_feed["items"][self.CID]], ["inv00000001"])
        self.assertEqual(ts.RSS_DOWN["until"], 0)    # one 404 is probably a deleted channel
        for _ in range(ts.RSS_DOWN_AFTER - 1):
            ts.yt_feed_one(self.CID)
        self.assertGreater(ts.RSS_DOWN["until"], time.time())
        self.calls.clear()
        ts.yt_feed_one(self.CID)                     # RSS is down: straight to the channel page
        self.assertFalse(any("feeds/videos.xml" in u for u in self.calls))

    def test_invidious_just_now_with_no_views_is_not_trusted(self):
        now = int(time.time())
        bogus = {"title": "Old", "author": "Chan", "published": now, "viewCount": 0}
        self.fake(rss_error=404, videos=[dict(bogus, videoId="old00000001")])
        ts.yt_feed_one(self.CID)                     # nothing known yet: no date rather than "just now"
        self.assertEqual(ts.yt_feed["items"][self.CID][0]["published"], 0)
        ts.yt_feed["items"][self.CID] = [{"id": "old00000001", "published": 1780000000, "views": 900}]
        self.fake(rss_error=404, videos=[dict(bogus, videoId="old00000001"), dict(bogus, videoId="new00000001")])
        ts.yt_feed_one(self.CID)
        got = {v["id"]: v for v in ts.yt_feed["items"][self.CID]}
        self.assertEqual((got["old00000001"]["published"], got["old00000001"]["views"]), (1780000000, 900))
        self.assertGreaterEqual(got["new00000001"]["published"], now)   # the channel was known: really new

    def test_working_rss_is_used(self):
        rss = ('<feed xmlns="http://www.w3.org/2005/Atom" xmlns:yt="http://www.youtube.com/xml/schemas/2015">'
               '<entry><yt:videoId>rss00000001</yt:videoId><title>From RSS</title>'
               '<published>2026-10-20T10:00:00+00:00</published></entry></feed>')
        self.fake(rss=rss.encode())
        ts.yt_feed_one(self.CID)
        self.assertEqual([v["id"] for v in ts.yt_feed["items"][self.CID]], ["rss00000001"])
        self.assertEqual(ts.RSS_DOWN["until"], 0)


class Engine(unittest.TestCase):
    """The built-in YouTube engine's own reading of YouTube's texts and answers (no network)."""

    def test_local_streams(self):
        # ?local=true (Invidious clients): the stream addresses point at this server, the plain answer keeps YouTube's
        fake = {"videoId": "dQw4w9WgXcQ", "formatStreams": [], "adaptiveFormats": [
            {"itag": "140", "url": "https://rr1---sn-x.googlevideo.com/videoplayback?expire=1&itag=140"}]}
        old = ts.eng_video
        ts.eng_video = lambda vid, hl="", gl="", fast=False: fake
        try:
            code, d = ts.eng_api("/api/v1/videos/dQw4w9WgXcQ", {"local": "true"})
            self.assertEqual(code, 200)
            self.assertEqual(d["adaptiveFormats"][0]["url"],
                             "/companion/videoplayback?expire=1&itag=140&host=rr1---sn-x.googlevideo.com")
            code, d = ts.eng_api("/api/v1/videos/dQw4w9WgXcQ", {})
            self.assertTrue(d["adaptiveFormats"][0]["url"].startswith("https://"))
            self.assertTrue(fake["adaptiveFormats"][0]["url"].startswith("https://"))     # the cached copy untouched
        finally:
            ts.eng_video = old

    def test_comments_token(self):
        # the protobuf YouTube's page builds for a video's first comments page (one request instead of two)
        self.assertEqual(ts._pb_varint(300), bytes([0xAC, 0x02]))
        self.assertEqual(len(ts._pb_varint(-1)), 10)
        self.assertEqual(ts._pb([(1, 1), (2, "ab"), (3, [(1, 2)])]), bytes([0x08, 1, 0x12, 2, 0x61, 0x62, 0x1A, 2, 0x08, 2]))
        top, new = ts._comments_token("dQw4w9WgXcQ"), ts._comments_token("dQw4w9WgXcQ", newest=True)
        raw = base64.urlsafe_b64decode(top)
        self.assertEqual(raw.count(b"dQw4w9WgXcQ"), 2)
        self.assertNotEqual(top, new)
        self.assertTrue(raw.startswith(b"\x12"))

    def test_counts(self):
        for text, n in (("1.2M views", 1200000), ("조회수 79만회", 790000), ("1,234 views", 1234), ("12万回視聴", 120000),
                        ("No views", 0), ("조회수 1.5억회", 150000000), ("1,5 mil visualizações", 1500),
                        ("2.3 млн просмотров", 2300000), ("구독자 123만명", 1230000),
                        ("13 тис. переглядів", 13000), ("1,7 млн переглядів", 1700000)):
            self.assertEqual(ts.eng_count(text), n, text)
        self.assertIsNone(ts.eng_count(""))

    def test_ages(self):
        now = 2_000_000_000
        for text, sec in (("3 days ago", 3 * 86400), ("3일 전", 3 * 86400), ("Streamed 2 weeks ago", 14 * 86400),
                          ("5분 전", 300), ("1年前", 365 * 86400), ("hace 2 horas", 7200),
                          ("2 дні тому", 2 * 86400), ("17 год тому", 17 * 3600), ("1 год назад", 365 * 86400),
                          ("3 тижні тому", 21 * 86400), ("1 міс. тому", 30 * 86400), ("2 р. тому", 2 * 365 * 86400)):
            self.assertEqual(now - ts.eng_ago(text, now), sec, text)
        self.assertEqual(ts.eng_ago("214M views"), 0)

    def test_search_filters(self):
        self.assertEqual(ts._search_params({"type": "video"}), "EgIQAQ==")              # YouTube's own "Videos" filter
        self.assertEqual(ts._search_params({"features": "live"}), "EgJAAQ==")
        self.assertEqual(base64.b64decode(ts._search_params({"features": "hdr"})), bytes([0x12, 3, 0xC8, 1, 1]))   # field 25
        self.assertEqual(base64.b64decode(ts._search_params({"sort": "views", "date": "week"})), bytes([8, 3, 0x12, 2, 8, 3]))
        self.assertIsNone(ts._search_params({}))

    def test_storyboards(self):
        spec = "https://i.ytimg.com/sb/abc/storyboard3_L$L/$N.jpg?sqp=x|48#27#100#10#10#0#default#rs$A|80#45#150#10#10#2000#M$M#rs$B"
        sb = ts._storyboards(spec, "aaaaaaaaaaa")
        self.assertEqual(sb[1]["templateUrl"], "https://i.ytimg.com/sb/abc/storyboard3_L1/M$M.jpg?sqp=x&sigh=rs%24B")
        self.assertEqual((sb[1]["storyboardCount"], sb[1]["interval"], sb[1]["width"]), (2, 2000, 80))

    def test_stream_addresses(self):
        url = "https://rr1---sn-abc.googlevideo.com/videoplayback?expire=1&itag=140"
        self.assertEqual(ts.gv_url(ts._companion_url(url)), url)
        self.assertIsNone(ts.gv_url("/companion/videoplayback?itag=140&host=example.com"))   # only YouTube's video servers

    def test_items(self):
        root = {"contents": [
            {"videoRenderer": {"videoId": "aaaaaaaaaaa", "title": {"runs": [{"text": "A video"}]},
                               "longBylineText": {"runs": [{"text": "Chan", "navigationEndpoint": {"browseEndpoint": {"browseId": "UC" + "c" * 22}}}]},
                               "viewCountText": {"simpleText": "1,234 views"}, "publishedTimeText": {"simpleText": "2 days ago"},
                               "lengthText": {"simpleText": "3:05"}}},
            {"channelRenderer": {"channelId": "UC" + "d" * 22, "title": {"simpleText": "Other"},
                                 "subscriberCountText": {"simpleText": "@other"}, "videoCountText": {"simpleText": "1.5M subscribers"}}},
            {"playlistRenderer": {"playlistId": "PL123", "title": {"simpleText": "List"}, "videoCount": "12"}},
            {"continuationItemRenderer": {"continuationEndpoint": {"continuationCommand": {"token": "NEXT"}}}}]}
        items = ts.eng_items(root)
        self.assertEqual([i["type"] for i in items], ["video", "channel", "playlist"])
        v, c, p = items
        self.assertEqual((v["viewCount"], v["lengthSeconds"], v["author"], v["authorUrl"]), (1234, 185, "Chan", "/channel/UC" + "c" * 22))
        self.assertGreater(v["published"], time.time() - 3 * 86400)
        self.assertEqual((c["subCount"], c["channelHandle"]), (1500000, "@other"))
        self.assertEqual(p["videoCount"], 12)
        self.assertEqual(ts.eng_cont(root), "NEXT")

    def test_fields(self):
        self.assertEqual(ts._fields({"a": 1, "b": 2, "c": 3}, "a,c"), {"a": 1, "c": 3})
        self.assertEqual(ts._fields([{"a": 1, "b": 2}], "b"), [{"b": 2}])

    def test_description_links(self):
        d = {"content": "Hi https://x.com/y and #tag", "commandRuns": [
            {"startIndex": 3, "length": 15, "onTap": {"innertubeCommand": {"urlEndpoint": {"url": "https://www.youtube.com/redirect?q=https%3A%2F%2Fx.com%2Fy"}}}},
            {"startIndex": 23, "length": 4, "onTap": {"innertubeCommand": {"browseEndpoint": {"browseId": "FEhashtag"},
                                                                          "commandMetadata": {"webCommandMetadata": {"url": "/hashtag/tag"}}}}}]}
        self.assertEqual(ts.eng_text_html(d), 'Hi <a href="https://x.com/y">https://x.com/y</a> and <a href="/hashtag/tag">#tag</a>')


class TopicPages(unittest.TestCase):
    """YouTube's topic pages (Music, Live, ...): shelves read from its browse answer."""

    def answer(self):
        by = {"runs": [{"text": "Some Channel", "navigationEndpoint": {"browseEndpoint": {"browseId": "UC" + "a" * 22}}}]}
        video = {"videoRenderer": {"videoId": "aaaaaaaaaaa", "title": {"runs": [{"text": "A video"}]}, "longBylineText": by,
                                   "lengthText": {"simpleText": "1:02:03"}, "viewCountText": {"simpleText": "1,234 views"},
                                   "publishedTimeText": {"simpleText": "2 days ago"}}}
        members = {"videoRenderer": {"videoId": "bbbbbbbbbbb", "title": {"simpleText": "Members"}, "longBylineText": by,
                                     "badges": [{"metadataBadgeRenderer": {"style": "BADGE_STYLE_TYPE_MEMBERS_ONLY"}}]}}
        playlist = {"lockupViewModel": {
            "contentId": "PL" + "c" * 32, "contentType": "LOCKUP_CONTENT_TYPE_PLAYLIST",
            "contentImage": {"collectionThumbnailViewModel": {"primaryThumbnail": {"thumbnailViewModel": {
                "image": {"sources": [{"url": "https://i.ytimg.com/vi/ccccccccccc/hqdefault.jpg", "width": 480, "height": 360}]},
                "overlays": [{"thumbnailOverlayBadgeViewModel": {"thumbnailBadges": [{"thumbnailBadgeViewModel": {"text": "100 videos"}}]}}]}}}},
            "metadata": {"lockupMetadataViewModel": {"title": {"content": "Top 100"}, "metadata": {"contentMetadataViewModel": {"metadataRows": [
                {"metadataParts": [{"text": {"content": "Charts", "commandRuns": [{"onTap": {"innertubeCommand": {"browseEndpoint": {"browseId": "UC" + "d" * 22}}}}]}},
                                   {"text": {"content": "Playlist"}}]}]}}}}}}
        station = {"lockupViewModel": {"contentId": "RD" + "e" * 30, "contentType": "LOCKUP_CONTENT_TYPE_STATION",
                                       "metadata": {"lockupMetadataViewModel": {"title": {"content": "Mix"}}}}}
        shelf = lambda title, items: {"richSectionRenderer": {"content": {"richShelfRenderer": {
            "title": {"runs": [{"text": title}]}, "contents": [{"richItemRenderer": {"content": i}} for i in items]}}}}
        return {"contents": {"twoColumnBrowseResultsRenderer": {"tabs": [{"tabRenderer": {"selected": True, "content": {
            "richGridRenderer": {"contents": [shelf("Charts", [playlist, station]), shelf("Best of the week", [video, members, video]),
                                              shelf("Nothing", [station])]}}}}]}}}

    def setUp(self):
        ts.topic_cache.clear()

    def test_shelves_in_order_with_videos_and_playlists(self):
        shelves = ts.topic_shelves(self.answer())
        self.assertEqual([s["title"] for s in shelves], ["Charts", "Best of the week"])   # an empty shelf is left out
        pl = shelves[0]["items"]
        self.assertEqual(len(pl), 1)                                                    # the mix is left out
        self.assertEqual(pl[0]["type"], "playlist")
        self.assertEqual(pl[0]["videoCount"], 100)
        self.assertEqual(pl[0]["author"], "Charts")                                     # not "Playlist"
        v = shelves[1]["items"]
        self.assertEqual(len(v), 1)                                                     # members only and the repeat are left out
        self.assertEqual((v[0]["videoId"], v[0]["author"], v[0]["authorId"], v[0]["lengthSeconds"]),
                         ("aaaaaaaaaaa", "Some Channel", "UC" + "a" * 22, 3723))

    def test_grid_video_length_from_its_overlay(self):
        g = {"videoId": "fffffffffff", "title": {"simpleText": "Game"},
             "thumbnailOverlays": [{"thumbnailOverlayTimeStatusRenderer": {"text": {"simpleText": "53:08"}, "style": "DEFAULT"}}]}
        self.assertEqual(ts.topic_item("gridVideoRenderer", g)["lengthSeconds"], 3188)

    def test_unknown_topic(self):
        self.assertEqual(ts.topic_page({"key": "nope"}), {"error": "unknown topic"})

    def test_cached_then_an_old_copy_when_youtube_fails(self):
        calls = []
        real = ts.yt_browse
        try:
            ts.yt_browse = lambda body, region, hl: calls.append((body["browseId"], region, hl)) or self.answer()
            a = ts.topic_page({"key": "music", "region": "kr", "hl": "ko"})
            self.assertEqual(calls, [(ts.TOPICS["music"], "KR", "ko")])
            self.assertEqual(ts.topic_page({"key": "music", "region": "KR", "hl": "ko"}), a)
            self.assertEqual(len(calls), 1)
            ts.topic_cache[("music", "KR", "ko")] = (0, a)                              # gone stale

            def down(*args):
                raise OSError("timed out")
            ts.yt_browse = down
            self.assertEqual(ts.topic_page({"key": "music", "region": "KR", "hl": "ko"}), a)
            self.assertIn("error", ts.topic_page({"key": "live", "region": "KR", "hl": "ko"}))
        finally:
            ts.yt_browse = real


class HubTests(unittest.TestCase):
    """Genre hubs: seed channels + curated search, mode filtering, snapshot archive, caching."""

    def setUp(self):
        ts.hub_cache.clear()
        self._snap = ts.HUB_SNAP
        self._dir = tempfile.mkdtemp(prefix="th-hubsnap-")
        ts.HUB_SNAP = os.path.join(self._dir, "hub-snapshots.json")
        self._prof = ts.HUB_PROFILE_FILE
        ts.HUB_PROFILE_FILE = os.path.join(self._dir, "hub-profile.txt")
        self._real_ch = ts.eng_channel_tab
        ts.eng_channel_tab = lambda *a, **k: {"videos": []}   # no network in tests

    def tearDown(self):
        ts.HUB_SNAP = self._snap
        ts.HUB_PROFILE_FILE = self._prof
        ts.eng_channel_tab = self._real_ch
        shutil.rmtree(self._dir, ignore_errors=True)

    def _make_video(self, vid, length=180, views=1000, short=False, live_now=False):
        return {
            "type": "video",
            "videoId": vid,
            "title": f"Video {vid}",
            "author": "Test Channel",
            "authorId": "UC" + "a" * 22,
            "lengthSeconds": length,
            "viewCount": views,
            "viewCountText": f"{views} views",
            "published": int(time.time()) - 86400,
            "publishedText": "1 day ago",
            "liveNow": live_now,
            "short": short,
            "videoThumbnails": [],
            "authorThumbnails": [],
            "description": "",
            "descriptionHtml": "",
            "authorVerified": False,
            "authorUrl": "/channel/UC" + "a" * 22,
            "premium": False,
            "isUpcoming": False,
            "premiereTimestamp": 0,
            "isNew": False,
            "is4k": False,
            "is8k": False,
            "isVr180": False,
            "isVr360": False,
            "is3d": False,
            "hasCaptions": False,
        }

    def test_unknown_hub(self):
        self.assertEqual(ts.hub_page({"key": "nope"}), {"error": "unknown hub"})

    def test_unknown_mode(self):
        self.assertEqual(ts.hub_page({"key": "us-rap", "mode": "weird"}), {"error": "unknown mode"})

    def test_hub_filter_dedupe_and_short_drop(self):
        # Two queries return overlapping videos, one is a short
        lists = [
            [self._make_video("aaaaaaaaaaa", length=200), self._make_video("bbbbbbbbbbb", length=300)],
            [self._make_video("aaaaaaaaaaa", length=200), self._make_video("ccccccccccc", length=400)],
        ]
        # Short video in second query
        lists[1].append(self._make_video("ddddddddddd", length=30, short=True))
        filtered = ts._hub_filter(lists, "us-rap", "now")
        ids = [v["videoId"] for v in filtered]
        self.assertEqual(len(filtered), 3)
        self.assertIn("aaaaaaaaaaa", ids)
        self.assertIn("bbbbbbbbbbb", ids)
        self.assertIn("ccccccccccc", ids)
        self.assertNotIn("ddddddddddd", ids)  # short dropped

    def test_hub_filter_length_filter_rap(self):
        # us-rap: min_len=60, max_len=900
        lists = [
            [self._make_video("short_vid", length=30)],      # too short
            [self._make_video("good_vid", length=180)],       # ok
            [self._make_video("long_vid", length=1000)],      # too long
            [self._make_video("unknown_vid", length=0)],      # unknown length -> kept for rap
        ]
        filtered = ts._hub_filter(lists, "us-rap", "now")
        ids = [v["videoId"] for v in filtered]
        self.assertEqual(ids, ["good_vid", "unknown_vid"])

    def test_hub_filter_drops_type_beat_and_upcoming(self):
        beat = self._make_video("beat1", length=170)
        beat["title"] = "Bad Guy Type Beat X 2026 | Free Rap Instrumental"
        up = self._make_video("upcoming1", length=200)
        up["isUpcoming"] = True
        ok = self._make_video("ok1", length=200)
        filtered = ts._hub_filter([[beat, up, ok]], "us-rap", "now")
        self.assertEqual([v["videoId"] for v in filtered], ["ok1"])
        # EDM has no such exclusion: sets are long anyway
        beat2 = self._make_video("beat2", length=2000)
        beat2["title"] = "Live Set Type Beat Session"   # contrived; exclusion is rap-only
        self.assertEqual([v["videoId"] for v in ts._hub_filter([[beat2]], "edm-live", "now")], ["beat2"])
        # ...but EDM streams drop ticket-sale countdowns
        cd = self._make_video("countdown1", length=3600, live_now=True)
        cd["title"] = "Awakenings Summer Festival - Ticket sale countdown"
        self.assertEqual(ts._hub_filter([[cd]], "edm-live", "live"), [])

    def test_hub_filter_edm_live_unknown_length_with_live_now(self):
        # edm-live: min_len=1200, max_len=0 (no max), unknown length kept if liveNow
        lists = [
            [self._make_video("live_now", length=0, live_now=True)],   # kept
            [self._make_video("not_live", length=0, live_now=False)],  # dropped
            [self._make_video("long_enough", length=1500)],            # kept
            [self._make_video("too_short", length=600)],               # dropped (<1200)
        ]
        filtered = ts._hub_filter(lists, "edm-live", "now")
        ids = [v["videoId"] for v in filtered]
        self.assertIn("live_now", ids)
        self.assertIn("long_enough", ids)
        self.assertNotIn("not_live", ids)
        self.assertNotIn("too_short", ids)

    def test_hub_filter_evergreen_sorts_by_views_desc(self):
        lists = [
            [self._make_video("low", length=200, views=100)],
            [self._make_video("high", length=200, views=1000)],
            [self._make_video("mid", length=200, views=500)],
        ]
        filtered = ts._hub_filter(lists, "us-rap", "evergreen")
        ids = [v["videoId"] for v in filtered]
        self.assertEqual(ids, ["high", "mid", "low"])

    def test_hub_filter_now_preserves_interleaved_order(self):
        # Round-robin: query1[0], query2[0], query1[1], query2[1], ...
        lists = [
            [self._make_video("q1_0", length=200), self._make_video("q1_1", length=200)],
            [self._make_video("q2_0", length=200), self._make_video("q2_1", length=200)],
        ]
        filtered = ts._hub_filter(lists, "us-rap", "now")
        ids = [v["videoId"] for v in filtered]
        self.assertEqual(ids, ["q1_0", "q2_0", "q1_1", "q2_1"])

    def test_hub_page_us_rap_now(self):
        calls = []
        real_eng_search = ts.eng_search
        def fake_eng_search(params, hl, gl):
            calls.append((params, hl, gl))
            q = params.get("q", "")
            if "american rap" in q:
                return [self._make_video("us1", length=200, views=5000)]
            elif "hip hop" in q:
                return [self._make_video("us2", length=300, views=3000)]
            elif "usa rap" in q:
                return [self._make_video("us3", length=400, views=1000)]
            return []
        try:
            ts.eng_search = fake_eng_search
            result = ts.hub_page({"key": "us-rap", "mode": "now"})
            self.assertEqual(result["key"], "us-rap")
            self.assertEqual(result["mode"], "now")
            self.assertEqual(result["region"], "US")
            self.assertEqual(result["hl"], "en")
            self.assertIn("generatedAt", result)
            self.assertEqual(len(result["items"]), 3)
            # Should be interleaved: q1[0], q2[0], q3[0]
            ids = [v["videoId"] for v in result["items"]]
            self.assertEqual(ids, ["us1", "us2", "us3"])
            self.assertEqual(len(calls), 3)
        finally:
            ts.eng_search = real_eng_search

    def test_hub_page_edm_live_mode(self):
        calls = []
        real_eng_search = ts.eng_search
        def fake_eng_search(params, hl, gl):
            calls.append((params, hl, gl))
            q = params.get("q", "")
            if "EDM live set" in q:
                return [self._make_video("edm1", length=1500, live_now=True)]
            elif "DJ set live festival" in q:
                return [self._make_video("edm2", length=1800, live_now=True)]
            elif "electronic music live set" in q:
                return [self._make_video("edm3", length=2100, live_now=True)]
            return []
        try:
            ts.eng_search = fake_eng_search
            result = ts.hub_page({"key": "edm-live", "mode": "live"})
            self.assertEqual(result["key"], "edm-live")
            self.assertEqual(result["mode"], "live")
            self.assertEqual(result["region"], "US")
            self.assertEqual(len(result["items"]), 3)  # 3 queries
            # Check that features=live was passed
            for call in calls:
                self.assertEqual(call[0].get("features"), "live")
        finally:
            ts.eng_search = real_eng_search

    def test_hub_page_edm_now_includes_duration_long(self):
        calls = []
        real_eng_search = ts.eng_search
        def fake_eng_search(params, hl, gl):
            calls.append(params)
            return [self._make_video("edm1", length=1500)]
        try:
            ts.eng_search = fake_eng_search
            ts.hub_page({"key": "edm-live", "mode": "now"})
            for params in calls:
                self.assertEqual(params.get("duration"), "long")
        finally:
            ts.eng_search = real_eng_search

    def test_hub_page_cache(self):
        calls = []
        real_eng_search = ts.eng_search
        def fake_eng_search(params, hl, gl):
            calls.append(params)
            return [self._make_video("cached1", length=200)]
        try:
            ts.eng_search = fake_eng_search
            ts.hub_page({"key": "us-rap", "mode": "now"})
            ts.hub_page({"key": "us-rap", "mode": "now"})
            # Second call should not call eng_search again
            self.assertEqual(len(calls), 3)  # 3 queries, called only once
        finally:
            ts.eng_search = real_eng_search

    def test_hub_page_fresh_bypasses_cache(self):
        calls = []
        real_eng_search = ts.eng_search
        def fake_eng_search(params, hl, gl):
            calls.append(params)
            return [self._make_video("fresh1", length=200)]
        try:
            ts.eng_search = fake_eng_search
            ts.hub_page({"key": "us-rap", "mode": "now"})
            ts.hub_page({"key": "us-rap", "mode": "now"})                # cached
            ts.hub_page({"key": "us-rap", "mode": "now", "fresh": "1"})  # rebuilt
            self.assertEqual(len(calls), 6)  # 3 queries x 2 builds, the cached call skipped
        finally:
            ts.eng_search = real_eng_search

    def test_hub_page_eng_search_failure_yields_empty(self):
        calls = []
        real_eng_search = ts.eng_search
        def fake_eng_search(params, hl, gl):
            calls.append(params)
            q = params.get("q", "")
            if "american rap" in q:
                raise ts.EngError("YouTube down", 502)
            elif "hip hop" in q:
                return [self._make_video("us2", length=300)]
            elif "usa rap" in q:
                return [self._make_video("us3", length=400)]
            return []
        try:
            ts.eng_search = fake_eng_search
            result = ts.hub_page({"key": "us-rap", "mode": "now"})
            # Should still return results from other queries
            self.assertEqual(len(result["items"]), 2)  # 2 successful queries
        finally:
            ts.eng_search = real_eng_search

    def test_hub_page_seed_channels_first_and_sorted_by_mode(self):
        # Seed channels supply the first lists; "now" asks them for newest, "evergreen" for popular
        seen_sorts = []
        def fake_ch(cid, tab, qs, hl, gl):
            seen_sorts.append(qs.get("sort_by"))
            return {"videos": [self._make_video("seed-" + cid[-4:], length=200, views=777)]}
        real_search = ts.eng_search
        ts.eng_channel_tab = fake_ch
        # A global mega-hit from generic search: kept in "now" as discovery,
        # absent from rap "evergreen" (seed channels' popular tabs only).
        ts.eng_search = lambda params, hl, gl: [self._make_video("global-hit", length=200, views=10 ** 9)]
        try:
            r = ts.hub_page({"key": "ru-rap", "mode": "now"})
            self.assertTrue(r["items"])
            self.assertTrue(all(v["videoId"].startswith("seed-") for v in r["items"][:len(ts.HUBS["ru-rap"]["channels"])]))
            self.assertIn("global-hit", [v["videoId"] for v in r["items"]])
            self.assertIn("newest", seen_sorts)
            ts.hub_cache.clear()
            r2 = ts.hub_page({"key": "ru-rap", "mode": "evergreen"})
            self.assertIn("popular", seen_sorts)
            self.assertNotIn("global-hit", [v["videoId"] for v in r2["items"]])
        finally:
            ts.eng_search = real_search

    def test_hub_snapshot_record_and_evergreen_merge(self):
        # Pure merge: archived items join fresh results, most-viewed first, _-fields stripped
        fresh = [self._make_video("fresh1", length=200, views=100)]
        arch = [dict(self._make_video("old1", length=200, views=9999), _firstSeen=123)]
        merged = ts._hub_merge_archive(fresh, arch)
        self.assertEqual([v["videoId"] for v in merged], ["old1", "fresh1"])
        self.assertNotIn("_firstSeen", merged[0])
        # Round trip: recording a "now" answer makes it appear in a later evergreen
        ts._hub_snap_record("uk-rap", [dict(self._make_video("archived1", length=210, views=424242), title="Was Trending")])
        self.assertEqual(ts._hub_snap_load()["uk-rap"][0]["videoId"], "archived1")
        real_search = ts.eng_search
        ts.eng_search = lambda params, hl, gl: [self._make_video("fresh2", length=200, views=5)]
        try:
            r = ts.hub_page({"key": "uk-rap", "mode": "evergreen"})
            ids = [v["videoId"] for v in r["items"]]
            self.assertIn("archived1", ids)
            self.assertEqual(ids[0], "archived1")   # most-viewed first
            self.assertEqual(r["archived"], 1)      # archive size reported to the client
        finally:
            ts.eng_search = real_search

    def test_hub_filter_live_mode_liveNow_first(self):
        lists = [[
            self._make_video("vod1", length=3600, live_now=False),
            self._make_video("live1", length=0, live_now=True),
            self._make_video("vod2", length=3600, live_now=False),
            self._make_video("live2", length=3600, live_now=True),
        ]]
        filtered = ts._hub_filter(lists, "edm-live", "live")
        self.assertEqual([v["videoId"] for v in filtered], ["live1", "live2", "vod1", "vod2"])

    def test_hub_filter_now_demotes_subfloor_views(self):
        # Newest-upload junk (a promo with 11 views) queues below proven
        # items but stays in the list; order within each group is kept.
        lists = [[
            self._make_video("junk1", length=200, views=11),
            self._make_video("real1", length=200, views=5000),
            self._make_video("junk2", length=200, views=99),
            self._make_video("real2", length=200, views=100),
        ]]
        filtered = ts._hub_filter(lists, "us-rap", "now")
        self.assertEqual([v["videoId"] for v in filtered], ["real1", "real2", "junk1", "junk2"])

    def test_hub_filter_live_seed_authors_first(self):
        # Among live streams, a seed channel's stream beats a stray search
        # hit even with fewer concurrent viewers; VODs stay last.
        seed_id = ts.HUBS["edm-live"]["channels"][0]
        stray = self._make_video("stray-live", length=0, views=99999, live_now=True)
        seed = self._make_video("seed-live", length=0, views=5, live_now=True)
        seed["authorId"] = seed_id
        vod = self._make_video("vod1", length=3600, views=10 ** 6)
        filtered = ts._hub_filter([[stray, vod, seed]], "edm-live", "live")
        self.assertEqual([v["videoId"] for v in filtered], ["seed-live", "stray-live", "vod1"])

    def test_hub_snapshot_prunes_old_entries(self):
        old = dict(self._make_video("ancient1", length=200, views=999999), _firstSeen=int(time.time()) - 500 * 86400)
        with open(ts.HUB_SNAP, "w", encoding="utf-8") as fh:
            json.dump({"us-rap": [old]}, fh)
        ts._hub_snap_record("us-rap", [self._make_video("fresh1", length=200, views=10)])
        ids = [v["videoId"] for v in ts._hub_snap_load()["us-rap"]]
        self.assertEqual(ids, ["fresh1"])   # >400 days old: pruned despite its views

    def test_hub_profile_set_get_clear_validate(self):
        self.assertEqual(ts._hub_profile_get(), "")
        self.assertTrue(ts._hub_profile_set("ru-rap:now"))
        self.assertEqual(ts._hub_profile_get(), "ru-rap:now")
        self.assertFalse(ts._hub_profile_set("nope:now"))
        self.assertFalse(ts._hub_profile_set("us-rap:weird"))
        self.assertFalse(ts._hub_profile_set("us-rap"))
        self.assertEqual(ts._hub_profile_get(), "ru-rap:now")   # unchanged by bad sets
        self.assertTrue(ts._hub_profile_set(""))
        self.assertEqual(ts._hub_profile_get(), "")


class MostReplayed(unittest.TestCase):
    """The "Most replayed" heat line, from YouTube's /next answer."""

    def answer(self, n=100, peak="2140"):
        markers = [{"startMillis": str(i * 2000), "durationMillis": "2000", "intensityScoreNormalized": (i % 10) / 9} for i in range(n)]
        ml = {"markerType": "MARKER_TYPE_HEATMAP", "markers": markers,
              "markersDecoration": {"timedMarkerDecorations": [{"decorationTimeMillis": peak, "label": {"runs": [{"text": "Most replayed"}]}}]}}
        return {"frameworkUpdates": {"entityBatchUpdate": {"mutations": [
            {"payload": {"somethingElse": {}}}, {"payload": {"macroMarkersListEntity": {"markersList": ml}}}]}}}

    def setUp(self):
        ts.heat_cache.clear()

    def test_heat_points_span_and_peak(self):
        h = ts.heat_from_next(self.answer())
        self.assertEqual(len(h["heat"]), 100)
        self.assertEqual(h["heat"][9], 1.0)
        self.assertEqual(h["span"], 200.0)
        self.assertEqual(h["peak"], 2.1)

    def test_no_heat_for_small_videos(self):
        self.assertEqual(ts.heat_from_next({})["heat"], [])
        self.assertEqual(ts.heat_from_next(self.answer(n=3))["heat"], [])
        self.assertIsNone(ts.heat_from_next(self.answer(peak=None))["peak"])

    def test_bad_id_and_cache(self):
        self.assertIn("error", ts.heat_page({"v": "../etc"}))
        calls = []
        real = ts.yt_next
        try:
            ts.yt_next = lambda vid: calls.append(vid) or self.answer()
            a = ts.heat_page({"v": "aaaaaaaaaaa"})
            self.assertEqual(ts.heat_page({"v": "aaaaaaaaaaa"}), a)
            self.assertEqual(calls, ["aaaaaaaaaaa"])
        finally:
            ts.yt_next = real

    def stub_next(self, fn):
        real = ts.yt_next
        ts.yt_next = fn
        self.addCleanup(setattr, ts, "yt_next", real)

    def expires_in(self, vid):
        return ts.heat_cache._data[vid][0] - time.time()

    def test_heat_kept_six_hours_none_ten_minutes(self):
        self.stub_next(lambda vid: self.answer() if vid == "aaaaaaaaaaa" else {})
        self.assertTrue(ts.heat_page({"v": "aaaaaaaaaaa"})["heat"])
        self.assertEqual(ts.heat_page({"v": "bbbbbbbbbbb"})["heat"], [])
        self.assertAlmostEqual(self.expires_in("aaaaaaaaaaa"), ts.HEAT_TTL, delta=5)
        self.assertAlmostEqual(self.expires_in("bbbbbbbbbbb"), ts.HEAT_MISS_TTL, delta=5)

    def test_past_its_time_it_is_asked_again(self):
        ts.heat_cache.put("aaaaaaaaaaa", {"heat": [0.5] * 10, "span": 1, "peak": None}, ttl=-1)
        self.stub_next(lambda vid: self.answer())
        self.assertEqual(len(ts.heat_page({"v": "aaaaaaaaaaa"})["heat"]), 100)

    def test_old_answer_when_youtube_fails(self):
        old = {"heat": [0.5] * 10, "span": 1, "peak": None}
        ts.heat_cache.put("aaaaaaaaaaa", old, ttl=-3600)
        ts.heat_cache.sweep()                                      # a week past its time it's still there

        def down(vid):
            raise urllib.error.URLError("down")
        self.stub_next(down)
        self.assertEqual(ts.heat_page({"v": "aaaaaaaaaaa"}), old)
        self.assertEqual(ts.heat_page({"v": "bbbbbbbbbbb"}), {"heat": [], "span": 0, "peak": None})

    def test_each_answer_is_a_copy(self):
        self.stub_next(lambda vid: self.answer())
        ts.heat_page({"v": "aaaaaaaaaaa"})["heat"].clear()
        self.assertEqual(len(ts.heat_page({"v": "aaaaaaaaaaa"})["heat"]), 100)

    def test_one_request_for_players_asking_at_once(self):
        gate, calls = threading.Event(), []

        def slow(vid):
            calls.append(vid)
            gate.wait(5)
            return self.answer()
        self.stub_next(slow)
        misses = ts.heat_cache.stats()["misses"]
        out = []
        threads = [threading.Thread(target=lambda: out.append(ts.heat_page({"v": "aaaaaaaaaaa"}))) for _ in range(4)]
        for t in threads:
            t.start()
        deadline = time.time() + 5
        while ts.heat_cache.stats()["misses"] - misses < 4 and time.time() < deadline:
            time.sleep(0.01)
        gate.set()
        for t in threads:
            t.join(5)
        self.assertEqual(calls, ["aaaaaaaaaaa"])
        self.assertEqual(len(out), 4)
        self.assertTrue(all(o == out[0] and o["heat"] for o in out))

    def test_dearrow_thumb_checks_its_input(self):
        self.assertEqual(ts.dearrow_thumb({"v": "aaaaaaaaaaa", "t": "1;x"})[0], 400)
        self.assertEqual(ts.dearrow_thumb({"v": "a/b", "t": "1.5"})[0], 400)


class Sidx(unittest.TestCase):
    @staticmethod
    def box(version, timescale, first_offset, refs, earliest=0):
        n = 8 if version else 4
        body = bytes([version, 0, 0, 0]) + (1).to_bytes(4, "big") + timescale.to_bytes(4, "big")
        body += earliest.to_bytes(n, "big") + first_offset.to_bytes(n, "big")
        body += (0).to_bytes(2, "big") + len(refs).to_bytes(2, "big")
        for size, duration, *flag in refs:
            body += (size | (flag[0] if flag else 0)).to_bytes(4, "big")
            body += duration.to_bytes(4, "big") + (0x90000000).to_bytes(4, "big")
        payload = b"sidx" + body
        return (len(payload) + 4).to_bytes(4, "big") + payload

    def test_version_0(self):
        b = self.box(0, 1000, 0, [(1000, 2500), (2000, 4000), (3000, 500)])
        refs, pos = ts._sidx(b)
        self.assertEqual([r[0] for r in refs], [1000, 2000, 3000])
        self.assertEqual([r[1] for r in refs], [2.5, 4.0, 0.5])
        self.assertEqual(pos, len(b))

    def test_version_1(self):
        b = self.box(1, 90000, 0, [(500, 180000), (700, 45000)], earliest=2 ** 33)
        refs, pos = ts._sidx(b)
        self.assertEqual([r[0] for r in refs], [500, 700])
        self.assertEqual([r[1] for r in refs], [2.0, 0.5])
        self.assertEqual(pos, len(b))

    def test_first_offset_moves_the_returned_offset(self):
        for version in (0, 1):
            b = self.box(version, 1000, 64, [(100, 1000)])
            self.assertEqual(ts._sidx(b)[1], len(b) + 64)

    def test_version_1_first_offset_is_64_bit(self):
        b = self.box(1, 1000, 2 ** 32 + 5, [(100, 1000)])
        self.assertEqual(ts._sidx(b)[1], len(b) + 2 ** 32 + 5)

    def test_offset_counts_bytes_before_the_box(self):
        prefix = b"\x00" * 20
        b = self.box(0, 1000, 8, [(100, 1000)])
        self.assertEqual(ts._sidx(prefix + b)[1], len(prefix) + len(b) + 8)

    def test_reference_type_bit_is_not_part_of_the_size(self):
        b = self.box(0, 1000, 0, [(1234, 1000, 0x80000000)])
        self.assertEqual(ts._sidx(b)[0], [(1234, 1.0)])

    def test_no_references(self):
        b = self.box(0, 1000, 0, [])
        self.assertEqual(ts._sidx(b), ([], len(b)))

    def test_without_a_sidx_box(self):
        for data in (b"", b"\x00\x00\x00\x08ftyp", b"sidx", b"\x00sidx"):
            with self.assertRaises(ValueError):
                ts._sidx(data)


class Health(unittest.TestCase):
    def test_health(self):
        h = ts.health()
        self.assertTrue(h["ok"])
        self.assertFalse(h["warp_proxy"])


class InstanceLinks(unittest.TestCase):
    def test_links_are_checked(self):
        raw = json.dumps([{"name": "Hub", "url": "https://home.example/"}, {"name": "TV app", "url": "/y/tv.apk"},
                          {"name": "bad", "url": "javascript:alert(1)"}, {"name": "", "url": "https://x/"},
                          {"name": "other site", "url": "//evil.example/"}, "junk"])
        self.assertEqual(ts._links(raw), [{"name": "Hub", "url": "https://home.example/"}, {"name": "TV app", "url": "/y/tv.apk"}])
        self.assertEqual(ts._links(""), [])
        self.assertEqual(ts._links("not json"), [])
        self.assertEqual(ts._links('{"name": "x"}'), [])


class HlsOneQuality(unittest.TestCase):
    def setUp(self):
        fmt = lambda itag, size, fps, br: {"itag": itag, "url": "u", "init": "0-1", "index": "2-3", "size": size, "fps": fps,
                                           "bitrate": br, "type": 'video/mp4; codecs="avc1.64002a"'}
        self.d = {"adaptiveFormats": [fmt("137", "1920x1080", 30, 4000000), fmt("299", "1920x1080", 60, 6000000),
                                      fmt("136", "1280x720", 30, 2000000), fmt("160", "256x144", 30, 100000),
                                      {"itag": "140", "url": "u", "init": "0-1", "index": "2-3", "bitrate": 128000,
                                       "type": 'audio/mp4; codecs="mp4a.40.2"'}]}
        self._vj = ts._video_json
        self._warm = ts.HLS_WARM_POOL.submit
        ts._video_json = lambda vid: self.d
        ts.HLS_WARM_POOL.submit = lambda *a, **kw: None

    def tearDown(self):
        ts._video_json = self._vj
        ts.HLS_WARM_POOL.submit = self._warm

    def variants(self, h):
        return re.findall(r"\n(\w{11}/\d+)\.m3u8", ts.hls_master("aaaaaaaaaaa", h))

    def test_all_qualities_without_a_cap(self):
        self.assertEqual(self.variants(0), ["aaaaaaaaaaa/160", "aaaaaaaaaaa/136", "aaaaaaaaaaa/137", "aaaaaaaaaaa/299"])

    def test_best_one_up_to_the_cap(self):
        self.assertEqual(self.variants(4320), ["aaaaaaaaaaa/299"])     # 1080p60 over 1080p30
        self.assertEqual(self.variants(720), ["aaaaaaaaaaa/136"])
        self.assertEqual(self.variants(100), ["aaaaaaaaaaa/160"])      # nothing that small: the smallest


class OtherSites(unittest.TestCase):
    """Personal parts answer only TubeHaus' own pages; client addresses can't be made up."""

    class Fake:
        def __init__(self, headers, peer="127.0.0.1"):
            self.headers, self.client_address, self.sent = headers, (peer, 1234), None
            self.close_connection = False

        def send(self, code, obj):
            self.sent = code

    def ask(self, path, headers, peer="127.0.0.1"):
        f = self.Fake(headers, peer)
        return ts.H.cross_site(f, path), f.sent

    def ip(self, xff, peer="127.0.0.1"):
        return ts.H.client_ip(self.Fake({"X-Forwarded-For": xff} if xff else {}, peer))

    def test_which_parts_are_personal(self):
        for p in ("/api/p/yt/lib", "/api/p/yt/pl/new", "/api/p/yt/dl", "/api/p/auth/login", "/api/p/admin/stats"):
            self.assertTrue(ts.personal(p), p)
        for p in ("/api/p/health", "/api/p/live/x.m3u8", "/api/p/hls/aaaaaaaaaaa.m3u8", "/api/p/sub/aaaaaaaaaaa.vtt",
                  "/api/p/yt/dathumb?v=1", "/api/p/auth/check", "/api/v1/videos/aaaaaaaaaaa", "/companion/x"):
            self.assertFalse(ts.personal(p), p)

    def test_own_page_and_apps_pass(self):
        self.assertEqual(self.ask("/api/p/yt/lib", {"Sec-Fetch-Site": "same-origin", "Origin": "https://t.example"}), (False, None))
        self.assertEqual(self.ask("/api/p/yt/lib", {}), (False, None))             # apps and scripts send neither
        self.assertEqual(self.ask("/api/p/yt/lib", {"Origin": "https://t.example", "Host": "t.example"}), (False, None))

    def test_other_sites_are_refused(self):
        self.assertEqual(self.ask("/api/p/yt/lib", {"Sec-Fetch-Site": "cross-site"}), (True, 403))
        self.assertEqual(self.ask("/api/p/yt/pl/new", {"Origin": "https://evil.example", "Host": "t.example"}), (True, 403))
        self.assertEqual(self.ask("/api/p/yt/pl/new", {"Sec-Fetch-Site": "same-site", "Origin": "https://evil.sslip.io",
                                                      "Host": "t.sslip.io"}), (True, 403))
        self.assertEqual(self.ask("/api/p/yt/pl/new", {"Origin": "null", "Host": "t.example"}), (True, 403))

    def test_app_sign_in_page_opens_after_single_sign_on(self):
        # #122: the provider's site sends the browser back, and the last hop to this page counts as cross-site
        top = lambda h: ts.H.top_page(self.Fake(h))
        self.assertTrue(top({"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "navigate", "Sec-Fetch-Dest": "document"}))
        self.assertTrue(top({}))                                                       # older browsers send none
        self.assertFalse(top({"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "cors", "Sec-Fetch-Dest": "empty"}))
        self.assertFalse(top({"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "navigate", "Sec-Fetch-Dest": "iframe"}))
        # the Allow button's post still has to come from the server's own page
        self.assertEqual(self.ask("/api/p/auth/app/allow", {"Sec-Fetch-Site": "cross-site"}), (True, 403))

    def test_playback_stays_open(self):
        self.assertEqual(self.ask("/api/p/live/aaaaaaaaaaa.m3u8", {"Sec-Fetch-Site": "cross-site"}), (False, None))

    def test_client_address(self):
        self.assertEqual(self.ip(""), "127.0.0.1")
        self.assertEqual(self.ip("9.9.9.9"), "9.9.9.9")
        self.assertEqual(self.ip("1.2.3.4, 9.9.9.9"), "9.9.9.9")          # the visitor wrote 1.2.3.4
        self.assertEqual(self.ip("9.9.9.9, 172.18.0.1"), "9.9.9.9")       # nginx, then Caddy
        self.assertEqual(self.ip("192.168.1.5"), "192.168.1.5")                   # at home
        self.assertEqual(self.ip("1.2.3.4", peer="8.8.4.4"), "8.8.4.4") # not from a proxy: ignored

    def test_client_address_behind_cloudflare(self):
        old, ts.PUBLIC_PROXIES = ts.PUBLIC_PROXIES, 1
        try:
            self.assertEqual(self.ip("1.2.3.4, 9.9.9.9, 104.16.0.1"), "9.9.9.9")
        finally:
            ts.PUBLIC_PROXIES = old


class HouseholdAccounts(unittest.TestCase):
    """HT_ACCOUNTS=1 without public mode: one library per account, password change, casting per account."""

    def setUp(self):
        self.old = (ts.ACCOUNTS, ts.PUBLIC_MODE, ts.USERS, getattr(ts._req, "user", None))
        ts.ACCOUNTS, ts.PUBLIC_MODE = True, False
        ts.USERS = os.path.join(tempfile.mkdtemp(prefix="th-users-"), "users.json")
        ts.auth_tries.clear()

    def tearDown(self):
        ts.ACCOUNTS, ts.PUBLIC_MODE, ts.USERS, ts._req.user = self.old
        ts.auth_tries.clear()

    def as_user(self, u):
        ts._req.user = u

    def test_each_account_has_its_own_library(self):
        self.as_user("hh_anna")
        self.assertEqual(ts.ytlib_post("/api/p/yt/pos", {"id": "aaaaaaaaaaa", "t": 30, "len": 100})[0], 200)
        self.as_user("hh_ben")
        self.assertNotIn("aaaaaaaaaaa", ts._yt_load()["pos"])
        ts.ytlib_post("/api/p/yt/pos", {"id": "bbbbbbbbbbb", "t": 5, "len": 100})
        self.as_user("hh_anna")
        self.assertEqual(set(ts._yt_load()["pos"]), {"aaaaaaaaaaa"})
        self.assertTrue(os.path.exists(os.path.join(ts.STATE, "users", "hh_anna", "ytlib.json")))
        self.assertIn("hh_ben", ts._lib_owners())
        self.assertIsNone(ts._lib_owners()[0])                      # and the shared one
        self.assertNotIn("bbbbbbbbbbb", ts._yt_load(None)["pos"])   # nothing went into the shared library

    def test_account_folders_stay_inside_users(self):
        for bad in ("../etc", "a/b", "..", "AB", "x", "", None, "a"*25):
            self.assertIsNone(ts._udir(bad), bad)
        self.assertTrue(ts._udir("hh_anna").endswith(os.path.join("users", "hh_anna")))

    def test_no_accounts_means_the_shared_library(self):
        ts.ACCOUNTS = False
        self.as_user("hh_anna")
        self.assertEqual(ts._ytlib_file(), ts.YTLIB)

    def test_public_instances_keep_libraries_in_browsers(self):
        ts.PUBLIC_MODE = True
        self.as_user("hh_anna")
        self.assertEqual(ts._ytlib_file(), ts.YTLIB)

    def test_first_account_takes_over_the_shared_library(self):
        ts.jsave(ts.YTLIB, {"subs": {"UCaaaaaaaaaaaaaaaaaaaaaa": {"name": "x"}}, "hist": [], "pos": {}})
        try:
            self.assertEqual(ts.auth_signup({"username": "hh_first", "password": "a fine password"}, "7.7.7.7")[0], 200)
            self.assertIn("UCaaaaaaaaaaaaaaaaaaaaaa", ts._yt_load("hh_first")["subs"])
            self.assertEqual(ts.auth_signup({"username": "hh_second", "password": "a fine password"}, "7.7.7.8")[0], 200)
            self.assertEqual(ts._yt_load("hh_second")["subs"], {})
        finally:
            os.remove(ts.YTLIB)

    def test_password_change(self):
        _, d = ts.auth_signup({"username": "hh_pw", "password": "old password 1"}, "8.8.8.1")
        old_cookie = d["cookie"]
        self.assertEqual(ts.auth_password({"old": "wrong one!", "new": "new password 2"}, "hh_pw", "8.8.8.1")[0], 403)
        self.assertEqual(ts.auth_password({"old": "old password 1", "new": "short"}, "hh_pw", "8.8.8.1")[0], 400)
        self.assertEqual(ts.auth_password({"old": "old password 1", "new": "x"}, None, "8.8.8.1")[0], 401)
        code, _ = ts.auth_password({"old": "old password 1", "new": "new password 2"}, "hh_pw", "8.8.8.1")
        self.assertEqual(code, 200)
        self.assertIsNone(ts.session_user(old_cookie))              # other devices are signed out
        self.assertEqual(ts.session_user(ts.session_make("hh_pw", ts.jload(ts.USERS, {})["hh_pw"]["gen"])), "hh_pw")
        self.assertEqual(ts.auth_login({"username": "hh_pw", "password": "new password 2"}, "8.8.8.2")[0], 200)
        self.assertEqual(ts.auth_login({"username": "hh_pw", "password": "old password 1"}, "8.8.8.3")[0], 401)

    def test_casting_stays_within_an_account(self):
        self.as_user("hh_tvowner")
        ts.cast_wait({"id": "tv-living-room", "name": "TV", "tv": "1"})
        self.assertIn("tv-living-room", [x["id"] for x in ts.cast_devices()["devices"]])
        self.as_user("hh_other")
        self.assertNotIn("tv-living-room", [x["id"] for x in ts.cast_devices()["devices"]])
        code, _ = ts.cast_send({"to": "tv-living-room", "cmd": {"type": "toggle"}})
        self.assertEqual(code, 404)
        self.assertEqual(ts.cast_wait({"id": "tv-living-room", "name": "x"}), {"error": "bad id"})

    def test_library_calls_need_a_sign_in(self):
        class F:
            sent = None
            def send(self, code, obj): self.sent = code
        f = F()
        self.as_user(None)
        self.assertTrue(ts.H.needs_sign_in(f, "/api/p/yt/lib"))
        self.assertEqual(f.sent, 401)
        self.assertFalse(ts.H.needs_sign_in(f, "/api/p/auth/login"))
        self.assertFalse(ts.H.needs_sign_in(f, "/api/p/live/aaaaaaaaaaa.m3u8"))
        self.as_user("hh_anna")
        self.assertFalse(ts.H.needs_sign_in(f, "/api/p/yt/lib"))




class CleanCaptions(unittest.TestCase):
    RAW = ("WEBVTT\nKind: captions\nLanguage: en\n\n"
           "00:03:08.000 --> 00:03:09.000 align:start position:0%\n \nhaven't been doing that yet.\n\n"
           "00:03:09.000 --> 00:03:10.500\nhaven't been doing that yet.\n"
           "Now<00:03:09.217><c> is</c><00:03:09.316><c> the</c><00:03:09.417><c> time.</c>\n")

    def test_word_timings_and_settings_go(self):
        out = ts._clean_vtt(self.RAW)
        self.assertNotIn("<", out)
        self.assertNotIn("align:", out)
        self.assertIn("Now is the time.", out)
        # the rolling line shows once
        self.assertEqual(out.count("haven't been doing that yet."), 1)

    def test_line_after_a_pause(self):
        # a cue after a pause has " " as its top line; the words under it belong to the cue and keep its start
        raw = ("WEBVTT\n\n00:00:05.200 --> 00:00:06.230\n \nWhat's<00:00:05.360><c> up,</c><00:00:05.480><c> friend?</c>\n\n"
               "00:00:06.230 --> 00:00:06.240\nWhat's up, friend?\n \n\n"
               "00:00:06.240 --> 00:00:07.790\nWhat's up, friend?\nanother<00:00:06.480><c> video.</c>\n")
        out = ts._clean_vtt(raw)
        self.assertIn("00:00:05.200 --> 00:00:06.230\nWhat's up, friend?\n", out)
        self.assertIn("00:00:06.240 --> 00:00:07.790\nanother video.\n", out)
        self.assertEqual(out.count("What's up, friend?"), 1)


class TitleTranslation(unittest.TestCase):
    def setUp(self):
        self.asked = []
        self.real = ts._translate_auto

        def fake(lines, tl):
            self.asked.append(list(lines))
            return [(None, False) if l == "no answer" else (None, True) if l.startswith("mine:") else ("[%s] %s" % (tl, l), True) for l in lines]
        ts._translate_auto = fake
        ts.tr_mem, ts.tr_saved = {}, 0.0

    def tearDown(self):
        ts._translate_auto = self.real
        ts.tr_mem = None

    def test_translated_once_and_remembered(self):
        code, d = ts.titles_tr({"tl": "ko", "q": ["Why is the sky blue?", "mine: already Korean", "Why is the sky blue?"]})
        self.assertEqual(code, 200)
        self.assertEqual(d["t"], ["[ko] Why is the sky blue?", "mine: already Korean", "[ko] Why is the sky blue?"])
        self.assertEqual(self.asked, [["Why is the sky blue?", "mine: already Korean"]])       # each title once
        ts.titles_tr({"tl": "ko", "q": ["Why is the sky blue?", "mine: already Korean"]})
        self.assertEqual(len(self.asked), 1)                                                   # nothing asked again
        self.assertEqual(ts.jload(ts.TR_FILE, {})["ko"]["Why is the sky blue?"], "[ko] Why is the sky blue?")

    def test_each_language_has_its_own(self):
        ts.titles_tr({"tl": "ko", "q": ["Hello"]})
        self.assertEqual(ts.titles_tr({"tl": "ja", "q": ["Hello"]})[1]["t"], ["[ja] Hello"])
        self.assertEqual(len(self.asked), 2)

    def test_no_answer_is_asked_again_later(self):
        self.assertEqual(ts.titles_tr({"tl": "ko", "q": ["no answer"]})[1]["t"], ["no answer"])
        ts.titles_tr({"tl": "ko", "q": ["no answer"]})
        self.assertEqual(len(self.asked), 2)

    def test_bad_requests_and_limits(self):
        self.assertEqual(ts.titles_tr({"tl": "../x", "q": ["a"]})[0], 400)
        self.assertEqual(ts.titles_tr({"tl": "ko", "q": "a"})[0], 400)
        code, d = ts.titles_tr({"tl": "ko", "q": ["t%d" % i for i in range(200)] + ["x" * 5000]})
        self.assertEqual(len(d["t"]), 60)                                                      # 60 titles a request
        self.assertTrue(all(len(x) <= 300 for q in self.asked for x in q))

    def test_only_so_many_are_kept(self):
        keep, ts.TR_KEEP = ts.TR_KEEP, 5
        try:
            ts.titles_tr({"tl": "ko", "q": ["a%d" % i for i in range(9)]})
            self.assertEqual(list(ts.tr_mem["ko"]), ["a4", "a5", "a6", "a7", "a8"])
        finally:
            ts.TR_KEEP = keep

    def test_not_on_public_instances(self):
        ts.PUBLIC_MODE = True
        try:
            self.assertTrue(ts.public_blocked("POST", "/api/p/yt/tr"))
        finally:
            ts.PUBLIC_MODE = False
        self.assertTrue(ts.personal("/api/p/yt/tr"))            # other web sites can't use it as a translator


class MusicSongsFromAlbums(unittest.TestCase):
    """Music search: a song's album recording first, the music videos and lyric uploads of it left out."""

    def setUp(self):
        self.albums = {
            "MPREb_lovepoem": {"songs": [ts._m_song("aaaaaaaaaaa", "Blueming", "IU", album="Love poem", album_id="MPREb_lovepoem"),
                                         ts._m_song("bbbbbbbbbbb", "Love poem", "IU", album="Love poem", album_id="MPREb_lovepoem")]},
            "MPREb_karaoke": {"songs": [ts._m_song("ccccccccccc", "Blueming", "Karaoke Kings", album="Hits", album_id="MPREb_karaoke")]},
        }
        self._album, self._song_of = ts._album_cached, ts.music_song_of
        ts._album_cached = lambda bid, hl, region: self.albums[bid]
        ts.music_song_of = lambda *a: {}

    def tearDown(self):
        ts._album_cached, ts.music_song_of = self._album, self._song_of

    def test_album_track_first_and_its_videos_dropped(self):
        videos = [ts._m_song("v0000000001", "[MV] IU(아이유) _ Blueming(블루밍)", "1theK (원더케이)"),
                  ts._m_song("v0000000002", "IU Blueming Lyrics (아이유 블루밍 가사)", "Lemoring"),
                  ts._m_song("v0000000003", "[IU] Blueming Live Clip (2019 IU Tour Concert)", "이지금 [IU Official]"),
                  ts._m_song("v0000000004", "Through the Night(밤편지)", "이지금 [IU Official]")]
        albums = [{"id": "MPREb_karaoke", "sub": "Single • Karaoke Kings • 2020", "kind": "album"},
                  {"id": "MPREb_lovepoem", "sub": "EP • IU • 2019", "kind": "album"}]
        out = ts.music_songs_first_from_albums("아이유 블루밍", [], albums, videos, "ko", "KR")
        self.assertEqual(out[0]["id"], "aaaaaaaaaaa")                  # IU's own recording, not the karaoke album
        ids = [s["id"] for s in out]
        self.assertNotIn("ccccccccccc", ids)
        self.assertNotIn("v0000000001", ids)                          # the music video of the same song
        self.assertNotIn("v0000000002", ids)                          # a lyric upload of it
        self.assertEqual(ids[-1], "v0000000003")                      # a live version: kept, last
        self.assertIn("v0000000004", ids)                             # another song stays

    def test_nothing_found_keeps_the_videos(self):
        videos = [ts._m_song("v0000000009", "Some vlog", "Someone")]
        self.assertEqual(ts.music_songs_first_from_albums("abc xyz", [], [], videos, "en", "US"), videos)



class MemoryCaches(unittest.TestCase):
    UCID = "UC" + "memcachetest" + "0" * 10      # its own: other tests subscribe to UCaaa... and fetch it behind

    def setUp(self):
        self._it_call = ts.it_call
        self.calls = 0

        def fake(endpoint, body, **k):
            self.calls += 1
            return {"contents": {"page": body["browseId"]}}
        ts.it_call = fake
        self.saved = [(c, dict(c)) for c in (ts.eng_ch_cache, ts.api_cache, ts.vid_cache)]
        for c, _ in self.saved:
            c.clear()

    def tearDown(self):
        ts.it_call = self._it_call
        for c, before in self.saved:
            c.clear()
            c.update(before)

    def test_feed_reads_dont_keep_channel_pages(self):
        quiet = ts.ch_unkept(lambda: ts._ch_browse(self.UCID, "en", "US"))
        self.assertEqual(quiet(), {"contents": {"page": self.UCID}})
        self.assertEqual(ts.eng_ch_cache, {})
        ts._ch_browse(self.UCID, "en", "US")                      # someone opening the channel: kept
        self.assertEqual(len(ts.eng_ch_cache), 1)
        quiet()                                                    # and a feed read still uses it
        self.assertEqual(self.calls, 2)

    def test_pages_are_kept_again_after_a_feed_read_fails(self):
        def boom():
            raise RuntimeError("YouTube")
        with self.assertRaises(RuntimeError):
            ts.ch_unkept(boom)()
        ts._ch_browse(self.UCID, "en", "US")
        self.assertEqual(len(ts.eng_ch_cache), 1)

    def test_a_stale_answer_refreshed_behind_a_feed_read_keeps_no_page(self):
        path = f"/api/v1/channels/{self.UCID}/videos"
        key = (path, (), "", "")
        ts.api_cache[key] = (time.time() - 700, 200, {"videos": [], "continuation": None})   # past its TTL, not stale
        started = []

        class Caught:                                              # the refresh thread, run below by hand: no timing
            def __init__(self, target, args, **k):
                started.append((target, args))

            def start(self):
                pass
        thread = ts.threading.Thread
        ts.threading.Thread = Caught
        try:
            code, _ = ts.ch_unkept(lambda: ts.eng_api(path, {}))()
        finally:
            ts.threading.Thread = thread
        self.assertEqual(code, 200)
        self.assertEqual(len(started), 1)
        target, args = started[0]
        target(*args)                                              # in this thread, outside ch_unkept
        self.assertEqual(self.calls, 1)                            # it was refreshed behind the answer...
        self.assertEqual(ts.eng_ch_cache, {})                      # ...without keeping the page
        self.assertNotIn(key, ts.api_busy)

    def test_feed_jobs_are_marked(self):
        self.assertEqual(ts.yt_feed_one.__name__, "yt_feed_one")
        for fn in (ts.yt_feed_one, ts.yt_fill_thumbs):
            self.assertEqual(fn.__code__.co_name, "run", fn.__name__ + " isn't wrapped by ch_unkept")

    def test_gc_drops_only_entries_too_old_to_be_served(self):
        now = time.time()
        ts.eng_ch_cache.update({"old": (now - ts.CH_TTL - 1, {}), "new": (now - 5, {})})
        ts.api_cache.update({"old": (now - ts.API_STALE - 1, 200, {}), "stale but served": (now - ts.API_STALE + 60, 200, {})})
        ts.vid_cache.update({"old": (now - ts.VID_STALE - 1, 200, b"{}"), "new": (now, 200, b"{}")})
        ts.mem_gc()
        self.assertEqual(set(ts.eng_ch_cache), {"new"})
        self.assertEqual(set(ts.api_cache), {"stale but served"})
        self.assertEqual(set(ts.vid_cache), {"new"})

    @unittest.skipUnless(platform.libc_ver()[0] == "glibc", "glibc only")
    def test_malloc_trim_found_on_glibc(self):
        self.assertIsNotNone(ts._malloc_trim)


class CacheClass(unittest.TestCase):
    """ts.Cache: byte budget, ttl/stale/keep, LRU, single-flight, sweep, stats."""

    def make(self, max_bytes=10000, ttl=60, **k):
        name = "test-%d" % id(self)
        c = ts.Cache(name, max_bytes / (1024 * 1024), ttl, **k)
        self.addCleanup(ts.CACHES.pop, name, None)
        return c

    def test_registered_by_name(self):
        c = self.make()
        self.assertIs(ts.CACHES[c.name], c)
        self.assertIs(ts.CACHES["heat"], ts.heat_cache)

    def test_fresh_stale_and_gone(self):
        c = self.make(stale=60)
        c.put("fresh", 1)
        c.put("stale", 2, ttl=-10)
        c.put("gone", 3, ttl=-61)
        self.assertEqual([c.get(k) for k in ("fresh", "stale", "gone", "never")], [1, 2, None, None])
        self.assertEqual(c.get("gone", allow_expired=True), 3)
        self.assertEqual(c.stats()["hits"], 2)
        self.assertEqual(c.stats()["misses"], 2)                  # the expired read counts as neither

    def test_ttl_from_the_value(self):
        c = self.make(ttl=lambda v: 60 if v else -1)
        c.put("full", [1])
        c.put("empty", [])
        self.assertEqual(c.get("full"), [1])
        self.assertIsNone(c.get("empty"))
        c.put("empty", [], ttl=60)                                 # an explicit ttl wins
        self.assertEqual(c.get("empty"), [])

    def test_json_values_are_copies(self):
        c = self.make()
        v = {"a": [1, 2]}
        c.put("k", v)
        v["a"].append(3)
        c.get("k")["a"].append(4)
        self.assertEqual(c.get("k"), {"a": [1, 2]})
        fetched = c.get_or_fetch("f", lambda: {"b": [1]})
        fetched["b"].append(2)
        self.assertEqual(c.get("f"), {"b": [1]})

    def test_bytes_store(self):
        c = self.make(store="bytes")
        c.put("k", b"\x00\xffabc")
        self.assertEqual(c.get("k"), b"\x00\xffabc")
        self.assertEqual(c.stats()["bytes"], 5)

    def test_least_recently_used_goes_first_by_bytes(self):
        c = self.make(max_bytes=30)
        for k in "abc":
            c.put(k, "x" * 8)                                      # 10 bytes each as JSON
        self.assertEqual(c.stats()["bytes"], 30)
        c.get("a")                                                 # used: b is now the oldest
        c.put("d", "x" * 8)
        self.assertEqual([c.get(k) is not None for k in "abcd"], [True, False, True, True])
        self.assertEqual(c.stats()["evictions"], 1)
        c.put("a", "x" * 18)                                       # replaced: its old size is given back
        self.assertEqual(c.stats()["bytes"], 30)
        self.assertEqual(len(c), 2)

    def test_a_value_over_the_budget_is_not_kept(self):
        c = self.make(max_bytes=30)
        c.put("a", "x")
        c.put("big", "x" * 100)
        self.assertIsNone(c.get("big"))
        self.assertEqual(c.get("a"), "x")
        self.assertEqual(c.stats()["evictions"], 0)

    def test_sweep_keeps_what_can_still_be_read(self):
        c = self.make(stale=10, keep=100)
        c.put("fresh", 1)
        c.put("kept", 2, ttl=-50)
        c.put("dead", 3, ttl=-101)
        self.assertEqual(c.sweep(), 1)
        self.assertEqual(c.get("kept", allow_expired=True), 2)
        self.assertEqual(c.sweep(time.time() + 200), 2)
        self.assertEqual(c.stats()["entries"], 0)
        self.assertEqual(c.stats()["bytes"], 0)

    def test_sweep_without_stale_or_keep_drops_at_ttl(self):
        c = self.make()
        c.put("a", 1, ttl=-1)
        c.put("b", 1)
        c.sweep()
        self.assertEqual(len(c), 1)

    def test_clear(self):
        c = self.make()
        c.put("a", 1)
        c.clear()
        self.assertEqual((len(c), c.stats()["bytes"]), (0, 0))

    def test_stats(self):
        c = self.make(max_bytes=1024)
        c.put("a", 1)
        c.get("a")
        c.get("b")
        self.assertEqual(c.stats(), {"entries": 1, "bytes": 1, "hits": 1, "misses": 1, "evictions": 0, "max_bytes": 1024})

    def test_get_or_fetch_fresh_hit_doesnt_fetch(self):
        c = self.make()
        calls = []
        self.assertEqual(c.get_or_fetch("k", lambda: calls.append(1) or "v"), "v")
        self.assertEqual(c.get_or_fetch("k", lambda: calls.append(1) or "w"), "v")
        self.assertEqual(calls, [1])

    def test_stale_is_answered_and_fetched_again_behind(self):
        c = self.make(stale=60)
        c.put("k", "old", ttl=-1)
        started = []

        class Caught:                                              # the refresh thread, run below by hand
            def __init__(self, target, args, **k):
                started.append((target, args))

            def start(self):
                pass
        thread = ts.threading.Thread
        ts.threading.Thread = Caught
        try:
            self.assertEqual(c.get_or_fetch("k", lambda: "new"), "old")
            self.assertEqual(c.get_or_fetch("k", lambda: "newer"), "old")   # one refresh at a time
        finally:
            ts.threading.Thread = thread
        self.assertEqual(len(started), 1)
        target, args = started[0]
        target(*args)
        self.assertEqual(c.get("k"), "new")
        self.assertEqual(c._busy, {})

    def test_a_failed_refresh_behind_is_logged_and_released(self):
        c = self.make(stale=60)
        c.put("k", "old", ttl=-1)
        logged = []
        log = ts.log
        ts.log = lambda tag, msg, *a, **k: logged.append(tag)
        try:
            ev = threading.Event()
            c._busy["k"] = ev

            def boom():
                raise RuntimeError("YouTube")
            c._fetch_put("k", boom, None, ev)
        finally:
            ts.log = log
        self.assertEqual(logged, ["cache:" + c.name])
        self.assertEqual(c._busy, {})
        self.assertTrue(ev.is_set())
        self.assertEqual(c.get("k"), "old")

    def run_together(self, c, fetch, n=6):
        """n threads ask for one missing key at once; returns their answers (or exceptions)"""
        gate, out = threading.Event(), []

        def one():
            try:
                out.append(c.get_or_fetch("k", lambda: fetch(gate)))
            except Exception as e:
                out.append(e)
        threads = [threading.Thread(target=one) for _ in range(n)]
        for t in threads:
            t.start()
        deadline = time.time() + 5
        while c.stats()["misses"] < n and time.time() < deadline:    # all have looked and found nothing
            time.sleep(0.01)
        gate.set()
        for t in threads:
            t.join(5)
        return out

    def test_single_flight_one_fetch_for_many(self):
        c = self.make()
        calls = []

        def fetch(gate):
            calls.append(1)
            gate.wait(5)
            return {"v": 1}
        out = self.run_together(c, fetch)
        self.assertEqual(calls, [1])
        self.assertEqual(out, [{"v": 1}] * 6)
        self.assertEqual(c._busy, {})

    def test_single_flight_error_waiters_fetch_themselves(self):
        c = self.make()
        calls = []

        def fetch(gate):
            calls.append(1)
            if len(calls) == 1:
                gate.wait(5)
                raise RuntimeError("YouTube")
            return "v"
        out = self.run_together(c, fetch)
        self.assertEqual(sum(isinstance(o, RuntimeError) for o in out), 1)   # the one that asked first
        self.assertEqual(out.count("v"), 5)
        self.assertGreaterEqual(len(calls), 2)
        self.assertEqual(c.get("k"), "v")
        self.assertEqual(c._busy, {})

    def test_mem_gc_sweeps_and_logs_each_cache(self):
        c = self.make()
        c.put("a", 1, ttl=-1)
        logged = []
        log = ts.log
        ts.log = lambda tag, msg, *a, **k: logged.append((tag, k.get("every")))
        try:
            ts.mem_gc()
        finally:
            ts.log = log
        self.assertEqual(len(c), 0)
        self.assertIn(("cache:" + c.name, ts.CACHE_STATS_EVERY), logged)
        self.assertIn(("cache:heat", ts.CACHE_STATS_EVERY), logged)

class FeedPersist(unittest.TestCase):
    """The subscription feed is saved after each refresh and read back at startup, so a restart doesn't ask
    every channel's Videos tab for lengths again."""
    CID = "UC" + "feedpersist" + "0" * 11        # its own: other tests leave feed fetches running behind
    VISITOR = "UC" + "feedvisitor" + "0" * 11
    RSS = ('<feed xmlns="http://www.w3.org/2005/Atom" xmlns:yt="http://www.youtube.com/xml/schemas/2015">'
           '<entry><yt:videoId>rss00000001</yt:videoId><title>One</title>'
           '<published>2026-11-20T10:00:00+00:00</published></entry>'
           '<entry><yt:videoId>rss00000002</yt:videoId><title>Two</title>'
           '<published>2026-11-21T10:00:00+00:00</published></entry></feed>').encode()

    def setUp(self):
        self.dir = tempfile.mkdtemp(dir=STATE)
        self.path = os.path.join(self.dir, "feed.json")
        self.old_get, self.old_inv, self.old_updated = ts.get, ts._inv, ts.yt_feed["updated"]
        self.calls = []
        ts.RSS_DOWN.update(until=0, fails=0)
        ts.CH_GONE.pop(self.CID, None)
        for c in (self.CID, self.VISITOR):
            ts.yt_feed["items"].pop(c, None)

    def tearDown(self):
        ts.get, ts._inv = self.old_get, self.old_inv
        ts.yt_feed["updated"] = self.old_updated
        ts.RSS_DOWN.update(until=0, fails=0)
        for c in (self.CID, self.VISITOR):
            ts.yt_feed["items"].pop(c, None)

    def entry(self, vid, **k):
        return dict({"id": vid, "title": "T", "author": "Chan", "authorId": self.CID, "published": 1790000000,
                     "views": 1, "short": False, "len": 300}, **k)

    def write(self, v):
        with open(self.path, "w", encoding="utf-8") as f:
            f.write(v if isinstance(v, str) else json.dumps(v))

    def fake(self):
        page = json.dumps({"videos": [{"videoId": "rss00000001", "lengthSeconds": 61},
                                      {"videoId": "rss00000002", "lengthSeconds": 62}]}).encode()

        def get(url, *a, **k):
            self.calls.append(url)
            if "feeds/videos.xml" in url:
                return self.RSS
            raise AssertionError("only the RSS feed is fetched directly: " + url)

        def inv(path, *a, **k):
            self.calls.append(path)
            return page
        ts.get, ts._inv = get, inv

    def mine(self, part):                        # other tests' feed fetches may run through the stubs too
        return [u for u in self.calls if part in u and (self.CID in u or "/rss0000000" in u)]

    def test_missing_file(self):
        self.assertEqual(ts.feed_load(os.path.join(self.dir, "none.json")), 0)
        self.assertNotIn(self.CID, ts.yt_feed["items"])

    def test_corrupt_file(self):
        self.write('{"updated": 1, "items": {')
        self.assertEqual(ts.feed_load(self.path), 0)
        self.write("[1, 2]")
        self.assertEqual(ts.feed_load(self.path), 0)
        self.assertNotIn(self.CID, ts.yt_feed["items"])

    def test_old_or_future_file_is_ignored(self):
        for at in (time.time() - ts.FEED_MAX_AGE - 60, time.time() + 3600, "yesterday", None):
            self.write({"updated": at, "items": {self.CID: [self.entry("old00000001")]}})
            self.assertEqual(ts.feed_load(self.path), 0, at)
        self.assertNotIn(self.CID, ts.yt_feed["items"])

    def test_valid_file_drops_only_bad_entries(self):
        at = time.time() - 1000
        self.write({"updated": at, "items": {
            self.CID: [self.entry("ok000000001"), {"id": 5, "published": 1}, {"id": "x", "published": "1"},
                       {"id": "y", "published": True}, {"published": 1}, "junk"],
            "not a channel": [self.entry("bad00000001")], self.VISITOR: "junk"}})
        self.assertEqual(ts.feed_load(self.path), 1)
        self.assertEqual([e["id"] for e in ts.yt_feed["items"][self.CID]], ["ok000000001"])
        self.assertNotIn("not a channel", ts.yt_feed["items"])
        self.assertNotIn(self.VISITOR, ts.yt_feed["items"])
        self.assertGreaterEqual(ts.yt_feed["updated"], at)     # its saved time (a refresh behind may be newer)
        self.assertLess(ts.yt_feed["updated"], time.time() - 900)   # so the feed endpoint still refreshes

    def test_save_writes_only_subscriptions(self):
        ts.yt_feed["items"][self.CID] = [self.entry("sub00000001")]
        ts.yt_feed["items"][self.VISITOR] = [self.entry("vis00000001", authorId=self.VISITOR)]   # public mode
        ts.feed_save([self.CID, "UC" + "nothingyet" + "0" * 12], self.path)
        with open(self.path, encoding="utf-8") as f:
            d = json.load(f)
        self.assertEqual(set(d["items"]), {self.CID})
        self.assertEqual(d["items"][self.CID][0]["id"], "sub00000001")
        self.assertIn("updated", d)

    def test_nothing_to_save_keeps_the_file(self):
        self.write({"updated": 1, "items": {}})
        ts.feed_save([self.CID], self.path)                     # no feed yet (YouTube down): the old file stays
        with open(self.path, encoding="utf-8") as f:
            self.assertEqual(json.load(f), {"updated": 1, "items": {}})
        ts.feed_save([], os.path.join(self.dir, "new.json"))
        self.assertFalse(os.path.exists(os.path.join(self.dir, "new.json")))

    def test_after_a_restart_a_known_channel_asks_no_channel_page(self):
        self.write({"updated": time.time() - 3600, "items": {self.CID: [
            self.entry("rss00000001", len=600), self.entry("rss00000002", len=0, lenAsked=True)]}})
        self.assertEqual(ts.feed_load(self.path), 1)
        self.fake()
        ts.yt_feed_one(self.CID)
        self.assertEqual(len(self.mine("feeds/videos.xml")), 1)
        self.assertEqual(self.mine("/api/v1/"), [])            # neither the Videos tab nor a video one by one
        got = {e["id"]: e for e in ts.yt_feed["items"][self.CID]}
        self.assertEqual((got["rss00000001"]["len"], got["rss00000002"]["len"]), (600, 0))
        self.assertTrue(got["rss00000002"]["lenAsked"])        # a past live's 0 isn't asked again
        ts.yt_feed["items"].pop(self.CID)                      # without the saved feed: the Videos tab is read
        ts.yt_feed_one(self.CID)
        self.assertEqual(self.mine("/api/v1/channels/"), ["/api/v1/channels/%s/videos" % self.CID])
        self.assertEqual([e["len"] for e in ts.yt_feed["items"][self.CID]], [61, 62])



class ImageCache(unittest.TestCase):
    """eng_img caches successful Google/YouTube images in memory with LRU byte eviction."""

    def setUp(self):
        self._orig_fetch = ts._img_fetch_ka
        self._orig_max_bytes = ts._IMG_CACHE_MAX_BYTES
        with ts._IMG_CACHE_LK:
            ts._IMG_CACHE.clear()
            ts._IMG_CACHE_BYTES = 0

    def tearDown(self):
        ts._img_fetch_ka = self._orig_fetch
        ts._IMG_CACHE_MAX_BYTES = self._orig_max_bytes
        with ts._IMG_CACHE_LK:
            ts._IMG_CACHE.clear()
            ts._IMG_CACHE_BYTES = 0

    def test_cached_on_second_request(self):
        calls = []
        def fake_fetch(url, timeout=20):
            calls.append(url)
            return 200, "image/jpeg", b"JPEGDATA"
        ts._img_fetch_ka = fake_fetch
        r1 = ts.eng_img("/vi/aaaaaaaaaaa/mqdefault.jpg")
        r2 = ts.eng_img("/vi/aaaaaaaaaaa/mqdefault.jpg")
        self.assertEqual(r1, (200, "image/jpeg", b"JPEGDATA"))
        self.assertEqual(r2, r1)
        self.assertEqual(len(calls), 1)

    def test_non_200_not_cached(self):
        calls = []
        def fake_fetch(url, timeout=20):
            calls.append(url)
            return 404, "text/plain", b"not found"
        ts._img_fetch_ka = fake_fetch
        self.assertEqual(ts.eng_img("/vi/bbbbbbbbbbb/mqdefault.jpg")[0], 404)
        self.assertEqual(ts.eng_img("/vi/bbbbbbbbbbb/mqdefault.jpg")[0], 404)
        self.assertEqual(len(calls), 2)

    def test_byte_budget_evicts_oldest(self):
        ts._IMG_CACHE_MAX_BYTES = 10
        ts._img_fetch_ka = lambda url, timeout=20: (200, "image/jpeg", b"123456")
        ts.eng_img("/vi/ccccccccccc/mqdefault.jpg")
        ts.eng_img("/vi/ddddddddddd/mqdefault.jpg")
        with ts._IMG_CACHE_LK:
            self.assertEqual(len(ts._IMG_CACHE), 1)
            self.assertLessEqual(ts._IMG_CACHE_BYTES, 10)


class HlsMasterWarmup(unittest.TestCase):
    """hls_master pre-warms the selected video and default audio media playlists on a dedicated pool,
    and hls_media shares in-flight builds between warmups and client requests."""

    def setUp(self):
        self._orig_vj = ts._video_json
        self._orig_submit = ts.HLS_WARM_POOL.submit
        self._orig_build = ts._hls_media_build
        self._orig_wait_timeout = ts.HLS_WAIT_TIMEOUT
        with ts.hls_lk:
            ts.hls_cache.clear()
            ts.hls_wait.clear()

    def tearDown(self):
        ts._video_json = self._orig_vj
        ts.HLS_WARM_POOL.submit = self._orig_submit
        ts._hls_media_build = self._orig_build
        ts.HLS_WAIT_TIMEOUT = self._orig_wait_timeout
        with ts.hls_lk:
            ts.hls_cache.clear()
            ts.hls_wait.clear()

    def _wrap_wait_event(self, key, entered):
        with ts.hls_lk:
            ev = ts.hls_wait[key]
            orig_wait = ev.wait
            def tracked_wait(timeout=None):
                entered.set()
                return orig_wait(timeout)
            ev.wait = tracked_wait

    def test_submits_video_and_audio_warmup(self):
        ts._video_json = lambda vid: {
            "adaptiveFormats": [
                {"itag": "137", "type": 'video/mp4; codecs="avc1.640028"', "size": "1920x1080",
                 "bitrate": "3000000", "fps": 30, "index": "0-100", "init": "0-50", "url": "https://rr1.googlevideo.com/v"},
                {"itag": "140", "type": 'audio/mp4; codecs="mp4a.40.2"', "bitrate": "128000",
                 "index": "0-100", "init": "0-50", "url": "https://rr1.googlevideo.com/a"},
            ]
        }
        submitted = []
        ts.HLS_WARM_POOL.submit = lambda fn, *a, **kw: submitted.append(a)
        m3u = ts.hls_master("eeeeeeeeeee", h=1080)
        self.assertIn("eeeeeeeeeee/137.m3u8", m3u)
        self.assertEqual(submitted, [("eeeeeeeeeee", "137"), ("eeeeeeeeeee", "140")])

    def test_hls_media_deduplicates_inflight_requests(self):
        import threading
        started, entered, release = threading.Event(), threading.Event(), threading.Event()
        calls = []

        def slow_build(vid, itag):
            calls.append((vid, itag))
            started.set()
            release.wait(5)
            text = "#EXTM3U\n#EXT-X-ENDLIST\n"
            with ts.hls_lk:
                ts.hls_cache[(vid, itag)] = (ts.time.time(), text)
            return text

        ts._hls_media_build = slow_build
        results = []
        t1 = threading.Thread(target=lambda: results.append(ts.hls_media("fffffffffff", "137")))
        t1.start()
        self.assertTrue(started.wait(5))
        self._wrap_wait_event(("fffffffffff", "137"), entered)
        t2 = threading.Thread(target=lambda: results.append(ts.hls_media("fffffffffff", "137")))
        t2.start()
        self.assertTrue(entered.wait(5))
        release.set()
        t1.join(5)
        t2.join(5)
        self.assertEqual(len(calls), 1)
        self.assertEqual(results, ["#EXTM3U\n#EXT-X-ENDLIST\n", "#EXTM3U\n#EXT-X-ENDLIST\n"])

    def test_hls_media_releases_waiter_on_failure_with_active_follower(self):
        import threading
        started, entered, release = threading.Event(), threading.Event(), threading.Event()
        calls = []
        errs, results = [], []

        def flaky_build(vid, itag):
            calls.append((vid, itag))
            if len(calls) == 1:
                started.set()
                release.wait(5)
                raise RuntimeError("boom")
            text = "#EXTM3U\n#EXT-X-ENDLIST\n"
            with ts.hls_lk:
                ts.hls_cache[(vid, itag)] = (ts.time.time(), text)
            return text

        def run_owner():
            try:
                ts.hls_media("ggggggggggg", "137")
            except RuntimeError as e:
                errs.append(e)

        ts._hls_media_build = flaky_build
        t1 = threading.Thread(target=run_owner)
        t1.start()
        self.assertTrue(started.wait(5))
        self._wrap_wait_event(("ggggggggggg", "137"), entered)
        t2 = threading.Thread(target=lambda: results.append(ts.hls_media("ggggggggggg", "137")))
        t2.start()
        self.assertTrue(entered.wait(5))
        release.set()
        t1.join(5)
        t2.join(5)
        self.assertEqual(len(errs), 1)
        self.assertEqual(results, ["#EXTM3U\n#EXT-X-ENDLIST\n"])
        self.assertEqual(len(calls), 2)
        with ts.hls_lk:
            self.assertNotIn(("ggggggggggg", "137"), ts.hls_wait)

    def test_hls_media_timeout_does_not_duplicate_active_build(self):
        import threading
        started, entered, release = threading.Event(), threading.Event(), threading.Event()
        calls, errs = [], []
        ts.HLS_WAIT_TIMEOUT = 0.05

        def slow_build(vid, itag):
            calls.append((vid, itag))
            started.set()
            release.wait(5)
            text = "#EXTM3U\n#EXT-X-ENDLIST\n"
            with ts.hls_lk:
                ts.hls_cache[(vid, itag)] = (ts.time.time(), text)
            return text

        def run_follower():
            try:
                ts.hls_media("hhhhhhhhhhh", "137")
            except TimeoutError as e:
                errs.append(e)

        ts._hls_media_build = slow_build
        t1 = threading.Thread(target=lambda: ts.hls_media("hhhhhhhhhhh", "137"))
        t1.start()
        self.assertTrue(started.wait(5))
        self._wrap_wait_event(("hhhhhhhhhhh", "137"), entered)
        t2 = threading.Thread(target=run_follower)
        t2.start()
        self.assertTrue(entered.wait(5))
        t2.join(5)
        release.set()
        t1.join(5)
        self.assertEqual(len(errs), 1)
        self.assertEqual(len(calls), 1)



class ImgProxyTest(unittest.TestCase):
    def test_proxy_in_environment_goes_through_pic(self):
        calls = []

        class R:
            headers = {"Content-Type": "image/webp"}

            def read(self):
                return b"img"

        old_pic, old_conn = ts.PIC, ts.http.client.HTTPSConnection
        old_env = {k: os.environ.get(k) for k in ("HTTPS_PROXY", "https_proxy", "NO_PROXY", "no_proxy")}
        try:
            for k in old_env:
                os.environ.pop(k, None)
            os.environ["HTTPS_PROXY"] = "http://127.0.0.1:3128"

            class P:
                def open(self, req, timeout=None):
                    calls.append(req.full_url)
                    return R()

            ts.PIC = P()

            def no_direct(*a, **k):
                raise AssertionError("a direct connection was opened despite HTTPS_PROXY")

            ts.http.client.HTTPSConnection = no_direct
            status, ctype, body = ts._img_fetch_ka("https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg")
            self.assertEqual((status, ctype, body), (200, "image/webp", b"img"))
            self.assertEqual(calls, ["https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg"])
        finally:
            ts.PIC, ts.http.client.HTTPSConnection = old_pic, old_conn
            for k, v in old_env.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v


class CircuitBreaker(unittest.TestCase):
    def setUp(self):
        self._saved_cb = dict(ts._CB)
        ts._CB.clear()

    def tearDown(self):
        ts._CB.clear()
        ts._CB.update(self._saved_cb)

    def test_cb_check_ok_when_no_failures(self):
        ok, delay = ts._cb_check("videos")
        self.assertTrue(ok)
        self.assertEqual(delay, 0)

    def test_cb_record_success_clears_failures(self):
        ts._cb_record("videos", False)
        ts._cb_record("videos", False)
        self.assertEqual(ts._CB["videos"]["fails"], 2)
        ts._cb_record("videos", True)
        self.assertNotIn("videos", ts._CB)

    def test_cb_opens_after_max_failures(self):
        for _ in range(ts._CB_MAX_FAILS):
            ts._cb_record("search", False)
        st = ts._CB["search"]
        self.assertTrue(st["open_until"] > time.time())
        ok, delay = ts._cb_check("search")
        self.assertFalse(ok)
        self.assertGreater(delay, 0)

    def test_cb_key_extracts_endpoint_segment(self):
        self.assertEqual(ts._cb_key("/api/v1/videos/abc"), "videos")
        self.assertEqual(ts._cb_key("/api/v1/search"), "search")
        self.assertEqual(ts._cb_key("/api/v1/channels/UCx"), "channels")

    def test_cb_key_bare_endpoint_names(self):
        self.assertEqual(ts._cb_key("videos"), "videos")
        self.assertEqual(ts._cb_key("visitor_id"), "visitor_id")
        self.assertEqual(ts._cb_key(""), "")
        self.assertEqual(ts._cb_key("/"), "/")

    def test_health_exposes_circuit_state(self):
        h = ts.health()
        self.assertEqual(h["circuits"], {})
        for _ in range(ts._CB_MAX_FAILS):
            ts._cb_record("videos", False)
        c = ts.health()["circuits"]["videos"]
        self.assertEqual(c["fails"], ts._CB_MAX_FAILS)
        self.assertTrue(c["open"])
        self.assertGreater(c["retry_in"], 0)

    def test_tb_frames_deepest_function(self):
        def boom_inner():
            raise ValueError("x")
        try:
            boom_inner()
        except ValueError as e:
            frames = ts._tb_frames(e)
        self.assertIn("boom_inner", frames)
        self.assertIn("test_server.py", frames)


class PartyRooms(unittest.TestCase):
    def setUp(self):
        with ts.party_cond:
            ts.parties.clear()

    def tearDown(self):
        with ts.party_cond:
            ts.parties.clear()

    def create(self, **kw):
        code, d = ts.party_create({"v": "dQw4w9WgXcQ", "t": 12, "playing": True, "name": "Ann", **kw})
        self.assertEqual(code, 200)
        return d

    def test_create_rejects_bad_video_and_sanitizes_name(self):
        self.assertEqual(ts.party_create({"v": "nope"})[0], 400)
        d = ts.party_create({"v": "dQw4w9WgXcQ", "name": "<b>\x01Bo\x02</b>"})[1]
        self.assertEqual(d["members"], ["bBo/b"])
        self.assertEqual(len(d["code"]), 6)
        self.assertTrue(set(d["code"]) <= set(ts.PARTY_CODE))
        d = ts.party_create({"v": "dQw4w9WgXcQ", "name": "  "})[1]
        self.assertEqual(d["members"], ["Guest"])

    def test_state_time_is_clamped_and_tolerates_junk(self):
        d = self.create(t=10 ** 9)
        self.assertEqual(d["state"]["t"], 86400.0)
        d = self.create(t=-5)
        self.assertEqual(d["state"]["t"], 0.0)
        d = self.create(t="abc")
        self.assertEqual(d["state"]["t"], 0.0)

    def test_join_leave_and_membership(self):
        d = self.create()
        code, me = d["code"], d["me"]
        self.assertEqual(ts.party_join({"code": "ZZZZZZ"})[0], 404)
        code2, joined = ts.party_join({"code": code.lower(), "name": "Ben"})
        self.assertEqual(code2, 200)
        self.assertEqual(sorted(joined["members"]), ["Ann", "Ben"])
        # rejoining with your member id keeps one seat
        _, again = ts.party_join({"code": code, "name": "Ben", "me": joined["me"]})
        self.assertEqual(len(again["members"]), 2)
        self.assertEqual(ts.party_update({"code": code, "me": "stranger", "say": "hi"})[0], 404)
        self.assertEqual(ts.party_update({"code": code, "me": joined["me"], "leave": True})[0], 200)
        self.assertEqual(ts.party_wait({"code": code, "me": joined["me"], "since": "0"})[0], 404)
        self.assertEqual(ts.party_wait({"code": code, "me": me, "since": "0"})[0], 200)

    def test_chat_reactions_and_state_updates(self):
        d = self.create()
        code, me = d["code"], d["me"]
        for i in range(60):
            ts.party_update({"code": code, "me": me, "say": f"msg {i}\x07"})
        _, view = ts.party_wait({"code": code, "me": me, "since": "0"})
        self.assertEqual(len(view["chat"]), 50)
        self.assertEqual(view["chat"][-1]["text"], "msg 59")
        ts.party_update({"code": code, "me": me, "react": "🔥"})
        _, view = ts.party_wait({"code": code, "me": me, "since": "0"})
        self.assertEqual([x["e"] for x in view["reacts"]], ["🔥"])
        # an unknown reaction is ignored, not treated as a state reset
        ts.party_update({"code": code, "me": me, "react": "💥"})
        _, view = ts.party_wait({"code": code, "me": me, "since": "0"})
        self.assertEqual(view["state"]["t"], 12)
        self.assertTrue(view["state"]["playing"])
        ts.party_update({"code": code, "me": me, "v": "abc123XYZ_-", "t": 99, "playing": False})
        _, view = ts.party_wait({"code": code, "me": me, "since": "0"})
        self.assertEqual((view["state"]["v"], view["state"]["t"], view["state"]["playing"]), ("abc123XYZ_-", 99.0, False))
        self.assertEqual(view["state"]["by"], "Ann")

    def test_room_full_and_idle_gc(self):
        d = self.create()
        code = d["code"]
        for _ in range(19):
            self.assertEqual(ts.party_join({"code": code, "name": "x"})[0], 200)
        self.assertEqual(ts.party_join({"code": code, "name": "one too many"})[0], 403)
        with ts.party_cond:
            for m in ts.parties[code]["members"].values():
                m["seen"] -= 1900
        self.create()
        self.assertNotIn(code, ts.parties)


class AppPairing(unittest.TestCase):
    def setUp(self):
        with ts.app_lock:
            ts.app_pairs.clear()
        with ts.pairing_codes_lock:
            ts.pairing_codes.clear()

    def tearDown(self):
        with ts.app_lock:
            ts.app_pairs.clear()
        with ts.pairing_codes_lock:
            ts.pairing_codes.clear()

    def test_poll_waits_then_issues_one_token(self):
        code = ts.app_pair_start("My <App>")
        self.assertEqual(len(code), 8)
        self.assertEqual(ts.app_pair_poll(code), (200, {"waiting": True}))
        self.assertTrue(ts.app_pair_allow(code, "someuser"))
        status, d = ts.app_pair_poll(code)
        self.assertEqual(status, 200)
        self.assertEqual(d["user"], "someuser")
        self.assertTrue(d["token"])
        self.assertEqual(ts.app_pair_poll(code)[0], 404)      # consumed

    def test_expired_code_is_dead_everywhere(self):
        code = ts.app_pair_start("app")
        with ts.app_lock:
            ts.app_pairs[code]["exp"] -= 601
        self.assertEqual(ts.app_pair_poll(code)[0], 404)
        self.assertFalse(ts.app_pair_allow(code, "someuser"))
        self.assertIn("expired", ts.app_pair_page(code, "someuser"))

    def test_page_escapes_name_and_user(self):
        code = ts.app_pair_start("ok")
        page = ts.app_pair_page(code, "a<b")
        self.assertIn("a&lt;b", page)
        self.assertNotIn("a<b", page)

    def test_device_pairing_codes_expire_and_are_swept(self):
        code = ts._pairing_code_create("dev1", "Phone")
        entry = ts._pairing_code_consume(code)
        self.assertEqual(entry["deviceId"], "dev1")
        self.assertIsNone(ts._pairing_code_consume(code))     # one-time
        stale = ts._pairing_code_create("dev2", "Old")
        with ts.pairing_codes_lock:
            ts.pairing_codes[stale]["expiresAt"] -= 301
        self.assertIsNone(ts._pairing_code_consume(stale))
        # creating a fresh code sweeps expired ones instead of growing forever
        with ts.pairing_codes_lock:
            ts.pairing_codes["STALE123"] = {"deviceId": "x", "name": "y", "type": "phone",
                                            "expiresAt": ts.time.time() - 1}
        ts._pairing_code_create("dev3", "New")
        with ts.pairing_codes_lock:
            self.assertNotIn("STALE123", ts.pairing_codes)


class MusicState(unittest.TestCase):
    def test_put_first_dedupe_and_drop(self):
        d = {}
        v = "dQw4w9WgXcQ"
        self.assertTrue(ts.music_state_post(d, {"k": "recent", "item": {"id": v, "title": "Song"}}))
        self.assertTrue(ts.music_state_post(d, {"k": "recent", "item": {"id": "abc123XYZ_-", "title": "Two"}}))
        self.assertEqual([x["id"] for x in d["music"]["recent"]], ["abc123XYZ_-", v])
        ts.music_state_post(d, {"k": "recent", "item": {"id": v, "title": "Song again"}})
        self.assertEqual([x["id"] for x in d["music"]["recent"]], [v, "abc123XYZ_-"])
        ts.music_state_post(d, {"k": "recent", "drop": v})
        self.assertEqual([x["id"] for x in d["music"]["recent"]], ["abc123XYZ_-"])

    def test_bad_list_and_bad_item_rejected(self):
        d = {}
        self.assertFalse(ts.music_state_post(d, {"k": "nope", "item": {"id": "dQw4w9WgXcQ"}}))
        self.assertFalse(ts.music_state_post(d, {"k": "recent", "item": {"id": "too-short"}}))
        self.assertFalse(ts.music_state_post(d, {"k": "recent", "item": "not-a-dict"}))

    def test_merge_keeps_server_items_first_and_survives_junk(self):
        d = {"music": {"likes": [{"id": "dQw4w9WgXcQ"}, {"title": "no id"}, "junk"]}}
        ok = ts.music_state_post(d, {"lists": {"likes": [{"id": "dQw4w9WgXcQ"}, {"id": "abc123XYZ_-"}]}})
        self.assertTrue(ok)
        self.assertEqual(d["music"]["likes"][0]["id"], "dQw4w9WgXcQ")
        self.assertEqual(d["music"]["likes"][-1]["id"], "abc123XYZ_-")


class FeedFor(unittest.TestCase):
    def setUp(self):
        self.chan = "UC" + "a" * 22
        with ts.load_lk:
            ts.yt_feed["items"][self.chan] = [{"id": "x", "published": 5}, {"id": "y", "published": 9}]
            ts.yt_feed_at[self.chan] = ts.time.time()

    def tearDown(self):
        with ts.load_lk:
            ts.yt_feed["items"].pop(self.chan, None)
            ts.yt_feed_at.pop(self.chan, None)

    def test_filters_dedupes_and_sorts_newest_first(self):
        out = ts.feed_for([self.chan, self.chan, "not-a-channel", "UCshort"])
        self.assertEqual([e["id"] for e in out["items"]], ["y", "x"])
        self.assertFalse(out["updating"])

    def test_stale_channel_is_fetched_once(self):
        chan2 = "UC" + "b" * 22
        orig = ts.yt_feed_one
        ts.yt_feed_one = lambda cid: ts.yt_feed["items"].__setitem__(cid, [{"id": "z", "published": 1}])
        try:
            out = ts.feed_for([chan2])
        finally:
            ts.yt_feed_one = orig
            with ts.load_lk:
                ts.yt_feed["items"].pop(chan2, None)
                ts.yt_feed_at.pop(chan2, None)
        self.assertEqual([e["id"] for e in out["items"]], ["z"])
        self.assertFalse(out["updating"])


class SavedSize(unittest.TestCase):
    def setUp(self):
        self.path = os.path.join(ts.STATE, "saved", "index.json")
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        self.old = open(self.path, "rb").read() if os.path.exists(self.path) else None

    def tearDown(self):
        if self.old is None:
            if os.path.exists(self.path):
                os.remove(self.path)
        else:
            open(self.path, "wb").write(self.old)

    def test_sums_sizes_and_tolerates_junk_entries(self):
        json.dump({"a": {"size": 100}, "b": "junk", "c": {"size": "abc"}, "d": {"size": 50}, "e": [1, 2]},
                  open(self.path, "w"))
        self.assertEqual(ts.saved_size(), 150)

    def test_missing_index_is_zero(self):
        if os.path.exists(self.path):
            os.remove(self.path)
        self.assertEqual(ts.saved_size(), 0)


class LyricsParsing(unittest.TestCase):
    def test_lrc_timestamps_multi_stamps_and_metadata(self):
        text = "[ti:Title]\n[00:12.34]hello world\n[01:02.5][01:03]two stamps\nno stamps\n[00:00.00]start\n[offset:120]"
        self.assertEqual(ts.lyrics_lrc(text),
                         [[0, "start"], [12340, "hello world"], [62500, "two stamps"], [63000, "two stamps"]])

    def test_queries_combine_title_and_artist_and_dedupe(self):
        self.assertEqual(ts.lyrics_queries("Artist - Song Title (Official Music Video)", "ArtistVEVO"),
                         ["Song Title Artist", "Song Title"])
        self.assertEqual(ts.lyrics_queries("Just A Title", ""), ["Just A Title"])
        self.assertEqual(ts.lyrics_queries("", ""), [])


class CastControlPage(unittest.TestCase):
    def test_page_escapes_name_and_has_all_commands(self):
        page = ts.cast_control_page("abc12345", '<b>TV</b> & "x"')
        self.assertNotIn("<b>TV</b>", page)
        self.assertIn("&lt;b&gt;TV&lt;/b&gt;", page)
        self.assertIn('var did = "abc12345"', page)
        self.assertNotIn('esc("', page)      # the Python esc() must not leak into the page's JavaScript
        for cmd in ("toggle", "pause", "next", "prev", "volume_up", "volume_down", "power_off"):
            self.assertIn(f"type:'{cmd}'", page)
        self.assertIn("/yt/cast/wait?id=", page)
        self.assertIn("/yt/cast/send", page)


class GoogleHost(unittest.TestCase):
    """the SSRF guard every visitor fetch (streams, pictures, captions) passes through"""

    def test_youtube_and_google_over_https_only(self):
        for u in ("https://www.youtube.com/watch?v=x", "https://i.ytimg.com/vi/x/hq.jpg",
                  "https://www.googlevideo.com/videoplayback", "https://WWW.YOUTUBE.COM./x",
                  "https://youtube.com:8443/x", "https://meta.google.com/"):
            self.assertTrue(ts.google_host(u), u)
        for u in ("https://evilgoogle.com/", "https://google.com@evil.com/", "http://www.youtube.com/",
                  "https://notyoutube.com.evil.com/", "https://google.com.evil.com/",
                  "https://youtube.com.evil.com/", "", "not a url", "https://127.0.0.1/"):
            self.assertFalse(ts.google_host(u), u)


class EngineItems(unittest.TestCase):
    def test_vitem_defaults_and_counts(self):
        it = ts.eng_vitem({"videoId": "dQw4w9WgXcQ", "title": "T", "authorId": "UCx",
                           "viewCountText": "1.2M views", "lengthSeconds": 200}, author="Fallback")
        self.assertEqual(it["author"], "Fallback")
        self.assertEqual(it["viewCount"], 1200000)
        self.assertEqual(it["published"], 0)                    # no date text, no date
        self.assertEqual(it["videoThumbnails"][0]["url"].split("/vi/")[1], "dQw4w9WgXcQ/maxres.jpg")
        self.assertNotIn("short", it)
        short = ts.eng_vitem({"videoId": "dQw4w9WgXcQ", "short": True})
        self.assertTrue(short["short"])

    def test_chitem_handle_and_subs_from_either_field(self):
        ch = ts.eng_chitem({"channelId": "UCabc", "title": "Chan", "subscriberCountText": "@handle",
                            "videoCountText": "1.5M subscribers"})
        self.assertEqual((ch["channelHandle"], ch["subCount"]), ("@handle", 1500000))
        self.assertIsNone(ts.eng_chitem({"title": "no id"}))
        self.assertIsNone(ts.eng_chitem({"channelId": 42}))

    def test_plitem_tolerates_missing_id(self):
        self.assertEqual(ts.eng_plitem({"title": "PL"})["playlistId"], "")
        self.assertEqual(ts.eng_plitem({"playlistId": "PLx", "videoCount": 3})["videoCount"], 3)


class EnvFixed(unittest.TestCase):
    def test_env_presence_and_accounts_special_case(self):
        import unittest.mock as mock
        with mock.patch.dict(os.environ, {"HT_YT_PROXY": " 1.2.3.4:8080 "}, clear=False):
            self.assertTrue(ts.env_fixed("HT_YT_PROXY"))
        with mock.patch.dict(os.environ, {"HT_YT_PROXY": "   "}, clear=False):
            self.assertFalse(ts.env_fixed("HT_YT_PROXY"))
        with mock.patch.dict(os.environ, {"TUBEHAUS_AUTH": "basic"}, clear=False):
            os.environ.pop("HT_ACCOUNTS", None)
            self.assertTrue(ts.env_fixed("HT_ACCOUNTS"))


class ResolveMaster(unittest.TestCase):
    def run_with(self, stdout, stderr=""):
        import types
        orig = ts.subprocess.run
        ts.subprocess.run = lambda *a, **k: types.SimpleNamespace(stdout=stdout, stderr=stderr)
        try:
            return ts.resolve_master("dQw4w9WgXcQ")
        finally:
            ts.subprocess.run = orig

    def test_builds_variants_from_hls_formats_only(self):
        info = json.dumps({"formats": [
            {"format_id": 98, "protocol": "m3u8_native", "vcodec": "avc1.640028", "acodec": "mp4a.40.2",
             "height": 720, "width": 1280, "fps": 30, "tbr": 2500, "url": "https://x/720.m3u8"},
            {"format_id": 140, "protocol": "m3u8", "vcodec": "none", "height": 0, "url": "https://x/audio"},
            {"format_id": 18, "protocol": "https", "vcodec": "avc1", "height": 360, "width": 640, "url": "https://x/18"},
            {"format_id": "96", "protocol": "m3u8", "vcodec": "avc1.4d401e", "height": 480, "width": 854, "url": "https://x/480.m3u8"},
        ]})
        got = self.run_with(info)
        self.assertEqual(sorted(got["variants"]), ["96", "98"])
        self.assertIn("BANDWIDTH=2500000", got["variants"]["98"][0])
        self.assertIn("RESOLUTION=1280x720", got["variants"]["98"][0])
        self.assertIn('CODECS="avc1.4d401e,mp4a.40.2"', got["variants"]["96"][0])     # default audio codec
        self.assertIn("FRAME-RATE=30", got["variants"]["96"][0])                      # default frame rate

    def test_bad_ytdlp_output_raises_with_its_error(self):
        with self.assertRaises(RuntimeError) as cm:
            self.run_with("", "ERROR: Video unavailable")
        self.assertIn("ERROR: Video unavailable", str(cm.exception))


class DashMpd(unittest.TestCase):
    def build(self, formats, length="3723.9"):
        orig_json, orig_fill = ts._video_json, ts._fill_ranges
        ts._video_json = lambda vid: {"lengthSeconds": length, "adaptiveFormats": formats}
        ts._fill_ranges = lambda d: None
        try:
            return ts.dash_mpd("dQw4w9WgXcQ")
        finally:
            ts._video_json, ts._fill_ranges = orig_json, orig_fill

    def test_manifest_filters_dedupes_and_escapes(self):
        fmts = [
            {"url": "https://rr.googlevideo.com/v?a=1&b=2", "init": "0-10", "index": "11-20",
             "type": 'video/webm; codecs="vp9"', "itag": 248, "bitrate": "2500000.5", "size": "1920x1080", "fps": "29.97"},
            {"url": "https://rr.googlevideo.com/vhdr", "init": "0-10", "index": "11-20",
             "type": 'video/webm; codecs="vp9.2"', "itag": 337, "bitrate": 9000000, "size": "1920x1080", "fps": 30},
            {"url": "https://rr.googlevideo.com/v8k", "init": "0-10", "index": "11-20",
             "type": 'video/webm; codecs="vp9.2"', "itag": 337, "bitrate": 20000000, "size": "7680x4320", "fps": 60},
            {"url": "https://rr.googlevideo.com/vdup", "init": "0-10", "index": "11-20",
             "type": 'video/webm; codecs="vp9"', "itag": 248, "bitrate": 2500000, "size": "1920x1080", "fps": 30},
            {"url": "https://rr.googlevideo.com/a?xtags=drc%3D1", "init": "0-5", "index": "6-9",
             "type": 'audio/webm; codecs="opus"', "itag": 999, "bitrate": 50000},
            {"url": "https://rr.googlevideo.com/a2", "init": "0-5", "index": "6-9",
             "type": 'audio/webm; codecs="opus"', "itag": 251, "bitrate": 128000,
             "audioTrack": {"id": "ko.3", "displayName": "Korean dub"}},
        ]
        mpd = self.build(fmts)
        self.assertIn('mediaPresentationDuration="PT3723S"', mpd)      # float-string length tolerated
        self.assertIn('bandwidth="2500000"', mpd)                      # float-string bitrate tolerated
        self.assertIn('frameRate="29"', mpd)
        self.assertIn('lang="ko"', mpd)
        self.assertIn('value="dub"', mpd)
        self.assertIn("<Label>Korean dub</Label>", mpd)
        self.assertIn("a=1&amp;b=2", mpd)                              # URLs escaped for XML
        self.assertEqual(mpd.count("<Representation"), 3)              # SDR 1080 + HDR-only 8k + audio; HDR-at-SDR-size, dup itag and drc dropped
        self.assertIn('height="4320"', mpd)
        with self.assertRaises(ValueError):
            self.build([])


class LiveWindow(unittest.TestCase):
    def test_rebuilds_full_window_ending_at_newest(self):
        lines = ["#EXTM3U", "#EXT-X-VERSION:3", "#EXT-X-TARGETDURATION:1", "#EXT-X-MEDIA-SEQUENCE:41"]
        for sq in (41, 42, 43):
            lines += ["#EXTINF:1.000,", f"https://rr.googlevideo.com/id/abc/itag/98/sq/{sq}/seg.ts"]
        out = ts.live_window("\n".join(lines))
        self.assertIn("#EXT-X-MEDIA-SEQUENCE:4\n", out)                # 43 - LIVE_WINDOW(40) + 1
        self.assertEqual(out.count("#EXTINF:"), 40)
        self.assertIn("/api/p/live/s/", out)
        self.assertTrue(out.endswith("\n"))

    def test_without_sq_numbers_falls_back_to_encoding_each_segment(self):
        out = ts.live_window("#EXTM3U\n#EXTINF:2.0,\nhttps://x.googlevideo.com/plain/seg1.ts\n")
        self.assertIn("#EXTINF:2.0,", out)
        self.assertIn(ts.LIVE_BASE, out)
        self.assertNotIn("plain/seg1", out)                            # encoded, not leaked raw


class YtdlStatusAndGc(unittest.TestCase):
    def setUp(self):
        self.job = "testjob123456"
        self.addCleanup(lambda: ts.ytdl_jobs.pop(self.job, None))

    def test_status_percentages(self):
        self.assertEqual(ts.ytdl_status("nope")["status"], "error")
        ts.ytdl_jobs[self.job] = {"status": "download", "prog": {"a": (50, 100), "b": (25, 100)}, "name": "v.mp4"}
        st = ts.ytdl_status(self.job)
        self.assertEqual((st["pct"], st["size"]), (35.6, 200))
        ts.ytdl_jobs[self.job].update(status="merge")
        self.assertEqual(ts.ytdl_status(self.job)["pct"], 97)
        ts.ytdl_jobs[self.job].update(status="done")
        self.assertEqual(ts.ytdl_status(self.job)["pct"], 100)

    def test_gc_keeps_active_and_recent_deletes_old(self):
        import tempfile as tf
        root = tf.mkdtemp(prefix="ytdl-gc-")
        orig = ts.YTDL_DIR
        ts.YTDL_DIR = root
        now = ts.time.time()
        def mk(name, age):
            p = os.path.join(root, name)
            os.makedirs(p)
            f = os.path.join(p, "f.bin")
            open(f, "w").write("x")
            os.utime(f, (now - age, now - age))
            os.utime(p, (now - age, now - age))
            return p
        try:
            old = mk("oldjob000001", 10000)
            active = mk("active000001", 10000)
            recent = mk("recent000001", 60)
            ts.ytdl_jobs["active000001"] = {"status": "download", "prog": {}}
            try:
                ts.ytdl_gc()
                self.assertFalse(os.path.exists(old))
                self.assertTrue(os.path.exists(active))
                self.assertTrue(os.path.exists(recent))
            finally:
                ts.ytdl_jobs.pop("active000001", None)
        finally:
            ts.YTDL_DIR = orig
            shutil.rmtree(root, ignore_errors=True)

    def test_gc_without_dir_is_quiet(self):
        orig = ts.YTDL_DIR
        ts.YTDL_DIR = os.path.join(tempfile.gettempdir(), "tubehaus-no-such-dir-xyz")
        try:
            ts.ytdl_gc()
        finally:
            ts.YTDL_DIR = orig


class CapDirect(unittest.TestCase):
    VID = "dQw4w9WgXcQ"

    def tearDown(self):
        ts.cap_fail.pop((self.VID, "en", False), None)

    def test_fresh_cache_returned_without_fetching(self):
        path = ts._cap_cache(self.VID, "en", False)
        existed = os.path.exists(path)
        old = open(path, "rb").read() if existed else None
        orig_run = ts.subprocess.run
        def boom(*a, **k):
            raise AssertionError("must not fetch")
        ts.subprocess.run = boom
        try:
            open(path, "wb").write(b"WEBVTT cached")
            ts.cap_fail.pop((self.VID, "en", False), None)
            self.assertEqual(ts.cap_direct(self.VID, "en"), b"WEBVTT cached")
        finally:
            ts.subprocess.run = orig_run
            if old is None:
                if os.path.exists(path):
                    os.remove(path)
            else:
                open(path, "wb").write(old)

    def test_recent_failure_is_not_retried(self):
        path = ts._cap_cache(self.VID, "en", False)
        if os.path.exists(path):
            os.remove(path)
        ts.cap_fail[(self.VID, "en", False)] = ts.time.time()
        with self.assertRaises(ValueError):
            ts.cap_direct(self.VID, "en")

    def test_bad_language_rejected(self):
        with self.assertRaises(ValueError):
            ts.cap_direct(self.VID, "../etc")


class TopicItems(unittest.TestCase):
    UC = "UC" + "a" * 22

    def byline(self, name="Chan Name"):
        return {"runs": [{"text": name, "navigationEndpoint": {"browseEndpoint": {"browseId": self.UC}}}]}

    def test_video_renderer_fields_and_live_badge(self):
        v = {"videoId": "dQw4w9WgXcQ", "title": {"runs": [{"text": "Hello"}]}, "longBylineText": self.byline(),
             "lengthText": "3:45", "viewCountText": "1,234 views", "publishedTimeText": "2 days ago",
             "badges": [{"metadataBadgeRenderer": {"style": "BADGE_STYLE_TYPE_LIVE_NOW"}}]}
        it = ts.topic_item("videoRenderer", v)
        self.assertEqual((it["author"], it["authorId"], it["lengthSeconds"], it["liveNow"]),
                         ("Chan Name", self.UC, 225, True))

    def test_rejects_bad_id_members_only_and_unknown_kinds(self):
        self.assertIsNone(ts.topic_item("videoRenderer", {"videoId": "short"}))
        members = {"videoId": "dQw4w9WgXcQ", "badges": [{"metadataBadgeRenderer": {"style": "BADGE_STYLE_TYPE_MEMBERS_ONLY"}}]}
        self.assertIsNone(ts.topic_item("videoRenderer", members))
        self.assertIsNone(ts.topic_item("adSlotRenderer", {}))
        self.assertIsNone(ts.topic_item("lockupViewModel", {"contentId": "dQw4w9WgXcQ",
                                                           "metadata": {"feedAdMetadataViewModel": {"ad": "x"}}}))

    def test_lockup_video_and_playlist(self):
        def part(text, browse=None):
            t = {"content": text}
            if browse:
                t["navigationEndpoint"] = {"browseEndpoint": {"browseId": browse}}
            return {"text": t}
        lock = {"contentId": "dQw4w9WgXcQ", "contentType": "LOCKUP_CONTENT_TYPE_VIDEO",
                "metadata": {"lockupMetadataViewModel": {"title": {"content": "Locked Title"},
                    "metadata": {"contentMetadataViewModel": {"metadataRows": [
                        {"metadataParts": [part("Chan Name", self.UC)]},
                        {"metadataParts": [part("10K views"), part("1 day ago")]}]}}}}}
        it = ts.topic_item("lockupViewModel", lock)
        self.assertEqual((it["title"], it["author"], it["authorId"], it["viewCountText"], it["publishedText"]),
                         ("Locked Title", "Chan Name", self.UC, "10K views", "1 day ago"))
        pl = {"contentId": "PL" + "x" * 16, "contentType": "LOCKUP_CONTENT_TYPE_PLAYLIST",
              "metadata": {"lockupMetadataViewModel": {"title": {"content": "Mix Tape"}}}}
        got = ts.topic_item("lockupViewModel", pl)
        self.assertEqual((got["type"], got["title"]), ("playlist", "Mix Tape"))

    def test_shorts_and_reel(self):
        sh = {"onTap": {"innertubeCommand": {"reelWatchEndpoint": {"videoId": "dQw4w9WgXcQ"}}},
              "overlayMetadata": {"primaryText": {"content": "Short One"}, "secondaryText": {"content": "5K views"}}}
        it = ts.topic_item("shortsLockupViewModel", sh)
        self.assertEqual((it["title"], it["short"]), ("Short One", True))
        reel = ts.topic_item("reelItemRenderer", {"videoId": "abc123XYZ_-",
                                                  "headline": {"runs": [{"text": "Reel Headline"}]},
                                                  "viewCountText": "9 views"})
        self.assertEqual((reel["title"], reel["short"]), ("Reel Headline", True))
        self.assertIsNone(ts.topic_item("reelItemRenderer", {"videoId": "bad"}))

    def test_topic_items_walks_and_dedupes(self):
        root = {"contents": [
            {"videoRenderer": {"videoId": "dQw4w9WgXcQ", "title": {"runs": [{"text": "A"}]}}},
            {"videoRenderer": {"videoId": "dQw4w9WgXcQ", "title": {"runs": [{"text": "A dup"}]}}},
            {"reelItemRenderer": {"videoId": "abc123XYZ_-", "headline": {"runs": [{"text": "Short"}]}}},
        ]}
        self.assertEqual([(i["videoId"], i["title"]) for i in ts.topic_items(root)],
                         [("dQw4w9WgXcQ", "A"), ("abc123XYZ_-", "Short")])


class BasicAccount(unittest.TestCase):
    def setUp(self):
        for f in (ts.USERS, ts.SESSION_KEY):
            if os.path.exists(f):
                os.remove(f)
        ts.auth_tries.clear()
        ts.basic_ok.clear()
        ts.auth_signup({"username": "erin", "password": "erin's secret pw"}, "10.0.0.1")
        ts.auth_tries.clear()

    def tearDown(self):
        ts.basic_ok.clear()
        ts.auth_tries.clear()

    def test_correct_wrong_and_unknown(self):
        self.assertEqual(ts.basic_account("Erin", "erin's secret pw", "10.0.0.2"), "erin")
        self.assertIsNone(ts.basic_account("erin", "wrong password", "10.0.0.2"))
        self.assertIsNone(ts.basic_account("nobody", "erin's secret pw", "10.0.0.2"))
        self.assertIsNone(ts.basic_account("bad name!", "erin's secret pw", "10.0.0.2"))

    def test_lockout_after_ten_tries(self):
        # seed nine tries on this network, then one real wrong password is the tenth
        ts.auth_tries["login:10.0.0.3"] = [ts.time.time()] * 9
        self.assertIsNone(ts.basic_account("erin", "wrong password", "10.0.0.3"))
        self.assertIsNone(ts.basic_account("erin", "erin's secret pw", "10.0.0.3"))   # locked out even with the right password
        ts.auth_tries.clear()
        self.assertEqual(ts.basic_account("erin", "erin's secret pw", "10.0.0.3"), "erin")

    def test_password_change_invalidates_the_cache(self):
        self.assertEqual(ts.basic_account("erin", "erin's secret pw", "10.0.0.4"), "erin")
        users = json.load(open(ts.USERS))
        salt = bytes.fromhex(users["erin"]["salt"])
        users["erin"]["hash"] = ts._pw_hash("a brand new password", salt)
        users["erin"]["gen"] = 2
        json.dump(users, open(ts.USERS, "w"))
        self.assertIsNone(ts.basic_account("erin", "erin's secret pw", "10.0.0.4"))    # old password, cached under gen 1
        self.assertEqual(ts.basic_account("erin", "a brand new password", "10.0.0.4"), "erin")


class EngCaptionList(unittest.TestCase):
    VID = "dQw4w9WgXcQ"

    def tearDown(self):
        with ts.eng_caps_lk:
            ts.eng_caps.pop(self.VID, None)

    def stub(self, tracks):
        def fake(vid):
            with ts.eng_caps_lk:
                ts.eng_caps[vid] = (ts.time.time(), tracks)
        return fake

    def test_shape_quoting_and_cache(self):
        tracks = [{"label": "English (auto)", "language_code": "en", "kind": "asr"},
                  {"label": "Deutsch & Co", "language_code": "de", "kind": "standard"}]
        orig = ts._video_json
        ts._video_json = self.stub(tracks)
        try:
            got = ts.eng_caption_list(self.VID)
        finally:
            ts._video_json = orig
        self.assertEqual(got[0]["languageCode"], "en")
        self.assertEqual(got[1]["url"], f"/companion/api/v1/captions/{self.VID}?label=Deutsch+%26+Co")

        def boom(vid):
            raise AssertionError("fresh cache must be used")
        ts._video_json = boom
        try:
            self.assertEqual(ts.eng_caption_list(self.VID), got)      # served from cache
            with ts.eng_caps_lk:                                       # age it past the TTL: refetch happens
                ts.eng_caps[self.VID] = (ts.time.time() - 4 * 3600, tracks[:1])
            ts._video_json = self.stub(tracks)
            self.assertEqual(len(ts.eng_caption_list(self.VID)), 2)
        finally:
            ts._video_json = orig


class EngSuggest(unittest.TestCase):
    def stub_yt(self, text):
        import types
        class R:
            headers = types.SimpleNamespace(get_content_charset=lambda: "utf-8")
            def read(self):
                return text.encode()
        class FakeYT:
            def open(self, req, timeout=None):
                return R()
        return FakeYT()

    def test_jsonp_and_plain_json_answers(self):
        orig = ts.YT
        ts.YT = self.stub_yt('window.google.ac.h(["hello",[["hello world",0],["hello there",1],[42,2]],{"x":1}])')
        try:
            self.assertEqual(ts.eng_suggest({"q": "hello"}, "ko", "KR")["suggestions"], ["hello world", "hello there"])
            ts.YT = self.stub_yt('["hello",[["plain json",0]]]')
            self.assertEqual(ts.eng_suggest({"q": "hello"}, "en", "US")["suggestions"], ["plain json"])
        finally:
            ts.YT = orig

    def test_garbage_and_network_failure_give_empty(self):
        orig = ts.YT
        try:
            ts.YT = self.stub_yt("garbage with no structure")
            self.assertEqual(ts.eng_suggest({"q": "hello"}, "en", "US"), {"query": "hello", "suggestions": []})
            ts.YT = self.stub_yt('window.google.ac.h(["only-one-element"])')
            self.assertEqual(ts.eng_suggest({"q": "hello"}, "en", "US")["suggestions"], [])
        finally:
            ts.YT = orig

    def test_blank_query_never_fetches(self):
        class Boom:
            def open(self, *a, **k):
                raise AssertionError("must not fetch")
        orig = ts.YT
        ts.YT = Boom()
        try:
            self.assertEqual(ts.eng_suggest({"q": "   "}, "en", "US"), {"query": "   ", "suggestions": []})
        finally:
            ts.YT = orig


class MusicSongsFor(unittest.TestCase):
    def vr(self, vid, title, secs, badges=None, overlays=None, upcoming=False):
        d = {"videoId": vid, "title": {"runs": [{"text": title}]}, "lengthText": secs,
             "longBylineText": {"runs": [{"text": "Artist", "navigationEndpoint": {"browseEndpoint": {"browseId": "UC" + "a" * 22}}}]}}
        if badges:
            d["badges"] = [{"metadataBadgeRenderer": {"style": b}} for b in badges]
        if overlays:
            d["thumbnailOverlays"] = overlays
        if upcoming:
            d["upcomingEventData"] = {"startTime": "2999-01-01T00:00:00Z"}
        return {"videoRenderer": d}

    def test_filters_live_upcoming_shorts_and_wrong_lengths(self):
        contents = [
            self.vr("dQw4w9WgXcQ", "Good Song", "3:30"),
            self.vr("abc123XYZ_-", "Too Long Epic", "25:00"),
            self.vr("live1234567", "Live Now", "3:00", badges=["BADGE_STYLE_TYPE_LIVE_NOW"]),
            self.vr("short123456", "A Short", "3:00", overlays=[{"thumbnailOverlayBadgeViewModel": {"style": "SHORTS"}}]),            self.vr("upcome12345", "Upcoming", "5:00", upcoming=True),
            self.vr("nolength123", "No Length Known", ""),
        ]
        orig = ts.yt_call
        ts.yt_call = lambda *a, **k: {"contents": contents}
        try:
            got = ts.music_songs_for("q", "en", "US")
        finally:
            ts.yt_call = orig
        self.assertEqual([(s["id"], s["len"]) for s in got], [("dQw4w9WgXcQ", 210), ("nolength123", 0)])
        self.assertEqual(got[0]["artist"], "Artist")


class EngApiNow(unittest.TestCase):
    def setUp(self):
        self.orig = {k: getattr(ts, k) for k in ("eng_video", "eng_search", "eng_channel", "eng_channel_tab")}
        self.seen = {}

    def tearDown(self):
        for k, v in self.orig.items():
            setattr(ts, k, v)

    def test_stats_and_unknown_paths(self):
        code, d = ts.eng_api_now("/api/v1/stats", {})
        self.assertEqual((code, d["software"]["name"]), (200, "tubehaus"))
        self.assertEqual(ts.eng_api_now("/api/v1/nope", {}), (404, {"error": "Not found"}))
        self.assertEqual(ts.eng_api_now("/api/v1/auth/foo", {})[0], 404)

    def test_language_and_region_are_sanitized(self):
        ts.eng_search = lambda qs, hl, gl: self.seen.update(hl=hl, gl=gl) or {"ok": True}
        ts.eng_api_now("/api/v1/search", {"hl": "../../etc", "region": "usa1"})
        self.assertEqual(self.seen, {"hl": "en", "gl": "US"})
        ts.eng_api_now("/api/v1/search", {"hl": "ko", "region": "kr"})
        self.assertEqual(self.seen, {"hl": "ko", "gl": "KR"})

    def test_video_fast_partial_and_local_rewrite(self):
        ts.eng_video = lambda vid, hl="en", gl="US", fast=False: {
            "adaptiveFormats": [{"url": "https://rr.googlevideo.com/v?x=1", "itag": 248}],
            "formatStreams": [{"url": "/already/local", "itag": 18}]}
        code, d = ts.eng_api_now("/api/v1/videos/dQw4w9WgXcQ", {"fast": "1", "local": "true"})
        self.assertEqual(code, 200)
        self.assertTrue(d["partial"])
        self.assertTrue(d["adaptiveFormats"][0]["url"].startswith("/companion/videoplayback?"))
        self.assertEqual(d["formatStreams"][0]["url"], "/already/local")

    def test_channel_tabs_route_latest_to_videos(self):
        ts.eng_channel_tab = lambda ucid, tab, qs, hl, gl: self.seen.update(ucid=ucid, tab=tab) or {"items": []}
        ts.eng_api_now("/api/v1/channels/UCabc/latest", {})
        self.assertEqual(self.seen, {"ucid": "UCabc", "tab": "videos"})
        ts.eng_channel = lambda ucid, hl, gl: {"authorId": ucid}
        self.assertEqual(ts.eng_api_now("/api/v1/channels/UCabc", {}), (200, {"authorId": "UCabc"}))

    def test_engine_errors_pass_through_others_become_500(self):
        def denied(*a, **k):
            raise ts.EngError("denied by the engine", 403)
        ts.eng_search = denied
        self.assertEqual(ts.eng_api_now("/api/v1/search", {}), (403, {"error": "denied by the engine"}))
        def boom(*a, **k):
            raise RuntimeError("kaboom")
        ts.eng_search = boom
        self.assertEqual(ts.eng_api_now("/api/v1/search", {})[0], 500)


class OidcStart(unittest.TestCase):
    def setUp(self):
        self.saved = (ts.OIDC_ID, ts.OIDC_SCOPES, ts.PUBLIC, dict(ts.oidc_meta))
        with ts.auth_lk:
            ts.oidc_pending.clear()
        ts.OIDC_ID = "client-123"
        ts.OIDC_SCOPES = "openid profile"
        ts.PUBLIC = "https://example.com"
        ts.oidc_meta.update(d={"authorization_endpoint": "https://idp.example.com/authorize?prompt=consent",
                               "token_endpoint": "https://idp.example.com/token",
                               "userinfo_endpoint": "https://idp.example.com/me"}, at=ts.time.time())

    def tearDown(self):
        ts.OIDC_ID, ts.OIDC_SCOPES, ts.PUBLIC, meta = self.saved
        ts.oidc_meta.clear()
        ts.oidc_meta.update(meta)
        with ts.auth_lk:
            ts.oidc_pending.clear()

    def test_authorize_url_and_pending_state(self):
        import urllib.parse as up
        url, state = ts.oidc_start("https://evil.com/steal", link="erin")
        q = dict(up.parse_qsl(up.urlsplit(url).query))
        self.assertEqual(up.urlsplit(url).scheme + "://" + up.urlsplit(url).netloc + up.urlsplit(url).path,
                         "https://idp.example.com/authorize")
        self.assertEqual(q["prompt"], "consent")                       # endpoint's own query preserved
        self.assertEqual(q["response_type"], "code")
        self.assertEqual(q["client_id"], "client-123")
        self.assertEqual(q["redirect_uri"], "https://example.com/api/p/auth/oidc/callback")
        self.assertEqual(q["state"], state)
        self.assertEqual(q["code_challenge_method"], "S256")
        self.assertTrue(q["code_challenge"])
        with ts.auth_lk:
            verifier, back, exp, link = ts.oidc_pending[state]
        self.assertEqual(back, "/")                                    # off-site return refused
        self.assertEqual(link, "erin")
        self.assertGreater(exp, ts.time.time())
        self.assertTrue(verifier)

    def test_expired_pending_entries_are_swept(self):
        with ts.auth_lk:
            ts.oidc_pending["stale-state"] = ("v", "/", ts.time.time() - 1, None)
        ts.oidc_start("/watch?v=x")
        with ts.auth_lk:
            self.assertNotIn("stale-state", ts.oidc_pending)

    def test_safe_back(self):
        self.assertEqual(ts._safe_back("/feed/subscriptions"), "/feed/subscriptions")
        self.assertEqual(ts._safe_back("//evil.com/x"), "/")
        self.assertEqual(ts._safe_back("https://evil.com"), "/")
        self.assertEqual(ts._safe_back("/watch?v=a b"), "/watch?v=a%20b")
        self.assertEqual(ts._safe_back("/x\r\nSet-Cookie: y"), "/x%0D%0ASet-Cookie:%20y")
        self.assertEqual(ts._safe_back("/" + "a" * 2000), "/")
        self.assertEqual(ts._safe_back(""), "/")

    def test_oidc_username(self):
        self.assertEqual(ts._oidc_username({"preferred_username": "Ann Lee!"}, "s1", {}), "ann_lee")
        self.assertEqual(ts._oidc_username({"preferred_username": "Ann Lee!"}, "s1", {"ann_lee": {}}), "ann_lee_2")
        self.assertEqual(ts._oidc_username({"email": "bob@example.com"}, "s1", {}), "bob")
        got = ts._oidc_username({}, "some-subject", {})
        self.assertTrue(got.startswith("user_") and len(got) == 11)


class EngResolve(unittest.TestCase):
    def test_url_forms(self):
        v = "dQw4w9WgXcQ"
        for u in (f"https://www.youtube.com/watch?v={v}&t=5", f"https://youtu.be/{v}?si=x",
                  f"https://www.youtube.com/shorts/{v}", f"https://www.youtube.com/live/{v}",
                  f"https://www.youtube.com/embed/{v}"):
            self.assertEqual(ts.eng_resolve(u), {"videoId": v, "pageType": "WEB_PAGE_TYPE_WATCH"}, u)
        uc = "UC" + "a" * 22
        self.assertEqual(ts.eng_resolve(f"https://www.youtube.com/channel/{uc}/videos")["ucid"], uc)

    def test_prev_parameter_is_not_a_video(self):
        # "prev=" ends in "v=": it must not be mistaken for the video parameter
        orig = ts.it_call
        ts.it_call = lambda *a, **k: {"endpoint": {"watchEndpoint": {"videoId": "abc123XYZ_-"}}}
        try:
            self.assertEqual(ts.eng_resolve("https://example.com/list?prev=dQw4w9WgXcQ")["videoId"], "abc123XYZ_-")
        finally:
            ts.it_call = orig

    def test_fallbacks_and_404(self):
        orig = ts.it_call
        try:
            ts.it_call = lambda *a, **k: {"endpoint": {"browseEndpoint": {"browseId": "UC" + "b" * 22, "params": "p"},
                                                      "commandMetadata": {"webCommandMetadata": {"webPageType": "WEB_PAGE_TYPE_CHANNEL"}}}}
            got = ts.eng_resolve("https://www.youtube.com/@handle")
            self.assertEqual((got["ucid"], got["params"]), ("UC" + "b" * 22, "p"))
            ts.it_call = lambda *a, **k: {"endpoint": {}}
            with self.assertRaises(ts.EngError) as cm:
                ts.eng_resolve("https://example.com/nothing")
            self.assertEqual(cm.exception.code, 404)
        finally:
            ts.it_call = orig


class EngFormatUrl(unittest.TestCase):
    def stub(self, formats):
        orig = ts._video_json
        ts._video_json = lambda vid: {"adaptiveFormats": formats, "formatStreams": []}
        self.addCleanup(lambda: setattr(ts, "_video_json", orig))

    def test_prefers_original_track_over_dub_and_drc(self):
        dub = {"itag": 140, "url": "https://x/dub", "audioTrack": {"id": "ko.3"}}
        drc = {"itag": 140, "url": "https://x/orig-drc?xtags=drc%3D1%3Aacont%3Doriginal", "audioTrack": {"id": "en.4", "isDefault": True}}
        orig = {"itag": 140, "url": "https://x/orig?xtags=acont%3Doriginal", "audioTrack": {"id": "en.4"}}
        self.stub([dub, drc, orig])
        self.assertEqual(ts.eng_format_url("dQw4w9WgXcQ", 140), "https://x/orig?xtags=acont%3Doriginal")

    def test_falls_back_to_non_drc_then_first(self):
        dub = {"itag": 140, "url": "https://x/dub", "audioTrack": {"id": "ko.3"}}
        self.stub([dub])
        self.assertEqual(ts.eng_format_url("dQw4w9WgXcQ", "140"), "https://x/dub")   # itag type-insensitive
        with self.assertRaises(ValueError):
            ts.eng_format_url("dQw4w9WgXcQ", 999)


class LiveCcFactory(unittest.TestCase):
    def setUp(self):
        self.made = []
        made = self.made
        class Fake:
            def __init__(self, vid, engine="whisper"):
                self.vid, self.engine = vid, engine
                made.append(self)
        self.orig_cls, self.orig_engines = ts.LiveCaptioner, ts.LIVECC_ENGINES
        ts.LiveCaptioner = Fake
        ts.LIVECC_ENGINES = {"whisper": "/bin/w", "alt": "/bin/a"}
        with ts.LIVE_CC_LOCK:
            ts.LIVE_CC.clear()

    def tearDown(self):
        ts.LiveCaptioner, ts.LIVECC_ENGINES = self.orig_cls, self.orig_engines
        with ts.LIVE_CC_LOCK:
            ts.LIVE_CC.clear()

    def test_caches_per_video_and_engine_and_falls_back(self):
        a = ts.live_cc("dQw4w9WgXcQ", "alt")
        self.assertIs(a, ts.live_cc("dQw4w9WgXcQ", "alt"))
        self.assertIsNot(a, ts.live_cc("dQw4w9WgXcQ", "whisper"))
        self.assertEqual(ts.live_cc("abc123XYZ_-", "bogus").engine, "whisper")   # unknown engine: the default
        self.assertEqual(ts.live_cc("abc123XYZ_-").engine, "whisper")
        self.assertEqual(len(self.made), 3)

    def test_cc_time(self):
        self.assertEqual(ts._cc_time("1:02:03.5"), 3723.5)
        self.assertEqual(ts._cc_time("0:00:09"), 9.0)


class EngTrending(unittest.TestCase):
    def setUp(self):
        self.old = dict(ts.eng_trend)
        ts.eng_trend.clear()
        self.orig_page, self.orig_search = ts.topic_page, ts.eng_search

    def tearDown(self):
        ts.topic_page, ts.eng_search = self.orig_page, self.orig_search
        ts.eng_trend.clear()
        ts.eng_trend.update(self.old)

    def item(self, vid, **kw):
        return {"type": "video", "videoId": vid, "title": vid, **kw}

    def test_interleaves_dedupes_skips_shorts_and_caches(self):
        pages = {
            "music": {"shelves": [{"items": [self.item("m1xxxxxxx"), self.item("m2xxxxxxx"), self.item("dupxxxxxx")]}]},
            "gaming": {"shelves": [{"items": [self.item("g1xxxxxxx"), self.item("dupxxxxxx"), self.item("s1xxxxxxx", short=True)]}]},
            "sports": {"shelves": [{"items": [self.item("sp1xxxxxx")]}]},
            "news": {"shelves": [{"items": [self.item("n1xxxxxxx")]}]},
            "learning": {"shelves": [{"items": [self.item("l1xxxxxxx")]}]},
        }
        calls = []
        def fake_page(req):
            calls.append(req["key"])
            return pages[req["key"]]
        ts.topic_page = fake_page
        ts.eng_search = lambda *a, **k: (_ for _ in ()).throw(AssertionError("topic pages had content"))
        got = ts.eng_trending({"type": "bogus"}, "en", "US")   # unknown type: the default topic set
        ids = [v["videoId"] for v in got]
        self.assertEqual(ids[0], "m1xxxxxxx")            # music first (default key order)
        self.assertIn("g1xxxxxxx", ids)
        self.assertNotIn("s1xxxxxxx", ids)                # shorts excluded
        self.assertEqual(ids.count("dupxxxxxx"), 1)       # deduped across shelves
        n = len(calls)
        ts.eng_trending({"type": "bogus"}, "en", "US")
        self.assertEqual(len(calls), n)                   # second call served from the 30-minute cache

    def test_empty_topic_falls_back_to_search(self):
        ts.topic_page = lambda req: {"shelves": []}
        seen = {}
        def fake_search(qs, hl, gl):
            seen.update(qs)
            return [{"videoId": "foundvideo1"}]
        ts.eng_search = fake_search
        got = ts.eng_trending({"type": "sports"}, "en", "US")
        self.assertEqual([v["videoId"] for v in got], ["foundvideo1"])
        self.assertEqual(seen["q"], "sports")


class HtmlEscape(unittest.TestCase):
    def test_escapes_markup_and_quotes(self):
        self.assertEqual(ts.html_escape('<a href="x">&'), '&lt;a href=&quot;x&quot;&gt;&amp;')
        self.assertEqual(ts.html_escape(None), "")
        self.assertEqual(ts.html_escape("plain"), "plain")


class WarpIp(unittest.TestCase):
    def stub(self, body=None, boom=False):
        class R:
            def read(self):
                return body.encode()
        class FakeYT:
            def open(self, url, timeout=None):
                if boom:
                    raise OSError("down")
                return R()
        return FakeYT()

    def test_parses_trace_and_tolerates_garbage(self):
        orig = ts.YT
        try:
            ts.YT = self.stub("fl=1\nip=203.0.113.7\nts=1\n")
            self.assertEqual(ts.warp_ip(), "203.0.113.7")
            ts.YT = self.stub("fl=1\nloc=KR\n")
            self.assertEqual(ts.warp_ip(), "?")
            ts.YT = self.stub(boom=True)
            self.assertEqual(ts.warp_ip(), "?")
        finally:
            ts.YT = orig


class EngKidsTv(unittest.TestCase):
    def setUp(self):
        self.orig_call, self.orig_ready, self.orig_ejs = ts.it_call, ts._ejs_ready, dict(ts._ejs)
        self.orig_run = ts._ejs_run

    def tearDown(self):
        ts.it_call, ts._ejs_ready, ts._ejs_run = self.orig_call, self.orig_ready, self.orig_run
        ts._ejs.clear()
        ts._ejs.update(self.orig_ejs)

    def ok_answer(self, **kw):
        d = {"playabilityStatus": {"status": "OK"},
             "streamingData": {"adaptiveFormats": [{"itag": 137, "url": "https://x/v?n=abc&itag=137"}],
                               "formats": []}}
        d.update(kw)
        return d

    def test_kids_requires_ok_and_a_url(self):
        ts.it_call = lambda *a, **k: self.ok_answer()
        self.assertIsNotNone(ts.eng_kids("dQw4w9WgXcQ"))
        ts.it_call = lambda *a, **k: {"playabilityStatus": {"status": "LOGIN_REQUIRED"}}
        self.assertIsNone(ts.eng_kids("dQw4w9WgXcQ"))
        ts.it_call = lambda *a, **k: {"playabilityStatus": {"status": "OK"}, "streamingData": {"adaptiveFormats": [{"itag": 1}]}}
        self.assertIsNone(ts.eng_kids("dQw4w9WgXcQ"))

    def test_tv_plain_urls_pass_and_ciphers_get_solved(self):
        ts._ejs_ready = lambda: 4242
        d = self.ok_answer()
        d["streamingData"]["adaptiveFormats"] = [{"itag": 137, "url": "https://x/v?itag=137"}]
        ts.it_call = lambda *a, **k: d
        self.assertIs(ts.eng_tv("dQw4w9WgXcQ"), d)
        ciphered = self.ok_answer()
        ciphered["streamingData"]["adaptiveFormats"] = [
            {"itag": 137, "signatureCipher": "s=THE_SIG&sp=signature&url=https%3A%2F%2Fx%2Fv%3Fitag%3D137"}]
        ts.it_call = lambda *a, **k: ciphered
        ts._ejs_run = lambda kind, payload, pre: json.dumps({"responses": [{"data": {"THE_SIG": "SIG42"}}]})
        got = ts.eng_tv("dQw4w9WgXcQ")
        f = got["streamingData"]["adaptiveFormats"][0]
        self.assertIn("signature=SIG42", f["url"])
        self.assertNotIn("signatureCipher", f)

    def test_tv_without_signature_timestamp_gives_up(self):
        ts._ejs_ready = lambda: 0
        ts.it_call = lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not call"))
        self.assertIsNone(ts.eng_tv("dQw4w9WgXcQ"))
        ts._ejs_ready = lambda: 4242
        ts.it_call = lambda *a, **k: {"playabilityStatus": {"status": "ERROR"}}
        self.assertIsNone(ts.eng_tv("dQw4w9WgXcQ"))


class EngComments(unittest.TestCase):
    VID = "dQw4w9WgXcQ"

    def page(self):
        uc = "UC" + "a" * 22
        return {"frameworkUpdates": {"entityBatchUpdate": {"mutations": [
                    {"payload": {"commentEntityPayload": {
                        "author": {"channelId": uc, "displayName": "Ann", "isVerified": True},
                        "toolbar": {"replyCount": "3", "likeCountNotliked": "1.2K"},
                        "properties": {"commentId": "c1", "publishedTime": "2 days ago",
                                       "content": {"content": "Hello <b>world</b>\nline2"}}}}}]}},
                "onResponseReceivedEndpoints": [{"appendContinuationItemsAction": {"continuationItems": [
                    {"commentThreadRenderer": {"commentViewModel": {"commentViewModel": {"commentId": "c1"}}}},
                    {"continuationItemRenderer": {"continuationEndpoint": {"continuationCommand": {"token": "NEXTOK"}}}}]}}]}

    def stub_call(self, fn):
        orig = ts.it_call
        ts.it_call = fn
        self.addCleanup(lambda: setattr(ts, "it_call", orig))

    def test_continuation_page(self):
        self.stub_call(lambda *a, **k: self.page())
        out = ts.eng_comments(self.VID, {"continuation": "tok"}, "en", "US")
        self.assertEqual(out["continuation"], "NEXTOK")
        c = out["comments"][0]
        self.assertEqual((c["author"], c["authorId"], c["likeCount"], c["isPinned"]), ("Ann", "UC" + "a" * 22, 1200, False))
        self.assertEqual(c["contentHtml"], "Hello &lt;b&gt;world&lt;/b&gt;<br>line2")

    def test_first_page_via_built_token(self):
        seen = {}
        def fake(endpoint, body, **kw):
            seen.update(body)
            return self.page()
        self.stub_call(fake)
        out = ts.eng_comments(self.VID, {}, "en", "US")
        self.assertEqual(len(out["comments"]), 1)
        self.assertTrue(seen["continuation"])            # the locally built token was used

    def test_comments_turned_off_is_404(self):
        def fake(endpoint, body, **kw):
            if "continuation" in body and body["continuation"] == ts._comments_token(self.VID, False):
                raise ts.EngError("nope", 500)
            return {"engagementPanels": [], "contents": {}}
        self.stub_call(fake)
        with self.assertRaises(ts.EngError) as cm:
            ts.eng_comments(self.VID, {}, "en", "US")
        self.assertEqual(cm.exception.code, 404)


class EngJson(unittest.TestCase):
    def test_ok_and_error_paths(self):
        orig = ts.eng_api
        try:
            ts.eng_api = lambda path, qs: (200, {"a": "é"})
            self.assertEqual(ts.eng_json("/api/v1/stats?x=1"), '{"a": "é"}'.encode())
            ts.eng_api = lambda path, qs: (403, {"error": "denied"})
            with self.assertRaises(ts.EngError) as cm:
                ts.eng_json("/api/v1/search")
            self.assertEqual((cm.exception.code, str(cm.exception)), (403, "denied"))
        finally:
            ts.eng_api = orig


class MusicApi(unittest.TestCase):
    def setUp(self):
        self.old_cache = dict(ts.music_cache)
        ts.music_cache.clear()
        self.orig = {k: getattr(ts, k) for k in ("music_search", "music_album", "music_artist", "music_mix", "music_lyrics")}

    def tearDown(self):
        ts.music_cache.clear()
        ts.music_cache.update(self.old_cache)
        for k, v in self.orig.items():
            setattr(ts, k, v)

    def test_validation(self):
        self.assertEqual(ts.music_api("/api/p/yt/music/search", {"q": "  "})[0], 400)
        self.assertEqual(ts.music_api("/api/p/yt/music/album", {"id": "bad"})[0], 400)
        ts.music_artist = lambda bid, hl, region: {"id": bid}
        self.assertEqual(ts.music_api("/api/p/yt/music/artist", {"id": "UC" + "a" * 22}),
                         (200, {"id": "UC" + "a" * 22}))
        self.assertEqual(ts.music_api("/api/p/yt/music/mix", {"list": "x"})[0], 400)
        self.assertEqual(ts.music_api("/api/p/yt/music/lyrics", {"v": "bad", "title": "T"})[0], 400)
        self.assertEqual(ts.music_api("/api/p/yt/music/lyrics", {"v": "dQw4w9WgXcQ"})[0], 400)
        self.assertEqual(ts.music_api("/api/p/yt/music/nope", {})[0], 404)

    def test_search_route_and_cache(self):
        calls = []
        def fake_search(q, hl, region):
            calls.append(q)
            return {"songs": [{"id": "dQw4w9WgXcQ"}]}
        ts.music_search = fake_search
        code, out = ts.music_api("/api/p/yt/music/search", {"q": "hello", "hl": "KO", "region": "kr"})
        self.assertEqual(code, 200)
        self.assertEqual(out["songs"][0]["id"], "dQw4w9WgXcQ")
        code2, out2 = ts.music_api("/api/p/yt/music/search", {"q": "hello", "hl": "KO", "region": "kr"})
        self.assertEqual((code2, out2), (200, out))
        self.assertEqual(calls, ["hello"])               # second answer came from the cache

    def test_album_route_validates_id_shape(self):
        ts.music_album = lambda bid, hl, region: {"id": bid}
        code, out = ts.music_api("/api/p/yt/music/album", {"id": "MPREb12345678"})
        self.assertEqual((code, out), (200, {"id": "MPREb12345678"}))


class Paged(unittest.TestCase):
    KEY = ("test-kind", ("k1", "en"))

    def setUp(self):
        with ts.eng_pages_lk:
            ts.eng_pages.pop(self.KEY, None)
        self.calls = []

    def tearDown(self):
        with ts.eng_pages_lk:
            ts.eng_pages.pop(self.KEY, None)

    def first(self):
        self.calls.append("first")
        return ["a", "b"], "tok1"

    def more(self, tok):
        self.calls.append(("more", tok))
        return {"tok1": (["c", "d"], "tok2"), "tok2": (["e"], None)}[tok]

    def test_pages_walk_tokens_and_reuse_them(self):
        self.assertEqual(ts._paged("test-kind", ("k1", "en"), 1, self.first, self.more), ["a", "b"])
        self.assertEqual(ts._paged("test-kind", ("k1", "en"), 2, self.first, self.more), ["c", "d"])
        self.assertEqual(ts._paged("test-kind", ("k1", "en"), 3, self.first, self.more), ["e"])
        self.assertEqual(self.calls, ["first", ("more", "tok1"), ("more", "tok2")])

    def test_cold_cache_walks_from_the_start(self):
        self.assertEqual(ts._paged("test-kind", ("k1", "en"), 3, self.first, self.more), ["e"])
        self.assertEqual(self.calls, ["first", ("more", "tok1"), ("more", "tok2")])

    def test_beyond_the_end_is_empty_not_a_crash(self):
        self.assertEqual(ts._paged("test-kind", ("k1", "en"), 9, self.first, self.more), [])
        self.assertEqual(ts._paged("test-kind", ("k1", "en"), 99, self.first, self.more), [])

    def test_page_below_one_is_page_one(self):
        self.assertEqual(ts._paged("test-kind", ("k1", "en"), 0, self.first, self.more), ["a", "b"])


class EngPlaylistMix(unittest.TestCase):
    UC = "UC" + "a" * 22

    def test_playlist_header_and_index_backfill(self):
        orig_paged, orig_call = ts._paged, ts.it_call
        seen = {}
        def fake_paged(kind, key, page, first, more, mp=20):
            seen.update(kind=kind, page=page)
            return [{"type": "video", "videoId": "dQw4w9WgXcQ", "index": None},
                    {"type": "video", "videoId": "abc123XYZ_-", "index": 7},
                    {"type": "channel", "videoId": "nope"}]
        header = {"header": {"playlistHeaderRenderer": {
                      "title": {"runs": [{"text": "Old Title"}]},
                      "ownerText": {"runs": [{"text": "DJ Owner", "navigationEndpoint": {"browseEndpoint": {"browseId": self.UC}}}]},
                      "numVideosText": {"simpleText": "42 videos"}}},
                  "metadata": {"playlistMetadataRenderer": {"title": "Meta Title", "description": "Desc <b>x</b>"}}}
        ts._paged = fake_paged
        ts.it_call = lambda *a, **k: header
        try:
            got = ts.eng_playlist("PLabcdefghijklmnopqrst", {"page": "2"}, "en", "US")
        finally:
            ts._paged, ts.it_call = orig_paged, orig_call
        self.assertEqual(seen["page"], 2)
        self.assertEqual(got["title"], "Meta Title")
        self.assertEqual((got["author"], got["authorId"], got["authorUrl"]), ("DJ Owner", self.UC, "/channel/" + self.UC))
        self.assertEqual(got["videoCount"], 42)
        self.assertEqual([v["videoId"] for v in got["videos"]], ["dQw4w9WgXcQ", "abc123XYZ_-"])   # channel dropped
        self.assertEqual([v["index"] for v in got["videos"]], [100, 7])                            # page 2 backfill, existing kept
        self.assertEqual(got["playlistThumbnail"], "https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg")
        self.assertEqual(got["descriptionHtml"], "Desc &lt;b&gt;x&lt;/b&gt;")

    def test_missing_playlist_is_404(self):
        orig_call = ts.it_call
        with ts.eng_pages_lk:
            ts.eng_pages.pop(("playlist", ("missingPL1234567", "en")), None)
        ts.it_call = lambda *a, **k: {"alerts": [{"alertRenderer": {"text": {"runs": [{"text": "Playlist unavailable"}]}}}]}
        try:
            with self.assertRaises(ts.EngError) as cm:
                ts.eng_playlist("missingPL1234567", {}, "en", "US")
            self.assertEqual(cm.exception.code, 404)
        finally:
            ts.it_call = orig_call
            with ts.eng_pages_lk:
                ts.eng_pages.pop(("playlist", ("missingPL1234567", "en")), None)

    def test_mix_reads_watch_playlist_and_empty_is_404(self):
        orig_call = ts.it_call
        plvid = {"videoId": "dQw4w9WgXcQ", "title": {"runs": [{"text": "Song One"}]},
                 "shortBylineText": {"runs": [{"text": "Chan"}]}, "lengthText": "3:00"}
        body_seen = {}
        def fake(ep, body, **kw):
            body_seen.update(body)
            return {"contents": {"twoColumnWatchNextResults": {"playlist": {"playlist": {
                "title": {"simpleText": "My Mix"}, "contents": [{"playlistVideoRenderer": plvid}]}}}}}
        ts.it_call = fake
        try:
            got = ts.eng_mix("RDdQw4w9WgXcQ", "en", "US")
            self.assertEqual(body_seen.get("videoId"), "dQw4w9WgXcQ")     # RD<id> mix seed
            self.assertEqual((got["title"], [v["title"] for v in got["videos"]]), ("My Mix", ["Song One"]))
            ts.it_call = lambda *a, **k: {"contents": {}}
            with self.assertRaises(ts.EngError) as cm:
                ts.eng_mix("RDdQw4w9WgXcQ", "en", "US")
            self.assertEqual(cm.exception.code, 404)
        finally:
            ts.it_call = orig_call


class EngCommunitySearch(unittest.TestCase):
    UC = "UC" + "a" * 22

    def test_community_continuation_posts(self):
        orig_call = ts.it_call
        post = {"backstagePostRenderer": {"postId": "post1",
                "contentText": {"runs": [{"text": "Hello "}, {"text": "site", "navigationEndpoint": {"urlEndpoint": {"url": "https://example.com/?a=1&b=2"}}}]},
                "publishedTimeText": {"runs": [{"text": "3 days ago"}]}, "voteCount": {"simpleText": "12"}}}
        ts.it_call = lambda *a, **k: {"onResponseReceivedActions": [
            {"appendContinuationItemsAction": {"continuationItems": [post, post]}}]}
        try:
            got = ts.eng_community(self.UC, {"continuation": "tok"}, "en", "US")
        finally:
            ts.it_call = orig_call
        self.assertEqual(got["authorId"], self.UC)
        self.assertEqual(len(got["comments"]), 1)                        # duplicate post dropped
        c = got["comments"][0]
        self.assertEqual(c["contentHtml"], 'Hello <a href="https://example.com/?a=1&amp;b=2">site</a>')
        self.assertEqual((c["likeCount"], c["commentId"]), (12, "post1"))

    def test_channel_search_empty_query_and_first_page(self):
        self.assertEqual(ts.eng_channel_search(self.UC, {}, "en", "US"), [])
        orig_browse, orig_sel = ts._ch_browse, ts._sel_tab
        key = ("chsearch", (self.UC, "cats", "en"))
        with ts.eng_pages_lk:
            ts.eng_pages.pop(key, None)
        ts._ch_browse = lambda ucid, hl, gl, params=None, q=None: {"metadata": {"channelMetadataRenderer": {"title": "Chan"}}}
        ts._sel_tab = lambda d: {"videoRenderer": {"videoId": "dQw4w9WgXcQ", "title": {"runs": [{"text": "Cat Video"}]}}}
        try:
            got = ts.eng_channel_search(self.UC, {"q": "cats"}, "en", "US")
        finally:
            ts._ch_browse, ts._sel_tab = orig_browse, orig_sel
            with ts.eng_pages_lk:
                ts.eng_pages.pop(key, None)
        self.assertEqual([v["title"] for v in got], ["Cat Video"])
        self.assertEqual(got[0]["author"], "Chan")


class MusicSearch(unittest.TestCase):
    def row(self, bid, page_type, title, sub):
        return {"musicResponsiveListItemRenderer": {
            "navigationEndpoint": {"browseEndpoint": {"browseId": bid,
                "browseEndpointContextSupportedConfigs": {"browseEndpointContextMusicConfig": {"pageType": page_type}}}},
            "flexColumns": [{"musicResponsiveListItemFlexColumnRenderer": {"text": {"runs": [{"text": title}]}}},
                            {"musicResponsiveListItemFlexColumnRenderer": {"text": {"runs": [{"text": sub}]}}}],
            "thumbnail": {"musicThumbnailRenderer": {"thumbnail": {"thumbnails": [{"url": "https://i.ytimg.com/x.jpg", "width": 60, "height": 60}]}}}}}

    def test_kinds_filtered_and_songs_pass_through(self):
        orig_call, orig_songs, orig_first = ts.yt_call, ts.music_songs_for, ts.music_songs_first_from_albums
        def fake_call(ep, body, **kw):
            if body.get("params") == ts.M_ARTISTS:
                return {"contents": [self.row("UC" + "a" * 22, "MUSIC_PAGE_TYPE_ARTIST", "The Artist", "Artist • 1M"),
                                      self.row("MPREb12345678", "MUSIC_PAGE_TYPE_ALBUM", "Wrong Kind Here", "Album")]}
            return {"contents": [self.row("MPREb12345678", "MUSIC_PAGE_TYPE_ALBUM", "The Album", "Album • Artist"),
                                  self.row("UC" + "b" * 22, "MUSIC_PAGE_TYPE_ARTIST", "Wrong Kind Here", "Artist")]}
        ts.yt_call = fake_call
        ts.music_songs_for = lambda q, hl, region: [{"id": "dQw4w9WgXcQ", "title": "Song"}]
        ts.music_songs_first_from_albums = lambda q, artists, albums, songs, hl, region: songs
        try:
            got = ts.music_search("hello", "en", "US")
        finally:
            ts.yt_call, ts.music_songs_for, ts.music_songs_first_from_albums = orig_call, orig_songs, orig_first
        self.assertEqual([a["title"] for a in got["artists"]], ["The Artist"])
        self.assertEqual([a["title"] for a in got["albums"]], ["The Album"])
        self.assertEqual(got["songs"], [{"id": "dQw4w9WgXcQ", "title": "Song"}])

    def test_failing_parts_degrade_to_empty(self):
        orig_call, orig_songs, orig_first = ts.yt_call, ts.music_songs_for, ts.music_songs_first_from_albums
        def boom(*a, **k):
            raise RuntimeError("down")
        ts.yt_call = boom
        ts.music_songs_for = boom
        ts.music_songs_first_from_albums = lambda q, a, b, s, hl, region: s
        try:
            got = ts.music_search("hello", "en", "US")
        finally:
            ts.yt_call, ts.music_songs_for, ts.music_songs_first_from_albums = orig_call, orig_songs, orig_first
        self.assertEqual(got, {"artists": [], "albums": [], "songs": []})


class VisitorAndWall(unittest.TestCase):
    def setUp(self):
        self.old_vis, self.old_rerolls = dict(ts._vis), list(ts._vis_rerolls)
        self.old_wall = dict(ts.BOT_WALL)
        self.visitor_file = ts.ENG_VISITOR
        self.old_bytes = open(self.visitor_file, "rb").read() if os.path.exists(self.visitor_file) else None

    def tearDown(self):
        ts._vis.clear(); ts._vis.update(self.old_vis)
        ts._vis_rerolls[:] = self.old_rerolls
        ts.BOT_WALL.clear(); ts.BOT_WALL.update(self.old_wall)
        if self.old_bytes is None:
            if os.path.exists(self.visitor_file):
                os.remove(self.visitor_file)
        else:
            open(self.visitor_file, "wb").write(self.old_bytes)

    def boom(self, *a, **k):
        raise AssertionError("must not fetch")

    def test_bot_walled_window(self):
        ts.BOT_WALL.update(until=ts.time.time() + 60, n=1)
        self.assertTrue(ts.bot_walled())
        ts.BOT_WALL.update(until=ts.time.time() - 1, n=1)
        self.assertFalse(ts.bot_walled())

    def test_visitor_memory_then_saved_then_fresh(self):
        orig_fetch = ts._eng_fetch_visitor
        ts._eng_fetch_visitor = self.boom
        try:
            ts._vis["v"] = "preset"
            self.assertEqual(ts.eng_visitor(), "preset")
            ts._vis["v"] = None
            json.dump({"visitorData": "saved-v", "at": ts.time.time()}, open(self.visitor_file, "w"))
            self.assertEqual(ts.eng_visitor(), "saved-v")
            ts._vis["v"] = None
            json.dump({"visitorData": "stale-v", "at": ts.time.time() - 8 * 86400}, open(self.visitor_file, "w"))
            ts._eng_fetch_visitor = lambda: "fresh-v"
            self.assertEqual(ts.eng_visitor(), "fresh-v")
        finally:
            ts._eng_fetch_visitor = orig_fetch

    def test_reroll_capped_twice_per_six_hours(self):
        orig_fetch = ts._eng_fetch_visitor
        calls = []
        def fetch():
            calls.append(1)
            return f"v{len(calls)}"
        ts._eng_fetch_visitor = fetch
        ts._vis_rerolls[:] = []
        try:
            self.assertTrue(ts.eng_reroll())
            self.assertTrue(ts.eng_reroll())
            self.assertFalse(ts.eng_reroll())                  # third within six hours refused
            self.assertEqual(len(calls), 2)
            self.assertEqual(ts._vis["v"], "v2")
            ts._vis_rerolls[:] = [ts.time.time() - 7 * 3600] * 2
            self.assertTrue(ts.eng_reroll())                   # old rerolls pruned
            ts._eng_fetch_visitor = lambda: None
            ts._vis_rerolls[:] = []
            self.assertFalse(ts.eng_reroll())                  # a failed fetch consumes nothing
            self.assertEqual(ts._vis_rerolls, [])
        finally:
            ts._eng_fetch_visitor = orig_fetch


class MusicPages(unittest.TestCase):
    UC = "UC" + "a" * 22

    def row(self, vid="dQw4w9WgXcQ", title="Song One", artist="The Artist", secs="3:33"):
        return {"musicResponsiveListItemRenderer": {
            "playlistItemData": {"videoId": vid},
            "flexColumns": [
                {"musicResponsiveListItemFlexColumnRenderer": {"text": {"runs": [{"text": title}]}}},
                {"musicResponsiveListItemFlexColumnRenderer": {"text": {"runs": [
                    {"text": artist, "navigationEndpoint": {"browseEndpoint": {"browseId": self.UC}}}]}}}],
            "fixedColumns": [{"musicResponsiveListItemFixedColumnRenderer": {"text": {"runs": [{"text": secs}]}}}],
            "thumbnail": {"musicThumbnailRenderer": {"thumbnail": {"thumbnails": [
                {"url": "https://lh3.googleusercontent.com/x", "width": 100, "height": 100}]}}}}}

    def stub_call(self, fn):
        orig = ts.yt_call
        ts.yt_call = fn
        self.addCleanup(lambda: setattr(ts, "yt_call", orig))

    def test_album_header_and_songs(self):
        header = {"musicResponsiveHeaderRenderer": {
            "title": {"runs": [{"text": "The Album"}]},
            "subtitle": {"runs": [{"text": "Album"}]},
            "secondSubtitle": {"runs": [{"text": "2020 • 10 songs"}]},
            "straplineTextOne": {"runs": [{"text": "The Artist", "navigationEndpoint": {"browseEndpoint": {"browseId": self.UC}}}]},
            "thumbnail": {"croppedSquareThumbnailRenderer": {"thumbnail": {"thumbnails": [
                {"url": "https://lh3.googleusercontent.com/art", "width": 100, "height": 100}]}}}}}
        browse = dict(header)
        browse["contents"] = [self.row(), self.row(vid="bad"), self.row(vid="abc123XYZ_-", title="Song Two", artist="")]
        self.stub_call(lambda *a, **k: browse)
        got = ts.music_album("MPREb12345678", "en", "US")
        self.assertEqual((got["title"], got["artist"], got["artistId"]), ("The Album", "The Artist", self.UC))
        self.assertEqual([(s["id"], s["album"], s["len"]) for s in got["songs"]],
                         [("dQw4w9WgXcQ", "The Album", 213), ("abc123XYZ_-", "The Album", 213)])
        self.assertEqual(got["songs"][1]["artist"], "The Artist")      # filled from the header

    def test_artist_shelves_songs_and_fallback(self):
        two_row = {"navigationEndpoint": {"browseEndpoint": {"browseId": "MPREb12345678",
                     "browseEndpointContextSupportedConfigs": {"browseEndpointContextMusicConfig": {"pageType": "MUSIC_PAGE_TYPE_ALBUM"}}}},
                   "title": {"runs": [{"text": "The Album"}]}, "subtitle": {"runs": [{"text": "2020"}]},
                   "thumbnailRenderer": {"musicThumbnailRenderer": {"thumbnail": {"thumbnails": [
                       {"url": "https://i.ytimg.com/a.jpg", "width": 60, "height": 60}]}}}}
        d = {"header": {"musicImmersiveHeaderRenderer": {"title": {"runs": [{"text": "The Artist"}]},
                                                        "monthlyListenerCount": {"runs": [{"text": "1M"}]}}},
             "contents": [
                 {"musicCarouselShelfRenderer": {"header": {"musicCarouselShelfBasicHeaderRenderer": {"title": {"runs": [{"text": "Albums"}]}}},
                                                  "contents": [{"musicTwoRowItemRenderer": two_row}]}},
                 {"musicShelfRenderer": {"contents": [self.row(artist="")]}}]}
        self.stub_call(lambda *a, **k: d)
        got = ts.music_artist(self.UC, "en", "US")
        self.assertEqual(got["name"], "The Artist")
        self.assertEqual(got["audience"], "1M")
        self.assertEqual(got["songs"][0]["artist"], "The Artist")
        self.assertEqual(got["shelves"][0]["title"], "Albums")
        self.assertEqual(got["shelves"][0]["items"][0]["kind"], "album")
        # no Top songs shelf: fall back to a name search
        d2 = {"header": {"musicImmersiveHeaderRenderer": {"title": {"runs": [{"text": "The Artist"}]}}}, "contents": []}
        self.stub_call(lambda *a, **k: d2)
        orig_songs = ts.music_songs_for
        ts.music_songs_for = lambda q, hl, region: [{"id": "dQw4w9WgXcQ"}] * 15
        self.addCleanup(lambda: setattr(ts, "music_songs_for", orig_songs))
        got2 = ts.music_artist(self.UC, "en", "US")
        self.assertEqual(len(got2["songs"]), 12)

    def test_mix_skips_live_and_bad_items(self):
        def panel(vid, title, length=None):
            p = {"videoId": vid, "title": {"runs": [{"text": title}]},
                 "shortBylineText": {"runs": [{"text": "Chan", "navigationEndpoint": {"browseEndpoint": {"browseId": self.UC}}}]}}
            if length:
                p["lengthText"] = length
            return {"playlistPanelVideoRenderer": p}
        d = {"contents": {"twoColumnWatchNextResults": {"playlist": {"playlist": {"contents": [
            panel("dQw4w9WgXcQ", "One", "3:00"), panel("abc123XYZ_-", "Live"), panel("bad", "Bad", "2:00")]}}}}}
        self.stub_call(lambda *a, **k: d)
        got = ts.music_mix("RDabc", "dQw4w9WgXcQ", "en", "US")
        self.assertEqual([(s["id"], s["len"], s["artist"]) for s in got], [("dQw4w9WgXcQ", 180, "Chan")])


class MusicLyrics(unittest.TestCase):
    def stub_lrclib(self, found):
        import types
        class R:
            def read(self, n=-1):
                return json.dumps(found).encode()
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False
        orig = ts.urllib.request.urlopen
        ts.urllib.request.urlopen = lambda req, timeout=None: R()
        self.addCleanup(lambda: setattr(ts.urllib.request, "urlopen", orig))

    def test_synced_pick_for_this_recording(self):
        self.stub_lrclib([{"trackName": "Song Title", "artistName": "Artist", "duration": 210,
                           "instrumental": False, "syncedLyrics": "[00:01.00]hello\n[00:02.50]world", "plainLyrics": ""}])
        got = ts.music_lyrics("Artist - Song Title", "Artist", 210)
        self.assertEqual(got, {"synced": True, "lines": [[1000, "hello"], [2500, "world"]], "len": 210})

    def test_plain_fallback_and_instrumental_skip(self):
        self.stub_lrclib([
            {"trackName": "Song Title", "duration": 210, "instrumental": True, "plainLyrics": "instrumental words"},
            {"trackName": "Song Title", "duration": 211, "instrumental": False, "syncedLyrics": "", "plainLyrics": "plain one\nplain two"}])
        got = ts.music_lyrics("Artist - Song Title", "Artist", 210)
        self.assertEqual(got, {"synced": False, "lines": [[0, "plain one"], [0, "plain two"]]})

    def test_nothing_found(self):
        self.stub_lrclib([])
        self.assertEqual(ts.music_lyrics("Artist - Song Title", "Artist", 210), {"synced": False, "lines": []})


class YtFeedChannelPage(unittest.TestCase):
    CID = "UC" + "c" * 22

    def tearDown(self):
        with ts.load_lk:
            ts.yt_feed["items"].pop(self.CID, None)

    def test_keeps_known_date_and_views_for_unreadable_ones(self):
        orig_inv = ts._inv
        now = int(ts.time.time())
        with ts.load_lk:
            ts.yt_feed["items"][self.CID] = [{"id": "knownvideo1", "published": now - 100000, "views": 555}]
        payload = {"videos": [
            {"videoId": "knownvideo1", "title": "Known", "published": now - 5, "viewCount": 0, "lengthSeconds": 100},
            {"videoId": "newvideo123", "title": "New", "published": now - 5, "viewCount": None, "lengthSeconds": 50},
            {"videoId": "oldvideo123", "title": "Old", "published": now - 50000, "viewCount": 42, "lengthSeconds": 70},
            {"title": "no id", "published": now, "viewCount": 1},
        ]}
        ts._inv = lambda path, timeout=20: json.dumps(payload)
        try:
            got = ts.yt_feed_channel_page(self.CID)
        finally:
            ts._inv = orig_inv
        by_id = {v["id"]: v for v in got}
        self.assertEqual((by_id["knownvideo1"]["published"], by_id["knownvideo1"]["views"]), (now - 100000, 555))
        self.assertEqual(by_id["newvideo123"]["published"], now)      # channel known, so unreadable date means new
        self.assertEqual((by_id["oldvideo123"]["published"], by_id["oldvideo123"]["views"]), (now - 50000, 42))
        self.assertNotIn("no id", by_id)

    def test_engine_failure_is_none(self):
        orig_inv = ts._inv
        def boom(path, timeout=20):
            raise RuntimeError("down")
        ts._inv = boom
        try:
            self.assertIsNone(ts.yt_feed_channel_page(self.CID))
        finally:
            ts._inv = orig_inv


class GvOpenFetch(unittest.TestCase):
    def setUp(self):
        self.orig_conn, self.orig_fetch, self.orig_sabr = ts._gv_conn, ts.gv_fetch, ts.sabr_get
        self.conns = []

    def tearDown(self):
        ts._gv_conn, ts.gv_fetch, ts.sabr_get = self.orig_conn, self.orig_fetch, self.orig_sabr

    def fake_conn(self, status=200, body=b"DATA", fail=None):
        class Resp:
            reason = "OK"
            headers = {}
            will_close = True
            def __init__(self):
                self._body = body
            def read(self, amt=-1):
                return self._body
            def isclosed(self):
                return True
        class Conn:
            def __init__(self):
                self.closed = False
                self.requests = []
            def request(self, method, path, headers=None):
                self.requests.append((method, path, headers))
                if fail:
                    raise fail
            def getresponse(self):
                r = Resp()
                r.status = status
                return r
            def close(self):
                self.closed = True
        c = Conn()
        self.conns.append(c)
        return c

    def test_fetch_200_and_headers_pass_through(self):
        c = self.fake_conn()
        ts._gv_conn = lambda host, timeout: (c, False)
        r = ts.gv_fetch("https://rr1.googlevideo.com/videoplayback?itag=140", {"Range": "bytes=0-9"})
        self.assertEqual(r.read(), b"DATA")
        self.assertEqual(c.requests[0][1], "/videoplayback?itag=140")
        self.assertEqual(c.requests[0][2], {"Range": "bytes=0-9"})

    def test_fetch_403_not_retried_500_retried(self):
        c = self.fake_conn(status=403)
        ts._gv_conn = lambda host, timeout: (c, False)
        with self.assertRaises(urllib.error.HTTPError) as cm:
            ts.gv_fetch("https://rr1.googlevideo.com/x", {})
        self.assertEqual(cm.exception.code, 403)
        self.assertEqual(len(c.requests), 1)

        made = []
        def factory(host, timeout):
            c = self.fake_conn(status=500)
            made.append(c)
            return c, False
        ts._gv_conn = factory
        with self.assertRaises(urllib.error.HTTPError) as cm:
            ts.gv_fetch("https://rr1.googlevideo.com/x", {})
        self.assertEqual(cm.exception.code, 500)
        self.assertEqual(len(made), 4)                    # initial try + 3 retries, then give up

    def test_fetch_dns_blip_on_fresh_connection_retries(self):
        import socket as _socket
        good = self.fake_conn()
        seq = [self.fake_conn(fail=_socket.gaierror("dns")), self.fake_conn(fail=_socket.gaierror("dns")), good]
        ts._gv_conn = lambda host, timeout: (seq.pop(0), False)
        r = ts.gv_fetch("https://rr1.googlevideo.com/x", {})
        self.assertEqual(r.read(), b"DATA")

    def test_fetch_redirect_and_non_googlevideo_use_urllib(self):
        seen = []
        class FakeYT:
            def open(self, req, timeout=None):
                seen.append(req.full_url)
                return "urllib-marker"
        orig_yt = ts.YT
        ts.YT = FakeYT()
        try:
            c = self.fake_conn(status=302)
            ts._gv_conn = lambda host, timeout: (c, False)
            self.assertEqual(ts.gv_fetch("https://rr1.googlevideo.com/x", {}), "urllib-marker")
            self.assertTrue(c.closed)
            ts._gv_conn = lambda *a: (_ for _ in ()).throw(AssertionError("must not tunnel"))
            self.assertEqual(ts.gv_fetch("https://example.com/x", {}), "urllib-marker")
        finally:
            ts.YT = orig_yt

    def test_open_companion_and_sabr_paths(self):
        seen = {}
        def fake_fetch(url, headers, timeout=60):
            seen.update(url=url, headers=headers, timeout=timeout)
            return "fetched"
        ts.gv_fetch = fake_fetch
        got = ts.gv_open("/companion/videoplayback?itag=140&host=rr1.googlevideo.com", rng="bytes=0-9", timeout=7)
        self.assertEqual(got, "fetched")
        self.assertEqual(seen["url"], "https://rr1.googlevideo.com/videoplayback?itag=140")
        self.assertEqual(seen["headers"]["Range"], "bytes=0-9")
        self.assertEqual(seen["timeout"], 7)
        with self.assertRaises(ValueError):
            ts.gv_open("/companion/videoplayback?host=evil.example.com")
        with self.assertRaises(ValueError):
            ts.gv_open("http://rr1.googlevideo.com/x")

        ts.sabr_get = lambda path, rng=None, timeout=60: (path, rng, timeout)
        self.assertEqual(ts.gv_open("/companion/sabr?u=https://x/v&range=10-19"),
                         ("/track?u=https://x/v", "bytes=10-19", 60))

    def test_sabr_get_builds_local_request(self):
        seen = {}
        orig = ts.urllib.request.urlopen
        def fake(req, timeout=None):
            seen.update(url=req.full_url, range=req.get_header("Range"), timeout=timeout)
            return "resp"
        ts.urllib.request.urlopen = fake
        try:
            self.assertEqual(ts.sabr_get("/track?x=1", rng="bytes=0-99", timeout=9), "resp")
        finally:
            ts.urllib.request.urlopen = orig
        self.assertEqual(seen["url"], f"http://127.0.0.1:{ts.SABR_PORT}/track?x=1")
        self.assertEqual((seen["range"], seen["timeout"]), ("bytes=0-99", 9))


class WarpSorryAndRotate(unittest.TestCase):
    def test_warp_sorry(self):
        import io as _io
        class R:
            def __init__(self, url):
                self._url = url
            def geturl(self):
                return self._url
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False
        class FakeYT:
            def __init__(self, fn):
                self.fn = fn
            def open(self, req, timeout=None):
                return self.fn()
        orig = ts.YT
        try:
            ts.YT = FakeYT(lambda: R("https://www.google.com/sorry/index?continue=x"))
            self.assertTrue(ts.warp_sorry())
            ts.YT = FakeYT(lambda: R("https://www.youtube.com/watch?v=jNQXAC9IVRw"))
            self.assertFalse(ts.warp_sorry())
            def raise429():
                raise urllib.error.HTTPError("https://www.youtube.com/watch?v=jNQXAC9IVRw", 429, "Too Many", {}, _io.BytesIO(b""))
            ts.YT = FakeYT(raise429)
            self.assertTrue(ts.warp_sorry())
            def raise404():
                raise urllib.error.HTTPError("https://www.youtube.com/watch?v=jNQXAC9IVRw", 404, "No", {}, _io.BytesIO(b""))
            ts.YT = FakeYT(raise404)
            self.assertFalse(ts.warp_sorry())
            def boom():
                raise OSError("down")
            ts.YT = FakeYT(boom)
            self.assertFalse(ts.warp_sorry())
        finally:
            ts.YT = orig

    def test_rotate_state_machine(self):
        import types as _types
        saved = (ts.WARP_ROTATE, ts.YT_PROXY, list(ts.rot_hist), ts.warp_ip, ts.subprocess.run, ts.time.sleep)
        calls = []
        ips = iter([])
        ts.WARP_ROTATE, ts.YT_PROXY = True, "127.0.0.1:40000"
        ts.warp_ip = lambda: next(ips, "?")
        ts.subprocess.run = lambda cmd, **k: (calls.append(tuple(cmd[2:])), _types.SimpleNamespace(stdout="", stderr=""))[1]
        ts.time.sleep = lambda s: None
        now = ts.time.time()
        try:
            ts.WARP_ROTATE = False
            self.assertFalse(ts.warp_rotate("walled", now))
            ts.WARP_ROTATE = True
            ts.rot_hist[:] = [now - 1]
            self.assertTrue(ts.warp_rotate("walled", now - 60))       # someone rotated while we waited
            self.assertEqual(calls, [])
            ts.rot_hist[:] = [now - 10]
            self.assertFalse(ts.warp_rotate("walled", now - 5))       # inside the 45s gap
            ts.rot_hist[:] = [now - 100] * 6
            self.assertFalse(ts.warp_rotate("walled", now - 50))      # burst cap reached (started after the last one)
            self.assertEqual(calls, [])
            ts.rot_hist[:] = []
            ips = iter(["1.1.1.1", "2.2.2.2"])
            self.assertTrue(ts.warp_rotate("walled", now - 200))      # happy path: new address at once
            self.assertEqual(calls, [("disconnect",), ("connect",)])
            self.assertEqual(len(ts.rot_hist), 1)
            calls.clear()
            ts.rot_hist[:] = []
            ips = iter(["1.1.1.1", "1.1.1.1", "3.3.3.3"])
            self.assertTrue(ts.warp_rotate("walled", now - 200))      # same address: re-register
            self.assertIn(("registration", "delete"), calls)
            self.assertIn(("registration", "new"), calls)
            self.assertIn(("proxy", "port", "40000"), calls)
        finally:
            ts.WARP_ROTATE, ts.YT_PROXY, ts.warp_ip, ts.subprocess.run, ts.time.sleep = saved[0], saved[1], saved[3], saved[4], saved[5]
            ts.rot_hist[:] = saved[2]


class SabrLiveFirstMusicImg(unittest.TestCase):
    def test_sabr_live_first_env_logic(self):
        import unittest.mock as mock
        orig = ts.SABR
        try:
            ts.SABR = "0"
            with mock.patch.dict(os.environ, {"HT_SABR_LIVE": "first"}):
                self.assertFalse(ts.sabr_live_first("dQw4w9WgXcQ"))
            ts.SABR = "1"
            with mock.patch.dict(os.environ, {"HT_SABR_LIVE": "first"}):
                self.assertTrue(ts.sabr_live_first("dQw4w9WgXcQ"))
            with mock.patch.dict(os.environ, {"HT_SABR_LIVE": "yes"}):
                self.assertFalse(ts.sabr_live_first("dQw4w9WgXcQ"))
            with mock.patch.dict(os.environ, {}, clear=True):
                self.assertFalse(ts.sabr_live_first("dQw4w9WgXcQ"))
        finally:
            ts.SABR = orig

    def img_stub(self, ctype="image/jpeg", body=b"IMG", boom=False):
        class R:
            headers = {"Content-Type": ctype}
            def read(self, n=-1):
                return body
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False
        class FakeYT:
            def open(self, req, timeout=None):
                if boom:
                    raise OSError("down")
                return R()
        return FakeYT()

    def test_music_img(self):
        orig = ts.YT
        try:
            self.assertEqual(ts.music_img({"u": "http://lh3.googleusercontent.com/x"})[0], 400)
            self.assertEqual(ts.music_img({"u": "https://evil.example.com/x.jpg"})[0], 400)
            self.assertEqual(ts.music_img({})[0], 400)
            ts.YT = self.img_stub()
            self.assertEqual(ts.music_img({"u": "https://lh3.googleusercontent.com/x=w200"}), (200, "image/jpeg", b"IMG"))
            ts.YT = self.img_stub(ctype="text/html")
            self.assertEqual(ts.music_img({"u": "https://i.ytimg.com/vi/x/hq.jpg"})[0], 404)
            ts.YT = self.img_stub(body=b"")
            self.assertEqual(ts.music_img({"u": "https://i.ytimg.com/vi/x/hq.jpg"})[0], 404)
            ts.YT = self.img_stub(boom=True)
            self.assertEqual(ts.music_img({"u": "https://i.ytimg.com/vi/x/hq.jpg"})[0], 404)
        finally:
            ts.YT = orig


class OidcFinish(unittest.TestCase):
    def setUp(self):
        self.saved = (ts.OIDC_ID, ts.OIDC_SECRET, ts.OIDC_ISSUER, ts.OIDC_CLAIM, ts.PUBLIC,
                      dict(ts.oidc_meta), dict(ts.oidc_pending))
        for f in (ts.USERS, ts.SESSION_KEY):
            if os.path.exists(f):
                os.remove(f)
        with ts.auth_lk:
            ts.oidc_pending.clear()
        ts.auth_tries.clear()
        ts.OIDC_ID, ts.OIDC_SECRET = "client-123", "s3cr3t"
        ts.OIDC_ISSUER, ts.OIDC_CLAIM = "https://idp.example.com", "preferred_username"
        ts.PUBLIC = "https://example.com"
        ts.oidc_meta.update(at=ts.time.time(), d={
            "authorization_endpoint": "https://idp.example.com/authorize",
            "token_endpoint": "https://idp.example.com/token",
            "userinfo_endpoint": "https://idp.example.com/me"})
        self.orig_urlopen = ts.urllib.request.urlopen
        self.seen = {}

    def tearDown(self):
        ts.urllib.request.urlopen = self.orig_urlopen
        (ts.OIDC_ID, ts.OIDC_SECRET, ts.OIDC_ISSUER, ts.OIDC_CLAIM, ts.PUBLIC,
         meta, pend) = self.saved
        ts.oidc_meta.clear(); ts.oidc_meta.update(meta)
        with ts.auth_lk:
            ts.oidc_pending.clear(); ts.oidc_pending.update(pend)

    def pending(self, state="st1", link=None, back="/feed"):
        with ts.auth_lk:
            ts.oidc_pending[state] = ("verifier-1", back, ts.time.time() + 600, link)

    def stub_endpoints(self, claims=None, token=None):
        import io as _io
        seen = self.seen
        class R:
            def __init__(self, obj):
                self._obj = obj
            def read(self):
                return json.dumps(self._obj).encode()
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False
        def fake(req, timeout=None):
            url = req.full_url
            if url.endswith("/token"):
                seen["token_headers"] = dict(req.headers)
                seen["token_form"] = dict(urllib.parse.parse_qsl(req.data.decode()))
                if isinstance(token, Exception):
                    raise token
                return R(token if token is not None else {"access_token": "tok-9"})
            seen["userinfo_auth"] = req.get_header("Authorization")
            return R(claims if claims is not None else {"sub": "sub-1", "preferred_username": "Ann Lee"})
        ts.urllib.request.urlopen = fake

    def finish(self, state="st1", **kw):
        return ts.oidc_finish({"state": [state], "code": ["code-1"]}, bound=state, **kw)

    def test_state_must_match_and_is_consumed(self):
        self.pending()
        with self.assertRaises(ValueError):
            ts.oidc_finish({"state": ["other"], "code": ["c"]}, bound="st1")
        with self.assertRaises(ValueError):
            ts.oidc_finish({"state": ["nope"], "code": ["c"]}, bound="nope")
        self.stub_endpoints()
        self.assertEqual(self.finish()[0], "ann_lee")
        with self.assertRaises(ValueError):
            self.finish()                                   # the same state cannot be finished twice

    def test_provider_error_and_missing_token(self):
        self.pending("st-err")
        with self.assertRaises(ValueError) as cm:
            ts.oidc_finish({"state": ["st-err"], "error": ["access_denied"]}, bound="st-err")
        self.assertIn("access_denied", str(cm.exception))
        self.pending("st-err")                              # error consumed the first state; seed a fresh one
        self.stub_endpoints(token={})
        with self.assertRaises(ValueError):
            ts.oidc_finish({"state": ["st-err"], "code": ["c"]}, bound="st-err")

    def test_happy_path_creates_then_reuses_account(self):
        self.stub_endpoints()
        self.pending("st-a", back="/watch?v=x")
        user, gen, back = self.finish("st-a")
        self.assertEqual((user, gen, back), ("ann_lee", 1, "/watch?v=x"))
        self.assertEqual(self.seen["userinfo_auth"], "Bearer tok-9")
        self.assertEqual(self.seen["token_form"]["code_verifier"], "verifier-1")
        self.assertEqual(self.seen["token_form"]["redirect_uri"], "https://example.com/api/p/auth/oidc/callback")
        self.assertIn("Authorization", self.seen["token_headers"])     # client_secret_basic by default
        expect = "Basic " + __import__("base64").b64encode(b"client-123:s3cr3t").decode()
        self.assertEqual(self.seen["token_headers"]["Authorization"], expect)
        users = json.load(open(ts.USERS))
        self.assertEqual(users["ann_lee"]["oidc"], "https://idp.example.com|sub-1")
        self.assertEqual(users["ann_lee"]["hash"], "")                 # provider-only account: no password
        self.pending("st-b")
        user2, _, _ = self.finish("st-b")
        self.assertEqual(user2, "ann_lee")                             # same sub: same account
        self.assertEqual(len(json.load(open(ts.USERS))), 1)

    def test_userinfo_without_sub_and_token_refusal(self):
        import io as _io
        self.stub_endpoints(claims={"preferred_username": "Ann"})
        self.pending("st-c")
        with self.assertRaises(ValueError):
            self.finish("st-c")
        self.pending("st-d")
        self.stub_endpoints(token=urllib.error.HTTPError("https://idp.example.com/token", 400, "bad", {}, _io.BytesIO(b"")))
        with self.assertRaises(ValueError) as cm:
            self.finish("st-d")
        self.assertIn("400", str(cm.exception))

    def test_link_to_existing_password_account(self):
        ts.auth_signup({"username": "erin", "password": "erin's secret pw"}, "10.9.9.9")
        self.stub_endpoints()
        self.pending("st-link", link="erin")
        user, gen, _ = self.finish("st-link")
        self.assertEqual(user, "erin")
        users = json.load(open(ts.USERS))
        self.assertEqual(users["erin"]["oidc"], "https://idp.example.com|sub-1")
        self.pending("st-gone", link="ghost")
        with self.assertRaises(ValueError):
            self.finish("st-gone")

    def test_secret_post_when_provider_says_so(self):
        ts.oidc_meta["d"]["token_endpoint_auth_methods_supported"] = ["client_secret_post"]
        self.stub_endpoints()
        self.pending("st-post")
        self.finish("st-post")
        self.assertEqual(self.seen["token_form"].get("client_secret"), "s3cr3t")
        self.assertNotIn("Authorization", self.seen["token_headers"])


class EngPlayerState(unittest.TestCase):
    VID = "dQw4w9WgXcQ"

    def setUp(self):
        self.orig = (ts.ENG_PLAYERS, ts.it_call, ts.eng_reroll, ts.warp_rotate,
                     dict(ts.BOT_WALL), dict(ts.BOT_REFUSED))
        ts.ENG_PLAYERS = [({"clientName": "C1"}, 1, "ua1"), ({"clientName": "C2"}, 2, "ua2")]
        ts.BOT_WALL.update(until=0.0, n=0)
        ts.BOT_REFUSED.clear()

    def tearDown(self):
        (ts.ENG_PLAYERS, ts.it_call, ts.eng_reroll, ts.warp_rotate, wall, refused) = self.orig
        ts.BOT_WALL.clear(); ts.BOT_WALL.update(wall)
        ts.BOT_REFUSED.clear(); ts.BOT_REFUSED.update(refused)

    def ok(self, vid="x"):
        return {"playabilityStatus": {"status": "OK"},
                "streamingData": {"adaptiveFormats": [{"itag": 1, "url": "https://x/v"}]}}

    def walled(self):
        return {"playabilityStatus": {"status": "LOGIN_REQUIRED", "reason": "sign in to confirm you're not a bot"},
                "streamingData": {}}

    def script(self, answers):
        calls = []
        it = iter(answers)
        def fake(ep, body, client, cid, ua, timeout=None):
            calls.append(client["clientName"])
            a = next(it)
            if isinstance(a, Exception):
                raise a
            return a
        ts.it_call = fake
        return calls

    def test_first_ok_client_wins(self):
        calls = self.script([self.ok()])
        d, client = ts._eng_player(self.VID, 3)
        self.assertEqual((client, calls), ("C1", ["C1"]))

    def test_second_client_after_wall(self):
        calls = self.script([self.walled(), self.ok()])
        d, client = ts._eng_player(self.VID, 3)
        self.assertEqual((client, calls), ("C2", ["C1", "C2"]))

    def test_404_reraises_other_errors_stop_after_one_pass(self):
        self.script([ts.EngError("gone", 404)])
        with self.assertRaises(ts.EngError):
            ts._eng_player(self.VID, 3)
        calls = self.script([ts.EngError("boom", 500), ts.EngError("boom", 500)])
        ts.eng_reroll = lambda: (_ for _ in ()).throw(AssertionError("reroll must not run"))
        d, client = ts._eng_player(self.VID, 3)
        self.assertIsNone(client)
        self.assertEqual(d["playabilityStatus"]["status"], "ERROR")
        self.assertEqual(calls, ["C1", "C2"])            # errors are not a wall: no second pass

    def test_all_walled_rerolls_then_warps_then_gives_up(self):
        ts.eng_reroll = lambda: True
        calls = self.script([self.walled(), self.walled(), self.ok()])
        d, client = ts._eng_player(self.VID, 3)
        self.assertEqual((client, calls), ("C1", ["C1", "C2", "C1"]))

        ts.eng_reroll = lambda: False
        seen = {}
        def fake_rotate(why, started):
            seen["why"] = why
            return True
        ts.warp_rotate = fake_rotate
        calls = self.script([self.walled(), self.walled(), self.ok()])
        d, client = ts._eng_player(self.VID, 3)
        self.assertEqual(client, "C1")
        self.assertEqual(seen["why"], "player LOGIN_REQUIRED")

        ts.warp_rotate = lambda why, started: False
        walled_d = self.walled()
        calls = self.script([walled_d, self.walled()])
        d, client = ts._eng_player(self.VID, 3)
        self.assertIsNone(client)
        self.assertIs(d, walled_d)                       # the first refusal is what's kept

    def test_ok_without_urls_is_kept_but_not_a_win(self):
        no_urls = {"playabilityStatus": {"status": "OK"}, "streamingData": {"adaptiveFormats": [{"itag": 1}]}}
        calls = self.script([no_urls, self.ok()])
        d, client = ts._eng_player(self.VID, 3)
        self.assertEqual(client, "C2")

    def test_wrapper_caches_refusals_and_clears_on_success(self):
        ts._eng_player = lambda vid, tries: (self.walled(), None)
        orig = ts._eng_player
        self.addCleanup(lambda: setattr(ts, "_eng_player", orig))
        ts.eng_player(self.VID)
        self.assertEqual(ts.BOT_WALL["n"], 1)
        self.assertGreater(ts.BOT_WALL["until"], ts.time.time() + 30)
        self.assertIn(self.VID, ts.BOT_REFUSED)
        ts._eng_player = lambda vid, tries: (_ for _ in ()).throw(AssertionError("cached refusal must be used"))
        d, client = ts.eng_player(self.VID)
        self.assertIsNone(client)


class VidBg(unittest.TestCase):
    def setUp(self):
        self.saved = (ts.VID_PREFETCH, ts.SABR, ts.PUBLIC_MODE, dict(ts.vid_cache), set(ts.vid_busy))
        self.fetched = []
        self.orig_fetch, self.orig_sleep = ts.vid_fetch, ts.time.sleep
        ts.vid_fetch = lambda key, *a, **k: self.fetched.append(key)
        ts.time.sleep = lambda s: None
        ts.PUBLIC_MODE = False

    def tearDown(self):
        ts.VID_PREFETCH, ts.SABR, ts.PUBLIC_MODE, cache, busy = self.saved
        ts.vid_cache.clear(); ts.vid_cache.update(cache)
        ts.vid_busy.clear(); ts.vid_busy.update(busy)
        ts.vid_fetch, ts.time.sleep = self.orig_fetch, self.orig_sleep

    def test_refresh_only_without_prefetch_source(self):
        ts.vid_busy.add("/api/v1/videos/dQw4w9WgXcQ")
        ts.vid_bg("/api/v1/videos/dQw4w9WgXcQ")
        self.assertEqual(self.fetched, ["/api/v1/videos/dQw4w9WgXcQ"])
        self.assertNotIn("/api/v1/videos/dQw4w9WgXcQ", ts.vid_busy)

    def test_prefetch_skips_cached_bad_and_caps(self):
        ts.VID_PREFETCH, ts.SABR = 2, "1"
        ts.vid_cache["/api/v1/videos/hotvideo123"] = (0, {})
        src = {"recommendedVideos": [{"videoId": "hotvideo123"}, {"videoId": "bad"},
                                     {"videoId": "goodvideo12"}, {"videoId": "goodvideo34"}, {"videoId": "goodvideo56"}]}
        ts.vid_bg(None, src)
        self.assertEqual(self.fetched, ["/api/v1/videos/goodvideo12", "/api/v1/videos/goodvideo34"])

    def test_sabr_only_caps_at_one_and_public_mode_never_prefetches(self):
        ts.VID_PREFETCH, ts.SABR = 5, "only"
        src = {"recommendedVideos": [{"videoId": "goodvideo12"}, {"videoId": "goodvideo34"}]}
        ts.vid_bg(None, src)
        self.assertEqual(self.fetched, ["/api/v1/videos/goodvideo12"])
        self.fetched.clear()
        ts.PUBLIC_MODE = True
        ts.SABR = "1"
        ts.vid_bg(None, src)
        self.assertEqual(self.fetched, [])

    def test_bot_wall_stops_prefetching(self):
        ts.VID_PREFETCH, ts.SABR = 5, "1"
        orig_wall = ts.bot_walled
        ts.bot_walled = lambda: True
        self.addCleanup(lambda: setattr(ts, "bot_walled", orig_wall))
        ts.vid_bg(None, {"recommendedVideos": [{"videoId": "goodvideo12"}]})
        self.assertEqual(self.fetched, [])


class ShortsNext(unittest.TestCase):
    def setUp(self):
        self.orig_guest, self.orig_load = ts.guest, ts._sh_load
        ts.guest = lambda: True                                  # deterministic empty-profile branch
        ts._sh_load = lambda: (_ for _ in ()).throw(AssertionError("guest branch must not load"))
        self.addCleanup(lambda: (setattr(ts, "guest", self.orig_guest), setattr(ts, "_sh_load", self.orig_load)))

    def stub_pools(self, items):
        orig_pool, orig_search = ts._sh_pool, ts._sh_search
        keys = []
        ts._sh_pool = lambda key, ttl, fn: (keys.append(key), fn())[1]
        ts._sh_search = lambda *a, **k: items
        self.addCleanup(lambda: (setattr(ts, "_sh_pool", orig_pool), setattr(ts, "_sh_search", orig_search)))
        return keys

    def item(self, vid, title="A dance", src="pop"):
        return {"id": vid, "title": title, "src": src, "authorId": "UC" + vid[:2] + "x" * 20,
                "views": 1000, "published": ts.time.time()}

    def test_guest_d_branch_and_popular_pool(self):
        keys = self.stub_pools([self.item("dQw4w9WgXcQ"), self.item("abc123XYZ_-")])
        got = ts.shorts_next({"n": "2"})
        self.assertEqual(sorted(v["id"] for v in got["items"]), ["abc123XYZ_-", "dQw4w9WgXcQ"])   # rank order is randomised
        self.assertEqual(got["learned"], {"channels": 0, "keywords": 0})
        self.assertIn("pop:US", keys)

    def test_bad_n_and_region_and_skip(self):
        self.stub_pools([self.item("dQw4w9WgXcQ"), self.item("abc123XYZ_-")])
        got = ts.shorts_next({"n": "banana", "region": "xx1", "skip": "dQw4w9WgXcQ,short"})
        self.assertEqual([v["id"] for v in got["items"]], ["abc123XYZ_-"])

    def test_seq_seed_creates_reel_pool_only_for_valid_ids(self):
        keys = self.stub_pools([])
        ts.shorts_next({"seq": "1", "seed": "dQw4w9WgXcQ", "region": "KR"})
        self.assertIn("reel:dQw4w9WgXcQ", keys)
        keys.clear()
        ts.shorts_next({"seq": "1", "seed": "too-short"})
        self.assertFalse(any(k.startswith("reel:") for k in keys))


class LiveEntry(unittest.TestCase):
    VID = "dQw4w9WgXcQ"

    def setUp(self):
        self.old_cache = dict(ts.LIVE_CACHE)
        ts.LIVE_CACHE.clear()
        self.resolves = []
        self.refreshed = []
        self.orig_resolve, self.orig_refresher = ts.resolve_master, ts.live_refresher
        ts.resolve_master = lambda vid: (self.resolves.append(vid), {"at": ts.time.time(), "variants": {}, "used": 0})[1]
        ts.live_refresher = lambda vid: self.refreshed.append(vid)

    def tearDown(self):
        ts.resolve_master, ts.live_refresher = self.orig_resolve, self.orig_refresher
        ts.LIVE_CACHE.clear()
        ts.LIVE_CACHE.update(self.old_cache)

    def test_miss_resolves_and_starts_refresher_once_per_entry(self):
        e = ts.live_entry(self.VID)
        self.assertEqual(self.resolves, [self.VID])
        self.assertGreater(e["used"], 0)
        ts.live_entry(self.VID)
        self.assertEqual(self.resolves, [self.VID])              # fresh hit: no re-resolve

    def test_stale_and_forced_reresolve(self):
        ts.live_entry(self.VID)
        ts.LIVE_CACHE[self.VID]["at"] = ts.time.time() - 1801
        ts.live_entry(self.VID)
        self.assertEqual(len(self.resolves), 2)
        ts.live_entry(self.VID, force=True)
        self.assertEqual(len(self.resolves), 3)


class MemGcAndLoops(unittest.TestCase):
    def sleep_seq(self, seq):
        orig = ts.time.sleep
        it = iter(seq)
        def fake(s):
            nxt = next(it)
            if nxt == "stop":
                raise KeyboardInterrupt
        ts.time.sleep = fake
        self.addCleanup(lambda: setattr(ts.time, "sleep", orig))

    def test_mem_gc_drops_only_stale_entries(self):
        now = ts.time.time()
        saved = []
        for cache, lk in ((ts.eng_ch_cache, ts.eng_ch_lk), (ts.api_cache, ts.api_lk), (ts.vid_cache, ts.vid_lk)):
            with lk:
                saved.append(dict(cache))
                cache.clear()
                cache["old"] = (now - 10 * 86400, "x")
                cache["fresh"] = (now, "x")
        try:
            ts.mem_gc()
            for cache, lk in ((ts.eng_ch_cache, ts.eng_ch_lk), (ts.api_cache, ts.api_lk), (ts.vid_cache, ts.vid_lk)):
                with lk:
                    self.assertNotIn("old", cache)
                    self.assertIn("fresh", cache)
        finally:
            for (cache, lk), old in zip(((ts.eng_ch_cache, ts.eng_ch_lk), (ts.api_cache, ts.api_lk), (ts.vid_cache, ts.vid_lk)), saved):
                with lk:
                    cache.clear()
                    cache.update(old)

    def test_mem_gc_loop_runs_body_then_a_sleep_stops_it(self):
        calls = []
        orig = ts.mem_gc
        ts.mem_gc = lambda: calls.append(1)
        self.addCleanup(lambda: setattr(ts, "mem_gc", orig))
        self.sleep_seq([None, "stop"])
        with self.assertRaises(KeyboardInterrupt):
            ts.mem_gc_loop()
        self.assertEqual(calls, [1])

    def test_yt_feed_and_ytdl_gc_loops(self):
        calls = []
        orig_refresh, orig_gc = ts.yt_feed_refresh, ts.ytdl_gc
        ts.yt_feed_refresh = lambda: calls.append("feed")
        ts.ytdl_gc = lambda: calls.append("gc")
        self.addCleanup(lambda: (setattr(ts, "yt_feed_refresh", orig_refresh), setattr(ts, "ytdl_gc", orig_gc)))
        self.sleep_seq(["stop"])
        with self.assertRaises(KeyboardInterrupt):
            ts.yt_feed_loop()
        self.sleep_seq(["stop"])
        with self.assertRaises(KeyboardInterrupt):
            ts.ytdl_gc_loop()
        self.assertEqual(calls, ["feed", "gc"])

    def test_stats_loop_prunes_and_saves_and_skips_when_not_public(self):
        orig_sleep = ts.time.sleep
        try:
            ts.time.sleep = lambda s: (_ for _ in ()).throw(AssertionError("must not loop"))
            orig_public = ts.PUBLIC_MODE
            ts.PUBLIC_MODE = False
            try:
                ts.stats_loop()
            finally:
                ts.PUBLIC_MODE = orig_public
        finally:
            ts.time.sleep = orig_sleep

        import tempfile as _tf
        saved = (ts.PUBLIC_MODE, ts.STATS, dict(ts.stats))
        path = os.path.join(_tf.mkdtemp(prefix="stats-"), "stats.json")
        recent = ts.time.strftime("%Y-%m-%dT%H", ts.time.gmtime())
        json.dump({"2000-01-01T00": {"plays": 3}, recent: {"plays": 9}}, open(path, "w"))
        ts.PUBLIC_MODE, ts.STATS = True, path
        ts.stats.clear()
        ts.stats[recent] = {"plays": 2}
        ts.stats["2001-01-01T00"] = {"plays": 4}
        self.sleep_seq([None, "stop"])
        try:
            with self.assertRaises(KeyboardInterrupt):
                ts.stats_loop()
        finally:
            ts.PUBLIC_MODE, ts.STATS, old_stats = saved[0], saved[1], saved[2]
            ts.stats.clear()
            ts.stats.update(old_stats)
        on_disk = json.load(open(path))
        self.assertNotIn("2000-01-01T00", on_disk)          # pruned by age
        self.assertNotIn("2001-01-01T00", on_disk)
        self.assertEqual(on_disk[recent], {"plays": 2})     # in-memory counts win over the file


class YtFeedRefresh(unittest.TestCase):
    def test_dedupes_subs_and_resets_running(self):
        orig = {k: getattr(ts, k) for k in ("_lib_owners", "_yt_load", "yt_feed_one", "feed_save", "yt_fill_thumbs", "mem_gc")}
        old_left = ts._FEED_ASK.get("left")
        fetched, saved_subs, gc_calls = [], [], []
        ts._lib_owners = lambda: ["u1", "u2"]
        ts._yt_load = lambda u=None: {"subs": ["UC" + "a" * 22, "UC" + "b" * 22]}
        ts.yt_feed_one = lambda cid: fetched.append(cid)
        ts.feed_save = lambda subs: saved_subs.append(list(subs))
        ts.yt_fill_thumbs = lambda: None
        ts.mem_gc = lambda: gc_calls.append(1)
        ts.yt_feed["running"] = False
        try:
            ts.yt_feed_refresh()
            self.assertEqual(sorted(fetched), ["UC" + "a" * 22, "UC" + "b" * 22])   # once each, though two owners follow both
            self.assertEqual(saved_subs, [["UC" + "a" * 22, "UC" + "b" * 22]])
            self.assertFalse(ts.yt_feed["running"])
            self.assertGreater(ts.yt_feed["updated"], 0)
            self.assertEqual(gc_calls, [1])
            self.assertEqual(ts._FEED_ASK["left"], 300)
            ts.yt_feed["running"] = True                     # a refresh already running: do nothing
            fetched.clear()
            ts.yt_feed_refresh()
            self.assertEqual(fetched, [])
        finally:
            for k, v in orig.items():
                setattr(ts, k, v)
            ts.yt_feed["running"] = False
            if old_left is None:
                ts._FEED_ASK.pop("left", None)
            else:
                ts._FEED_ASK["left"] = old_left


class LiveRefresherRun(unittest.TestCase):
    VID = "dQw4w9WgXcQ"

    def setUp(self):
        self.old_cache = dict(ts.LIVE_CACHE)
        ts.LIVE_CACHE.clear()
        self.orig_sleep, self.orig_resolve = ts.time.sleep, ts.resolve_master

    def tearDown(self):
        ts.time.sleep, ts.resolve_master = self.orig_sleep, self.orig_resolve
        ts.LIVE_CACHE.clear()
        ts.LIVE_CACHE.update(self.old_cache)

    def test_unused_entry_is_dropped_and_loop_ends(self):
        ts.LIVE_CACHE[self.VID] = {"at": ts.time.time(), "used": ts.time.time() - 121, "variants": {}}
        ts.time.sleep = lambda s: None
        ts.live_refresher(self.VID)                          # returns after dropping
        self.assertNotIn(self.VID, ts.LIVE_CACHE)

    def test_used_entry_is_reresolved_keeping_used(self):
        used_at = ts.time.time()
        ts.LIVE_CACHE[self.VID] = {"at": used_at - 600, "used": used_at, "variants": {"old": 1}}
        ts.resolve_master = lambda vid: {"at": ts.time.time(), "variants": {"new": 2}, "used": 0}
        sleeps = iter([None, "stop"])
        def fake_sleep(s):
            if next(sleeps) == "stop":
                raise KeyboardInterrupt
        ts.time.sleep = fake_sleep
        with self.assertRaises(KeyboardInterrupt):
            ts.live_refresher(self.VID)
        e = ts.LIVE_CACHE[self.VID]
        self.assertEqual(e["variants"], {"new": 2})
        self.assertEqual(e["used"], used_at)                 # the watcher's last use survives the re-resolve


class EngSabrCases(unittest.TestCase):
    VID = "dQw4w9WgXcQ"

    def setUp(self):
        self.saved = (ts.SABR, dict(ts._sabr), ts.sabr_get, ts.warp_sorry, ts.warp_rotate, ts.time.sleep)
        self.addCleanup(self.restore)

    def restore(self):
        ts.SABR, sabr, ts.sabr_get, ts.warp_sorry, ts.warp_rotate, ts.time.sleep = (
            self.saved[0], self.saved[1], self.saved[2], self.saved[3], self.saved[4], self.saved[5])
        ts._sabr.clear()
        ts._sabr.update(sabr)

    def ok_answer(self):
        return {"playabilityStatus": {"status": "OK"}, "streamingData": {"adaptiveFormats": [{"itag": 137, "url": "https://x"}]}}

    def stub_get(self, fn):
        import types as _t
        class R:
            def __init__(self, obj):
                self._obj = obj
            def read(self):
                return json.dumps(self._obj).encode()
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False
        def fake(path, timeout=60):
            out = fn(path)
            if isinstance(out, Exception):
                raise out
            return R(out)
        ts.sabr_get = fake

    def test_off_and_not_ready(self):
        ts.SABR = "0"
        ts.sabr_get = lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not call"))
        self.assertIsNone(ts.eng_sabr(self.VID))
        ts.SABR = "1"
        ts._sabr["ok"] = False
        self.assertIsNone(ts.eng_sabr(self.VID))             # not ready, and not waited for

    def test_ok_and_not_ok_answers(self):
        ts.SABR = "1"
        ts._sabr["ok"] = True
        self.stub_get(lambda path: self.ok_answer())
        self.assertEqual(ts.eng_sabr(self.VID, "ko", "KR")["playabilityStatus"]["status"], "OK")
        self.stub_get(lambda path: {"playabilityStatus": {"status": "ERROR", "reason": "nope"}})
        self.assertIsNone(ts.eng_sabr(self.VID))
        self.stub_get(lambda path: {"playabilityStatus": {"status": "OK"}, "streamingData": {}})
        self.assertIsNone(ts.eng_sabr(self.VID))

    def test_502_sorry_retries_once_after_rotation(self):
        import io as _io
        ts.SABR = "1"
        ts._sabr["ok"] = True
        answers = iter([urllib.error.HTTPError("http://127.0.0.1/prepare", 502, "bad gateway", {}, _io.BytesIO(b"")),
                        self.ok_answer()])
        self.stub_get(lambda path: next(answers))
        ts.warp_sorry = lambda: True
        rotated = []
        ts.warp_rotate = lambda why, started: (rotated.append(why), True)[1]
        got = ts.eng_sabr(self.VID)
        self.assertEqual(got["playabilityStatus"]["status"], "OK")
        self.assertEqual(rotated, ["watch page sorry"])

    def test_only_mode_waits_for_the_helper(self):
        ts.SABR = "only"
        ts._sabr["ok"] = False
        self.stub_get(lambda path: self.ok_answer())
        sleeps = []
        def fake_sleep(s):
            sleeps.append(s)
            if len(sleeps) == 2:
                ts._sabr["ok"] = True
        ts.time.sleep = fake_sleep
        self.assertIsNotNone(ts.eng_sabr(self.VID))
        self.assertEqual(sleeps, [0.5, 0.5])


class LiveSegmentRetry(unittest.TestCase):
    VID = "dQw4w9WgXcQ"
    PLAYLIST = "https://rr1.googlevideo.com/api/hls/itag/98/playlist.m3u8"
    SEG_URL = "https://rr1.googlevideo.com/videoplayback/id/dQw4w9WgXcQxyz/itag/98/goap/sq/41/seg.ts"

    def setUp(self):
        self.saved = (ts.live_entry, ts.YT, ts.time.sleep)
        self.addCleanup(self.restore)
        self.forces, self.sleeps = [], []

        def fake_entry(vid, force=False):
            self.forces.append(force)
            return {"variants": {"98": (None, self.PLAYLIST)}}
        ts.live_entry = fake_entry
        ts.time.sleep = lambda s: self.sleeps.append(s)

    def restore(self):
        ts.live_entry, ts.YT, ts.time.sleep = self.saved

    def playlist(self, last):
        lines = ["#EXTM3U"]
        for sq in range(last - 2, last + 1):
            lines.append("https://rr1.googlevideo.com/videoplayback/id/%sxyz/itag/98/sq/%d/x.ts" % (self.VID, sq))
        return ("\n".join(lines) + "\n").encode()

    def install_yt(self, playlists):
        outer = self

        class Resp:
            def __init__(self, body):
                self._body = body

            def read(self):
                return self._body

        self.seg_resp = Resp(b"SEGMENT")
        self.seg_urls = []
        queue = list(playlists)

        class FakeYT:
            def open(self, req, timeout=None):
                if isinstance(req, str):
                    out = queue.pop(0)
                    if isinstance(out, Exception):
                        raise out
                    return Resp(out)
                outer.seg_urls.append(req.full_url)
                return outer.seg_resp
        ts.YT = FakeYT()

    def test_unparseable_url_returns_none_without_resolving(self):
        ts.live_entry = lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not resolve"))
        ts.YT = type("Y", (), {"open": lambda s, *a, **k: (_ for _ in ()).throw(AssertionError("must not fetch"))})()
        self.assertIsNone(ts.live_segment_retry("https://example.com/nope.ts", 403))

    def test_recovers_through_the_current_playlist_template(self):
        self.install_yt([self.playlist(42)])
        got = ts.live_segment_retry(self.SEG_URL, 403)
        self.assertIs(got, self.seg_resp)
        self.assertEqual(self.forces, [True])              # a 403 forces one re-resolve
        self.assertEqual(self.sleeps, [])
        self.assertEqual(len(self.seg_urls), 1)
        self.assertIn("/sq/41/", self.seg_urls[0])
        self.assertNotIn("/sq/42/", self.seg_urls[0])

    def test_segment_not_produced_yet_waits_then_recovers(self):
        self.install_yt([self.playlist(40), self.playlist(42)])
        got = ts.live_segment_retry(self.SEG_URL, 500)
        self.assertIs(got, self.seg_resp)
        self.assertEqual(self.forces, [False, False])
        self.assertEqual(self.sleeps, [1])                 # min(3, 41 - 40)

    def test_mid_retry_403_forces_a_reresolve_once(self):
        import io as _io
        err = urllib.error.HTTPError(self.PLAYLIST, 403, "Forbidden", {}, _io.BytesIO(b""))
        self.install_yt([err, self.playlist(42)])
        got = ts.live_segment_retry(self.SEG_URL, 500)
        self.assertIs(got, self.seg_resp)
        self.assertEqual(self.forces, [False, True])
        self.assertEqual(self.sleeps, [1])

    def test_exhausted_attempts_return_none(self):
        self.install_yt([OSError("down"), OSError("down"), OSError("down")])
        self.assertIsNone(ts.live_segment_retry(self.SEG_URL, 500))
        self.assertEqual(self.forces, [False, False, False])
        self.assertEqual(self.sleeps, [1, 1, 1])
        self.assertEqual(self.seg_urls, [])


class LivePullWatchWorker(unittest.TestCase):
    VID = "dQw4w9WgXcQ"

    class FakePool:
        def __init__(self, fn):
            self.fn = fn
            self.urls = []

        def get(self, url, timeout=30):
            self.urls.append(url)
            return self.fn(url)

    def setUp(self):
        self.saved = (ts.GV_POOL, ts.live_entry, ts.time.sleep)
        self.addCleanup(self.restore)
        self.sleeps = []
        ts.time.sleep = lambda s: self.sleeps.append(s)

    def restore(self):
        ts.GV_POOL, ts.live_entry, ts.time.sleep = self.saved

    def make_pull(self):
        started = []

        class FakeThread:
            def __init__(self, target=None, name=None, args=(), daemon=None):
                self.target, self.name, self.args = target, name, args
                self.started = False
                started.append(self)

            def start(self):
                self.started = True
        orig = ts.threading.Thread
        ts.threading.Thread = FakeThread
        try:
            pull = ts.LivePull(self.VID, "98")
        finally:
            ts.threading.Thread = orig
        return pull, started

    def test_construction_starts_watch_and_workers(self):
        pull, started = self.make_pull()
        self.assertEqual(len(started), 1 + ts.PULL_WORKERS)
        self.assertTrue(all(t.started for t in started))
        self.assertEqual(started[0].target, pull.watch)
        self.assertEqual(started[1].target, pull.worker)

    def test_watch_polls_playlist_and_queues_backfill(self):
        pull, _ = self.make_pull()
        text = ("#EXTM3U\n#EXT-X-DISCONTINUITY-SEQUENCE:7\n"
                "#EXTINF:1.0,\nhttps://rr1/videoplayback/id/v/itag/98/sq/40/x.ts\n"
                "#EXTINF:1.0,\nhttps://rr1/videoplayback/id/v/itag/98/sq/41/x.ts\n"
                "#EXT-X-DISCONTINUITY\n"
                "#EXTINF:2.0,\nhttps://rr1/videoplayback/id/v/itag/98/sq/42/x.ts\n")
        ts.live_entry = lambda vid, force=False: {"variants": {"98": (None, "https://rr1/pl")}}
        ts.GV_POOL = self.FakePool(lambda url: (200, "text/plain", text.encode()))

        def stop(s):
            self.sleeps.append(s)
            raise KeyboardInterrupt
        ts.time.sleep = stop
        with self.assertRaises(KeyboardInterrupt):
            pull.watch()
        self.assertEqual(pull.last, 42)
        self.assertTrue(pull.tmpl.endswith("/sq/42/x.ts"))
        self.assertEqual(pull.meta[40], {"dur": 1.0, "disc": False, "dseq": 7})
        self.assertEqual(pull.meta[42], {"dur": 2.0, "disc": True, "dseq": 8})
        self.assertEqual(pull.queued, 42)
        self.assertEqual(pull.q.qsize(), 41 + 3)           # backfill 2..42 plus 43..45 ahead of the edge
        items = [pull.q.get_nowait() for _ in range(pull.q.qsize())]
        self.assertIn((1, 2), items)
        self.assertIn((1, 42), items)
        self.assertIn((2, 45), items)

    def test_worker_fetches_once_and_skips_duplicates(self):
        pull, _ = self.make_pull()
        pull.tmpl, pull.last = "https://rr1/videoplayback/itag/98/sq/42/x.ts", 42
        ts.GV_POOL = self.FakePool(lambda url: (200, None, b"BODY"))
        pull.q.put((1, 41))
        pull.q.put((1, 41))
        pull.q.put((9, -1))
        pull.worker()
        self.assertEqual(pull.segs[41], ("video/mp2t", b"BODY"))
        self.assertEqual(pull.stats["pulled"], 1)
        self.assertEqual(len(ts.GV_POOL.urls), 1)
        self.assertIn("/sq/41/", ts.GV_POOL.urls[0])
        self.assertEqual(pull.inflight, set())
        self.assertEqual(self.sleeps, [])

    def test_worker_retries_with_backoff_then_requeues_failed_segment(self):
        pull, _ = self.make_pull()
        pull.tmpl, pull.last = "https://rr1/videoplayback/itag/98/sq/42/x.ts", 42
        answers = iter([(500, None, b"")] * 8 + [(200, "video/mp2t", b"OKSEG")])
        ts.GV_POOL = self.FakePool(lambda url: next(answers))
        pull.q.put((1, 42))
        pull.q.put((9, -1))
        pull.worker()
        self.assertEqual(pull.segs[42], ("video/mp2t", b"OKSEG"))
        self.assertEqual(pull.stats["retry"], 8)
        self.assertEqual(pull.stats["fail"], 1)
        self.assertEqual(pull.stats["pulled"], 1)
        self.assertEqual([round(s, 2) for s in self.sleeps], [0.2, 0.4, 0.6, 0.8, 1.0, 1.2, 1.4, 1.6])

    def test_worker_403_forces_reresolve(self):
        pull, _ = self.make_pull()
        pull.tmpl, pull.last = "https://rr1/videoplayback/itag/98/sq/42/x.ts", 42
        forces = []
        ts.live_entry = lambda vid, force=False: forces.append(force)
        answers = iter([(403, None, b""), (200, "video/mp2t", b"SEG")])
        ts.GV_POOL = self.FakePool(lambda url: next(answers))
        pull.q.put((1, 41))
        pull.q.put((9, -1))
        pull.worker()
        self.assertEqual(forces, [True])
        self.assertEqual(pull.segs[41], ("video/mp2t", b"SEG"))
        self.assertEqual(self.sleeps, [0.2])

    def test_playlist_fresh_stale_and_window(self):
        pull, _ = self.make_pull()
        pull.text, pull.text_at = "#EXTM3U\n", ts.time.time()
        self.assertEqual(pull.playlist(), "#EXTM3U\n")
        pull.text_at = 0
        self.assertIsNone(pull.playlist())
        pull.tmpl, pull.last = "https://rr1/videoplayback/itag/98/sq/2/x.ts", 2
        pull.meta = {0: {"dur": 1.0, "disc": False, "dseq": 7},
                     1: {"dur": 1.0, "disc": False, "dseq": 7},
                     2: {"dur": 2.0, "disc": True, "dseq": 8}}
        out = pull.window()
        self.assertIn("#EXT-X-MEDIA-SEQUENCE:0", out)
        self.assertIn("#EXT-X-DISCONTINUITY-SEQUENCE:7", out)
        self.assertEqual(out.count("#EXT-X-DISCONTINUITY\n"), 1)
        self.assertIn("#EXTINF:2.000000,", out)
        segs = [l for l in out.splitlines() if l.startswith(ts.LIVE_BASE)]
        self.assertEqual(len(segs), 3)

    def test_segment_hit_out_of_window_and_urgent_queue(self):
        pull, _ = self.make_pull()
        pull.tmpl, pull.last = "https://rr1/videoplayback/itag/98/sq/42/x.ts", 42
        pull.segs[41] = ("video/mp2t", b"HIT")
        self.assertEqual(pull.segment(41), ("video/mp2t", b"HIT"))
        self.assertEqual(pull.stats["hit"], 1)
        self.assertIsNone(pull.segment(999))               # beyond the window: no waiting
        self.assertEqual(pull.stats["miss"], 1)
        self.assertIsNone(pull.segment(42, timeout=0.05))  # queued urgently, then times out
        self.assertEqual(pull.stats["miss"], 2)
        self.assertIn(42, pull.urgent)
        self.assertEqual(pull.q.get_nowait(), (0, 42))

    def test_live_pull_factory_lookup_without_creating(self):
        saved = dict(ts.LIVE_PULL)
        try:
            ts.LIVE_PULL.clear()
            self.assertIsNone(ts.live_pull(self.VID, "98", create=False))
            fake = object()
            ts.LIVE_PULL[(self.VID, "98")] = fake
            self.assertIs(ts.live_pull(self.VID, "98", create=False), fake)
            self.assertIs(ts.live_pull(self.VID, "98"), fake)
        finally:
            ts.LIVE_PULL.clear()
            ts.LIVE_PULL.update(saved)


class GVPoolReuse(unittest.TestCase):
    def setUp(self):
        import http.client as _hc
        self._hc = _hc
        self._orig_conn, self._orig_proxy = _hc.HTTPSConnection, ts.YT_PROXY
        self.addCleanup(lambda: (setattr(_hc, "HTTPSConnection", self._orig_conn), setattr(ts, "YT_PROXY", self._orig_proxy)))
        self.responses, self.instances = [], []
        outer = self

        class Sock:
            def settimeout(self, t):
                pass

        class Resp:
            def __init__(self, status, body=b"", headers=None, will_close=False):
                self.status, self._body, self._h, self.will_close = status, body, headers or {}, will_close

            def read(self):
                return self._body

            def getheader(self, name):
                return self._h.get(name)

        class Conn:
            def __init__(self, host, port, timeout=None):
                self.host, self.port, self.timeout = host, port, timeout
                self.requests, self.closed, self.sock, self.tunnel, self.fail = [], False, Sock(), None, False
                outer.instances.append(self)

            def set_tunnel(self, h, p):
                self.tunnel = (h, p)

            def request(self, method, path):
                self.requests.append(path)
                if self.fail:
                    raise OSError("stale")

            def getresponse(self):
                return outer.responses.pop(0)

            def close(self):
                self.closed = True
        self.Resp, self.Conn = Resp, Conn
        _hc.HTTPSConnection = Conn

    def test_reuses_pooled_connection_through_proxy_tunnel(self):
        ts.YT_PROXY = "127.0.0.1:40000"
        pool = ts.GVPool()
        self.responses = [self.Resp(200, b"A", {"Content-Type": "video/mp2t"}),
                          self.Resp(200, b"B", {"Content-Type": "video/mp2t"})]
        st, ct, body = pool.get("https://rr1---sn-x.googlevideo.com/videoplayback?id=1", timeout=15)
        self.assertEqual((st, body), (200, b"A"))
        conn = self.instances[0]
        self.assertEqual((conn.host, conn.port), ("127.0.0.1", 40000))
        self.assertEqual(conn.tunnel, ("rr1---sn-x.googlevideo.com", 443))
        self.assertEqual(conn.requests, ["/videoplayback?id=1"])
        st, ct, body = pool.get("https://rr1---sn-x.googlevideo.com/videoplayback?id=2")
        self.assertEqual(body, b"B")
        self.assertEqual(len(self.instances), 1)
        self.assertEqual(conn.requests, ["/videoplayback?id=1", "/videoplayback?id=2"])

    def test_redirect_is_followed_on_the_pooled_connection(self):
        ts.YT_PROXY = ""
        pool = ts.GVPool()
        self.responses = [self.Resp(302, b"", {"Location": "/newpath?x=1"}), self.Resp(200, b"FINAL")]
        st, ct, body = pool.get("https://h.example/old")
        self.assertEqual((st, body), (200, b"FINAL"))
        self.assertEqual(len(self.instances), 1)
        self.assertEqual(self.instances[0].requests, ["/old", "/newpath?x=1"])

    def test_stale_pooled_connection_is_retried_fresh(self):
        ts.YT_PROXY = ""
        pool = ts.GVPool()
        self.responses = [self.Resp(200, b"A"), self.Resp(200, b"B")]
        self.assertEqual(pool.get("https://h.example/a")[2], b"A")
        self.instances[0].fail = True
        self.assertEqual(pool.get("https://h.example/b")[2], b"B")
        self.assertTrue(self.instances[0].closed)
        self.assertEqual(len(self.instances), 2)

    def test_closing_response_is_not_pooled(self):
        ts.YT_PROXY = ""
        pool = ts.GVPool()
        self.responses = [self.Resp(200, b"A", will_close=True), self.Resp(200, b"B")]
        self.assertEqual(pool.get("https://h.example/a")[2], b"A")
        self.assertTrue(self.instances[0].closed)
        self.assertEqual(pool.get("https://h.example/a")[2], b"B")
        self.assertEqual(len(self.instances), 2)


class SabrLoopRun(unittest.TestCase):
    def setUp(self):
        import subprocess as _sp
        self._sp = _sp
        self.saved = (ts.SABR, ts._deno, ts.YT_PROXY, dict(ts._sabr), ts.time.sleep, ts.time.time, _sp.Popen)
        self.addCleanup(self.restore)
        self.popen_calls = []

        class FakeProc:
            def __init__(self, lines):
                self.stdout = lines

            def wait(self):
                return 0
        self.FakeProc = FakeProc

    def restore(self):
        ts.SABR, ts._deno, ts.YT_PROXY, sabr, ts.time.sleep, ts.time.time, self._sp.Popen = (
            self.saved[0], self.saved[1], self.saved[2], self.saved[3], self.saved[4], self.saved[5], self.saved[6])
        ts._sabr.clear()
        ts._sabr.update(sabr)

    def install(self, procs):
        ts._deno = lambda: "/fake/deno"
        ts.SABR = "1"
        queue = list(procs)

        def fake_popen(cmd, env=None, stdout=None, stderr=None, text=None, errors=None):
            self.popen_calls.append({"cmd": cmd, "env": env, "stdout": stdout, "stderr": stderr})
            item = queue.pop(0)
            if isinstance(item, Exception):
                raise item
            return item
        self._sp.Popen = fake_popen

    def stopping_sleep(self, record):
        def fake(s):
            record.append(s)
            raise KeyboardInterrupt
        return fake

    def test_off_and_no_deno_return_without_starting(self):
        self.install([])
        ts.SABR = "0"
        ts.sabr_loop()
        ts.SABR = "1"
        ts._deno = lambda: None
        ts.sabr_loop()
        self.assertEqual(self.popen_calls, [])

    def test_ready_line_marks_ok_then_backs_off_10s(self):
        proc = self.FakeProc(["[sabr] listening", "plain noise", "libEGL warning"])
        self.install([proc])
        ts.YT_PROXY = "127.0.0.1:40000"
        ts._sabr.update({"proc": None, "ok": False, "fails": 0})
        sleeps = []
        ts.time.sleep = self.stopping_sleep(sleeps)
        with self.assertRaises(KeyboardInterrupt):
            ts.sabr_loop()
        self.assertEqual(sleeps, [10])
        self.assertIs(ts._sabr["proc"], proc)
        self.assertFalse(ts._sabr["ok"])
        self.assertEqual(ts._sabr["fails"], 1)
        call = self.popen_calls[0]
        self.assertEqual(call["cmd"][0], "/fake/deno")
        self.assertTrue(call["cmd"][-1].endswith("sabr.mjs"))
        self.assertEqual(call["env"]["HT_SABR_PORT"], str(ts.SABR_PORT))
        self.assertEqual(call["env"]["HTTPS_PROXY"], "http://127.0.0.1:40000")
        self.assertEqual(call["env"]["NO_PROXY"], "127.0.0.1,localhost")
        self.assertEqual(call["stdout"], self._sp.PIPE)
        self.assertEqual(call["stderr"], self._sp.STDOUT)

    def test_long_run_resets_the_failure_count(self):
        proc = self.FakeProc([])
        self.install([proc])
        ts._sabr.update({"proc": None, "ok": False, "fails": 3})
        calls = [0]

        def fake_time():
            calls[0] += 1
            return 1000 if calls[0] == 1 else 1700 + calls[0]
        ts.time.time = fake_time
        sleeps = []
        ts.time.sleep = self.stopping_sleep(sleeps)
        with self.assertRaises(KeyboardInterrupt):
            ts.sabr_loop()
        self.assertEqual(ts._sabr["fails"], 0)
        self.assertEqual(sleeps, [5])

    def test_spawn_failure_is_logged_and_backed_off(self):
        self.install([OSError("noexec")])
        ts._sabr.update({"proc": None, "ok": True, "fails": 0})
        sleeps = []
        ts.time.sleep = self.stopping_sleep(sleeps)
        with self.assertRaises(KeyboardInterrupt):
            ts.sabr_loop()
        self.assertEqual(sleeps, [10])
        self.assertEqual(ts._sabr["fails"], 1)
        self.assertFalse(ts._sabr["ok"])


class DoctorChecks(unittest.TestCase):
    def setUp(self):
        self.saved = (ts.YT_PROXY, ts.YT, ts.eng_search, ts.eng_video, ts.gv_open, ts.STATE,
                      ts.YTDLP, ts.WHISPER_BIN, ts.WHISPER_MODEL, shutil.which)
        self.addCleanup(self.restore)
        self.stream_calls = 0
        self.search_out = [{"id": "x"}]
        self.video_out = {"title": "Me at the zoo", "client": "WEB",
                          "adaptiveFormats": [{"type": "audio/mp4", "url": "https://x/a"}]}
        self.mapping = {"https://www.cloudflare.com/cdn-cgi/trace": b"ip=203.0.113.7\nwarp=on\n",
                        "https://www.youtube.com/generate_204": b""}
        outer = self

        class FakeYT:
            def open(self, url, timeout=10):
                outer.urls.append(url)
                out = outer.mapping[url]
                if isinstance(out, Exception):
                    raise out

                class R:
                    def read(self):
                        return out
                return R()
        self.urls = []
        ts.YT = FakeYT()
        ts.YT_PROXY = "127.0.0.1:40000"

        def fake_search(q, hl, gl):
            if isinstance(outer.search_out, Exception):
                raise outer.search_out
            return outer.search_out

        def fake_video(vid):
            if isinstance(outer.video_out, Exception):
                raise outer.video_out
            return outer.video_out

        class StreamResp:
            def read(self):
                outer.stream_calls += 1
                return b"x" * 10000
        ts.eng_search, ts.eng_video = fake_search, fake_video
        ts.gv_open = lambda url, rng, timeout: StreamResp()
        ts.STATE = tempfile.mkdtemp(prefix="doctor-")
        ts.YTDLP, ts.WHISPER_BIN, ts.WHISPER_MODEL = "/nonexistent/yt-dlp", "", ""
        shutil.which = lambda cmd: "/usr/bin/ffmpeg" if cmd == "ffmpeg" else None

    def restore(self):
        (ts.YT_PROXY, ts.YT, ts.eng_search, ts.eng_video, ts.gv_open, ts.STATE,
         ts.YTDLP, ts.WHISPER_BIN, ts.WHISPER_MODEL, shutil.which) = self.saved

    def run_doctor(self):
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            fails = ts.doctor()
        return fails, buf.getvalue()

    def test_all_required_checks_pass(self):
        fails, out = self.run_doctor()
        self.assertEqual(fails, 0)
        self.assertIn("warp=on", out)
        self.assertIn("203.0.113.7", out)
        self.assertIn("Stream download", out)
        self.assertIn("10000", out)
        self.assertIn("All required checks passed.", out)
        self.assertEqual(self.stream_calls, 1)
        self.assertIn("warn", out)                          # yt-dlp/whisper are optional

    def test_each_required_failure_is_counted(self):
        import io as _io
        self.mapping["https://www.cloudflare.com/cdn-cgi/trace"] = b"ip=203.0.113.7\nwarp=off\n"
        self.mapping["https://www.youtube.com/generate_204"] = OSError("down")
        self.search_out = RuntimeError("boom")
        self.video_out = {"adaptiveFormats": []}
        fails, out = self.run_doctor()
        self.assertEqual(fails, 4)                          # WARP, reachable, search, video
        self.assertIn("[FAIL] WARP proxy", out)
        self.assertIn("[FAIL] YouTube reachable", out)
        self.assertIn("[FAIL] Search", out)
        self.assertIn("[FAIL] Video lookup", out)
        self.assertNotIn("Stream download", out)
        self.assertIn("4 required check(s) failed.", out)

    def test_generate_204_http_204_counts_as_reachable(self):
        import io as _io
        ts.YT_PROXY = ""
        self.mapping["https://www.youtube.com/generate_204"] = urllib.error.HTTPError(
            "https://www.youtube.com/generate_204", 204, "No Content", {}, _io.BytesIO(b""))
        fails, out = self.run_doctor()
        self.assertEqual(fails, 0)
        self.assertIn("HTTP 204", out)
        self.assertNotIn("https://www.cloudflare.com/cdn-cgi/trace", self.urls)

    def test_video_without_audio_format_fails_lookup(self):
        self.video_out = {"title": "Silent", "adaptiveFormats": [{"type": "video/mp4", "url": "https://x/v"}]}
        fails, out = self.run_doctor()
        self.assertEqual(fails, 1)
        self.assertIn("[FAIL] Video lookup", out)
        self.assertEqual(self.stream_calls, 0)


class HandlerCookies(unittest.TestCase):
    """cookie_value / cookie_user / basic_user / secure / send_cookie / app_page on a fake handler."""

    class Fake:
        def __init__(self, headers=None, path="/", command="GET"):
            import io as _io
            self.headers, self.path, self.command = headers or {}, path, command
            self.client_address = ("127.0.0.1", 1234)
            self.wfile = _io.BytesIO()
            self.code, self.hdrs, self.sent = None, {}, None

        def qs(self):
            return {k: v[0] for k, v in ts.urllib.parse.parse_qs(ts.urllib.parse.urlsplit(self.path).query).items()}

        def client_ip(self):
            return self.client_address[0]

        def cookie_user(self):
            return ts.H.cookie_user(self)

        def basic_user(self):
            return ts.H.basic_user(self)

        def secure(self):
            return ts.H.secure(self)

        def send_page(self, page):
            return ts.H.send_page(self, page)

        def send_response(self, code):
            self.code = code

        def send_header(self, k, v):
            self.hdrs[k] = v

        def end_headers(self):
            pass

        def send(self, code, obj):
            self.sent = (code, obj)

    def setUp(self):
        self.saved = (ts.ACCOUNTS, ts.OIDC_ONLY, ts.PUBLIC, ts.session_user, ts.basic_account, ts.app_pair_page)
        self.addCleanup(lambda: (setattr(ts, "ACCOUNTS", self.saved[0]), setattr(ts, "OIDC_ONLY", self.saved[1]),
                                 setattr(ts, "PUBLIC", self.saved[2]), setattr(ts, "session_user", self.saved[3]),
                                 setattr(ts, "basic_account", self.saved[4]), setattr(ts, "app_pair_page", self.saved[5])))
        ts.ACCOUNTS, ts.OIDC_ONLY = True, False
        ts.session_user = lambda tok: {"good": "alice", "good2": "bob"}.get(tok)
        self.basic_calls = []

        def fake_basic(user, pw, ip):
            self.basic_calls.append((user, pw, ip))
            return "carol" if (user, pw) == ("carol", "pw") else None
        ts.basic_account = fake_basic

    def basic(self, user="carol", pw="pw"):
        return "Basic " + base64.b64encode(("%s:%s" % (user, pw)).encode()).decode()

    def test_cookie_value(self):
        f = self.Fake({"Cookie": "a=1; th_session=tok=with=equals; b=2"})
        self.assertEqual(ts.H.cookie_value(f, "th_session"), "tok=with=equals")
        self.assertEqual(ts.H.cookie_value(f, "missing"), "")
        self.assertEqual(ts.H.cookie_value(self.Fake({}), "th_session"), "")

    def test_cookie_user_from_session_cookie(self):
        f = self.Fake({"Cookie": "th_session=good"})
        self.assertEqual(ts.H.cookie_user(f), "alice")

    def test_expired_cookie_falls_through_to_bearer_then_basic(self):
        f = self.Fake({"Cookie": "th_session=stale", "Authorization": "Bearer good2"})
        self.assertEqual(ts.H.cookie_user(f), "bob")
        f = self.Fake({"Cookie": "th_session=stale", "Authorization": self.basic()})
        self.assertEqual(ts.H.cookie_user(f), "carol")
        f = self.Fake({"Cookie": "th_session=stale"})
        self.assertIsNone(ts.H.cookie_user(f))

    def test_bearer_is_case_insensitive_and_trimmed(self):
        self.assertEqual(ts.H.cookie_user(self.Fake({"Authorization": "bearer  good2 "})), "bob")

    def test_basic_user_once_per_request_and_gates(self):
        f = self.Fake({"Authorization": self.basic()})
        self.assertEqual(ts.H.basic_user(f), "carol")
        self.assertEqual(ts.H.basic_user(f), "carol")
        self.assertEqual(self.basic_calls, [("carol", "pw", "127.0.0.1")])
        f2 = self.Fake({"Authorization": self.basic(pw="wrong")})
        self.assertIsNone(ts.H.basic_user(f2))
        self.assertIsNone(ts.H.basic_user(f2))
        self.assertEqual(len(self.basic_calls), 2)          # a wrong password is also tried only once
        self.assertIsNone(ts.H.basic_user(self.Fake({"Authorization": "Basic a"})))
        ts.ACCOUNTS = False
        self.assertIsNone(ts.H.basic_user(self.Fake({"Authorization": self.basic()})))
        ts.ACCOUNTS, ts.OIDC_ONLY = True, True
        self.assertIsNone(ts.H.basic_user(self.Fake({"Authorization": self.basic()})))

    def test_secure_follows_the_forwarded_proto(self):
        ts.PUBLIC = "https://t.example"
        self.assertTrue(ts.H.secure(self.Fake({})))
        self.assertFalse(ts.H.secure(self.Fake({"X-Forwarded-Proto": "http"})))
        ts.PUBLIC = "http://t.example:8080"
        self.assertFalse(ts.H.secure(self.Fake({})))
        self.assertTrue(ts.H.secure(self.Fake({"X-Forwarded-Proto": "https"})))
        ts.PUBLIC = "https://t.example"
        self.assertTrue(ts.H.secure(self.Fake({"X-Forwarded-Proto": "https, http"})))

    def test_send_cookie_validates_the_token_and_sets_flags(self):
        token = "alice.123.1." + "a" * 64
        f = self.Fake({"X-Forwarded-Proto": "https"})
        ts.H.send_cookie(f, 201, {"ok": True}, token, 3600.9)
        self.assertEqual(f.code, 201)
        self.assertEqual(f.hdrs["Set-Cookie"], "th_session=%s; Path=/; Max-Age=3600; HttpOnly; Secure; SameSite=Lax" % token)
        self.assertEqual(json.loads(f.wfile.getvalue()), {"ok": True})
        f = self.Fake({})
        ts.H.send_cookie(f, 200, {"ok": True}, "", 0)
        self.assertTrue(f.hdrs["Set-Cookie"].startswith("th_session=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax"))
        self.assertNotIn("Secure", f.hdrs["Set-Cookie"])
        f = self.Fake({"X-Forwarded-Proto": "https"})
        ts.H.send_cookie(f, 200, {}, "not-a-token", 60)
        self.assertTrue(f.hdrs["Set-Cookie"].startswith("th_session=; "))

    def test_send_page_headers(self):
        f = self.Fake({})
        ts.H.send_page(f, "café")
        body = "café".encode()
        self.assertEqual(f.code, 200)
        self.assertEqual(f.hdrs["Content-Type"], "text/html; charset=utf-8")
        self.assertEqual(f.hdrs["Cache-Control"], "no-store")
        self.assertEqual(f.hdrs["X-Frame-Options"], "DENY")
        self.assertEqual(f.hdrs["Content-Length"], str(len(body)))
        self.assertEqual(f.wfile.getvalue(), body)

    def test_app_page_redirects_signed_out_with_sanitized_code(self):
        ts.app_pair_page = lambda *a: (_ for _ in ()).throw(AssertionError("no page when signed out"))
        f = self.Fake({}, path="/api/p/auth/app?c=ab-cd!23ZZ99")
        ts.H.app_page(f)
        self.assertEqual(f.code, 302)
        self.assertEqual(f.hdrs["Location"], "/login?r=%2Fapi%2Fp%2Fauth%2Fapp%3Fc%3Dabcd23ZZ")

    def test_app_page_shows_the_pairing_page_when_signed_in(self):
        ts.app_pair_page = lambda c, user: "PAGE:%s:%s" % (c, user)
        f = self.Fake({"Cookie": "th_session=good"}, path="/api/p/auth/app?c=ab-cd")
        ts.H.app_page(f)
        self.assertEqual(f.code, 200)
        self.assertEqual(f.wfile.getvalue(), b"PAGE:ab-cd:alice")


class BasicGuardAndLimits(unittest.TestCase):
    class Fake:
        def __init__(self, headers=None, command="GET", ip="9.9.9.9"):
            import io as _io
            self.headers, self.command, self.ip = headers or {}, command, ip
            self.client_address = (ip, 1234)
            self.wfile = _io.BytesIO()
            self.code, self.hdrs, self.sent = None, {}, None

        def client_ip(self):
            return self.ip

        def send_response(self, code):
            self.code = code

        def send_header(self, k, v):
            self.hdrs[k] = v

        def end_headers(self):
            pass

        def send(self, code, obj):
            self.sent = (code, obj)

    def setUp(self):
        self.saved = (dict(ts.basic_fails), ts.stat, ts.rate_ok, ts.viewer_admit)
        self.addCleanup(self.restore)
        ts.basic_fails.clear()
        self.stat_calls, self.viewer_calls = [], []
        ts.stat = lambda *a, **k: self.stat_calls.append(a)
        ts.rate_ok = lambda ip: True
        ts.viewer_admit = lambda ip: (self.viewer_calls.append(ip), True)[1]

    def restore(self):
        ts.basic_fails.clear()
        ts.basic_fails.update(self.saved[0])
        ts.stat, ts.rate_ok, ts.viewer_admit = self.saved[1], self.saved[2], self.saved[3]

    def test_non_gate_paths_are_not_answered(self):
        f = self.Fake()
        self.assertFalse(ts.H.basic_guard(f, "/api/p/yt/lib"))
        self.assertIsNone(f.code)

    def test_gate_allows_when_not_blocked(self):
        f = self.Fake()
        self.assertTrue(ts.H.basic_guard(f, "/api/p/auth/basic-gate"))
        self.assertEqual((f.code, f.hdrs["Content-Length"]), (204, "0"))
        self.assertEqual(f.wfile.getvalue(), b"")

    def test_gate_blocks_after_ten_wrong_passwords(self):
        now = ts.time.time()
        ts.basic_fails["9.9.9.9"] = [now] * 10
        f = self.Fake()
        self.assertTrue(ts.H.basic_guard(f, "/api/p/auth/basic-gate"))
        self.assertEqual(f.code, 429)
        self.assertEqual(f.hdrs["Retry-After"], "600")
        self.assertIn(b"Too many wrong passwords", f.wfile.getvalue())

    def test_fail_endpoint_records_only_with_an_authorization_header(self):
        now = ts.time.time()
        ts.basic_fails["9.9.9.9"] = [now] * 9
        f = self.Fake({"Authorization": "Basic eDp5"})
        self.assertTrue(ts.H.basic_guard(f, "/api/p/auth/basic-fail"))
        self.assertEqual(len(ts.basic_fails["9.9.9.9"]), 10)
        self.assertEqual(f.code, 429)                       # the tenth wrong password blocks at once
        f = self.Fake({})
        ts.basic_fails["9.9.9.9"] = [now] * 9
        self.assertTrue(ts.H.basic_guard(f, "/api/p/auth/basic-fail"))
        self.assertEqual(len(ts.basic_fails["9.9.9.9"]), 9)
        self.assertEqual(f.code, 401)
        self.assertEqual(f.wfile.getvalue(), b"Please sign in.\n")

    def test_head_blocked_sends_no_body_but_the_length(self):
        now = ts.time.time()
        ts.basic_fails["9.9.9.9"] = [now] * 10
        f = self.Fake(command="HEAD")
        self.assertTrue(ts.H.basic_guard(f, "/api/p/auth/basic-gate"))
        self.assertEqual(f.code, 429)
        self.assertEqual(f.wfile.getvalue(), b"")
        self.assertEqual(int(f.hdrs["Content-Length"]), len(b"Too many wrong passwords from your network. Please try again in 10 minutes.\n"))

    def test_old_failures_are_pruned(self):
        now = ts.time.time()
        ts.basic_fails["9.9.9.9"] = [now - 1000] * 10
        f = self.Fake()
        self.assertTrue(ts.H.basic_guard(f, "/api/p/auth/basic-gate"))
        self.assertEqual(f.code, 204)
        self.assertNotIn("9.9.9.9", ts.basic_fails)

    def test_over_limit_exempts_streams_health_and_pictures(self):
        for p in ("/companion/videoplayback?id=x", "/api/p/health", "/vi/aaaaaaaaaaa/hq.jpg", "/ggpht/abc"):
            self.assertFalse(ts.H.over_limit(self.Fake(), p), p)
        self.assertEqual(self.stat_calls, [])

    def test_over_limit_rate_and_viewer_answers(self):
        ts.rate_ok = lambda ip: False
        f = self.Fake()
        self.assertTrue(ts.H.over_limit(f, "/api/p/yt/feed"))
        self.assertEqual(f.sent, (429, {"error": "Too many requests. Please slow down a little"}))
        self.assertEqual(self.stat_calls, [("visitors", "9.9.9.9")])
        ts.rate_ok = lambda ip: True
        ts.viewer_admit = lambda ip: (self.viewer_calls.append(ip), False)[1]
        f = self.Fake()
        self.assertTrue(ts.H.over_limit(f, "/api/v1/videos/aaaaaaaaaaa"))
        self.assertEqual(f.sent[0], 503)
        self.viewer_calls.clear()
        f = self.Fake()
        self.assertFalse(ts.H.over_limit(f, "/api/p/yt/feed"))   # not a watch request: viewers not consulted
        self.assertEqual(self.viewer_calls, [])


class LiveCaptionerItagTranscribe(unittest.TestCase):
    VID = "dQw4w9WgXcQ"

    def setUp(self):
        self.saved = (ts.live_entry, ts.subprocess.run, ts.WHISPER_MODEL)
        self.addCleanup(lambda: (setattr(ts, "live_entry", self.saved[0]),
                                 setattr(ts.subprocess, "run", self.saved[1]),
                                 setattr(ts, "WHISPER_MODEL", self.saved[2])))
        ts.WHISPER_MODEL = "/fake/model.bin"

    def make_cc(self):
        cc = object.__new__(ts.LiveCaptioner)
        cc.vid, cc.engine, cc.bin, cc.cues = self.VID, "whisper", "/fake/whisper", {}
        return cc

    def test_itag_picks_the_lowest_bandwidth_variant(self):
        ts.live_entry = lambda vid: {"variants": {
            "137": ("#EXT-X-STREAM-INF:BANDWIDTH=2500000,RESOLUTION=1920x1080", "u137"),
            "160": ("#EXT-X-STREAM-INF:BANDWIDTH=800000,RESOLUTION=854x480", "u160"),
            "18": ("no bandwidth line", "u18")}}
        self.assertEqual(self.make_cc()._itag(), "160")

    def test_itag_without_bandwidth_keeps_the_first_variant(self):
        ts.live_entry = lambda vid: {"variants": {"137": ("plain", "u"), "160": ("also plain", "u2")}}
        self.assertEqual(self.make_cc()._itag(), "137")

    def stub_run(self, ffmpeg_rc=0, ffmpeg_err=b"", whisper_out=b"", whisper_rc=0):
        calls = []

        class R:
            def __init__(self, rc, out, err):
                self.returncode, self.stdout, self.stderr = rc, out, err

        def fake_run(cmd, input=None, capture_output=False, timeout=None):
            calls.append((cmd, input))
            if cmd[0] == "ffmpeg":
                return R(ffmpeg_rc, b"", ffmpeg_err)
            return R(whisper_rc, whisper_out, b"bad model" if whisper_rc else b"")
        ts.subprocess.run = fake_run
        return calls

    def test_transcribe_splits_cues_by_segment_and_drops_junk(self):
        out = ("\n".join([
            "[0:00:01.000 --> 0:00:03.000] Hello world",
            "[0:00:02.000 --> 0:00:04.000] Thanks for watching!",
            "[0:00:05.000 --> 0:00:06.000] Boundary",
            "[0:00:06.500 --> 0:00:08.000] - Second line",
            "[0:00:07.000 --> 0:00:07.500] [Music]",
            "not a cue line",
        ]) + "\n").encode()
        calls = self.stub_run(whisper_out=out)
        cc = self.make_cc()
        cc.transcribe([10, 11], [b"AAAA", b"BBBB"], [5.0, 5.0])
        self.assertEqual(calls[0][1], b"AAAABBBB")
        self.assertEqual(calls[0][0][0], "ffmpeg")
        self.assertEqual(calls[1][0][:5], ["nice", "-n", "10", "/fake/whisper", "-m"])
        self.assertIn("/fake/model.bin", calls[1][0])
        self.assertEqual(cc.cues, {10: [[1.0, 3.0, "Hello world"]],
                                   11: [[0.0, 1.0, "Boundary"], [1.5, 3.0, "Second line"]]})

    def test_ffmpeg_failure_reports_stderr_even_when_not_utf8(self):
        self.stub_run(ffmpeg_rc=1, ffmpeg_err=b"\xff\xfe broken pipe")
        with self.assertRaises(RuntimeError) as cm:
            self.make_cc().transcribe([10], [b"AAAA"], [5.0])
        self.assertIn("broken pipe", str(cm.exception))

    def test_whisper_failure_reports_the_exit_code(self):
        self.stub_run(whisper_rc=2)
        with self.assertRaises(RuntimeError) as cm:
            self.make_cc().transcribe([10], [b"AAAA"], [5.0])
        self.assertIn("whisper exit 2", str(cm.exception))
        self.assertIn("bad model", str(cm.exception))


class CaptionsCleanHandler(unittest.TestCase):
    VID = "dQw4w9WgXcQ"
    RAW = b"WEBVTT\n\n00:00:01.000 --> 00:00:03.000\n<b>Hello</b> world\n"

    class Fake:
        def __init__(self, path):
            import io as _io
            self.path, self.wfile = path, _io.BytesIO()
            self.code, self.hdrs, self.sent = None, {}, None

        def qs(self):
            return {k: v[0] for k, v in ts.urllib.parse.parse_qs(ts.urllib.parse.urlsplit(self.path).query).items()}

        def send(self, code, obj):
            self.sent = (code, obj)

        def send_response(self, code):
            self.code = code

        def send_header(self, k, v):
            self.hdrs[k] = v

        def end_headers(self):
            pass

    def setUp(self):
        self.saved = (ts.eng_caption_list, ts.eng_caption)
        self.addCleanup(lambda: (setattr(ts, "eng_caption_list", self.saved[0]), setattr(ts, "eng_caption", self.saved[1])))
        self.list_calls, self.caption_calls = [], []
        ts.eng_caption_list = lambda vid: (self.list_calls.append(vid), [{"label": "English", "languageCode": "en"}])[1]
        ts.eng_caption = lambda vid, label="", lang="", tlang="": (
            self.caption_calls.append((vid, label, lang, tlang)), self.RAW)[1]

    def call(self, path):
        f = self.Fake(path)
        ts.H.captions_clean(f)
        return f

    def test_track_list_mode(self):
        f = self.call("/companion/api/v1/captions/" + self.VID)
        self.assertEqual(f.sent, (200, {"captions": [{"label": "English", "languageCode": "en"}]}))
        self.assertEqual(self.list_calls, [self.VID])
        self.assertEqual(self.caption_calls, [])

    def test_track_mode_cleans_the_vtt_and_sets_headers(self):
        f = self.call("/companion/api/v1/captions/%s?label=English" % self.VID)
        self.assertEqual(self.caption_calls, [(self.VID, "English", "", "")])
        self.assertEqual(f.code, 200)
        self.assertEqual(f.hdrs["Content-Type"], "text/vtt; charset=utf-8")
        self.assertEqual(f.hdrs["Cache-Control"], "private, max-age=3600")
        body = f.wfile.getvalue().decode()
        self.assertIn("Hello world", body)
        self.assertNotIn("<b>", body)

    def test_lang_and_tlang_are_passed_through(self):
        self.call("/companion/api/v1/captions/%s?lang=en&tlang=ko" % self.VID)
        self.assertEqual(self.caption_calls, [(self.VID, "", "en", "ko")])

    def test_engine_error_passes_its_code_through(self):
        def boom(vid, label="", lang="", tlang=""):
            raise ts.EngError("no such track", 404)
        ts.eng_caption = boom
        f = self.call("/companion/api/v1/captions/%s?label=English" % self.VID)
        self.assertEqual(f.sent, (404, {"error": "no such track"}))

    def test_other_failures_are_a_502(self):
        def boom(vid, label="", lang="", tlang=""):
            raise RuntimeError("down")
        ts.eng_caption = boom
        f = self.call("/companion/api/v1/captions/%s?label=English" % self.VID)
        self.assertEqual(f.sent, (502, {"error": "Couldn't get the captions"}))


class VideosApiHandler(unittest.TestCase):
    KEY = "/api/v1/videos/aaaaaaaaaaa"

    class Fake:
        def __init__(self, path):
            import io as _io
            self.path, self.wfile = path, _io.BytesIO()
            self.code, self.hdrs = None, {}

        def send_response(self, code):
            self.code = code

        def send_header(self, k, v):
            self.hdrs[k] = v

        def end_headers(self):
            pass

    def setUp(self):
        self.saved = (ts.vid_fetch_once, ts.bot_walled, ts.VID_PREFETCH, ts.threading.Thread, dict(ts.vid_cache), set(ts.vid_busy))
        self.addCleanup(self.restore)
        with ts.vid_lk:
            ts.vid_cache.clear()
            ts.vid_busy.clear()
        self.fetch_calls, self.fetch_out, self.threads = [], (200, b"{}"), []
        ts.vid_fetch_once = lambda key: (self.fetch_calls.append(key), self.fetch_out)[1]
        ts.bot_walled = lambda: False
        ts.VID_PREFETCH = 4
        outer = self

        class FakeThread:
            def __init__(self, target=None, args=(), name=None, daemon=None):
                self.rec = {"target": target, "args": args, "name": name, "started": False}
                outer.threads.append(self.rec)

            def start(self):
                self.rec["started"] = True
        ts.threading.Thread = FakeThread

    def restore(self):
        ts.vid_fetch_once, ts.bot_walled, ts.VID_PREFETCH, ts.threading.Thread = self.saved[0], self.saved[1], self.saved[2], self.saved[3]
        with ts.vid_lk:
            ts.vid_cache.clear()
            ts.vid_cache.update(self.saved[4])
            ts.vid_busy.clear()
            ts.vid_busy.update(self.saved[5])

    def call(self, path):
        f = self.Fake(path)
        ts.H.videos_api(f)
        return f

    def test_cold_miss_fetches_prefetches_and_warms_comments(self):
        self.fetch_out = (200, b'{"recommendedVideos": [1]}')
        f = self.call(self.KEY)
        self.assertEqual((f.code, f.wfile.getvalue()), (200, b'{"recommendedVideos": [1]}'))
        self.assertEqual(self.fetch_calls, [self.KEY])
        by_name = {t["name"]: t for t in self.threads}
        self.assertEqual(by_name["vid-warm"]["target"], ts.vid_bg)
        self.assertEqual(by_name["vid-warm"]["args"], (None, {"recommendedVideos": [1]}))
        self.assertEqual(by_name["comments-warm"]["target"], ts.eng_api)
        self.assertEqual(by_name["comments-warm"]["args"], ("/api/v1/comments/aaaaaaaaaaa", {"sort_by": "top"}))
        self.assertTrue(all(t["started"] for t in self.threads))

    def test_cold_miss_without_recommendations_skips_the_prefetch(self):
        self.fetch_out = (200, b"not json")
        f = self.call(self.KEY)
        self.assertEqual(f.code, 200)
        self.assertEqual([t["name"] for t in self.threads], ["comments-warm"])

    def test_prefetch_respects_the_bot_wall_and_the_setting(self):
        self.fetch_out = (200, b'{"recommendedVideos": [1]}')
        ts.bot_walled = lambda: True
        self.call(self.KEY)
        self.assertEqual([t["name"] for t in self.threads], ["comments-warm"])
        self.threads.clear()
        ts.bot_walled = lambda: False
        ts.VID_PREFETCH = 0
        self.call(self.KEY)
        self.assertEqual([t["name"] for t in self.threads], ["comments-warm"])

    def test_failed_fetch_passes_through_without_warming(self):
        self.fetch_out = (502, b"up broken")
        f = self.call(self.KEY)
        self.assertEqual((f.code, f.wfile.getvalue()), (502, b"up broken"))
        self.assertEqual(self.threads, [])

    def test_fresh_cache_hit_needs_no_fetch(self):
        with ts.vid_lk:
            ts.vid_cache[self.KEY] = (ts.time.time(), 200, b'{"x": 1}')
        f = self.call(self.KEY)
        self.assertEqual(f.wfile.getvalue(), b'{"x": 1}')
        self.assertEqual(self.fetch_calls, [])
        self.assertEqual(self.threads, [])

    def test_stale_hit_refreshes_in_background_once(self):
        with ts.vid_lk:
            ts.vid_cache[self.KEY] = (ts.time.time() - 1000, 200, b'{"x": 1}')   # > VID_FRESH, < VID_STALE
        self.call(self.KEY)
        self.assertEqual(self.fetch_calls, [])
        self.assertEqual(len(self.threads), 1)
        self.assertEqual(self.threads[0]["target"], ts.vid_bg)
        self.assertEqual(self.threads[0]["args"], (self.KEY,))
        self.call(self.KEY)                       # already refreshing: no second thread
        self.assertEqual(len(self.threads), 1)

    def test_fast_variant_falls_back_to_the_cached_full_answer(self):
        with ts.vid_lk:
            ts.vid_cache[self.KEY] = (ts.time.time(), 200, b'{"x": 2}')
        f = self.call(self.KEY + "?fast=1")
        self.assertEqual(f.wfile.getvalue(), b'{"x": 2}')
        self.assertEqual(self.fetch_calls, [])

    def test_hit_older_than_the_stale_limit_is_refetched(self):
        with ts.vid_lk:
            ts.vid_cache[self.KEY] = (ts.time.time() - 8000, 200, b'{"x": 3}')
        self.fetch_out = (200, b'{"x": 4}')
        f = self.call(self.KEY)
        self.assertEqual(self.fetch_calls, [self.KEY])
        self.assertEqual(f.wfile.getvalue(), b'{"x": 4}')


class ShortsCandidatesPool(unittest.TestCase):
    def setUp(self):
        self.saved = (ts._sh_pool, ts._sh_after, ts._sh_channel, ts._sh_search, ts._yt_load, ts.yt_feed)
        self.addCleanup(lambda: (setattr(ts, "_sh_pool", self.saved[0]), setattr(ts, "_sh_after", self.saved[1]),
                                 setattr(ts, "_sh_channel", self.saved[2]), setattr(ts, "_sh_search", self.saved[3]),
                                 setattr(ts, "_yt_load", self.saved[4]), setattr(ts, "yt_feed", self.saved[5])))
        self.pool_calls = []
        ts._sh_pool = lambda key, ttl, fetch: (self.pool_calls.append((key, ttl, fetch)), ["pool:" + key])[1]
        ts._sh_after = lambda vid: ("after", vid)
        ts._sh_channel = lambda cid: ("channel", cid)
        ts._sh_search = lambda q, region, src, tag=None: ("search", q, region, src, tag)
        ts._yt_load = lambda: {"subs": ["UCsub0000000000001", "UCother"]}
        ts.yt_feed = {"items": {"UCsub0000000000001": [
            {"id": "aaaaaaaaaaa", "short": True},
            {"id": "bad", "short": True},
            {"id": "bbbbbbbbbbb", "short": False},
            {"id": "eeeeeeeeeee", "short": True, "lengthSeconds": "bad-length"},
        ]}}

    def test_sh_item_tolerates_bad_lengths(self):
        self.assertEqual(ts._sh_item({"id": "aaaaaaaaaaa", "lengthSeconds": "45.9"}, "kw")["len"], 45)
        self.assertIsNone(ts._sh_item({"id": "aaaaaaaaaaa", "lengthSeconds": "bad"}, "kw"))
        sub = ts._sh_item({"id": "aaaaaaaaaaa", "lengthSeconds": "bad"}, "sub")
        self.assertEqual(sub["len"], 0)
        self.assertIsNone(ts._sh_item({"id": "aaaaaaaaaaa", "lengthSeconds": 9999}, "kw"))
        self.assertIsNone(ts._sh_item({"id": "short"}, "sub"))
        self.assertIsNotNone(ts._sh_item({"id": "aaaaaaaaaaa"}, "chan"))

    def test_candidates_compose_pools_in_order_and_capture_lambdas(self):
        d = {"seeds": ["ddddddddddd"],
             "ch": {"UCch1111111111111": 3.0, "UCsub0000000000001": 9.0, "UClow2222222222222": 0.4},
             "kw": {"dance": 1.0, "genre:pop": 5.0, "rock": 0.5, "music": 2.0}}
        pools = ts.shorts_candidates(d, "KR", seeds=("aaaaaaaaaaa", "bad-id", "aaaaaaaaaaa", "bbbbbbbbbbb", "ccccccccccc"))
        self.assertEqual([c[0] for c in self.pool_calls], [
            "reel:aaaaaaaaaaa", "reel:bbbbbbbbbbb", "ch:UCch1111111111111",
            "kw:KR:music", "kw:KR:dance", "pop:KR"])
        self.assertEqual([c[1] for c in self.pool_calls], [1800, 1800, 3600, 1800, 1800, 1800])
        # pools[2] is the subscriptions pool, built inline (not through _sh_pool)
        self.assertEqual([x and x["id"] for x in pools[2]], ["aaaaaaaaaaa", None, "eeeeeeeeeee"])
        fetches = [c[2] for c in self.pool_calls]
        self.assertEqual(fetches[1](), ("after", "bbbbbbbbbbb"))   # the seed is bound per-pool, not the last one
        self.assertEqual(fetches[0](), ("after", "aaaaaaaaaaa"))
        self.assertEqual(fetches[2](), ("channel", "UCch1111111111111"))
        self.assertEqual(fetches[3](), ("search", "music #shorts", "KR", "kw", "music"))
        self.assertEqual(fetches[5](), ("search", "#shorts", "KR", "pop", None))


class TranslateFallback(unittest.TestCase):
    RAW = "WEBVTT\n\n00:00:01.000 --> 00:00:03.000\nHello\n\n00:00:03.000 --> 00:00:05.000\nWorld\n"

    class Resp:
        def __init__(self, body):
            self._body = body

        def read(self):
            return self._body

    def setUp(self):
        self.saved = (ts.LT, ts.urllib.request.urlopen, ts.SUBS, ts.eng_caption_list, ts.eng_caption, ts.cap_direct, ts._translate)
        self.addCleanup(self.restore)
        ts.LT = ""

    def restore(self):
        (ts.LT, ts.urllib.request.urlopen, ts.SUBS, ts.eng_caption_list,
         ts.eng_caption, ts.cap_direct, ts._translate) = self.saved

    def test_google_success_reports_chunks_as_they_land(self):
        landed = []

        def fake_urlopen(req, timeout=None):
            qs = [v for k, v in ts.urllib.parse.parse_qsl(ts.urllib.parse.urlsplit(req.full_url).query) if k == "q"]
            return self.Resp(json.dumps([[q + "!"] for q in qs]).encode())
        ts.urllib.request.urlopen = fake_urlopen
        out = ts._translate(["Hello", "World"], "ko", lambda at, texts: landed.append((at, texts)))
        self.assertEqual(out, ["Hello!", "World!"])
        self.assertEqual(landed, [(0, ["Hello!", "World!"])])

    def install_fallback(self, libre_reply):
        def fake_urlopen(req, timeout=None):
            url = req.full_url if not isinstance(req, str) else req
            if "clients5.google.com" in url:
                raise OSError("429")
            body = json.loads(req.data)
            return self.Resp(json.dumps({"translatedText": libre_reply(body["q"])}).encode())
        ts.urllib.request.urlopen = fake_urlopen

    def test_libretranslate_answers_when_google_refuses(self):
        ts.LT = "http://lt.example"
        self.install_fallback(lambda q: ["Hola", "Mundo"])
        self.assertEqual(ts._translate(["Hello", "World"], "es"), ["Hola", "Mundo"])

    def test_libretranslate_wrong_line_count_keeps_the_originals(self):
        ts.LT = "http://lt.example"
        self.install_fallback(lambda q: ["only one"])
        self.assertEqual(ts._translate(["Hello", "World"], "es"), ["Hello", "World"])

    def test_no_fallback_configured_keeps_the_originals(self):
        def fake_urlopen(req, timeout=None):
            raise OSError("429")
        ts.urllib.request.urlopen = fake_urlopen
        self.assertEqual(ts._translate(["Hello", "World"], "es"), ["Hello", "World"])

    def test_sub_vtt_lands_translated_cues_and_caches_the_file(self):
        ts.SUBS = tempfile.mkdtemp(prefix="subs-")
        ts.eng_caption_list = lambda vid: [{"label": "English", "languageCode": "en"}]
        ts.eng_caption = lambda vid, label="": self.RAW.encode()

        def fake_translate(lines, tl, on_chunk=None):
            self.assertEqual(lines, ["Hello", "World"])
            on_chunk(0, ["Hola", "Mundo"])
            return ["Hola", "Mundo"]
        ts._translate = fake_translate
        data = ts._sub_vtt("dQw4w9WgXcQ", "ko")
        self.assertIn(b"Hola", data)
        self.assertIn(b"Mundo", data)
        self.assertNotIn(b"Hello", data)
        cache = os.path.join(ts.SUBS, "dQw4w9WgXcQ.ko.vtt")
        with open(cache, "rb") as fh:
            self.assertEqual(fh.read(), data)
        self.assertNotIn(("dQw4w9WgXcQ", "ko"), ts.sub_part)   # the partial entry is dropped at the end

    def test_sub_vtt_falls_back_to_a_direct_caption_fetch(self):
        ts.SUBS = tempfile.mkdtemp(prefix="subs-")
        ts.eng_caption_list = lambda vid: (_ for _ in ()).throw(RuntimeError("429"))
        cap_calls = []
        ts.cap_direct = lambda vid, lang, auto=False: (cap_calls.append((vid, lang, auto)), self.RAW.encode())[1]
        ts._translate = lambda lines, tl, on_chunk=None: lines
        data = ts._sub_vtt("dQw4w9WgXcQ", "ko")
        self.assertEqual(cap_calls, [("dQw4w9WgXcQ", "en", False)])
        self.assertIn(b"Hello", data)

    def test_sub_vtt_rejects_bad_ids_and_languages(self):
        with self.assertRaises(ValueError):
            ts._sub_vtt("bad", "ko")
        with self.assertRaises(ValueError):
            ts._sub_vtt("dQw4w9WgXcQ", "english!")


class MusicSongOf(unittest.TestCase):
    def setUp(self):
        self.saved = (ts.yt_call, ts._m_cards, ts._album_cached)
        self.addCleanup(lambda: (setattr(ts, "yt_call", self.saved[0]),
                                 setattr(ts, "_m_cards", self.saved[1]),
                                 setattr(ts, "_album_cached", self.saved[2])))
        self.search_calls, self.opened = [], []
        self.cards, self.albums = [], {}
        ts.yt_call = lambda kind, params, **k: (self.search_calls.append((kind, params, k)), {})[1]
        ts._m_cards = lambda d: self.cards
        ts._album_cached = lambda bid, hl, region: (self.opened.append(bid), self.albums[bid])[1]

    def test_finds_the_song_on_the_matching_album(self):
        self.cards = [{"kind": "album", "id": "MPREa1", "sub": "Album • IU • 2017"},
                      {"kind": "song", "id": "x", "sub": "Song • IU"}]
        self.albums = {"MPREa1": {"songs": [{"title": "Palette", "len": 280}]}}
        got = ts.music_song_of("IU - Palette (Official Music Video)", "IU", 285, "en", "US")
        self.assertEqual(got, {"song": {"title": "Palette", "len": 280}})
        self.assertEqual(self.opened, ["MPREa1"])
        kind, params, kw = self.search_calls[0]
        self.assertEqual(kind, "search")
        self.assertIn("Palette", params["query"])
        self.assertIn("IU", params["query"])

    def test_a_longer_recording_than_the_video_is_not_the_song(self):
        self.cards = [{"kind": "album", "id": "MPREa1", "sub": "Album • IU • 2017"}]
        self.albums = {"MPREa1": {"songs": [{"title": "Palette", "len": 280}]}}
        self.assertEqual(ts.music_song_of("IU - Palette (Official Music Video)", "IU", 100, "en", "US"), {})
        self.assertEqual(self.opened, ["MPREa1"])

    def test_albums_by_other_artists_are_not_opened(self):
        self.cards = [{"kind": "album", "id": "MPREa1", "sub": "Album • Someone Else • 2017"}]
        self.albums = {"MPREa1": {"songs": [{"title": "Palette", "len": 280}]}}
        self.assertEqual(ts.music_song_of("IU - Palette (Official Music Video)", "IU", 285, "en", "US"), {})
        self.assertEqual(self.opened, [])

    def test_a_short_artist_name_does_not_match_by_substring(self):
        self.cards = [{"kind": "album", "id": "MPREa1", "sub": "Album • IUXX • 2017"}]
        self.albums = {"MPREa1": {"songs": [{"title": "Palette", "len": 280}]}}
        self.assertEqual(ts.music_song_of("IU - Palette (Official Music Video)", "IU", 285, "en", "US"), {})
        self.assertEqual(self.opened, [])

    def test_a_long_artist_name_matches_by_substring(self):
        self.cards = [{"kind": "album", "id": "MPREa1", "sub": "Album • Some • 2020"}]
        self.albums = {"MPREa1": {"songs": [{"title": "Palette", "len": 10}]}}
        got = ts.music_song_of("Some Artist - Palette", "Some Artist", 0, "en", "US")
        self.assertEqual(got, {"song": {"title": "Palette", "len": 10}})

    def test_versions_are_not_looked_up(self):
        self.assertEqual(ts.music_song_of("Palette (Live Ver.)", "IU", 0, "en", "US"), {})
        self.assertEqual(self.search_calls, [])

    def test_at_most_three_albums_are_opened(self):
        self.cards = [{"kind": "album", "id": "MPREa%d" % i, "sub": "Album • IU • 2017"} for i in range(4)]
        self.albums = {"MPREa%d" % i: {"songs": []} for i in range(4)}
        self.assertEqual(ts.music_song_of("IU - Palette (Official Music Video)", "IU", 285, "en", "US"), {})
        self.assertEqual(self.opened, ["MPREa0", "MPREa1", "MPREa2"])


class RedirectRequestGuard(unittest.TestCase):
    def redirect(self, newurl, code=302):
        import io as _io
        req = ts.urllib.request.Request("https://www.youtube.com/watch?v=aaaaaaaaaaa")
        return ts._GoogleOnly().redirect_request(req, _io.BytesIO(b""), code, "Found", {}, newurl)

    def test_google_redirects_pass_through(self):
        got = self.redirect("https://rr1---sn.googlevideo.com/videoplayback?id=1")
        self.assertEqual(got.full_url, "https://rr1---sn.googlevideo.com/videoplayback?id=1")
        self.assertEqual(got.get_method(), "GET")

    def test_other_sites_are_refused_with_the_original_code(self):
        for url in ("https://evil.example/x", "http://rr1.googlevideo.com/x",
                    "https://youtube.com@evil.example/x", "ftp://www.youtube.com/x"):
            with self.assertRaises(urllib.error.HTTPError) as cm:
                self.redirect(url)
            self.assertEqual(cm.exception.code, 302, url)
            self.assertIn("refused", str(cm.exception))


class HandlerOptionsHead(unittest.TestCase):
    class Fake(ts.H):
        def __init__(self, path, command="GET"):
            import io as _io
            self.path, self.command = path, command
            self.headers = {}
            self.request_version = "HTTP/1.1"
            self.client_address = ("127.0.0.1", 1234)
            self.wfile = _io.BytesIO()
            self._headers_buffer = []
            self.code, self.hdrs = None, {}

        def send_response(self, code):
            self.code = code

        def send_header(self, k, v):
            self.hdrs[k] = v

        def end_headers(self):
            return ts.H.end_headers(self)

        def basic_guard(self, p):
            return ts.H.basic_guard(self, p)

    def test_options_personal_path_gets_no_cors(self):
        f = self.Fake("/api/p/yt/lib")
        ts.H.do_OPTIONS(f)
        self.assertEqual(f.code, 204)
        self.assertEqual(f.hdrs["Content-Length"], "0")
        self.assertNotIn("Access-Control-Allow-Origin", f.hdrs)

    def test_options_public_path_gets_cors(self):
        f = self.Fake("/api/p/health")
        ts.H.do_OPTIONS(f)
        self.assertEqual(f.code, 204)
        self.assertEqual(f.hdrs["Access-Control-Allow-Origin"], "*")
        self.assertEqual(f.hdrs["Access-Control-Allow-Methods"], "GET, POST, OPTIONS")
        self.assertEqual(f.hdrs["Access-Control-Allow-Headers"], "Content-Type")
        self.assertEqual(f.hdrs["Access-Control-Max-Age"], "86400")

    def test_head_non_live_has_no_content_type(self):
        f = self.Fake("/api/v1/videos/aaaaaaaaaaa", "HEAD")
        ts.H.do_HEAD(f)
        self.assertEqual(f.code, 200)
        self.assertEqual(f.hdrs["Connection"], "close")
        self.assertNotIn("Content-Type", f.hdrs)
        self.assertEqual(f.wfile.getvalue(), b"\r\n")   # only the header terminator from end_headers

    def test_head_live_playlist_and_segment_types(self):
        f = self.Fake("/api/p/live/aaaaaaaaaaa.m3u8", "HEAD")
        ts.H.do_HEAD(f)
        self.assertEqual(f.hdrs["Content-Type"], "application/vnd.apple.mpegurl")
        self.assertEqual(f.hdrs["Access-Control-Allow-Origin"], "*")   # from H.end_headers
        f = self.Fake("/api/p/live/s/abc123.ts", "HEAD")
        ts.H.do_HEAD(f)
        self.assertEqual(f.hdrs["Content-Type"], "video/mp2t")

    def test_log_message_is_silent(self):
        import contextlib
        import io as _io
        buf = _io.StringIO()
        with contextlib.redirect_stdout(buf):
            ts.H.log_message(self.Fake("/"), "GET /", 200, 1)
        self.assertEqual(buf.getvalue(), "")


class HandleOneRequestWrap(unittest.TestCase):
    class Fake:
        def __init__(self):
            self.command, self.path = "GET", "/api/p/health"
            self.close_connection = False

    def setUp(self):
        self.saved = ts.BaseHTTPRequestHandler.handle_one_request
        self.addCleanup(lambda: setattr(ts.BaseHTTPRequestHandler, "handle_one_request", self.saved))

    def test_success_value_passes_through(self):
        ts.BaseHTTPRequestHandler.handle_one_request = lambda self: "RET"
        f = self.Fake()
        self.assertEqual(ts.H.handle_one_request(f), "RET")
        self.assertFalse(f.close_connection)

    def test_unhandled_exception_closes_and_is_logged_not_raised(self):
        def boom(self):
            raise RuntimeError("kaboom")
        ts.BaseHTTPRequestHandler.handle_one_request = boom
        f = self.Fake()
        self.assertIsNone(ts.H.handle_one_request(f))
        self.assertTrue(f.close_connection)

    def test_broken_pipe_closes_quietly(self):
        def boom(self):
            raise BrokenPipeError("gone")
        ts.BaseHTTPRequestHandler.handle_one_request = boom
        f = self.Fake()
        self.assertIsNone(ts.H.handle_one_request(f))
        self.assertTrue(f.close_connection)


class ServerSlots(unittest.TestCase):
    class FakeReq:
        def __init__(self):
            self.sent = []

        def sendall(self, data):
            self.sent.append(data)

        def shutdown(self, how):
            pass

        def close(self):
            pass

    def make_server(self):
        srv = object.__new__(ts.Server)
        srv.slots = ts.threading.BoundedSemaphore(1)
        return srv

    def slot_free(self, srv):
        got = srv.slots.acquire(blocking=False)
        if got:
            srv.slots.release()
        return got

    def test_busy_server_answers_503_without_a_thread(self):
        srv = self.make_server()
        srv.slots.acquire()
        req = self.FakeReq()
        try:
            ts.Server.process_request(srv, req, ("1.2.3.4", 1234))
        finally:
            srv.slots.release()
        sent = b"".join(req.sent)
        self.assertTrue(sent.startswith(b"HTTP/1.1 503 Service Unavailable"))
        self.assertIn(b"Retry-After: 10", sent)
        self.assertTrue(sent.endswith(ts.Server.BUSY))

    def test_slot_is_acquired_on_accept_and_released_by_the_worker(self):
        import socketserver as _ss
        srv = self.make_server()
        mixin = _ss.ThreadingMixIn
        saved = (mixin.process_request, mixin.process_request_thread)
        self.addCleanup(lambda: (setattr(mixin, "process_request", saved[0]),
                                 setattr(mixin, "process_request_thread", saved[1])))
        calls = []
        mixin.process_request = lambda self, req, addr: calls.append(("accept", req, addr))
        mixin.process_request_thread = lambda self, req, addr: calls.append(("thread", req, addr))
        req = self.FakeReq()
        ts.Server.process_request(srv, req, ("1.2.3.4", 5))
        self.assertFalse(self.slot_free(srv))          # the one slot is held
        ts.Server.process_request_thread(srv, req, ("1.2.3.4", 5))
        self.assertTrue(self.slot_free(srv))
        self.assertEqual([c[0] for c in calls], ["accept", "thread"])

    def test_slot_is_released_even_when_the_worker_crashes(self):
        import socketserver as _ss
        srv = self.make_server()
        mixin = _ss.ThreadingMixIn
        saved = mixin.process_request_thread
        self.addCleanup(lambda: setattr(mixin, "process_request_thread", saved))

        def boom(self, req, addr):
            raise RuntimeError("worker died")
        mixin.process_request_thread = boom
        srv.slots.acquire()
        with self.assertRaises(RuntimeError):
            ts.Server.process_request_thread(srv, self.FakeReq(), ("1.2.3.4", 5))
        self.assertTrue(self.slot_free(srv))


class PlaylistStreamSSE(unittest.TestCase):
    class Fake:
        def __init__(self):
            import io as _io
            self.path, self.command = "/api/p/api/playlist/stream", "GET"
            self.headers = {}
            self.client_address = ("127.0.0.1", 1234)
            self.wfile = _io.BytesIO()
            self.code, self.hdrs = None, {}

        def qs(self):
            return {k: v[0] for k, v in ts.urllib.parse.parse_qs(ts.urllib.parse.urlsplit(self.path).query).items()}

        def client_ip(self):
            return ts.H.client_ip(self)

        def basic_guard(self, p):
            return ts.H.basic_guard(self, p)

        def cross_site(self, p):
            return ts.H.cross_site(self, p)

        def needs_sign_in(self, p):
            return ts.H.needs_sign_in(self, p)

        def over_limit(self, p):
            return ts.H.over_limit(self, p)

        def send(self, code, obj):
            return ts.H.send(self, code, obj)

        def send_response(self, code):
            self.code = code

        def send_header(self, k, v):
            self.hdrs[k] = v

        def end_headers(self):
            pass

    def setUp(self):
        self.saved = (ts.ACCOUNTS, ts._playlist_load, ts._playlist_enrich, ts.rate_ok, ts.viewer_admit, ts.stat, list(ts.playlist_subs))
        self.addCleanup(self.restore)
        ts.ACCOUNTS = False
        ts._playlist_load = lambda: ["aaaaaaaaaaa"]
        ts._playlist_enrich = lambda items: {}
        ts.rate_ok = lambda ip: True
        ts.viewer_admit = lambda ip: True
        ts.stat = lambda *a, **k: None
        with ts.playlist_subs_lock:
            ts.playlist_subs.clear()

    def restore(self):
        (ts.ACCOUNTS, ts._playlist_load, ts._playlist_enrich, ts.rate_ok, ts.viewer_admit, ts.stat, subs) = self.saved
        with ts.playlist_subs_lock:
            ts.playlist_subs[:] = subs

    def test_stream_sends_the_initial_event_and_unsubscribes_on_close(self):
        import _thread
        f = self.Fake()
        done, errors = [], []

        def run():
            try:
                ts.H.do_GET(f)
            except Exception as ex:                       # surfaced by the asserts below
                errors.append(ex)
            finally:
                done.append(1)
        _thread.start_new_thread(run, ())
        q = None
        for _ in range(200):
            with ts.playlist_subs_lock:
                if ts.playlist_subs:
                    q = ts.playlist_subs[0]
                    break
            if done:
                break
            ts.time.sleep(0.01)
        self.assertIsNotNone(q, "the stream never subscribed")
        self.assertEqual(errors, [])
        q.put(None)                                       # the subscriber going away
        for _ in range(200):
            if done:
                break
            ts.time.sleep(0.01)
        self.assertEqual(done, [1])
        self.assertEqual(errors, [])
        self.assertEqual(f.code, 200)
        self.assertEqual(f.hdrs["Content-Type"], "text/event-stream")
        body = f.wfile.getvalue()
        self.assertIn(b"event: init", body)
        self.assertIn(b'"aaaaaaaaaaa"', body)
        with ts.playlist_subs_lock:
            self.assertEqual(ts.playlist_subs, [])

    def test_keepalive_thread_posts_a_comment_every_15_seconds(self):
        import _thread
        saved_thread, saved_sleep = ts.threading.Thread, ts.time.sleep
        targets = []

        class FakeThread:
            def __init__(self, target=None, daemon=None):
                self.target, self.daemon = target, daemon
                targets.append(self)

            def start(self):
                pass

        f = self.Fake()
        done, errors = [], []

        def run():
            try:
                ts.H.do_GET(f)
            except Exception as ex:
                errors.append(ex)
            finally:
                done.append(1)
        q = None
        try:
            ts.threading.Thread = FakeThread
            _thread.start_new_thread(run, ())
            for _ in range(200):
                with ts.playlist_subs_lock:
                    if ts.playlist_subs:
                        q = ts.playlist_subs[0]
                        break
                if done:
                    break
                ts.time.sleep(0.01)
            self.assertIsNotNone(q, "the stream never subscribed")
            q.put(None)
            for _ in range(200):
                if done:
                    break
                ts.time.sleep(0.01)
        finally:
            ts.threading.Thread = saved_thread
        self.assertEqual(errors, [])
        self.assertEqual(len(targets), 1)
        sleeps = []

        class StopLoop(Exception):
            pass

        def fake_sleep(s):
            sleeps.append(s)
            if len(sleeps) == 2:
                raise StopLoop()
        ts.time.sleep = fake_sleep
        try:
            with self.assertRaises(StopLoop):
                targets[0].target()
        finally:
            ts.time.sleep = saved_sleep
        self.assertEqual(sleeps, [15, 15])
        self.assertEqual(q.get_nowait(), b": keepalive\n\n")


class ThermalQualityHandler(unittest.TestCase):
    """GET/POST /api/p/thermal/quality: localhost-only POST, quality file in /tmp."""

    QUALITY_FILE = "/tmp/tubehaus_thermal_quality"

    class Fake:
        def __init__(self, path, ip="127.0.0.1", command="GET", body=b"{}"):
            import io as _io
            self.path, self.command, self.ip = path, command, ip
            self.headers = {"Content-Length": str(len(body))}
            self.rfile = _io.BytesIO(body)
            self.wfile = _io.BytesIO()
            self.client_address = (ip, 1234)
            self.close_connection = False
            self.code, self.hdrs, self.sent = None, {}, None

        def qs(self):
            return {k: v[0] for k, v in ts.urllib.parse.parse_qs(ts.urllib.parse.urlsplit(self.path).query).items()}

        def client_ip(self):
            return self.ip

        def cookie_user(self):
            return ts.H.cookie_user(self)

        def basic_guard(self, p):
            return False

        def cross_site(self, p):
            return False

        def needs_sign_in(self, p):
            return False

        def over_limit(self, p):
            return False

        def send(self, code, obj):
            self.sent = (code, obj)
            return ts.H.send(self, code, obj)

        def send_response(self, code):
            self.code = code

        def send_header(self, k, v):
            self.hdrs[k] = v

        def end_headers(self):
            pass

    def setUp(self):
        self.saved_accounts = ts.ACCOUNTS
        self.addCleanup(lambda: setattr(ts, "ACCOUNTS", self.saved_accounts))
        ts.ACCOUNTS = False
        self.saved_quality = None
        if os.path.exists(self.QUALITY_FILE):
            with open(self.QUALITY_FILE, "rb") as fh:
                self.saved_quality = fh.read()
            os.remove(self.QUALITY_FILE)
        self.addCleanup(self.restore_quality)

    def restore_quality(self):
        if os.path.exists(self.QUALITY_FILE):
            os.remove(self.QUALITY_FILE)
        if self.saved_quality is not None:
            with open(self.QUALITY_FILE, "wb") as fh:
                fh.write(self.saved_quality)

    def set_quality(self, text):
        with open(self.QUALITY_FILE, "w") as fh:
            fh.write(text)

    def read_quality(self):
        with open(self.QUALITY_FILE) as fh:
            return fh.read()

    def post(self, query, ip="127.0.0.1"):
        f = self.Fake("/api/p/thermal/quality" + query, ip=ip, command="POST")
        ts.H.do_POST(f)
        return f

    def test_post_from_non_localhost_is_refused(self):
        self.set_quality("480")
        f = self.post("?q=720", ip="172.18.0.1")
        self.assertEqual(f.sent[0], 403)
        self.assertEqual(f.sent[1]["error"], "localhost only")
        self.assertEqual(self.read_quality(), "480")

    def test_post_valid_quality_is_stored_whole(self):
        f = self.post("?q=720")
        self.assertEqual(f.sent, (200, {"ok": True, "quality": "720"}))
        self.assertEqual(self.read_quality(), "720")
        f = self.post("?q=4320")
        self.assertEqual(f.sent, (200, {"ok": True, "quality": "4320"}))
        self.assertEqual(self.read_quality(), "4320")

    def test_post_invalid_or_missing_quality_is_a_400_with_the_value(self):
        f = self.post("?q=999")
        self.assertEqual(f.sent, (400, {"error": "invalid quality", "handler": "v1", "q": "999"}))
        self.assertFalse(os.path.exists(self.QUALITY_FILE))
        f = self.post("")
        self.assertEqual(f.sent[0], 400)
        self.assertEqual(f.sent[1]["q"], "")

    def test_get_returns_the_stored_quality_or_empty(self):
        f = self.Fake("/api/p/thermal/quality")
        ts.H.do_GET(f)
        self.assertEqual(f.sent, (200, {"quality": ""}))
        self.set_quality("1080\n")
        f = self.Fake("/api/p/thermal/quality")
        ts.H.do_GET(f)
        self.assertEqual(f.sent, (200, {"quality": "1080"}))


class HandlerDelete(unittest.TestCase):
    class Fake:
        def __init__(self, path):
            import io as _io
            self.path, self.command = path, "DELETE"
            self.headers = {}
            self.client_address = ("127.0.0.1", 1234)
            self.wfile = _io.BytesIO()
            self.close_connection = False
            self.code, self.hdrs, self.sent = None, {}, None

        def client_ip(self):
            return ts.H.client_ip(self)

        def cookie_user(self):
            return ts.H.cookie_user(self)

        def basic_guard(self, p):
            return ts.H.basic_guard(self, p)

        def cross_site(self, p):
            return ts.H.cross_site(self, p)

        def needs_sign_in(self, p):
            return ts.H.needs_sign_in(self, p)

        def send(self, code, obj):
            self.sent = (code, obj)
            return ts.H.send(self, code, obj)

        def send_response(self, code):
            self.code = code

        def send_header(self, k, v):
            self.hdrs[k] = v

        def end_headers(self):
            pass

    def setUp(self):
        self.saved = (ts.ACCOUNTS, ts._playlist_save, ts._playlist_broadcast, ts._device_unregister)
        self.addCleanup(lambda: (setattr(ts, "ACCOUNTS", self.saved[0]),
                                 setattr(ts, "_playlist_save", self.saved[1]),
                                 setattr(ts, "_playlist_broadcast", self.saved[2]),
                                 setattr(ts, "_device_unregister", self.saved[3])))
        ts.ACCOUNTS = False
        self.saved_playlists, self.broadcasts, self.unregistered = [], [], []
        ts._playlist_save = lambda items: self.saved_playlists.append(items)
        ts._playlist_broadcast = lambda *a: self.broadcasts.append(a)
        ts._device_unregister = lambda did: self.unregistered.append(did)

    def test_delete_playlist_clears_and_broadcasts(self):
        f = self.Fake("/api/playlist")
        ts.H.do_DELETE(f)
        self.assertEqual(self.saved_playlists, [[]])
        self.assertEqual(self.broadcasts, [("clear", {"items": [], "enriched": []})])
        self.assertEqual(f.sent, (200, {"items": [], "cleared": True}))

    def test_delete_device_unregisters(self):
        f = self.Fake("/api/devices/dev123")
        ts.H.do_DELETE(f)
        self.assertEqual(self.unregistered, ["dev123"])
        self.assertEqual(f.sent, (200, {"ok": True, "deviceId": "dev123"}))

    def test_delete_unknown_path_is_404(self):
        f = self.Fake("/api/p/yt/lib")
        ts.H.do_DELETE(f)
        self.assertEqual(f.sent, (404, {"error": "not found"}))
        self.assertEqual(self.unregistered, [])
        self.assertEqual(self.saved_playlists, [])


class PipeResume(unittest.TestCase):
    class Resp:
        def __init__(self, chunks):
            self.chunks = list(chunks)
            self.closed = False

        def read(self, n=-1):
            out = self.chunks.pop(0) if self.chunks else b""
            if isinstance(out, Exception):
                raise out
            return out

        def close(self):
            self.closed = True

    class Req:
        full_url = "https://rr1.googlevideo.com/videoplayback?id=x"

        def header_items(self):
            return [("User-Agent", "UA"), ("Range", "bytes=0-")]

    class Fake:
        def __init__(self, fail_write=False):
            import io as _io
            self.path = "/companion/videoplayback?id=x"
            self.wfile = _FailingWfile() if fail_write else _io.BytesIO()
            self.close_connection = False
            self.code, self.hdrs = None, {}

        def send_response(self, code):
            self.code = code

        def send_header(self, k, v):
            self.hdrs[k] = v

        def end_headers(self):
            pass

    def setUp(self):
        self.saved_gv_fetch = ts.gv_fetch
        self.addCleanup(lambda: setattr(ts, "gv_fetch", self.saved_gv_fetch))
        self.gv_calls, self.resume_resps = [], []

        def fake_gv_fetch(url, headers, timeout):
            self.gv_calls.append((url, headers, timeout))
            return self.resume_resps.pop(0)
        ts.gv_fetch = fake_gv_fetch

    def run_pipe(self, fake, resp, hdrs):
        return ts.H._pipe_resume(fake, self.Req(), resp, 200, hdrs, ts.time.time())

    def test_complete_body_is_copied_without_resuming(self):
        f = self.Fake()
        self.run_pipe(f, self.Resp([b"01234", b"56789", b""]), {"Content-Length": "10", "Content-Type": "video/mp4"})
        self.assertEqual(f.wfile.getvalue(), b"0123456789")
        self.assertEqual((f.code, f.hdrs["Content-Length"]), (200, "10"))
        self.assertFalse(f.close_connection)
        self.assertEqual(self.gv_calls, [])

    def test_cut_body_resumes_with_a_range_request(self):
        f = self.Fake()
        self.resume_resps = [self.Resp([b"56789", b""])]
        self.run_pipe(f, self.Resp([b"01234", b""]), {"Content-Length": "10"})
        self.assertEqual(f.wfile.getvalue(), b"0123456789")
        self.assertEqual(len(self.gv_calls), 1)
        url, headers, timeout = self.gv_calls[0]
        self.assertEqual(url, self.Req.full_url)
        self.assertEqual(headers["Range"], "bytes=5-")      # resume from what the client got
        ua = next(v for k, v in headers.items() if k.lower() == "user-agent")
        self.assertEqual(ua, "UA")                          # other headers preserved
        self.assertEqual(timeout, 30)

    def test_read_exception_is_treated_as_a_cut_and_resumed(self):
        f = self.Fake()
        self.resume_resps = [self.Resp([b"56789"])]
        self.run_pipe(f, self.Resp([b"01234", OSError("cut")]), {"Content-Length": "10"})
        self.assertEqual(f.wfile.getvalue(), b"0123456789")
        self.assertEqual(len(self.gv_calls), 1)

    def test_zero_byte_cut_gives_up_after_one_resume(self):
        f = self.Fake()
        self.resume_resps = [self.Resp([b""])]
        self.run_pipe(f, self.Resp([b""]), {"Content-Length": "10"})
        self.assertEqual(f.wfile.getvalue(), b"")
        self.assertEqual(len(self.gv_calls), 1)              # one try, not eight

    def test_client_going_away_closes_the_upstream_response(self):
        f = self.Fake(fail_write=True)
        resp = self.Resp([b"01234"])
        self.run_pipe(f, resp, {"Content-Length": "10"})
        self.assertTrue(resp.closed)
        self.assertEqual(self.gv_calls, [])

    def test_unknown_length_is_sent_close_delimited(self):
        f = self.Fake()
        self.run_pipe(f, self.Resp([b"abc", b""]), {"Content-Type": "video/mp4"})
        self.assertEqual(f.wfile.getvalue(), b"abc")
        self.assertEqual(f.hdrs["Connection"], "close")
        self.assertTrue(f.close_connection)
        self.assertEqual(self.gv_calls, [])


class _FailingWfile:
    def write(self, data):
        raise ConnectionResetError("client gone")

    def flush(self):
        pass


class HandlerPostPlaylistDevices(unittest.TestCase):
    VID_A, VID_B, VID_C = "aaaaaaaaaaa", "bbbbbbbbbbb", "ccccccccccc"

    class Fake:
        def __init__(self, path, body):
            import io as _io
            self.path, self.command = path, "POST"
            self.headers = {"Content-Length": str(len(body))}
            self.rfile = _io.BytesIO(body)
            self.wfile = _io.BytesIO()
            self.client_address = ("127.0.0.1", 1234)
            self.close_connection = False
            self.code, self.hdrs, self.sent = None, {}, None

        def qs(self):
            return {k: v[0] for k, v in ts.urllib.parse.parse_qs(ts.urllib.parse.urlsplit(self.path).query).items()}

        def client_ip(self):
            return "127.0.0.1"

        def cookie_user(self):
            return ts.H.cookie_user(self)

        def basic_guard(self, p):
            return False

        def cross_site(self, p):
            return False

        def needs_sign_in(self, p):
            return False

        def over_limit(self, p):
            return False

        def send(self, code, obj):
            self.sent = (code, obj)
            return ts.H.send(self, code, obj)

        def send_response(self, code):
            self.code = code

        def send_header(self, k, v):
            self.hdrs[k] = v

        def end_headers(self):
            pass

    def setUp(self):
        self.saved = (ts.ACCOUNTS, ts._playlist_load, ts._playlist_save, ts._playlist_broadcast,
                      ts._playlist_enrich, ts._pairing_code_create, ts._pairing_code_consume,
                      ts._device_register, ts._device_heartbeat, ts._device_list)
        self.addCleanup(self.restore)
        ts.ACCOUNTS = False
        self.playlist = []
        self.saved_playlists, self.broadcasts = [], []
        self.pair_calls, self.consume_calls, self.register_calls, self.heartbeat_calls = [], [], [], []
        self.consume_out = None
        ts._playlist_load = lambda: self.playlist
        ts._playlist_save = lambda items: (self.saved_playlists.append(list(items)), setattr(self, "playlist", list(items)))[0]
        ts._playlist_broadcast = lambda *a: self.broadcasts.append(a)
        ts._playlist_enrich = lambda items: [{"videoId": v} for v in items]
        ts._pairing_code_create = lambda *a: (self.pair_calls.append(a), "ABC123")[1]
        ts._pairing_code_consume = lambda code: (self.consume_calls.append(code), self.consume_out)[1]
        ts._device_register = lambda *a: self.register_calls.append(a)
        ts._device_heartbeat = lambda did: self.heartbeat_calls.append(did)
        ts._device_list = lambda: [{"deviceId": "d1"}]

    def restore(self):
        (ts.ACCOUNTS, ts._playlist_load, ts._playlist_save, ts._playlist_broadcast, ts._playlist_enrich,
         ts._pairing_code_create, ts._pairing_code_consume, ts._device_register,
         ts._device_heartbeat, ts._device_list) = self.saved

    def post(self, path, obj):
        f = self.Fake(path, json.dumps(obj).encode())
        ts.H.do_POST(f)
        return f

    def test_playlist_add_appends_saves_and_broadcasts(self):
        f = self.post("/api/p/api/playlist", {"videoId": self.VID_A})
        self.assertEqual(f.sent, (200, {"items": [self.VID_A], "added": self.VID_A}))
        self.assertEqual(self.saved_playlists, [[self.VID_A]])
        self.assertEqual(self.broadcasts[0][0], "add")
        self.assertEqual(self.broadcasts[0][1]["enriched"], [{"videoId": self.VID_A}])

    def test_playlist_add_duplicate_does_not_resave(self):
        self.playlist = [self.VID_A]
        f = self.post("/api/p/api/playlist", {"videoId": self.VID_A})
        self.assertEqual(f.sent, (200, {"items": [self.VID_A], "added": self.VID_A}))
        self.assertEqual(self.saved_playlists, [])
        self.assertEqual(len(self.broadcasts), 1)

    def test_playlist_add_validates_the_id_and_honours_insert_at(self):
        f = self.post("/api/p/api/playlist", {"videoId": "bad"})
        self.assertEqual(f.sent, (400, {"error": "Invalid video ID"}))
        self.assertEqual(self.saved_playlists, [])
        self.assertEqual(self.broadcasts, [])
        self.playlist = [self.VID_B]
        f = self.post("/api/p/api/playlist", {"videoId": self.VID_A, "insertAt": 0})
        self.assertEqual(f.sent[1]["items"], [self.VID_A, self.VID_B])
        self.playlist = [self.VID_B]
        f = self.post("/api/p/api/playlist", {"videoId": self.VID_A, "insertAt": "soon"})
        self.assertEqual(f.sent[1]["items"], [self.VID_B, self.VID_A])     # unparsable index appends

    def test_playlist_remove_actually_removes(self):
        self.playlist = [self.VID_A, self.VID_B]
        f = self.post("/api/p/api/playlist", {"action": "remove", "videoId": self.VID_A})
        self.assertEqual(f.sent, (200, {"items": [self.VID_B], "removed": self.VID_A}))
        self.assertEqual(self.saved_playlists, [[self.VID_B]])
        self.assertEqual(self.broadcasts[0][0], "add")     # the event the frontend re-renders on
        self.assertEqual(self.broadcasts[0][1]["enriched"], [{"videoId": self.VID_B}])
        f = self.post("/api/p/api/playlist", {"action": "remove", "videoId": "bad"})
        self.assertEqual(f.sent[0], 400)
        self.assertEqual(len(self.saved_playlists), 1)

    def test_playlist_clear(self):
        self.playlist = [self.VID_A]
        f = self.post("/api/p/api/playlist", {"action": "clear"})
        self.assertEqual(f.sent, (200, {"items": [], "cleared": True}))
        self.assertEqual(self.saved_playlists, [[]])
        self.assertEqual(self.broadcasts, [("clear", {"items": [], "enriched": []})])

    def test_playlist_control_actions(self):
        f = self.post("/api/p/api/playlist/control", {"action": "toggle"})
        self.assertEqual(f.sent, (200, {"ok": True, "control": {"action": "toggle"}}))
        self.assertEqual(self.broadcasts, [("control", {"action": "toggle"})])
        f = self.post("/api/p/api/playlist/control", {"action": "seek", "t": 42.9})
        self.assertEqual(f.sent[1]["control"], {"action": "seek", "t": 42})
        f = self.post("/api/p/api/playlist/control", {"action": "seek", "t": -5})
        self.assertEqual(f.sent[1]["control"]["t"], 0)
        f = self.post("/api/p/api/playlist/control", {"action": "volume", "level": 1.5})
        self.assertEqual(f.sent[1]["control"], {"action": "volume", "level": 1.0})
        f = self.post("/api/p/api/playlist/control", {"action": "playIndex", "index": -3})
        self.assertEqual(f.sent[1]["control"], {"action": "playIndex", "index": 0})
        for bad in ({"action": "bogus"}, {"action": "seek", "t": "soon"},
                    {"action": "volume", "level": "loud"}, {"action": "playIndex"}):
            self.broadcasts.clear()
            f = self.post("/api/p/api/playlist/control", bad)
            self.assertEqual(f.sent[0], 400, bad)
            self.assertEqual(self.broadcasts, [], bad)

    def test_playlist_reorder(self):
        self.playlist = [self.VID_A, self.VID_B, self.VID_C]
        f = self.post("/api/p/api/playlist/reorder", {"from": 0, "to": 2})
        self.assertEqual(f.sent, (200, {"items": [self.VID_B, self.VID_C, self.VID_A]}))
        self.assertEqual(self.saved_playlists, [[self.VID_B, self.VID_C, self.VID_A]])
        self.assertEqual(self.broadcasts[0][0], "reorder")
        f = self.post("/api/p/api/playlist/reorder", {"from": 99, "to": 0})
        self.assertEqual(f.sent, (400, {"error": "Index out of range"}))
        f = self.post("/api/p/api/playlist/reorder", {"from": "x", "to": 0})
        self.assertEqual(f.sent, (400, {"error": "Invalid indices"}))
        self.assertEqual(len(self.saved_playlists), 1)

    def test_devices_pair_claim_heartbeat(self):
        f = self.post("/api/p/api/devices/pair", {})
        self.assertEqual(f.sent, (400, {"error": "deviceId required"}))
        f = self.post("/api/p/api/devices/pair", {"deviceId": "dev1"})
        self.assertEqual(self.pair_calls, [("dev1", "Unknown Device", "phone")])
        self.assertEqual(f.sent, (200, {"code": "ABC123", "expiresIn": ts.PAIRING_CODE_TTL}))
        f = self.post("/api/p/api/devices/claim", {"code": "xyz"})
        self.assertEqual(self.consume_calls, ["XYZ"])          # codes are upper-cased
        self.assertEqual(f.sent, (400, {"error": "Invalid or expired code"}))
        self.consume_out = {"deviceId": "dev1", "name": "Phone", "type": "phone"}
        f = self.post("/api/p/api/devices/claim", {"code": "abc123"})
        self.assertEqual(self.register_calls, [("dev1", "Phone", "phone")])
        self.assertEqual(f.sent, (200, {"deviceId": "dev1", "name": "Phone"}))
        f = self.post("/api/p/api/devices/heartbeat", {})
        self.assertEqual(f.sent, (400, {"error": "deviceId required"}))
        f = self.post("/api/p/api/devices/heartbeat", {"deviceId": "dev1"})
        self.assertEqual(self.heartbeat_calls, ["dev1"])
        self.assertEqual(f.sent, (200, {"ok": True}))


if __name__ == "__main__":
    unittest.main()
