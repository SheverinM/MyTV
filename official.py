"""Conservatively discover new live HLS URLs on channel-specific official pages.

No third-party playlists, browser automation, API reverse engineering, cookies,
credentials, DRM keys, video segments, or geoblock circumvention.
"""
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener
from urllib.robotparser import RobotFileParser

AGENT="MyTV-Playlist-Check"
MAX_PAGE=2*1024*1024
MAX_MANIFEST=65536
MAX_ROBOTS=262144
MAX_PER_CHANNEL=8

def valid_page(url):
    try:
        p=urlsplit(url)
        return (p.scheme=="https" and bool(p.hostname) and p.username is None and
                p.password is None and p.port in (None,443) and not p.query and
                not p.fragment and not any(c.isspace() for c in url))
    except (ValueError,TypeError):
        return False

def load_sources(path, channels):
    data=json.loads(Path(path).read_text(encoding="utf-8"))["sources"]
    numbers={c["number"]:c["name"] for c in channels}
    if not isinstance(data,list) or len(data)>100:
        raise ValueError("Registro fonti non valido")
    seen=set()
    result=[]
    for source in data:
        n=source["number"]
        if (type(n) is not int or n in seen or not valid_page(source["page"])
                or type(source["enabled"]) is not bool):
            raise ValueError("Configurazione pagina ufficiale non valida")
        seen.add(n)
        if n not in numbers:
            continue
        if numbers[n]!=source["name"]:
            # Nome cambiato: non associamo automaticamente la vecchia pagina.
            source={**source,"enabled":False}
        result.append(source)
    return result

def normalize(name):
    return re.sub(r"[^a-z0-9]","",name.lower())

def matches_live_name(value,channel):
    name=normalize(channel)
    value=normalize(value)
    return value in {name,"diretta"+name,name+"indiretta",name+"live","live"+name,
                     name+"direttastreaming","direttastreaming"+name}

