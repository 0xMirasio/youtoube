"""Youtoube: single-user, ad-free mobile video web app."""
import base64, gzip, hashlib, ipaddress, json, mimetypes, os, random, re, secrets, sqlite3, struct, threading, time
import urllib.error, urllib.parse, urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import yt_dlp

ROOT = Path(__file__).resolve().parent.parent
PUBLIC = ROOT / "src" / "public"
DB_PATH = ROOT / "data" / "youtoube.sqlite3"
COOKIES = ROOT / "data" / "youtube_cookies.txt"  # optional, Netscape format
VERSION = re.findall(r"^## (\d+\.\d+\.\d+)", (ROOT / "HISTORY.md").read_text("utf-8"), re.M)[-1]
PORT = int(os.environ.get("PORT", 4190))
PUBLIC_URL = os.environ.get("PUBLIC_URL", f"http://localhost:{PORT}").rstrip("/")
CLIENT_ID = os.environ.get("GOOGLE_CLIENT_ID", "")
CLIENT_SECRET = os.environ.get("GOOGLE_CLIENT_SECRET", "")
ALLOWED_EMAIL = os.environ.get("ALLOWED_EMAIL", "").strip().lower()
OAUTH = bool(CLIENT_ID and CLIENT_SECRET)
SESSION_AGE = 365 * 24 * 3600
ID_RE = re.compile(r"^[\w-]{11}$")
CHANNEL_RE = re.compile(r"^UC[\w-]{22}$")


class HttpError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


# ---------------------------------------------------------------- storage
def db(sql, args=()):
    con = sqlite3.connect(DB_PATH, timeout=10)
    con.row_factory = sqlite3.Row
    try:
        with con:
            return [dict(r) for r in con.execute(sql, args).fetchall()]
    finally:
        con.close()


def init_db():
    DB_PATH.parent.mkdir(exist_ok=True)
    for sql in (
        "CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT)",
        "CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, expires INTEGER)",
        "CREATE TABLE IF NOT EXISTS history(id TEXT PRIMARY KEY, meta TEXT, position REAL, seen INTEGER)",
        "CREATE TABLE IF NOT EXISTS subs(id TEXT PRIMARY KEY, name TEXT)",
        "CREATE TABLE IF NOT EXISTS saved(kind TEXT, id TEXT, meta TEXT, added INTEGER, PRIMARY KEY(kind, id))",
    ):
        db(sql)


def kv_get(key):
    rows = db("SELECT v FROM kv WHERE k=?", (key,))
    return json.loads(rows[0]["v"]) if rows else None


def kv_set(key, value):
    db("INSERT OR REPLACE INTO kv VALUES(?,?)", (key, json.dumps(value)))


_cache, _cache_lock = {}, threading.Lock()


def cached(key, ttl, fn):
    with _cache_lock:
        hit = _cache.get(key)
    if hit and hit[0] > time.time():
        return hit[1]
    value = fn()
    with _cache_lock:
        if len(_cache) > 500:
            _cache.clear()
        _cache[key] = (time.time() + ttl, value)
    return value


def forget(prefix):
    with _cache_lock:
        for key in [k for k in _cache if k.startswith(prefix)]:
            del _cache[key]


def fetch(url, data=None, headers=None, method=None, timeout=20):
    req = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as res:
        return res.read()


# ---------------------------------------------------------------- Google account
def token_request(params):
    params.update(client_id=CLIENT_ID, client_secret=CLIENT_SECRET)
    return json.loads(fetch("https://oauth2.googleapis.com/token", urllib.parse.urlencode(params).encode()))


def access_token():
    tokens = kv_get("tokens")
    if not tokens:
        return None
    if tokens["expires"] < time.time() + 60:
        try:
            new = token_request({"grant_type": "refresh_token", "refresh_token": tokens["refresh"]})
        except urllib.error.HTTPError as e:
            if e.code in (400, 401):  # revoked or expired: sign in again
                db("DELETE FROM kv WHERE k='tokens'")
                db("DELETE FROM sessions")
            return None
        tokens.update(access=new["access_token"], expires=time.time() + new["expires_in"])
        kv_set("tokens", tokens)
    return tokens["access"]


