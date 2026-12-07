"""On-demand timestamp frames, cached locally; no complete video download."""
import os
from pathlib import Path
import uuid
import av
import yt_dlp
from filelock import FileLock
from app.services import library


def frame(task_id, seconds):
    uuid.UUID(task_id)
    note=library.get(task_id)
    if not note:
        raise ValueError('笔记尚未保存')
    audio=note.get('audio_meta', {})
    duration=audio.get('duration') or 0
    if seconds<0 or seconds>86400 or (duration and seconds>duration):
        raise ValueError('时间戳超出视频范围')
    folder=Path(os.getenv('NOTE_OUTPUT_DIR','note_results'))/'frames'/task_id
    folder.mkdir(parents=True,exist_ok=True)
    target=folder/f'{seconds}.jpg'
    with FileLock(str(target)+'.lock',timeout=90):
        if target.is_file():return target
        cached=list(folder.glob('source.*'))
        local=str(cached[0]) if cached else audio.get('video_path') or audio.get('file_path')
        source=None
        if local and Path(local).is_file():
            try:
                with av.open(local) as probe:
                    if probe.streams.video:source=local
            except av.error.FFmpegError:pass
        headers={}
        if source is None:
            from app.downloaders.bilibili_downloader import BilibiliDownloader
            from app.downloaders.external_downloader import _write_cookie_file, youtube_ydl_options
            platform = audio.get('platform', 'bilibili')
            downloader=BilibiliDownloader() if platform=='bilibili' else None
            options={'quiet':True,'no_warnings':True,'noplaylist':True,'format':'worstvideo[ext=mp4]/worst[ext=mp4]/worst','socket_timeout':15}
            if platform == 'youtube':
                options.update(youtube_ydl_options())
            temp_cookie = _write_cookie_file(platform) if platform in ('youtube', 'instagram') else None
            if downloader and downloader._cookiefile:
                options['cookiefile']=downloader._cookiefile
            elif temp_cookie:
                options['cookiefile']=temp_cookie
            webpage=(audio.get('raw_info') or {}).get('webpage_url') if platform in ('youtube','instagram') else 'https://www.bilibili.com/video/'+audio['video_id'].replace('_p','?p=')
            try:
                with yt_dlp.YoutubeDL(options) as ydl:
                    info=ydl.extract_info(webpage,download=False)
                if platform=='instagram':
                    options['outtmpl']=str(folder/'source.%(ext)s')
                    with FileLock(str(folder/'source.lock'),timeout=90), yt_dlp.YoutubeDL(options) as ydl:
                        info=ydl.extract_info(webpage,download=True)
                        source=ydl.prepare_filename(info)
                    headers={}
                else:
                    headers=info.get('http_headers',{})
            finally:
                if temp_cookie:
                    try:
                        os.unlink(temp_cookie)
                    except OSError:
                        pass
            if source is None:source=info['url']
        with av.open(source,options={'headers':''.join(f'{k}: {v}\r\n' for k,v in headers.items())} if headers else {},timeout=20) as container:
            stream=container.streams.video[0]
            container.seek(int(seconds/stream.time_base),stream=stream,backward=True)
            chosen=None
            for decoded in container.decode(stream):
                chosen=decoded
                if decoded.time is not None and decoded.time>=seconds:break
            if chosen is None:raise ValueError('未能读取对应画面')
            width=min(960,chosen.width);height=max(2,int(chosen.height*width/chosen.width)//2*2)
            image=chosen.reformat(width=width,height=height,format='yuvj420p')
            encoder=av.CodecContext.create('mjpeg','w');encoder.width=width;encoder.height=height;encoder.pix_fmt='yuvj420p'
            content=b''.join(bytes(p) for p in encoder.encode(image))+b''.join(bytes(p) for p in encoder.encode(None))
            temp=target.with_suffix('.tmp');temp.write_bytes(content);temp.replace(target)
        return target


