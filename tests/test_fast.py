import os
from unittest import TestCase
from unittest.mock import patch
os.environ.setdefault("API_ID", "1")
from fast_delivery import FORMAT, Recent
from yt_dlp import YoutubeDL


class FastTests(TestCase):
    def test_chat_scoped_expiry(self):
        recent = Recent(capacity=1, ttl=10)
        url = 'https://www.instagram.com/reel/test/'
        key = recent.key(1,2,url)
        with patch("fast_delivery.monotonic", return_value=1):
            recent.put(key,"telegram-id","title")
            self.assertEqual(recent.get(key),("telegram-id","title"))
            self.assertIsNone(recent.get(recent.key(1,3,url)))
            self.assertIsNone(recent.get(recent.key(2,2,url)))
        with patch("fast_delivery.monotonic", return_value=12):
            self.assertIsNone(recent.get(key))

    def test_prefer_combined_and_support_dash(self):
        def fmt(i,v,a,w,ext):
            return dict(format_id=i,vcodec=v,acodec=a,width=w,ext=ext,url=f"https://example.org/{i}.{ext}",protocol="https")
        video = fmt("dash-v","vp9","none",1080,"mp4")
        audio = fmt("dash-a","none","mp4a",0,"m4a")
        muxed = fmt("mux","avc1","mp4a",720,"mp4")
        with YoutubeDL({"quiet": True}) as ydl:
            select = ydl.build_format_selector(FORMAT)
            def pick(items):
                return next(iter(select(dict(formats=items,incomplete_formats=False,has_merged_format=True))))
            self.assertEqual(pick([audio,muxed,video])["format_id"],"mux")
            self.assertEqual(len(pick([audio,video])["requested_formats"]),2)
