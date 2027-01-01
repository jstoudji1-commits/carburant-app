"""API officielles. Aucun corps d'erreur ni URL signée dans les logs."""

import os, time
from urllib.parse import urlparse
import requests
from media import caption

GRAPH = "https://graph.facebook.com/v25.0/"
YT = "https://www.googleapis.com/youtube/v3/"
TT = "https://open.tiktokapis.com/v2/"
env = os.environ


def call(method, url, token=None, **kw):
    headers = kw.pop("headers", {})
    if token:
        headers["Authorization"] = "Bearer " + token
    for delay in (1, 3, None):
        r = requests.request(
            method, url, headers=headers, timeout=40, allow_redirects=False, **kw
        )
        if 200 <= r.status_code < 300:
            data = r.json() if r.content else {}
            if data.get("error", {}).get("code", "ok") != "ok":
                raise ValueError()
            return data
        if (
            method != "GET"
            or not delay
            or r.status_code not in (429, 500, 502, 503, 504)
        ):
            raise RuntimeError()
        wait = max(delay, int(r.headers.get("Retry-After", 0)))
        if wait > 60:
            raise RuntimeError()
        time.sleep(wait)


def auth(net):
    if net == "youtube":
        return call(
            "POST",
            "https://oauth2.googleapis.com/token",
            data=dict(
                client_id=env["YT_CLIENT_ID"],
                client_secret=env["YT_CLIENT_SECRET"],
                refresh_token=env["YT_REFRESH_TOKEN"],
                grant_type="refresh_token",
            ),
        )["access_token"]
    return env[net.upper() + "_TOKEN"]


def facebook(s, path, video, guard):
    guard()
    if video:
        return call(
            "POST",
            GRAPH + env["FB_PAGE"] + "/videos",
            auth("facebook"),
            files={"source": path.read_bytes()},
            data={"description": caption(s, "facebook")},
        )["id"]
    return call(
        "POST",
        GRAPH + env["FB_PAGE"] + "/photos",
        auth("facebook"),
        files={"source": path.read_bytes()},
        data={"message": caption(s, "facebook")},
    )["id"]


def instagram(s, path, video, guard):
    t = auth("instagram")
    base = GRAPH + env["IG_ACCOUNT"] + "/"
    guard()
    container = call(
        "POST",
        base + "media",
        t,
        data=dict(
            media_type="REELS", upload_type="resumable", caption=caption(s, "instagram")
        ),
    )
    url = container["uri"]
    if not url.startswith("https://rupload.facebook.com/"):
        raise ValueError()
    call(
        "POST",
        url,
        headers={
            "Authorization": "OAuth " + t,
            "offset": "0",
            "file_size": str(path.stat().st_size),
            "Content-Type": "application/octet-stream",
        },
        data=path.read_bytes(),
    )
    for _ in range(5):
        time.sleep(60)
        status = call(
            "GET", GRAPH + container["id"], t, params={"fields": "status_code"}
        )["status_code"]
        if status == "FINISHED":
            guard()
            return call(
                "POST", base + "media_publish", t, data={"creation_id": container["id"]}
            )["id"]
        if status != "IN_PROGRESS":
            break
    raise RuntimeError()


def youtube(s, path, video, guard):
    t = auth("youtube")
    meta = {
        "snippet": {
            "title": (s["zone"] + " • " + s["f"] + " • " + s["headline"])[:100],
            "description": caption(s, "youtube")
            .replace("<", "moins de ")
            .replace(">", "plus de "),
            "categoryId": "2",
        },
        "status": {
            "privacyStatus": env["YT_PRIVACY"],
            "selfDeclaredMadeForKids": False,
        },
    }
    r = requests.post(
        "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",
        headers={"Authorization": "Bearer " + t, "X-Upload-Content-Type": "video/mp4"},
        json=meta,
        timeout=30,
        allow_redirects=False,
    )
    url = r.headers["Location"]
    if r.status_code != 200 or not url.startswith("https://www.googleapis.com/"):
        raise ValueError()
    guard()
    return call(
        "PUT", url, t, data=path.read_bytes(), headers={"Content-Type": "video/mp4"}
    )["id"]


def tiktok(s, path, video, guard):
    size = path.stat().st_size
    if size > 64000000:
        raise ValueError()
    guard()
    data = call(
        "POST",
        TT + "post/publish/inbox/video/init/",
        auth("tiktok"),
        json={
            "source_info": {
                "source": "FILE_UPLOAD",
                "video_size": size,
                "chunk_size": size,
                "total_chunk_count": 1,
            }
        },
    )["data"]
    u = data["upload_url"]
    if urlparse(u).scheme != "https" or not urlparse(u).hostname.endswith(
        (".tiktokapis.com", ".tiktok.com")
    ):
        raise ValueError()
    guard()
    call(
        "PUT",
        u,
        data=path.read_bytes(),
        headers={
            "Content-Type": "video/mp4",
            "Content-Range": f"bytes 0-{size-1}/{size}",
        },
    )
    return data["publish_id"]


NETWORKS = {fn.__name__: fn for fn in (facebook, instagram, youtube, tiktok)}


def stats(net, id):
    t = auth(net)
    if net == "youtube":
        return call("GET", YT + "videos", t, params=dict(part="statistics", id=id))[
            "items"
        ][0]["statistics"]
    if net == "tiktok":
        return {
            "état": call(
                "POST", TT + "post/publish/status/fetch/", t, json={"publish_id": id}
            )["data"]["status"]
        }
    fields = (
        "like_count,comments_count"
        if net == "instagram"
        else "likes.limit(0).summary(true),comments.limit(0).summary(true)"
    )
    data = call("GET", GRAPH + id, t, params=dict(fields=fields))
    return {
        k: v["summary"]["total_count"] if isinstance(v, dict) else v
        for k, v in data.items()
        if k != "id"
    }
