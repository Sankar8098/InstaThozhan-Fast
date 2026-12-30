"""Public Instagram embed reader and local media verification for Insta Thozhan."""
import asyncio
import json
import re
from pathlib import Path
from urllib.parse import urlsplit

import fast_delivery
import ig_public
import instagram
import config


class EmbedUnavailable(Exception):
    """Instagram explicitly withheld playback from this embed."""


def _best_video_url(item):
    """Extract a playable video URL from direct URL, video_versions, or DASH."""
    if not isinstance(item, dict):
        return None

    if item.get("video_url"):
        return item["video_url"]

    versions = item.get("video_versions") or []
    valid = [v for v in versions if isinstance(v, dict) and v.get("url")]
    if valid:
        valid.sort(
            key=lambda v: (v.get("width") or 0) * (v.get("height") or 0),
            reverse=True,
        )
        return valid[0]["url"]

    dash = (item.get("dash_info") or {}).get("video_dash_manifest")
    if dash:
        matches = re.findall(
            r'<Representation[^>]*bandwidth="(\d+)"[^>]*>.*?<BaseURL>(.*?)</BaseURL>',
            dash,
            re.DOTALL,
        )
        if matches:
            matches.sort(key=lambda x: int(x[0]), reverse=True)
            return matches[0][1]

    for media in item.get("carousel_media") or []:
        url = _best_video_url(media)
        if url:
            return url

    return None


def _iter_media_nodes(data, shortcode):
    """Yield candidate media dicts matching shortcode from any nested structure."""
    stack = [data]
    while stack:
        obj = stack.pop()
        if isinstance(obj, dict):
            for key in ("shortcode_media", "media"):
                node = obj.get(key)
                if isinstance(node, dict) and (
                    (node.get("shortcode") or node.get("code") or shortcode) == shortcode
                ):
                    yield node

            if isinstance(obj.get("items"), list):
                for node in obj["items"]:
                    if isinstance(node, dict) and (
                        (node.get("code") or node.get("shortcode") or shortcode) == shortcode
                    ):
                        yield node

            if (obj.get("shortcode") == shortcode or obj.get("code") == shortcode) and any(
                k in obj for k in ("video_url", "video_versions", "dash_info", "is_video")
            ):
                yield obj

            stack.extend(obj.values())
        elif isinstance(obj, list):
            stack.extend(obj)


def parse_embed(html, shortcode):
    decoder = json.JSONDecoder()
    found_blocked = False
    found_video = False

    for match in re.finditer(r'"contextJSON"\s*:\s*', html):
        try:
            encoded, _ = decoder.raw_decode(html, match.end())
            data = json.loads(encoded) if isinstance(encoded, str) else encoded
            if not isinstance(data, dict):
                continue

            context = data.get("context") or {}
            if (
                context.get("shortcode") not in (None, shortcode)
                or context.get("copyright_blocked") is True
            ):
                if context.get("copyright_blocked") is True:
                    found_blocked = True
                continue

            for item in _iter_media_nodes(data, shortcode):
                if item.get("copyright_blocked") is True:
                    found_blocked = True
                    continue

                url = _best_video_url(item)
                if item.get("is_video") and url:
                    item = dict(item)
                    item["video_url"] = url
                    found_video = True
                    return item

                if item.get("is_video") or item.get("video_versions") or item.get("dash_info"):
                    found_blocked = True

        except (ValueError, TypeError, AttributeError):
            continue

    # Fallback regex in raw HTML when contextJSON didn't yield it
    if not found_video:
        m = re.search(
            r'"video_url"\s*:\s*"((?:\\.|[^"\\])*)"',
            html,
        )
        if m:
            try:
                raw = json.loads(f'"{m.group(1)}"')
            except Exception:
                raw = m.group(1).replace("\\/", "/").replace("\\u0026", "&")
            return {"shortcode": shortcode, "is_video": True, "video_url": raw}

    if found_blocked:
        raise EmbedUnavailable()

    return None


async def read_embed(client, code):
    for path in (
        f"https://www.instagram.com/p/{code}/embed/captioned/",
        f"https://www.instagram.com/reel/{code}/embed/captioned/",
    ):
        async with client.get(
            path,
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=10,
            allow_redirects=False,
        ) as response:
            if response.status != 200:
                continue
            body = bytearray()
            async for chunk in response.content.iter_chunked(65536):
                body.extend(chunk)
                if len(body) > 4 * 1024 * 1024:
                    break
            node = parse_embed(body.decode("utf8", "replace"), code)
            if node:
                return node
    return None