def api(path, params, method="GET", body=None):
    token = access_token()
    if not token:
        raise HttpError(401, "Compte Google non connecté")
    url = f"https://www.googleapis.com/youtube/v3/{path}?{urllib.parse.urlencode(params)}"
    headers = {"Authorization": "Bearer " + token, "Content-Type": "application/json"}
    data = json.dumps(body).encode() if body is not None else (b"" if method != "GET" else None)
    try:
        raw = fetch(url, data, headers, method)
    except urllib.error.HTTPError as e:
        try:
            message = json.loads(e.read())["error"]["message"]
        except Exception:
            message = e.reason
        raise HttpError(502, "API YouTube : " + re.sub("<[^>]+>", "", str(message)))
    return json.loads(raw) if raw else {}


def api_pages(path, params, limit=500):
    items, page = [], ""
    while len(items) < limit:
        data = api(path, {**params, "maxResults": 50, **({"pageToken": page} if page else {})})
        items += data.get("items", [])
        page = data.get("nextPageToken")
        if not page:
            break
    return items


def api_card(item):
    s = item["snippet"]
    vid = item["id"] if isinstance(item["id"], str) else item["id"].get("videoId")
    vid = s.get("resourceId", {}).get("videoId", vid)
    d = re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", item.get("contentDetails", {}).get("duration", ""))
    return card(vid, s["title"], s.get("videoOwnerChannelTitle") or s.get("channelTitle"),
                s.get("videoOwnerChannelId") or s.get("channelId"),
                duration=sum(int(n or 0) * m for n, m in zip(d.groups(), (3600, 60, 1))) if d else None,
                views=item.get("statistics", {}).get("viewCount"), published=s.get("publishedAt"))


def account():
    """Signed-in email, with the channel's name and picture when the API answers."""
    def load():
        items = api("channels", {"part": "snippet", "mine": "true"}).get("items", [])
        if not items:
            return {}
        snippet = items[0]["snippet"]
        return {"name": snippet["title"], "avatar": snippet["thumbnails"]["default"]["url"]}
    try:
        data = cached("account", 3600, load)
    except Exception:
        data = {}
    return {"email": kv_get("owner"), **data}


# ---------------------------------------------------------------- catalogue
def card(vid, title, channel=None, channel_id=None, duration=None, views=None, published=None, short=False):
    return {"id": vid, "title": title, "channel": channel, "channelId": channel_id, "duration": duration,
            "views": int(views) if views is not None else None, "published": published, "short": short}


def ydl(url, **opts):
    base = {"quiet": True, "no_warnings": True, "skip_download": True, "socket_timeout": 20}
    with yt_dlp.YoutubeDL({**base, **opts}) as y:
        return y.extract_info(url, download=False)


def flat(url, limit=30, **opts):
    info = ydl(url, extract_flat="in_playlist", playlistend=limit, **opts)
    out = []
    for e in info.get("entries") or []:
        if e and ID_RE.match(e.get("id") or ""):
            out.append(card(e["id"], e.get("title"), e.get("channel") or e.get("uploader") or info.get("channel"),
                            e.get("channel_id") or info.get("channel_id"), e.get("duration"), e.get("view_count"),
                            short="/shorts/" in (e.get("url") or "")))
    return info, out


def search(q):
    return cached("search:" + q, 900, lambda: flat(f"ytsearch30:{q}")[1])


def rss(channel_id):
    ns = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015",
          "media": "http://search.yahoo.com/mrss/"}
    try:
        root = ET.fromstring(fetch("https://www.youtube.com/feeds/videos.xml?channel_id=" + channel_id, timeout=10))
    except Exception:
        return []
    out = []
    for e in root.findall("a:entry", ns):
        stats = e.find(".//media:statistics", ns)
        link = e.find("a:link", ns)
        out.append(card(e.findtext("yt:videoId", None, ns), e.findtext("a:title", None, ns),
                        e.findtext("a:author/a:name", None, ns), channel_id,
                        views=stats.get("views") if stats is not None else None,
                        published=e.findtext("a:published", None, ns),
                        short=link is not None and "/shorts/" in link.get("href", "")))
    return out


