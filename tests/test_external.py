import copy
from pathlib import Path
import unittest
import external
import update
GOOD="https://media.example.com/main.m3u8"
NEW="https://media.example.com/new.m3u8"
OTHER="https://unknown.example.com/live.m3u8"

def c(): return {"number":1,"name":"Rai 1","group":"RAI","url":GOOD,"alternatives":[]}
def source(): return {"name":"Test","url":"https://example.com/feed.m3u"}
def status(ok=False): return {"channels":[{"number":1,"manifest_available":ok}]}
def feed(name="Rai 1 (1080p) [Geo-blocked]",number=1,url=NEW,directive=""):
    return f'#EXTM3U\n#EXTINF:-1 tvg-chno="{number}",{name}\n{directive}{url}\n'
def run(channels,content,result="live_confirmed",ok=False):
    return external.discover(channels,[source()],status(ok),lambda _:content,
                             update.valid_public_url,lambda url,hosts:result)

class ExternalTests(unittest.TestCase):
    def test_config_uses_open_licenses(self):
        feeds=external.load_sources(Path(external.__file__).parent/"sources.json")
        self.assertTrue(feeds)
        self.assertTrue(all(f["license"] in ("MIT","Unlicense","CC0-1.0") for f in feeds))

    def test_confirmed_hls_added_once_as_reserve(self):
        channels=[c()]
        self.assertEqual(run(channels,feed())["added_count"],1)
        self.assertEqual(channels[0]["url"],GOOD)
        self.assertEqual(channels[0]["alternatives"],[NEW])
        self.assertEqual(run(channels,feed())["added_count"],0)

    def test_matching_name_and_number_rejects_wrong_channel(self):
        channels=[c()]
        for text in [feed(name="Rai 2 HD"),feed(number=2),feed(name="Rai 1 +1"),feed(name="Rai 1 (1080p) [Not 24/7]")]:
            self.assertEqual(run(channels,text)["added_count"],0)

    def test_unknown_host_report_not_added(self):
        channels=[c()]
        report=run(channels,feed(url=OTHER))
        self.assertEqual(report["added_count"],0)
        self.assertEqual(report["sources"][0]["review_hosts"],[{"number":1,"host":"unknown.example.com"}])

    def test_exact_owned_domain_not_lookalike(self):
        self.assertTrue(external.trusted(c(),"stream.rai.it"))
        self.assertFalse(external.trusted(c(),"rai.it.example.com"))

    def test_no_tokens_no_mpd_no_referrer(self):
        channels=[c()]
        for text in [feed(url=NEW+"?token=SECRET"),feed(url=NEW.replace(".m3u8",".mpd")),feed(directive="#EXTVLCOPT:http-referrer=https://example.com/\n"),feed(directive="#KODIPROP:license_key=private\n")]:
            self.assertEqual(run(channels,text)["added_count"],0)
        self.assertEqual(channels,[c()])

    def test_jwt_in_url_path_rejected(self):
        channels=[c()]
        url="https://media.example.com/eyJexample.payload.signature/live.m3u8"
        self.assertFalse(update.valid_public_url(url))
        self.assertEqual(run(channels,feed(url=url))["added_count"],0)

    def test_reviewed_cdn_is_channel_specific(self):
        channel={"number":5,"name":"Canale 5","group":"MEDIASET",
                 "url":"https://live02-seg.msf.cdn.mediaset.net/live/ch-c5/c5-clr.isml/index.m3u8","alternatives":[]}
        good="https://live3-mediaset-it.akamaized.net/Content/hls_h0_clr_vos/live/channel(C5)/index.m3u8"
        wrong=good.replace("(C5)","(I1)")
        self.assertTrue(external.reviewed_cdn_url(channel,good))
        self.assertFalse(external.reviewed_cdn_url(channel,wrong))
        self.assertFalse(external.reviewed_cdn_url(channel,good.replace("akamaized.net","akamaized.net.example.com")))

    def test_ua_instruction_not_copied(self):
        channels=[c()]
        text=feed(directive="#EXTVLCOPT:http-user-agent=TEST\n")
        seen=[]
        def checker(url,hosts):
            seen.append(url)
            return "live_confirmed"
        self.assertEqual(external.discover(channels,[source()],status(),lambda _:text,update.valid_public_url,checker)["added_count"],1)
        self.assertEqual(seen,[NEW])
        self.assertNotIn("TEST",update.render(channels))

    def test_failures_preserved_no_unconfirmed_additions(self):
        channels=[c()]
        result=run(channels,feed(),"live_not_confirmed")
        self.assertEqual(result["added_count"],0)
        self.assertEqual(len(result["unconfirmed"]),1)
        self.assertEqual(channels,[c()])

    def test_dedup_across_sources(self):
        channels=[c()]
        result=external.discover(channels,[source(),{"name":"Another","url":"https://example.com/other.m3u"}],status(),lambda _:feed(),update.valid_public_url,lambda url,hosts:"live_confirmed")
        self.assertEqual(result["candidate_count"],1)
        self.assertEqual(result["added_count"],1)
        self.assertEqual(result["added"][0]["from"],["Test","Another"])

    def test_unavailable_feed_keeps_originals(self):
        channels=[c()]
        def unavailable(_): raise OSError("network")
        report=external.discover(channels,[source()],status(),unavailable,update.valid_public_url,lambda url,hosts:"live_confirmed")
        self.assertEqual(report["sources"][0]["state"],"unavailable")
        self.assertEqual(channels,[c()])

if __name__=="__main__":
    unittest.main()