async def verified(path):
    """Require a decodable video and at least one audio frame, not just a file extension."""
    code, _, _ = await instagram._run(
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-protocol_whitelist", "file,pipe",
        "-i", str(path), "-map", "0:v:0", "-map", "0:a:0", "-t", "2",
        "-abort_on", "empty_output_stream", "-f", "null", "-", timeout=25,
    )
    return code == 0


async def download(url, folder, progress=None, *, allow_silent=False):
    if "/share/" in url:
        url = await asyncio.to_thread(instagram._resolve_share, url)
    match = re.fullmatch(r"/(?:[\w.]+/)?reels?/([\w-]+)/?", urlsplit(url).path)
    if not match or allow_silent:
        return await instagram.download(url, folder, progress, allow_silent=allow_silent)

    code = match[1]
    media = folder / "media"
    media.mkdir(exist_ok=True)
    try:
        async with ig_public.session() as client:
            node = await read_embed(client, code)
            if node:
                path = media / "reel.mp4"
                await ig_public.save(
                    client, node["video_url"], path, config.MAX_FILE_SIZE,
                    progress, "📥 ரீலைப் பதிவிறக்குகிறேன்",
                )
                if await verified(path):
                    edges = (node.get("edge_media_to_caption") or {}).get("edges") or []
                    meta = {
                        "username": (node.get("owner") or {}).get("username"),
                        "description": edges[0]["node"].get("text") if edges else "",
                        "likes": (node.get("edge_liked_by") or {}).get("count"),
                        "comments": (node.get("edge_media_to_comment") or {}).get("count"),
                    }
                    (media / "post.json").write_text(json.dumps(meta), encoding="utf8")
                    print("Reel: embedded MP4 audio and video decoded")
                    return [path]
    except EmbedUnavailable:
        raise instagram.DownloadError(
            "இந்த ரீலின் வெளிப்புறப் பிளேபேக்கை Instagram பதிப்புரிமை காரணமாகக் கட்டுப்படுத்தியுள்ளது. "
            "அசல் வீடியோ உங்களிடம் இருந்தால் தனிப்பட்ட அரட்டையில் /fix பயன்படுத்துங்கள். "
            "தனி ஆடியோ இருந்தால் /merge பயன்படுத்துங்கள்."
        ) from None
    except Exception as exc:
        print(f"Embed unavailable: {type(exc).__name__}")

    direct = await fast_delivery.combined(url, media, progress)
    if direct and await verified(direct):
        print("Fast MP4: decoded audio and video")
        return [direct]
    files = await instagram.download(url, folder, progress)
    if len(files) == 1 and files[0].suffix.lower() in instagram.VIDEO_EXT:
        if not await verified(files[0]):
            raise instagram.DownloadError(
                "வீடியோ அல்லது ஆடியோவை இயக்க முடியவில்லை. அசல் கோப்புடன் /fix பயன்படுத்துங்கள்."
            )
    return files


async def prepare_upload(video: Path, audio: Path | None, output: Path):
    """Convert an explicitly supplied local file or pair. Never use remote inputs."""
    limits = [
        "-protocol_whitelist", "file,pipe", "-format_whitelist",
        "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,mp3,aac,wav,ogg,flac",
    ]
    args = ["ffmpeg", "-nostdin", "-v", "error", "-y", *limits, "-i", str(video)]
    if audio:
        args.extend([*limits, "-i", str(audio)])
    args += [
        "-map", "0:v:0", "-map", "1:a:0" if audio else "0:a:0",
        "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", "-map_metadata", "-1",
    ]
    if audio:
        args += ["-af", "apad", "-shortest"]
    _, codec, _ = await instagram._run(
        "ffprobe", "-v", "error", *limits, "-select_streams", "v:0",
        "-show_entries", "stream=codec_name", "-of", "csv=p=0", str(video), timeout=20,
    )
    options_list = [
        ["-c:v", "libx264", "-threads", "2", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p"]
    ]
    if codec.strip() == "h264":
        options_list.insert(0, ["-c:v", "copy"])
    for options in options_list:
        code, _, err = await instagram._run(*args, *options, str(output), timeout=240)
        if code == 0 and await verified(output):
            return
        if "matches no streams" in err:
            break
    raise instagram.DownloadError(
        "வீடியோவும் ஆடியோவும் தேவை. தனி ஆடியோவைச் சேர்க்க /merge பயன்படுத்துங்கள்."
    )