def subscriptions():
    if not kv_get("tokens"):
        return db("SELECT id, name, NULL AS avatar FROM subs ORDER BY name COLLATE NOCASE")

    def load():
        items = api_pages("subscriptions", {"part": "snippet", "mine": "true", "order": "alphabetical"}, 1000)
        return [{"id": i["snippet"]["resourceId"]["channelId"], "name": i["snippet"]["title"],
                 "avatar": i["snippet"]["thumbnails"]["default"]["url"]} for i in items]
    return cached("subs", 900, load)


def sub_feed():
    def load():
        with ThreadPoolExecutor(12) as pool:
            videos = [v for group in pool.map(rss, [s["id"] for s in subscriptions()[:300]]) for v in group]
        return sorted(videos, key=lambda v: v["published"] or "", reverse=True)[:200]
    return cached("feed", 900, load)


def popular():
    def load():
        params = {"part": "snippet,contentDetails,statistics", "chart": "mostPopular",
                  "regionCode": "FR", "maxResults": 40}
        return [api_card(i) for i in api("videos", params).get("items", [])]
    return cached("popular", 1800, load)


TOPICS = ["musique", "jeux vidéo", "actualités", "humour", "sport", "science", "cuisine", "documentaire",
          "technologie", "voyage", "cinéma", "bricolage"]


def recommended():
    """YouTube's own home page. It needs the cookies of a signed-in account."""
    if not COOKIES.is_file() or "LOGIN_INFO" not in COOKIES.read_text("utf-8", "ignore"):
        return []
    try:
        return flat(":ytrec", 60, cookiefile=str(COOKIES))[1]
    except yt_dlp.utils.DownloadError as e:
        print(f"recommendations unavailable: {e}")
        return []


def discover():
    """Fallback without cookies: popular videos, watched channels and random topics."""
    videos = []
    if kv_get("tokens"):
        try:
            videos = popular()
        except HttpError:
            pass
    rows = db("SELECT meta FROM history ORDER BY seen DESC LIMIT 30")
    names = list(filter(None, {json.loads(r["meta"]).get("channel") for r in rows}))
    queries = random.sample(names, min(2, len(names))) + random.sample(TOPICS, 3)
    with ThreadPoolExecutor(5) as pool:
        for found in pool.map(search, queries):
            videos = videos + random.sample(found, min(8, len(found)))
    random.shuffle(videos)
    return videos


def home():
    def load():
        videos = recommended() or discover()
        return list({v["id"]: v for v in videos if not v["short"]}.values())
    return cached("home", 300, load)


def related(vid):
    def load():
        try:
            items = flat(f"https://www.youtube.com/watch?v={vid}&list=RD{vid}", 25)[1]
        except Exception:
            items = []
        return items or search(info(vid)["title"])
    return [v for v in cached("related:" + vid, 3600, load) if v["id"] != vid]


def channel(cid):
    def load():
        meta, videos = flat(f"https://www.youtube.com/channel/{cid}/videos", 40)
        avatar = next((t["url"] for t in meta.get("thumbnails") or [] if t.get("id") == "avatar_uncropped"), None)
        return {"id": cid, "name": meta.get("channel") or meta.get("title"), "avatar": avatar,
                "followers": meta.get("channel_follower_count"), "videos": videos}
    data = cached("channel:" + cid, 900, load)
    return {**data, "subscribed": any(s["id"] == cid for s in subscriptions())}


def comments(vid):
    def load():
        if kv_get("tokens"):
            data = api("commentThreads", {"part": "snippet", "videoId": vid, "maxResults": 50,
                                          "order": "relevance", "textFormat": "plainText"})
            top = [i["snippet"]["topLevelComment"]["snippet"] for i in data.get("items", [])]
            return [{"author": c["authorDisplayName"], "text": c["textDisplay"], "likes": c["likeCount"],
                     "avatar": c["authorProfileImageUrl"]} for c in top]
        data = ydl("https://www.youtube.com/watch?v=" + vid, getcomments=True,
                   extractor_args={"youtube": {"max_comments": ["30", "30", "0"], "comment_sort": ["top"]}})
        return [{"author": c.get("author"), "text": c.get("text"), "likes": c.get("like_count"),
                 "avatar": c.get("author_thumbnail")} for c in data.get("comments") or []]
    return cached("comments:" + vid, 900, load)


# ---------------------------------------------------------------- playback
def info(vid):
    # Account cookies are used for videos and the home recommendations only.
    opts = {"cookiefile": str(COOKIES)} if COOKIES.is_file() else {}
    return cached("info:" + vid, 3 * 3600, lambda: ydl("https://www.youtube.com/watch?v=" + vid, **opts))


