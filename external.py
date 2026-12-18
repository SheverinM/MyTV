"""Import only distinct, verified HLS reserves for existing MyTV channels.

Open-source lists provide suggestions, not playback authorization. We do not
copy metadata, spoof user agents or use proxies, credentials, DRM or tokens.
Unknown CDN hosts remain candidates for manual review rather than being added.
"""
from collections import Counter
import json
from pathlib import Path
import re
from urllib.parse import urlsplit
import official

MAX_FEED=2*1024*1024
MAX_SOURCES=5
MAX_CHECKS=30
MAX_PER_CHANNEL=8

# Broadcaster-owned domains; shared CDN suffixes are deliberately not included.
# A CDN already present in the channel catalogue is also trusted for that
# channel (exact hostname, not a wildcard such as akamaized.net).
NETWORK_DOMAINS={
    "RAI":("rai.it", "raiplay.it"),
    "MEDIASET":("mediaset.net","mediaset.it"),
    "LA7":("la7.it","la7play.it"),
    "SKY":("tv8.it",),
}
CHANNEL_DOMAINS={
    9:("nove.tv",),
    28:("tv2000.it","play2000.it"),
    32:("qvc.it",),
    47:("supertv.it",),
    60:("sportitalia.it","sportitalialive.it")
}
ALIASES={
    "20":"20mediaset","mediaset20":"20mediaset",
    "27":"twentyseven","27twentyseven":"twentyseven","twentyseven27":"twentyseven",
    "raisportplus":"raisport"
}

def norm(name):
    name=name.strip()
    # Do not discard arbitrary suffixes, including regional channel names.
    name=re.sub(r"\s*\[Geo-blocked\]\s*$","",name,flags=re.I)
    name=re.sub(r"\s*\((?:\d{3,4}p|HD|SD|FHD|4K)\)\s*$","",name,flags=re.I)
    name=re.sub(r"\s+(?:HD|SD|FHD|4K)\s*$","",name,flags=re.I)
    n=re.sub(r"[^a-z0-9]","",name.lower())
    return ALIASES.get(n,n)

def parse_entries(text):
    if not text.lstrip("\ufeff \n\r\t").startswith("#EXTM3U"):
        raise ValueError("Non è una playlist M3U valida")
    entry=None
    for raw in text.splitlines():
        line=raw.strip()
        if line.startswith("#EXTINF:"):
            quoted=False
            comma=None
            for i,char in enumerate(line):
                if char=='"': quoted=not quoted
                elif char=="," and not quoted:
                    comma=i
                    break
            entry=None
            if comma is not None:
                attrs=dict(re.findall(r'([\w-]+)="([^"]*)"',line[:comma]))
                name=line[comma+1:].strip()
                entry={"number":attrs.get("tvg-chno"),"name":name,
                       "tvg_name":attrs.get("tvg-name"),"blocked":False,
                       "geo_labeled":bool(re.search(r"\[Geo-blocked\]",name,re.I)),
                       "not_continuous":bool(re.search(r"\[Not 24/7\]",name,re.I)),
                       "ua_ignored":False}
        elif entry is not None and line.upper().startswith("#EXTVLCOPT:HTTP-USER-AGENT="):
            # We never send the advertised UA. Accept only if the untouched URL
            # works with our ordinary probe, with no special access parameters.
            entry["ua_ignored"]=True
        elif entry is not None and line.upper().startswith(("#EXTVLCOPT", "#KODIPROP", "#EXTHTTP", "#EXT-X-KEY", "#EXT-X-SESSION-KEY")):
            entry["blocked"]=True
        elif line and not line.startswith("#"):
            if entry is not None:
                yield {**entry,"url":line}
            entry=None

def match_entry(entry,channels):
    names={norm(entry["name"])}
    if entry["tvg_name"]:
        names.add(norm(entry["tvg_name"]))
    names.discard("")
    matches=[c for c in channels if names=={norm(c["name"])}]
    if len(matches)!=1: return None
    c=matches[0]
    number=entry["number"]
    if number is not None and (not number.isdigit() or int(number)!=c["number"]):
        return None
    return c

def load_sources(path):
    data=json.loads(Path(path).read_text(encoding="utf-8"))["sources"]
    if not isinstance(data,list) or len(data)>MAX_SOURCES:
        raise ValueError("Registro playlist non valido")
    seen=set()
    for source in data:
        if (not isinstance(source["name"],str) or not source["name"].strip()
            or source["name"] in seen or source["license"] not in ("MIT","Unlicense","CC0-1.0")
            or type(source["enabled"]) is not bool or not official.valid_page(source["url"])):
            raise ValueError("Fonte esterna non valida")
        seen.add(source["name"])
    return [s for s in data if s["enabled"]]

def load_feed(url,assert_public_host):
    host=urlsplit(url).hostname
    def accept(candidate):
        if not official.valid_page(candidate) or urlsplit(candidate).hostname!=host: return False
        assert_public_host(candidate)
        return True
    content,_=official.get_text(url,accept,MAX_FEED,timeout=12)
    return content