class PublicHTML(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.video_depth=0
        self.links=[]
        self.in_json=False
        self.json_chunks=[]
        self.json_objects=[]

    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=="video":
            self.video_depth+=1
            if a.get("src"): self.links.append(a["src"])
        elif tag=="source" and self.video_depth and a.get("src"):
            self.links.append(a["src"])
        elif tag=="link" and a.get("rel","").lower()=="alternate" and a.get("type","").lower() in (
                "application/vnd.apple.mpegurl","application/x-mpegurl") and a.get("href"):
            self.links.append(a["href"])
        elif tag=="script" and a.get("type","").lower()=="application/ld+json":
            self.in_json=True
            self.json_chunks=[]

    def handle_data(self,data):
        if self.in_json: self.json_chunks.append(data)

    def handle_endtag(self,tag):
        if tag=="video" and self.video_depth: self.video_depth-=1
        elif tag=="script" and self.in_json:
            self.in_json=False
            try: self.json_objects.append(json.loads("".join(self.json_chunks)))
            except (ValueError,TypeError): pass
            self.json_chunks=[]

def walk_json(obj):
    if isinstance(obj,dict):
        yield obj
        for value in obj.values(): yield from walk_json(value)
    elif isinstance(obj,list):
        for value in obj: yield from walk_json(value)

def explicitly_live(obj):
    pub=obj.get("publication",[])
    pubs=pub if isinstance(pub,list) else [pub]
    return obj.get("isLiveBroadcast") is True or any(
        isinstance(p,dict) and p.get("isLiveBroadcast") is True for p in pubs)

def extract_public_links(html,page,channel):
    parser=PublicHTML()
    parser.feed(html)
    links=list(parser.links)
    for obj in walk_json(parser.json_objects):
        types=obj.get("@type",[])
        types=types if isinstance(types,list) else [types]
        if ("VideoObject" in types and explicitly_live(obj)
            and isinstance(obj.get("name"),str) and matches_live_name(obj["name"],channel)
            and isinstance(obj.get("contentUrl"),str)):
            links.append(obj["contentUrl"])
    out=[]
    for link in links:
        if not isinstance(link,str) or not link.strip() or len(link)>4096: continue
        url=urljoin(page,link.strip())
        try:
            path=urlsplit(url).path.lower()
        except ValueError:
            continue
        if not path.endswith(".m3u8"): continue
        if url not in out: out.append(url)
    return out

class LimitedRedirect(HTTPRedirectHandler):
    def __init__(self,accept):
        self.accept=accept
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        if not self.accept(newurl):
            raise ValueError("redirect_not_allowed")
        return super().redirect_request(req,fp,code,msg,headers,newurl)

def get_text(url,accept,limit,timeout=8):
    if not accept(url): raise ValueError("url_not_allowed")
    req=Request(url,headers={"User-Agent":AGENT+"/2.0","Accept":"text/html,text/plain,application/vnd.apple.mpegurl,*/*"})
    opener=build_opener(ProxyHandler({}),LimitedRedirect(accept))
    with opener.open(req,timeout=timeout) as response:
        if response.status!=200: raise ValueError("invalid_response")
        data=response.read(limit+1)
        if len(data)>limit: raise ValueError("too_large")
        return data.decode("utf-8-sig",errors="replace"),response.geturl()

class PageLoader:
    """One public page per configured channel, honoring cached robots policies."""
    def __init__(self,assert_public_host):
        self.assert_public_host=assert_public_host
        self.robots={}
        self.last={}

    def load(self,page):
        host=urlsplit(page).hostname
        def same_host(url):
            if not valid_page(url) or urlsplit(url).hostname!=host: return False
            self.assert_public_host(url)
            return True
        if host not in self.robots:
            robots_url=f"https://{host}/robots.txt"
            policy=RobotFileParser()
            try:
                txt,_=get_text(robots_url,same_host,MAX_ROBOTS,timeout=6)
                policy.parse(txt.splitlines())
            except HTTPError as exc:
                if exc.code in (404,410): policy.parse(["User-agent: *","Disallow:"])
                else: policy=None
            except (OSError,ValueError):
                policy=None
            if policy:
                delay=policy.crawl_delay(AGENT) or 1
                rate=policy.request_rate(AGENT)
                if rate and rate.requests: delay=max(delay,rate.seconds/rate.requests)
                if delay>8: policy=None
            self.robots[host]=policy
        policy=self.robots[host]
        if policy is None or not policy.can_fetch(AGENT,page):
            return "robots_denied_or_unavailable",None
        delay=policy.crawl_delay(AGENT) or 1
        rate=policy.request_rate(AGENT)
        if rate and rate.requests: delay=max(delay,rate.seconds/rate.requests)
        wait=delay-(time.monotonic()-self.last.get(host,0))
        if wait>0: time.sleep(wait)
        try:
            text,final=get_text(page,same_host,MAX_PAGE,timeout=6)
            self.last[host]=time.monotonic()
            if urlsplit(final).path.rstrip("/")!=urlsplit(page).path.rstrip("/"):
                return "page_redirected",None
            return "page_ok",text
        except (OSError,ValueError):
            self.last[host]=time.monotonic()
            return "page_unavailable",None

def manifest_info(text):
    """Distinguish a live media playlist, protected/VOD, and master variants."""
    lines=[line.strip() for line in text.splitlines() if line.strip()]
    if not lines or lines[0]!="#EXTM3U": return "not_hls",[]
    if any(re.match(r"^#EXT-X-(?:SESSION-)?KEY:",l,re.I)
           and not re.search(r"METHOD=NONE(?:,|$)",l,re.I) for l in lines):
        return "encrypted",[]
    if any(l=="#EXT-X-ENDLIST" or l=="#EXT-X-PLAYLIST-TYPE:VOD" for l in lines):
        return "not_live",[]
    if any(l.startswith("#EXT-X-TARGETDURATION:") for l in lines) and any(l.startswith("#EXTINF:") for l in lines):
        return "live",[]
    variants=[]
    for i,line in enumerate(lines[:-1]):
        if line.startswith("#EXT-X-STREAM-INF:") and not lines[i+1].startswith("#"):
            variants.append(lines[i+1])
    return ("master",variants[:2]) if variants else ("not_hls",[])

def probe_live(url,hosts,validate_url,assert_public_host):
    def accept(candidate):
        if not validate_url(candidate) or urlsplit(candidate).hostname not in hosts: return False
        assert_public_host(candidate)
        return True
    try:
        text,final=get_text(url,accept,MAX_MANIFEST)
        kind,variants=manifest_info(text)
        if kind=="live": return "live_confirmed"
        if kind!="master": return kind
        for relative in variants:
            variant=urljoin(final,relative)
            if not accept(variant): continue
            try:
                child,_=get_text(variant,accept,MAX_MANIFEST)
                if manifest_info(child)[0]=="live": return "live_confirmed"
            except (OSError,ValueError):
                continue
        return "live_not_confirmed"
    except (OSError,ValueError):
        return "live_not_confirmed"

def discover(channels,sources,check_status,load_page,validate_url,probe):
    """Append at most one new, distinct, live-confirmed reserve per channel."""
    available={c["number"] for c in check_status["channels"] if c["manifest_available"]}
    by_number={s["number"]:s for s in sources}
    results=[]
    added=[]
    for c in channels:
        n=c["number"]
        source=by_number.get(n)
        result={"number":n,"name":c["name"],"state":"no_official_page"}
        results.append(result)
        if n in available:
            result["state"]="existing_manifest_available"
            continue
        if not source or not source["enabled"]:
            result["state"]="manual_review"
            continue
        if 1+len(c["alternatives"])>=MAX_PER_CHANNEL:
            result["state"]="reserve_limit"
            continue
        state,html=load_page(source["page"])
        if state!="page_ok":
            result["state"]=state
            continue
        existing={c["url"],*c["alternatives"]}
        hosts={urlsplit(url).hostname for url in existing}
        urls=extract_public_links(html,source["page"],c["name"])
        candidates=[u for u in urls if validate_url(u) and u not in existing]
        # Multiple distinct new streams on one page could refer to unrelated
        # media; do not guess which one is the linear TV channel.
        if len(candidates)>1:
            result["state"]="ambiguous_review"
            continue
        if not candidates:
            result["state"]="no_new_public_hls"
            continue
        candidate=candidates[0]
        if urlsplit(candidate).hostname not in hosts:
            result["state"]="new_host_review"
            result["host"]=urlsplit(candidate).hostname
            continue
        state=probe(candidate,hosts)
        if state!="live_confirmed":
            result["state"]=state
            continue
        c["alternatives"].append(candidate)
        result["state"]="reserve_added"
        added.append({"number":n,"name":c["name"],"source":len(c["alternatives"])+1})
    return {"added_count":len(added),"added":added,"channels":results,
            "note":"Solo pagine ufficiali e pubbliche; mai playlist esterne. Nessun link attivo o riserva esistente viene rimosso."}
