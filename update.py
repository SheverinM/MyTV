#!/usr/bin/env python3
"""Regenerate MyTV.m3u from a curated catalogue; optionally probe HLS manifests."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import ipaddress
import json
from pathlib import Path
import re
import socket
import official
import external
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qsl, urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

ROOT = Path(__file__).resolve().parent
LIMIT = 65536
MAX_PER_CHANNEL = 8

def valid_public_url(url):
    if not isinstance(url, str) or not url or len(url)>4096 or any(x.isspace() for x in url):
        return False
    try:
        p = urlsplit(url)
        if p.scheme != "https" or not p.hostname or p.username or p.password or p.fragment or p.port not in (None, 443):
            return False
        # Signed JWTs can appear in the path, not only in query strings.
        # Reject them rather than propagating access tokens from a source feed.
        if re.search(r"(?i)eyJ[a-z0-9_-]+\.[a-z0-9_-]+\.[a-z0-9_-]+",p.path):
            return False
        if re.search(r"(?i)(?:^|/)(?:access[_-]?token|auth[_-]?token|jwt|signature|token)(?:/|=)",p.path):
            return False
        if p.query:
            # Only the public Rai relinker parameters already used by the app.
            fields = parse_qsl(p.query, keep_blank_values=True, strict_parsing=True)
            if p.hostname != "mediapolis.rai.it" or sorted(k for k, _ in fields) != ["cont", "output"]:
                return False
            args = dict(fields)
            if not args["cont"].isdigit() or args["output"] != "16":
                return False
        return True
    except (ValueError, TypeError):
        return False

def load_channels(path=ROOT / "channels.json"):
    channels = json.loads(path.read_text(encoding="utf-8"))["channels"]
    if not isinstance(channels, list) or not channels:
        raise ValueError("Il catalogo è vuoto")
    seen=set()
    for c in channels:
        n = c["number"]
        if type(n) is not int or n <= 0 or n in seen:
            raise ValueError("Numero canale non valido o duplicato")
        seen.add(n)
        for key in ("name", "group"):
            s = c[key]
            if not isinstance(s,str) or not s.strip() or re.search(r'[\r\n"\x00-\x1f]',s):
                raise ValueError(f"Metadati non validi: canale {n}")
        if not isinstance(c["alternatives"],list):
            raise ValueError(f"Riserve non valide: canale {n}")
        urls = [c["url"], *c["alternatives"]]
        if len(urls)>MAX_PER_CHANNEL or not all(valid_public_url(u) for u in urls):
            raise ValueError(f"Sorgenti non valide o riservate: canale {n}")
        # Deduplica senza alterare la precedenza delle sorgenti.
        c["alternatives"] = list(dict.fromkeys(u for u in c["alternatives"] if u != c["url"]))
    return channels

def render(channels):
    lines=["#EXTM3U"]
    for c in channels:
        name, group, n = c["name"], c["group"], c["number"]
        for url in [c["url"], *c["alternatives"]]:
            lines.extend([f'#EXTINF:-1 tvg-chno="{n}" tvg-name="{name}" group-title="{group}",{name}',url])
    return "\n".join(lines)+"\n"

def assert_public_host(url):
    p = urlsplit(url)
    if p.scheme != "https" or not p.hostname or p.username or p.password or p.port not in (None,443):
        raise ValueError("Endpoint non HTTPS o riservato")
    addresses=socket.getaddrinfo(p.hostname,443,type=socket.SOCK_STREAM)
    if not addresses or any(not ipaddress.ip_address(a[4][0]).is_global for a in addresses):
        raise ValueError("Endpoint non pubblico")

class PublicRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        assert_public_host(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)

def classify_manifest(data):
    text=data.decode("utf-8-sig",errors="replace").lstrip()
    if not text.startswith("#EXTM3U"):
        return "not_m3u"
    return "manifest_ok" if re.search(r"(?m)^#EXT-X-",text) else "not_hls"

def probe(url):
    # Nessun cookie, credenziale, proxy o download dei segmenti video.
    try:
        assert_public_host(url)
        request=Request(url, headers={"User-Agent":"MyTV-Playlist-Check/1.0", "Accept":"application/vnd.apple.mpegurl,application/x-mpegURL,*/*"})
        with build_opener(ProxyHandler({}), PublicRedirects()).open(request,timeout=10) as response:
            if response.status != 200: return f"http_{response.status}"
            return classify_manifest(response.read(LIMIT))
    except HTTPError as exc:
        return f"http_{exc.code}"
    except (URLError, TimeoutError, OSError, ValueError):
        return "unreachable"

def check(channels):
    entries=[(c["number"],i,u) for c in channels for i,u in enumerate([c["url"],*c["alternatives"]])]
    with ThreadPoolExecutor(max_workers=4) as executor:
        statuses=list(executor.map(probe,[e[2] for e in entries]))
    rows=[]
    for c in channels:
        results=[{"source":idx+1,"result":status} for (number,idx,_),status in zip(entries,statuses) if number==c["number"]]
        rows.append({"number":c["number"],"name":c["name"],"sources":results,"manifest_available":any(r["result"]=="manifest_ok" for r in results)})
    return {"checked_at":datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "channels":rows,"manifest_available":sum(r["manifest_available"] for r in rows),
            "total_channels":len(rows),"total_sources":len(entries),
            "note":"Controllo del manifesto HLS dalla rete GitHub, non della riproduzione video sul dispositivo. Nessun indirizzo eliminato o sostituito automaticamente."}

def record_added(status,added):
    row=next(c for c in status["channels"] if c["number"]==added["number"])
    row["sources"].append({"source":added["source"],"result":"manifest_ok"})
    if not row["manifest_available"]:
        row["manifest_available"]=True
        status["manifest_available"]+=1
    status["total_sources"]+=1

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check",action="store_true",help="Controlla i manifesti e cerca riserve dalle pagine ufficiali")
    parser.add_argument("--no-discovery",action="store_true",help="Verifica solo le sorgenti già presenti")
    args=parser.parse_args()
    channels=load_channels()
    status=None
    if args.check:
        status=check(channels)
        if not args.no_discovery:
            sources=official.load_sources(ROOT/"official_sources.json",channels)
            loader=official.PageLoader(assert_public_host)
            results=official.discover(channels,sources,status,loader.load,valid_public_url,
                lambda url,hosts: official.probe_live(url,hosts,valid_public_url,assert_public_host))
            status["official_discovery"]=results
            for added in results["added"]:
                record_added(status,added)
            feeds=external.load_sources(ROOT/"sources.json")
            hybrid=external.discover(channels,feeds,status,
                lambda url:external.load_feed(url,assert_public_host),valid_public_url,
                lambda url,hosts:official.probe_live(url,hosts,valid_public_url,assert_public_host))
            status["external_discovery"]=hybrid
            for added in hybrid["added"]:
                record_added(status,added)
            if results["added_count"] or hybrid["added_count"]:
                (ROOT/"channels.json").write_text(json.dumps({"channels":channels},ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
            print(f"Nuove riserve ufficiali confermate: {results['added_count']}")
            print(f"Nuove riserve confermate da playlist autorizzate: {hybrid['added_count']}")
    playlist=render(channels)
    (ROOT/"MyTV.m3u").write_text(playlist,encoding="utf-8")
    print(f"Playlist generata: {len(channels)} canali, {playlist.count('#EXTINF:')} indirizzi.")
    if status is not None:
        (ROOT/"status.json").write_text(json.dumps(status,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        print(f"Manifesto raggiungibile per {status['manifest_available']}/{status['total_channels']} canali; gli streaming rimangono tutti nel catalogo.")

if __name__=="__main__":
    main()