def direct(f):
    return f.get("protocol") in ("https", "http") and f.get("url")


def pick_formats(data):
    """H.264 video ladder + original-language AAC audio: playable on iOS and Android."""
    fmts = [f for f in data.get("formats") or [] if direct(f)]
    video = {}
    for f in fmts:
        if f.get("ext") == "mp4" and str(f.get("vcodec")).startswith("avc1") and f.get("acodec") == "none" \
                and f.get("height"):
            if f["height"] not in video or (f.get("tbr") or 0) > (video[f["height"]].get("tbr") or 0):
                video[f["height"]] = f
    audio = [f for f in fmts if str(f.get("acodec")).startswith("mp4a") and f.get("vcodec") == "none"
             and "drc" not in f["format_id"]]
    audio.sort(key=lambda f: (f.get("language_preference") or 0, f.get("abr") or 0), reverse=True)
    muxed = next((f for f in fmts if f.get("vcodec") not in (None, "none")
                  and f.get("acodec") not in (None, "none") and f.get("ext") == "mp4"), None)
    return sorted(video.values(), key=lambda f: -f["height"]), (audio[0] if audio else None), muxed


def parse_sidx(head):
    """Return (init_length, [(offset, size, seconds)]) from the start of a fragmented MP4."""
    pos = 0
    while pos + 8 <= len(head):
        size, kind = struct.unpack(">I4s", head[pos:pos + 8])
        if size < 8:
            break
        if kind == b"sidx":
            box = head[pos:pos + size]
            if len(box) < size:
                break
            version = box[8]
            timescale = struct.unpack(">I", box[16:20])[0]
            if version == 0:
                first, p = struct.unpack(">I", box[24:28])[0], 28
            else:
                first, p = struct.unpack(">Q", box[28:36])[0], 36
            count = struct.unpack(">H", box[p + 2:p + 4])[0]
            p += 4
            offset, segments = pos + size + first, []
            for _ in range(count):
                ref, duration = struct.unpack(">II", box[p:p + 8])
                p += 12
                segments.append((offset, ref & 0x7FFFFFFF, duration / timescale))
                offset += ref & 0x7FFFFFFF
            return pos, segments
        pos += size
    raise HttpError(502, "Index du flux illisible")


def open_stream(vid, format_id, byte_range):
    for attempt in (0, 1):
        f = next((f for f in info(vid).get("formats", []) if f["format_id"] == format_id and direct(f)), None)
        if not f:
            raise HttpError(404, "Format indisponible")
        # YouTube rejects a fresh URL until the pre-roll ad would have ended (the ad itself is never fetched).
        time.sleep(min(max(f.get("available_at", 0) + 0.5 - time.time(), 0), 30))
        headers = {**f.get("http_headers", {}), "Range": byte_range}
        try:
            return urllib.request.urlopen(urllib.request.Request(f["url"], headers=headers), timeout=20)
        except urllib.error.HTTPError as e:
            if e.code in (403, 410) and not attempt:
                forget("info:" + vid)  # expired URL: extract again
                continue
            raise HttpError(502, f"Flux refusé par YouTube ({e.code})")


def media_playlist(vid, format_id):
    def load():
        with open_stream(vid, format_id, "bytes=0-499999") as res:
            init, segments = parse_sidx(res.read())
        url = f"/stream/{vid}/{format_id}"
        longest = max(s[2] for s in segments)
        lines = ["#EXTM3U", "#EXT-X-VERSION:7", f"#EXT-X-TARGETDURATION:{int(longest) + 1}",
                 "#EXT-X-PLAYLIST-TYPE:VOD", f'#EXT-X-MAP:URI="{url}",BYTERANGE="{init}@0"']
        for offset, size, seconds in segments:
            lines += [f"#EXTINF:{seconds:.3f},", f"#EXT-X-BYTERANGE:{size}@{offset}", url]
        return "\n".join(lines + ["#EXT-X-ENDLIST", ""])
    return cached(f"info:{vid}:{format_id}", 3 * 3600, load)


