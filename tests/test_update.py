import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import update

class UpdateTests(unittest.TestCase):
    def test_catalogue_and_render(self):
        channels=update.load_channels()
        result=update.render(channels)
        self.assertTrue(result.startswith("#EXTM3U\n"))
        self.assertEqual(len(channels),len({c["number"] for c in channels}))
        self.assertEqual(result.count("#EXTINF:"),sum(1+len(c["alternatives"]) for c in channels))
        self.assertEqual(result.count("tvg-name="),result.count("#EXTINF:"))
        for channel in channels:
            self.assertIn(f'tvg-chno="{channel["number"]}"',result)
    def test_reject_tokens_and_insecure_urls(self):
        self.assertFalse(update.valid_public_url("https://example.com/a.m3u8?token=SECRET"))
        self.assertFalse(update.valid_public_url("https://user:pass@example.com/a.m3u8"))
        self.assertFalse(update.valid_public_url("http://example.com/a.m3u8"))
        self.assertTrue(update.valid_public_url("https://mediapolis.rai.it/relinker/relinkerServlet.htm?cont=1&output=16"))
        self.assertFalse(update.valid_public_url("https://mediapolis.rai.it/a?cont=1&output=16&token=X"))
    def test_hls_classification(self):
        self.assertEqual(update.classify_manifest(b"#EXTM3U\n#EXT-X-VERSION:3\n"),"manifest_ok")
        self.assertEqual(update.classify_manifest(b"#EXTM3U\n#EXTINF:-1,Channel\n"),"not_hls")
        self.assertEqual(update.classify_manifest(b"<html>Error</html>"),"not_m3u")
    def test_dedup_without_changing_primary(self):
        url="https://example.com/stream.m3u8"
        fallback="https://example.com/reserve.m3u8"
        data={"channels":[{"number":1,"name":"Test","group":"Test","url":url,"alternatives":[url,fallback,fallback]}]}
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/"channels.json"
            path.write_text(json.dumps(data))
            c=update.load_channels(path)[0]
        self.assertEqual(c["url"],url)
        self.assertEqual(c["alternatives"],[fallback])
    @patch("update.probe",return_value="http_403")
    def test_failed_checks_preserve_channels(self, mock):
        channels=update.load_channels()
        before=update.render(channels)
        result=update.check(channels)
        self.assertEqual(result["manifest_available"],0)
        self.assertEqual(result["total_channels"],len(channels))
        self.assertEqual(before,update.render(channels))

if __name__=="__main__":
    unittest.main()
