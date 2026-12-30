"""Short-lived, chat-scoped Telegram references and a one-pass MP4 path."""
import asyncio
from collections import OrderedDict
from pathlib import Path
import re
import sys
from time import monotonic
from urllib.parse import urlsplit

import config
import instagram

# 'b' means a combined stream. Metadata can be incomplete; decode before delivery.
FORMAT = (
    "b[ext=mp4][vcodec^=avc][acodec^=mp4a][width<=1080]/"
    "b[ext=mp4][width<=720]/b[ext=mp4][format_id!^=dash-]/"
    "bv[ext=mp4][vcodec^=avc]+ba[ext=m4a]/bv+ba/b"
)


class Recent:
    def __init__(self, capacity=256, ttl=900):
        self.capacity = capacity
        self.ttl = ttl
        self.items = OrderedDict()

    def key(self, chat_id, user_id, url):
        path = urlsplit(url).path.rstrip("/")
        if re.fullmatch(r"/(?:[\w.]+/)?reels?/[\w-]+", path) or path.startswith("/share/"):
            return chat_id, user_id, path

    def put(self, key, file_id, caption):
        if not key or not file_id:
            return
        self.items[key] = (monotonic()+self.ttl, file_id, caption)
        self.items.move_to_end(key)
        while len(self.items) > self.capacity:
            self.items.popitem(last=False)

    def get(self, key):
        item = self.items.get(key)
        if item and item[0] > monotonic():
            return item[1:]
        self.items.pop(key, None)
        return None


recent = Recent()


async def combined(url, media, progress):
    async def report(line):
        if progress:
            fields = line.split("|")
            if len(fields) == 3:
                await progress("📥 ரீலைப் பதிவிறக்குகிறேன்", *map(instagram._number, fields[1:]))

    # Single extraction, no user configuration, no thumbnail or playlist downloads.
    cmd = [sys.executable, "-m", "yt_dlp", "--ignore-config", "--no-playlist",
           "--socket-timeout", "10", "--retries", "1", "--fragment-retries", "1",
           "--max-filesize", str(config.MAX_FILE_SIZE), "--newline",
           "--progress-template", "download:PROG|%(progress.downloaded_bytes)s|%(progress.total_bytes,progress.total_bytes_estimate)s",
           "--write-info-json", "--merge-output-format", "mp4", "-f", FORMAT,
           "-o", str(media / "fast.%(ext)s"), url]
    try:
        code, _, err = await instagram._run(*cmd, timeout=min(90,config.DOWNLOAD_TIMEOUT), on_line=report)
    except asyncio.TimeoutError:
        return None
    path = media / "fast.mp4"
    if code or not path.is_file():
        print("Fast MP4:", instagram._failure_reason(err))
        return None
    return path