def master_playlist(vid, height):
    video, audio, _ = pick_formats(info(vid))
    if not video or not audio:
        raise HttpError(404, "Pas de flux adaptatif")
    if height:
        video = [f for f in video if f["height"] == height] or video[-1:]
    lines = ["#EXTM3U", "#EXT-X-VERSION:7", "#EXT-X-INDEPENDENT-SEGMENTS",
             f'#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="a",NAME="audio",DEFAULT=YES,AUTOSELECT=YES,'
             f'URI="{audio["format_id"]}.m3u8"']
    for f in video:
        rate = int(((f.get("tbr") or 1000) + (audio.get("tbr") or 128)) * 1000)
        lines.append(f'#EXT-X-STREAM-INF:BANDWIDTH={rate},RESOLUTION={f.get("width")}x{f["height"]},'
                     f'FRAME-RATE={f.get("fps") or 30},CODECS="{f["vcodec"]},{audio["acodec"]}",AUDIO="a"')
        lines.append(f'{f["format_id"]}.m3u8')
    return "\n".join(lines + [""])


def subtitle_tracks(data):
    tracks = dict(data.get("subtitles") or {})
    auto = data.get("automatic_captions") or {}
    for lang in (data.get("language"), "fr", "en"):
        if lang and lang not in tracks and lang in auto:
            tracks[lang] = auto[lang]
    return {lang: next(t["url"] for t in ts if t.get("ext") == "vtt")
            for lang, ts in tracks.items() if any(t.get("ext") == "vtt" for t in ts)}


def sponsor_segments(vid):
    def load():
        prefix = hashlib.sha256(vid.encode()).hexdigest()[:4]
        cats = urllib.parse.quote(json.dumps(["sponsor", "selfpromo", "interaction"]))
        try:
            data = json.loads(fetch(f"https://sponsor.ajay.app/api/skipSegments/{prefix}?categories={cats}", timeout=5))
        except Exception:
            return []
        return [{"start": s["segment"][0], "end": s["segment"][1], "category": s["category"]}
                for v in data if v["videoID"] == vid for s in v["segments"]]
    return cached("sponsor:" + vid, 3600, load)


def video_details(vid):
    data = info(vid)
    if data.get("is_live"):
        raise HttpError(422, "Les directs ne sont pas encore pris en charge")
    video, audio, muxed = pick_formats(data)
    meta = card(vid, data.get("title"), data.get("channel"), data.get("channel_id"), data.get("duration"),
                data.get("view_count"), short=(data.get("duration") or 999) <= 180
                and (data.get("height") or 0) > (data.get("width") or 1))
    date = data.get("upload_date")
    meta["published"] = f"{date[:4]}-{date[4:6]}-{date[6:]}" if date else None
    liked = bool(db("SELECT 1 FROM saved WHERE kind='like' AND id=?", (vid,)))
    if kv_get("tokens"):
        try:
            rating = api("videos/getRating", {"id": vid}).get("items", [{}])[0].get("rating")
            liked = rating == "like"
        except HttpError:
            pass
    seen = db("SELECT position FROM history WHERE id=?", (vid,))
    return {**meta, "description": data.get("description") or "", "likes": data.get("like_count"),
            "followers": data.get("channel_follower_count"), "chapters": data.get("chapters") or [],
            "heights": [f["height"] for f in video] if audio else [],
            "muxed": f"/stream/{vid}/{muxed['format_id']}" if muxed else None,
            "subtitles": sorted(subtitle_tracks(data)), "sponsors": sponsor_segments(vid),
            "liked": liked, "later": bool(db("SELECT 1 FROM saved WHERE kind='later' AND id=?", (vid,))),
            "subscribed": any(s["id"] == data.get("channel_id") for s in subscriptions()),
            "position": seen[0]["position"] if seen else 0}


# ---------------------------------------------------------------- library
def library():
    history = [{**json.loads(r["meta"]), "position": r["position"]}
               for r in db("SELECT meta, position FROM history ORDER BY seen DESC LIMIT 60")]
    saved = {k: [json.loads(r["meta"]) for r in
                 db("SELECT meta FROM saved WHERE kind=? ORDER BY added DESC", (k,))] for k in ("like", "later")}
    playlists = []
    if kv_get("tokens"):
        items = cached("playlists", 600, lambda: api_pages(
            "playlists", {"part": "snippet,contentDetails", "mine": "true"}, 200))
        playlists = [{"id": p["id"], "title": p["snippet"]["title"], "count": p["contentDetails"]["itemCount"],
                      "thumb": p["snippet"]["thumbnails"].get("medium", {}).get("url")} for p in items]
    return {"history": history, "later": saved["later"], "liked": saved["like"], "playlists": playlists}


