import copy
import unittest
from unittest.mock import Mock,patch
from pathlib import Path
import official
import update

GOOD="https://media.example.com/main.m3u8"
NEW="https://media.example.com/live.m3u8"
OTHER="https://other.example.com/live.m3u8"
PAGE="https://tv.example.com/diretta/rai1"

def chan(): return {"number":1,"name":"Rai 1","group":"RAI","url":GOOD,"alternatives":[]}
def source(enabled=True): return {"number":1,"name":"Rai 1","enabled":enabled,"page":PAGE}
def status(ok=False): return {"channels":[{"number":1,"manifest_available":ok}]}
def html(url=NEW): return f'<video><source type="application/x-mpegURL" src="{url}"></video>'
def run(channels,content,ok=False,result="live_confirmed",enabled=True):
    return official.discover(channels,[source(enabled)],status(ok),lambda _:("page_ok",content),
                          update.valid_public_url,lambda url,hosts:result)

class OfficialTests(unittest.TestCase):
    def test_registry_matches_catalogue(self):
        channels=update.load_channels()
        sources=official.load_sources(Path(official.__file__).parent/"official_sources.json",channels)
        self.assertTrue({s["number"] for s in sources} <= {c["number"] for c in channels})
        self.assertEqual(len({s["number"] for s in sources}),len(sources))

    def test_broken_channel_adds_only_live_confirmed_reserve(self):
        channels=[chan()]
        out=run(channels,html())
        self.assertEqual(out["added_count"],1)
        self.assertEqual(channels[0]["url"],GOOD)
        self.assertEqual(channels[0]["alternatives"],[NEW])
        self.assertEqual(run(channels,html())["added_count"],0)

    def test_healthy_channel_unchanged(self):
        channels=[chan()]
        self.assertEqual(run(channels,html(),ok=True)["added_count"],0)
        self.assertEqual(channels,[chan()])

    def test_private_token_or_unrelated_script_ignored(self):
        channels=[chan()]
        for content in [html(NEW+"?token=SECRET"),'<script>var stream="'+NEW+'"</script>','<video><source src="'+NEW.replace("https:","http:")+'"></video>']:
            self.assertEqual(run(channels,content)["added_count"],0)
        self.assertEqual(channels,[chan()])

    def test_all_new_hosts_need_review(self):
        channels=[chan()]
        out=run(channels,html(OTHER))
        self.assertEqual(out["channels"][0]["state"],"new_host_review")
        self.assertEqual(channels,[chan()])

    def test_multiple_candidates_are_not_guessed(self):
        channels=[chan()]
        out=run(channels,html()+html(NEW.replace("live","another")))
        self.assertEqual(out["channels"][0]["state"],"ambiguous_review")
        self.assertEqual(channels,[chan()])

    def test_unavailable_or_disabled_keeps_catalogue(self):
        channels=[chan()]
        self.assertEqual(run(channels,html(),result="live_not_confirmed")["added_count"],0)
        self.assertEqual(run(channels,html(),enabled=False)["added_count"],0)
        self.assertEqual(channels,[chan()])

    def test_jsonld_requires_channel_match_and_explicit_live(self):
        template='<script type="application/ld+json">{"@type":"VideoObject","name":"%s","contentUrl":"'+NEW+'","publication":{"@type":"BroadcastEvent","isLiveBroadcast":%s}}</script>'
        self.assertEqual(official.extract_public_links(template%("Rai 1","true"),PAGE,"Rai 1"),[NEW])
        self.assertEqual(official.extract_public_links(template%("Rai 1","false"),PAGE,"Rai 1"),[])
        self.assertEqual(official.extract_public_links(template%("Rai 2","true"),PAGE,"Rai 1"),[])

    def test_live_vod_and_encrypted_manifests(self):
        live="#EXTM3U\n#EXT-X-TARGETDURATION:8\n#EXTINF:8,\nsegment.ts\n"
        self.assertEqual(official.manifest_info(live)[0],"live")
        self.assertEqual(official.manifest_info(live+"#EXT-X-ENDLIST\n")[0],"not_live")
        self.assertEqual(official.manifest_info(live+'#EXT-X-KEY:METHOD=AES-128,URI="key"\n')[0],"encrypted")
        self.assertEqual(official.manifest_info("#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=200000\nvariant.m3u8\n"),("master",["variant.m3u8"]))

    def test_blocked_robots_never_fetches_page(self):
        loader=official.PageLoader(lambda url:None)
        with patch("official.get_text",return_value=("User-agent: *\nDisallow: /",PAGE)) as get:
            result=loader.load(PAGE)
        self.assertEqual(result[0],"robots_denied_or_unavailable")
        self.assertEqual(get.call_count,1)

    def test_master_variant_requires_live_playlist(self):
        master="#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=10000\nvariant.m3u8\n"
        live="#EXTM3U\n#EXT-X-TARGETDURATION:8\n#EXTINF:8,\nsegment.ts\n"
        with patch("official.get_text",side_effect=[(master,NEW),(live,NEW)]):
            self.assertEqual(official.probe_live(NEW,{"media.example.com"},update.valid_public_url,lambda url:None),"live_confirmed")

if __name__=="__main__":
    unittest.main()
