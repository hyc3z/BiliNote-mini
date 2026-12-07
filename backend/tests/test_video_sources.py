import os
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock
from app.utils.video_source import detect
from app.downloaders.external_downloader import ExternalDownloader, _write_cookie_file, youtube_ydl_options
from app.routers.note import VideoRequest
class Sources(unittest.TestCase):
    def test_supported_sources(self):
        for url,platform in [('https://youtu.be/BaW_jenozKc','youtube'),('https://www.youtube.com/watch?v=BaW_jenozKc','youtube'),('https://www.instagram.com/reel/ABC123/','instagram'),('BV1WHHy6pEqe','bilibili')]:
            self.assertEqual(detect(url),platform)
            request=VideoRequest(video_url=url,platform='bilibili',quality='medium',model_name='test',provider_id='1')
            self.assertEqual(request.platform,platform)
    def test_reject_fake_hosts_and_profiles(self):
        for url in ['https://youtube.com.evil.com/watch?v=x','http://localhost/watch?v=x','https://www.instagram.com/person/']:
            with self.assertRaises(ValueError):detect(url)
    def test_metadata_preserves_source_platform_without_downloading(self):
        url='https://youtu.be/BaW_jenozKc'
        with patch('app.downloaders.external_downloader.yt_dlp.YoutubeDL') as cls:
            ydl=cls.return_value.__enter__.return_value
            ydl.extract_info.return_value={'id':'BaW_jenozKc','title':'test','duration':10}
            result=ExternalDownloader().download(url,skip_download=True)
            ydl.extract_info.assert_called_once_with(url,download=False)
            self.assertEqual(result.platform,'youtube');self.assertEqual(result.raw_info['webpage_url'],url)
    def test_reject_live_stream(self):
        with patch('app.downloaders.external_downloader.yt_dlp.YoutubeDL') as cls:
            cls.return_value.__enter__.return_value.extract_info.return_value={'id':'x','is_live':True}
            with self.assertRaises(ValueError):ExternalDownloader().download('https://youtu.be/x',skip_download=True)
    def test_youtube_ydl_options_uses_available_js_runtimes_and_ejs_fallback(self):
        with patch('app.downloaders.external_downloader._find_deno_executable', return_value='C:/venv/Scripts/deno.exe'), \
             patch('app.downloaders.external_downloader.shutil.which', side_effect=lambda b: 'C:/node/node.exe' if b == 'node' else None), \
             patch('app.downloaders.external_downloader.importlib.util.find_spec', return_value=object()):
            opts = youtube_ydl_options()
            self.assertEqual(opts['js_runtimes'], {'deno': {'path': 'C:/venv/Scripts/deno.exe'}, 'node': {'path': 'C:/node/node.exe'}})
            self.assertNotIn('remote_components', opts)
        with patch('app.downloaders.external_downloader._find_deno_executable', return_value=None), \
             patch('app.downloaders.external_downloader.shutil.which', side_effect=lambda b: '/usr/bin/node' if b == 'node' else None), \
             patch('app.downloaders.external_downloader.importlib.util.find_spec', return_value=None):
            opts = youtube_ydl_options()
            self.assertEqual(opts['js_runtimes'], {'node': {'path': '/usr/bin/node'}})
            self.assertEqual(opts['remote_components'], ['ejs:github'])
    def test_youtube_options_applied_only_to_youtube(self):
        with patch('app.downloaders.external_downloader.youtube_ydl_options', return_value={'js_runtimes': {'deno': {'path': 'deno.exe'}}}), \
             patch('app.downloaders.external_downloader._write_cookie_file', return_value=None), \
             patch('app.downloaders.external_downloader.yt_dlp.YoutubeDL') as cls:
            ydl = cls.return_value.__enter__.return_value
            ydl.extract_info.return_value = {'id': 'BaW_jenozKc', 'title': 'test', 'duration': 10}
            ExternalDownloader().download('https://youtu.be/BaW_jenozKc', skip_download=True)
            yt_opts = cls.call_args.args[0]
            self.assertEqual(yt_opts.get('js_runtimes'), {'deno': {'path': 'deno.exe'}})
            ExternalDownloader().download('https://www.instagram.com/reel/ABC123/', skip_download=True)
            ig_opts = cls.call_args.args[0]
            self.assertNotIn('js_runtimes', ig_opts)
    def test_write_cookie_file_handles_compact_semicolons(self):
        with patch('app.downloaders.external_downloader.CookieConfigManager') as mgr:
            mgr.return_value.get.return_value = 'SID=abc;HSID=def; SSID=ghi'
            path = _write_cookie_file('youtube')
            self.assertIsNotNone(path)
            try:
                content = Path(path).read_text(encoding='utf-8')
                self.assertIn('.youtube.com\tTRUE\t/\tFALSE\t0\tSID\tabc\n', content)
                self.assertIn('.youtube.com\tTRUE\t/\tFALSE\t0\tHSID\tdef\n', content)
                self.assertIn('.youtube.com\tTRUE\t/\tFALSE\t0\tSSID\tghi\n', content)
            finally:
                os.unlink(path)