def playlist(pid):
    if pid == "liked":
        params = {"part": "snippet,contentDetails,statistics", "myRating": "like"}
        return [api_card(i) for i in api_pages("videos", params, 200)]
    items = api_pages("playlistItems", {"part": "snippet", "playlistId": pid}, 300)
    return [api_card(i) for i in items if i["snippet"]["title"] not in ("Private video", "Deleted video")]


def clean_card(body):
    vid = str(body.get("id", ""))
    if not ID_RE.match(vid):
        raise HttpError(400, "Vidéo invalide")
    text = lambda k: str(body[k])[:300] if body.get(k) else None
    num = lambda k: body[k] if isinstance(body.get(k), (int, float)) else None
    return card(vid, text("title"), text("channel"), text("channelId"), num("duration"), num("views"),
                text("published"), bool(body.get("short")))


def post_action(path, body):
    if path == "/api/progress":
        meta = clean_card(body.get("video") or {})
        db("INSERT OR REPLACE INTO history VALUES(?,?,?,?)",
           (meta["id"], json.dumps(meta), float(body.get("position") or 0), int(time.time())))
    elif path == "/api/history/clear":
        db("DELETE FROM history")
    elif path in ("/api/like", "/api/later"):
        meta, on = clean_card(body.get("video") or {}), bool(body.get("on"))
        kind = path.rsplit("/", 1)[1]
        if kind == "like" and kv_get("tokens"):
            api("videos/rate", {"id": meta["id"], "rating": "like" if on else "none"}, "POST")
        if on:
            db("INSERT OR REPLACE INTO saved VALUES(?,?,?,?)",
               (kind, meta["id"], json.dumps(meta), int(time.time())))
        else:
            db("DELETE FROM saved WHERE kind=? AND id=?", (kind, meta["id"]))
    elif path == "/api/subscribe":
        cid, on = str(body.get("id", "")), bool(body.get("on"))
        if not CHANNEL_RE.match(cid):
            raise HttpError(400, "Chaîne invalide")
        if kv_get("tokens"):
            if on:
                api("subscriptions", {"part": "snippet"}, "POST",
                    {"snippet": {"resourceId": {"kind": "youtube#channel", "channelId": cid}}})
            else:
                for item in api("subscriptions", {"part": "id", "mine": "true", "forChannelId": cid})["items"]:
                    api("subscriptions", {"id": item["id"]}, "DELETE")
        elif on:
            db("INSERT OR REPLACE INTO subs VALUES(?,?)", (cid, str(body.get("name", ""))[:200]))
        else:
            db("DELETE FROM subs WHERE id=?", (cid,))
        forget("subs")
        forget("feed")
    else:
        raise HttpError(404, "Introuvable")
    return {"ok": True}