def trusted(channel,host):
    if not host: return False
    known={urlsplit(u).hostname for u in [channel["url"],*channel["alternatives"]]}
    if host in known: return True
    domains=NETWORK_DOMAINS.get(channel["group"],())+CHANNEL_DOMAINS.get(channel["number"],())
    return any(host==d or host.endswith("."+d) for d in domains)

def reviewed_cdn_url(channel,url):
    """Narrow rules for identified public CDN candidates, not global CDN trust.

    The hostname and path must identify the same channel; a live probe is
    still required. Restrictions are not bypassed.
    """
    p=urlsplit(url)
    host=p.hostname
    path=p.path.lower()
    if channel["group"]=="MEDIASET" and host in ("live2-mediaset-it.akamaized.net","live3-mediaset-it.akamaized.net"):
        codes=set()
        for known in [channel["url"],*channel["alternatives"]]:
            k=urlsplit(known)
            if k.hostname and k.hostname.endswith(".msf.cdn.mediaset.net"):
                match=re.search(r"/live/ch-([a-z0-9]+)/",k.path.lower())
                if match: codes.add(match[1])
        return len(codes)==1 and path==f"/content/hls_h0_clr_vos/live/channel({next(iter(codes))})/index.m3u8"
    if channel["number"]==48 and channel["name"]=="Rai News 24":
        return host=="rainews1-live.akamaized.net" and bool(re.fullmatch(r"/hls/live/\d+/rainews1/rainews1/playlist\.m3u8",path))
    if channel["number"]==58 and channel["name"]=="Rai Sport":
        return host=="raisportuno3-live.akamaized.net" and bool(re.fullmatch(r"/hls/live/\d+/raisportuno3/raisportuno3/playlist\.m3u8",path))
    return False

def hls_candidate(url):
    p=urlsplit(url)
    return p.path.lower().endswith(".m3u8") or (
        p.hostname=="mediapolis.rai.it" and p.path=="/relinker/relinkerServlet.htm")

def discover(channels,sources,status,load,validate_url,probe):
    """Check up to 30 unique, vetted URLs per run. Never replace existing URLs."""
    logs=[]
    candidates={}
    by_num={c["number"]:c for c in channels}
    known={n:set([c["url"],*c["alternatives"]]) for n,c in by_num.items()}
    for source in sources:
        counts=Counter()
        log={"name":source["name"],"state":"ok","counts":counts,"review_hosts":[]}
        logs.append(log)
        review=set()
        try:
            entries=list(parse_entries(load(source["url"])))
        except (OSError,ValueError):
            log["state"]="unavailable"
            continue
        for e in entries:
            c=match_entry(e,channels)
            if c is None:
                counts["unmatched"]+=1
                continue
            n=c["number"]; u=e["url"]
            counts["matched"]+=1
            if e["blocked"] or e["not_continuous"] or not validate_url(u):
                counts["unsupported_or_private"]+=1
                continue
            if not hls_candidate(u):
                counts["not_hls"]+=1
                continue
            if u in known[n]:
                counts["already_present"]+=1
                continue
            host=urlsplit(u).hostname
            if not trusted(c,host) and not reviewed_cdn_url(c,u):
                counts["new_host_review"]+=1
                review.add((n,host))
                continue
            key=(n,u)
            if key not in candidates:
                candidates[key]={"logs":[],"geo_labeled":False}
            item=candidates[key]
            if log not in item["logs"]: item["logs"].append(log)
            item["geo_labeled"] |= e["geo_labeled"]
            counts["candidate"]+=1
        log["review_hosts"]=[{"number":n,"host":h} for n,h in sorted(review)]

    available={c["number"] for c in status["channels"] if c["manifest_available"]}
    checked=0
    added=[]
    unconfirmed=[]
    # Prioritize channels whose existing candidate manifests are not reachable.
    for (n,url),item in sorted(candidates.items(),key=lambda x:(x[0][0] in available,-len(x[1]["logs"]))):
        c=by_num[n]
        if len(known[n])>=MAX_PER_CHANNEL or checked>=MAX_CHECKS:
            for log in item["logs"]: log["counts"]["limit"]+=1
            continue
        host=urlsplit(url).hostname
        hosts={urlsplit(u).hostname for u in known[n]}|{host}
        checked+=1
        result=probe(url,hosts)
        for log in item["logs"]: log["counts"]["tested"]+=1
        names=[log["name"] for log in item["logs"]]
        if result=="live_confirmed":
            c["alternatives"].append(url)
            known[n].add(url)
            added.append({"number":n,"name":c["name"],"source":len(c["alternatives"])+1,
                          "from":names,"host":host})
            for log in item["logs"]: log["counts"]["added"]+=1
        else:
            unconfirmed.append({"number":n,"name":c["name"],"host":host,"result":result,
                                "from":names,"geo_labeled":item["geo_labeled"]})
            for log in item["logs"]: log["counts"]["not_confirmed"]+=1
    return {"sources":logs,"candidate_count":len(candidates),"tested":checked,"added_count":len(added),
            "added":added,"unconfirmed":unconfirmed,
            "note":"Le playlist esterne sono solo fonti; nessun indirizzo non verificato o host CDN non riconosciuto è aggiunto al catalogo. Non si usano UA esterni, DRM, token o proxy."}