# ---------------------------------------------------------------- HTTP
def local_host(host):
    name = urllib.parse.urlsplit("//" + host).hostname or ""
    if name == "localhost":
        return True
    try:
        return ipaddress.ip_address(name).is_private
    except ValueError:
        return False


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 60

    def log_message(self, fmt, *args):
        if args and str(args[1:2]) >= "('4":
            print(self.address_string(), fmt % args)

    def send(self, status, body, ctype="application/json", headers=()):
        if not isinstance(body, bytes):
            body = (body if isinstance(body, str) else json.dumps(body)).encode()
        headers = list(headers)
        if len(body) > 1024 and "gzip" in self.headers.get("Accept-Encoding", "") \
                and not ctype.startswith("image/"):
            body = gzip.compress(body, 5)
            headers.append(("Content-Encoding", "gzip"))
        self.send_response(status)
        for k, v in [("Content-Type", ctype), ("Content-Length", str(len(body))), ("Cache-Control", "no-cache"),
                     ("X-Content-Type-Options", "nosniff"), ("Referrer-Policy", "no-referrer")] + headers:
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def redirect(self, url, cookies=()):
        self.send(302, b"", "text/plain", [("Location", url)] + [("Set-Cookie", c) for c in cookies])

    def cookie(self, name, value, age):
        secure = "; Secure" if PUBLIC_URL.startswith("https") else ""
        return f"{name}={value}; Path=/; Max-Age={age}; HttpOnly; SameSite=Lax{secure}"

    def cookies(self):
        return {k: m.value for k, m in SimpleCookie(self.headers.get("Cookie", "")).items()}

    def authorized(self):
        if not OAUTH:  # without sign-in, never serve a public host name
            return local_host(self.headers.get("Host", ""))
        token = self.cookies().get("session", "")
        return bool(db("SELECT 1 FROM sessions WHERE token=? AND expires>?", (token, time.time())))

    def auth(self, path, query):
        if not OAUTH:
            raise HttpError(404, "Connexion Google non configurée")
        redirect_uri = PUBLIC_URL + "/auth/callback"
        if path == "/auth/login":
            state = secrets.token_urlsafe(24)
            params = {"client_id": CLIENT_ID, "redirect_uri": redirect_uri, "response_type": "code",
                      "scope": "openid email https://www.googleapis.com/auth/youtube.force-ssl",
                      "access_type": "offline", "prompt": "consent", "state": state}
            if ALLOWED_EMAIL:
                params["login_hint"] = ALLOWED_EMAIL
            return self.redirect("https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode(params),
                                 [self.cookie("state", state, 600)])
        if not query.get("code") or not secrets.compare_digest(query.get("state", ""), self.cookies().get("state", "-")):
            raise HttpError(400, "Connexion refusée ou expirée")
        data = token_request({"grant_type": "authorization_code", "code": query["code"], "redirect_uri": redirect_uri})
        # The ID token comes straight from Google over TLS, so its payload can be trusted.
        payload = data["id_token"].split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        email = claims.get("email", "").lower()
        owner = ALLOWED_EMAIL or kv_get("owner") or email  # first account wins if none configured
        if not email or not claims.get("email_verified") or email != owner:
            raise HttpError(403, "Ce compte n'est pas autorisé")
        old = kv_get("tokens") or {}
        refresh = data.get("refresh_token") or old.get("refresh")
        if not refresh or "youtube" not in data.get("scope", ""):
            raise HttpError(400, "Accès YouTube non accordé, recommencez en cochant l'autorisation")
        kv_set("owner", email)
        kv_set("tokens", {"refresh": refresh, "access": data["access_token"],
                          "expires": time.time() + data["expires_in"]})
        forget("")
        token = secrets.token_urlsafe(32)
        db("DELETE FROM sessions WHERE expires<?", (time.time(),))
        db("INSERT INTO sessions VALUES(?,?)", (token, int(time.time()) + SESSION_AGE))
        self.redirect("/", [self.cookie("session", token, SESSION_AGE), self.cookie("state", "", 0)])

    def stream(self, vid, format_id):
        m = re.match(r"bytes=(\d+)-(\d*)$", self.headers.get("Range", "bytes=0-"))
        if not m:
            raise HttpError(416, "Plage invalide")
        start = int(m[1])
        end = int(m[2]) if m[2] else start + 4 * 1024 * 1024 - 1  # YouTube throttles large ranges
        with open_stream(vid, format_id, f"bytes={start}-{end}") as res:
            self.send_response(res.status)
            for k in ("Content-Type", "Content-Length", "Content-Range"):
                if res.headers.get(k):
                    self.send_header(k, res.headers[k])
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Cache-Control", "private, max-age=3600")
            self.end_headers()
            try:
                while self.command != "HEAD" and (chunk := res.read(65536)):
                    self.wfile.write(chunk)
            except OSError:
                self.close_connection = True
            if self.command == "HEAD":
                self.close_connection = True

    def static(self, path):
        file = (PUBLIC / (path.lstrip("/") or "index.html")).resolve()
        if not file.is_relative_to(PUBLIC) or not file.is_file():
            raise HttpError(404, "Introuvable")
        ctype = "application/manifest+json" if file.suffix == ".webmanifest" \
            else mimetypes.guess_type(file.name)[0] or "application/octet-stream"
        body = file.read_bytes()
        if file.name == "sw.js":
            body = body.replace(b"__VERSION__", VERSION.encode())
        self.send(200, body, ctype)

    def get(self, path, query):
        if path == "/api/health":
            return self.send(200, {"ok": True, "version": VERSION})
        if path == "/api/me":
            ok = self.authorized()
            google = ok and bool(kv_get("tokens"))
            return self.send(200, {"version": VERSION, "oauth": OAUTH, "authorized": ok, "google": google,
                                   "account": account() if google else None})
        if path.startswith("/auth/"):
            return self.auth(path, query)
        if not path.startswith(("/api/", "/stream/", "/hls/", "/vtt/")):
            return self.static(path)
        if not self.authorized():
            raise HttpError(401, "Connexion requise")
        parts = path.strip("/").split("/")
        if parts[0] in ("stream", "hls", "vtt"):
            if len(parts) != 3 or not ID_RE.match(parts[1]):
                raise HttpError(404, "Introuvable")
            _, vid, name = parts
            if parts[0] == "stream":
                return self.stream(vid, name)
            if parts[0] == "vtt":
                url = subtitle_tracks(info(vid)).get(name.removesuffix(".vtt"))
                if not url:
                    raise HttpError(404, "Sous-titres indisponibles")
                try:  # YouTube rate-limits subtitles: keep them once fetched
                    text = cached(f"vtt:{vid}:{name}", 24 * 3600,
                                  lambda: fetch(url, headers=info(vid).get("http_headers")))
                except urllib.error.HTTPError as e:
                    raise HttpError(502, f"Sous-titres refusés par YouTube ({e.code}), réessayez plus tard")
                return self.send(200, text, "text/vtt; charset=utf-8")
            if name == "master.m3u8":
                height = int(query["h"]) if query.get("h", "").isdigit() else None
                body = master_playlist(vid, height)
            else:
                body = media_playlist(vid, name.removesuffix(".m3u8"))
            return self.send(200, body, "application/vnd.apple.mpegurl")
        arg = query.get("id", "")
        routes = {
            "/api/home": home, "/api/library": library,
            "/api/subscriptions": lambda: {"channels": subscriptions(), "videos": sub_feed()},
            "/api/search": lambda: search(query.get("q", "").strip()[:100] or "tendances"),
        }
        by_video = {"/api/video": video_details, "/api/related": related, "/api/comments": comments}
        if path in routes:
            return self.send(200, routes[path]())
        if path in by_video and ID_RE.match(arg):
            return self.send(200, by_video[path](arg))
        if path == "/api/channel" and CHANNEL_RE.match(arg):
            return self.send(200, channel(arg))
        if path == "/api/playlist" and re.match(r"^[\w-]{2,64}$", arg):
            return self.send(200, playlist(arg))
        raise HttpError(404, "Introuvable")

    def handle_errors(self, fn):
        try:
            fn()
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True
        except HttpError as e:
            self.send(e.status, {"error": str(e)})
        except yt_dlp.utils.DownloadError as e:
            message = re.sub(r"\x1b\[[\d;]*m|^ERROR: ", "", str(e))[:300]
            if "not a bot" in message:
                message = "YouTube bloque ce serveur (vérification anti-robot) : des cookies YouTube valides sont nécessaires."
            self.send(502, {"error": message})
        except Exception as e:
            print(f"error on {self.path}: {e!r}")
            self.send(500, {"error": "Erreur serveur"})

    def do_GET(self):
        url = urllib.parse.urlsplit(self.path)
        self.handle_errors(lambda: self.get(url.path, dict(urllib.parse.parse_qsl(url.query))))

    do_HEAD = do_GET

    def do_POST(self):
        def run():
            length = int(self.headers.get("Content-Length") or 0)
            if length > 65536:
                self.close_connection = True
                raise HttpError(413, "Requête trop grande")
            raw = self.rfile.read(length)
            # Custom header: cross-site forms cannot set it (CSRF protection).
            if self.headers.get("X-App") != "youtoube" or not self.authorized():
                raise HttpError(403, "Refusé")
            if self.path == "/api/logout":
                db("DELETE FROM sessions WHERE token=?", (self.cookies().get("session", ""),))
                return self.send(200, {"ok": True})
            self.send(200, post_action(self.path, json.loads(raw or b"{}")))
        self.handle_errors(run)


if __name__ == "__main__":
    init_db()
    print(f"Youtoube {VERSION} on port {PORT} (Google sign-in: {'on' if OAUTH else 'off'})")
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
