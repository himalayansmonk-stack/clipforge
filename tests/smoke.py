"""Real local HTTP + FFmpeg integration check. No external requests or copyrighted assets."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from unittest.mock import patch
import shutil
import array
import math
import copy
from http.server import SimpleHTTPRequestHandler
from functools import partial

ROOT = Path(__file__).resolve().parents[1]
test_root = Path(os.environ.get('CLIPFORGE_TEST_DIR', str(Path(tempfile.gettempdir()) / 'clipforge-smoke')))
test_root.mkdir(parents=True, exist_ok=True)
os.environ['CLIPFORGE_DATA'] = str(test_root / 'projects')
sys.path.insert(0, str(ROOT))
import server
server.initialize(inline=True)
from yt_dlp import YoutubeDL as RealYoutubeDL

server.os.environ.pop('OPENAI_API_KEY', None)
httpd = server.ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
base = f'http://127.0.0.1:{httpd.server_address[1]}'
threading.Thread(target=httpd.serve_forever, daemon=True).start()


class FixtureHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


fixture_httpd = server.ThreadingHTTPServer(('127.0.0.1', 0), partial(FixtureHandler, directory=str(test_root)))
fixture_base = f'http://127.0.0.1:{fixture_httpd.server_address[1]}'
threading.Thread(target=fixture_httpd.serve_forever, daemon=True).start()


def request(path, data=None, raw=False, headers=None):
    headers = headers or {}
    if data is not None and not raw:
        data = json.dumps(data).encode()
        headers['Content-Type'] = 'application/json'
    with urllib.request.urlopen(urllib.request.Request(base + path, data=data, headers=headers), timeout=60) as response:
        return json.load(response)


def complete(job):
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        result = request('/api/jobs/' + job['job_id'])
        if result['state'] == 'error':
            raise AssertionError(result)
        if result['state'] == 'done':
            return result['result']
        time.sleep(.2)
    raise AssertionError('Job timed out')


def must_reject(path, data, code=400):
    try:
        request(path, data)
        raise AssertionError('Request should have been rejected: ' + path)
    except urllib.error.HTTPError as exc:
        assert exc.code == code, exc


def audio_rms(path, start=0, duration=2):
    pcm = server.run(['ffmpeg', '-v', 'error', '-ss', str(start), '-i', str(path),
        '-t', str(duration), '-map', '0:a:0', '-ac', '1', '-ar', '8000', '-f', 'f32le', 'pipe:1'])
    samples = array.array('f', pcm)
    assert len(samples) >= duration * 7900, 'Audio is shorter than the requested clip'
    return math.sqrt(sum(s * s for s in samples) / len(samples))


try:
    assert request('/api/status')['ffmpeg']
    assert not request('/api/status')['ai']
    silent = test_root / 'silent.mp4'
    noisy = test_root / 'noisy.mp4'
    server.run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i',
                'testsrc2=duration=12:size=320x180:rate=12', '-an', '-c:v', 'libx264',
                '-preset', 'ultrafast', '-pix_fmt', 'yuv420p', str(silent)])
    server.run(['ffmpeg', '-y', '-v', 'error', '-i', str(silent), '-f', 'lavfi', '-i',
                'anoisesrc=duration=12:sample_rate=16000:amplitude=0.03', '-map', '0:v:0',
                '-map', '1:a:0', '-c:v', 'copy', '-c:a', 'aac', '-shortest', str(noisy)])
    for filename in (silent, noisy):
        p = request('/api/projects', {'title': filename.name})
        pid = p['id']
        p = request(f'/api/projects/{pid}/upload', filename.read_bytes(), raw=True,
                    headers={'Content-Type':'application/octet-stream', 'X-Filename':filename.name})
        assert p['media']['has_audio'] == (filename == noisy)
        p = complete(request(f'/api/projects/{pid}/analyze', {'length':15, 'count':3, 'ai':False}))
        assert len(p['clips']) == 1 and p['mode'] == 'activity', p
        for canvas, dimensions in [('landscape', (1280,720)), ('vertical_crop',(1080,1920)), ('vertical',(1080,1920)), ('square',(1080,1080))]:
            output = complete(request(f'/api/projects/{pid}/export', {'start':1.5,'end':4.5,'format':canvas}))
            path = server.DATA / pid / output['filename']
            info = server.probe(path)
            assert (info['width'], info['height']) == dimensions, info
            assert 2.8 <= info['duration'] <= 3.3, info
            assert info['has_audio'] == (filename == noisy), info
            if canvas in ('vertical', 'vertical_crop'):
                edge = server.run(['ffmpeg', '-v', 'error', '-ss', '1', '-i', str(path),
                    '-vf', 'crop=iw:16:0:0,scale=32:1', '-frames:v', '1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', 'pipe:1'])
                spread = max(edge) - min(edge)
                assert (spread > 30) if canvas == 'vertical_crop' else (spread < 10), (canvas, spread)
            print(f'PASS {filename.name}: {canvas} export {info["duration"]}s {dimensions}')
        source_url = f'/media/{pid}/{p["source_file"]}'
        with urllib.request.urlopen(urllib.request.Request(base + source_url, headers={'Range':'bytes=0-99'})) as response:
            assert response.status == 206
            assert len(response.read()) == 100
            assert response.headers['Content-Range'].startswith('bytes 0-99/')
        with urllib.request.urlopen(urllib.request.Request(base + source_url, headers={'Range':'bytes=-50'})) as response:
            assert response.status == 206 and len(response.read()) == 50
        must_reject(f'/api/projects/{pid}/analyze', {'ai':True})
        must_reject(f'/api/projects/{pid}/export', {'start':-1, 'end':4})
        # Persisted metadata is readable independently of the job table.
        assert server.read_project(pid)['clips'][0]['id'] == p['clips'][0]['id']
    must_reject('/api/projects', {'url':'https://example.com/watch?v=abcdefghijk'})
    linked = request('/api/projects', {'url':'https://youtu.be/abcdefghijk'})
    assert linked['youtube_id'] == 'abcdefghijk' and not linked['media']
    try:
        complete(request(f'/api/projects/{linked["id"]}/analyze', {'length':30}))
        raise AssertionError('Analysis without a source should fail')
    except AssertionError as exc:
        assert 'Upload the original' in str(exc)

    # Only YouTube metadata lookup is mocked. The real yt-dlp selector and downloader
    # retrieve separate synthetic tracks over local HTTP; FFmpeg really merges them.
    # No external video, music or AI provider is contacted.
    source_audio = test_root / 'audio.m4a'
    # Three distinct noise levels make an incorrect trim offset detectable.
    server.run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i',
        'anoisesrc=duration=12:sample_rate=16000:amplitude=0.05', '-af',
        "volume='if(lt(t,3),0.05,if(lt(t,6),0.3,1))':eval=frame", '-c:a', 'aac', str(source_audio)])
    fixture = dict(id='abcdefghijk', title='Synthetic YouTube fixture', duration=12,
        is_live=False, extractor='youtube', extractor_key='Youtube',
        webpage_url='https://www.youtube.com/watch?v=abcdefghijk', formats=[
            dict(format_id='fixture-video', url=fixture_base + '/silent.mp4', ext='mp4',
                 protocol='https', vcodec='avc1.42c01e', acodec='none', width=320, height=180,
                 filesize=silent.stat().st_size),
            dict(format_id='fixture-audio', url=fixture_base + '/audio.m4a', ext='m4a',
                 protocol='https', vcodec='none', acodec='mp4a.40.2', abr=128,
                 filesize=source_audio.stat().st_size)])

    with patch.object(RealYoutubeDL, 'extract_info', side_effect=lambda *a, **k: copy.deepcopy(fixture)):
        imported = complete(request(f'/api/projects/{linked["id"]}/import', {'start':1.5,'minutes':5,'length':15,'count':3}))
    assert imported['media'] and imported['clips'] and imported['source_kind'] == 'youtube'
    assert imported['media']['has_audio'] and imported['original_duration'] == 12
    assert imported['audio_source'] == 'original' and imported['import_version'] == 4
    assert 10.3 <= imported['media']['duration'] <= 10.8
    assert not imported.get('import_error')
    imported_path = server.source_path(imported)
    for output_time in (.5, 2.5, 5.5):
        assert .65 < audio_rms(imported_path, output_time, .4) / audio_rms(source_audio, output_time + 1.5, .4) < 1.4
    candidate = imported['clips'][0]
    saved = request(f'/api/projects/{imported["id"]}/clips/{candidate["id"]}',
        {'start':1,'end':4,'format':'landscape','expected_revision':0})
    export_job = request(f'/api/projects/{imported["id"]}/export', {'revision_id':saved['id']})
    request(f'/api/projects/{imported["id"]}/clips/{candidate["id"]}',
        {'start':2,'end':5,'format':'square','expected_revision':1})
    output = complete(export_job)
    output_path = server.DATA / imported['id'] / output['filename']
    assert server.probe(output_path)['has_audio']
    for output_time in (.1, 1.5):
        assert .65 < audio_rms(output_path, output_time, .25) / audio_rms(source_audio, output_time + 2.5, .25) < 1.4
    reopened = request(f'/api/projects/{imported["id"]}')
    assert reopened['clips'][0]['start'] == 2 and reopened['clips'][0]['format'] == 'square'
    assert reopened['exports'][0]['recipe']['start'] == 1 and reopened['exports'][0]['revision_id'] == saved['id']
    print('PASS paste-link import downloads and merges separate source tracks; trimmed export retains audible source audio')

    # Upgrade a real silent legacy section using only the original audio track.
    legacy = request('/api/projects', {'url':'https://youtu.be/abcdefghijk'})
    legacy_path = server.DATA / legacy['id'] / 'source.mp4'
    server.run(['ffmpeg', '-y', '-v', 'error', '-ss', '1.5', '-i', str(silent), '-t', '6',
                '-an', '-c:v', 'libx264', '-preset', 'ultrafast', str(legacy_path)])
    legacy.update(media=server.probe(legacy_path), source_kind='youtube', import_start=1.5)
    server.save_project(legacy)
    server.REPO.adopt_source(legacy['id'], 'source.mp4', legacy['media'], 'legacy', 1.5)
    old_analysis = complete(request(f'/api/projects/{legacy["id"]}/analyze', {'length':15,'count':1}))
    old_clip = old_analysis['clips'][0]
    request(f'/api/projects/{legacy["id"]}/clips/{old_clip["id"]}',
        {'start':1,'end':4,'format':'square','expected_revision':0})
    original_bytes = legacy_path.read_bytes()
    legacy_handle = legacy_path.open('rb')
    with patch.object(RealYoutubeDL, 'extract_info', side_effect=lambda *a, **k: copy.deepcopy(fixture)):
        restored = complete(request(f'/api/projects/{legacy["id"]}/import', {'length':15,'count':3}))
    assert restored['media']['has_audio'] and restored['clips']
    assert restored['media_revision'] and restored['import_start'] == 1.5
    kept_edit = next(c for c in restored['clips'] if c['id'] == old_clip['id'])
    assert kept_edit['revision'] == 2 and kept_edit['start'] == 1 and kept_edit['format'] == 'square'
    assert kept_edit['source_file'] == restored['source_file']
    assert legacy_path.read_bytes() == original_bytes and legacy_handle.read(100) == original_bytes[:100]
    legacy_handle.close()
    legacy_path = server.source_path(restored)
    for output_time in (.5, 2.5, 5):
        assert .65 < audio_rms(legacy_path, output_time, .4) / audio_rms(source_audio, output_time + 1.5, .4) < 1.4
    print('PASS earlier silent project restores source audio at its original section offset without another video download')

    # A crash after source publication retries analysis without another acquisition.
    recovery = request('/api/projects', {'url':'https://youtu.be/abcdefghijk'})
    with patch.object(RealYoutubeDL, 'extract_info', side_effect=lambda *a, **k: copy.deepcopy(fixture)), \
         patch.object(server, 'measure_activity', side_effect=ValueError('Injected analysis interruption')):
        interrupted_job = request(f'/api/projects/{recovery["id"]}/import', {'start':1.5,'minutes':5,'length':15,'count':1})
        try:
            complete(interrupted_job)
            raise AssertionError('Expected injected interruption')
        except AssertionError as exc:
            assert 'Injected analysis interruption' in str(exc)
    assert request('/api/jobs/' + interrupted_job['job_id'])['checkpoint']['prepared']
    with patch('yt_dlp.YoutubeDL', side_effect=AssertionError('Retry must not download source again')):
        request('/api/jobs/' + interrupted_job['job_id'] + '/retry', {})
        recovered = complete(interrupted_job)
    assert recovered['media']['has_audio'] and recovered['clips']
    print('PASS analysis retry reuses the validated source checkpoint without another download')

    short_audio = test_root / 'incomplete-audio.mp4'
    server.run(['ffmpeg', '-y', '-v', 'error', '-i', str(silent), '-f', 'lavfi', '-i',
        'anoisesrc=duration=2:sample_rate=16000:amplitude=0.1', '-c:v', 'copy', '-c:a', 'aac', str(short_audio)])
    try:
        server.verify_media(short_audio, 12, True)
        raise AssertionError('Incomplete audio coverage was accepted')
    except ValueError as exc:
        assert 'incomplete' in str(exc)
    print('PASS an output with an audio stream covering only part of the video is rejected')

    # A video-only source must never be reported as a successful audio import.
    class SilentDownloader:
        def __init__(self, params):
            self.params = params
            assert 'bestaudio' in params['format']
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def extract_info(self, *args, **kwargs):
            return dict(id='abcdefghijk', title='Missing audio fixture', duration=12, is_live=False)
        def process_ie_result(self, *args, **kwargs):
            template = self.params['outtmpl']
            template = template['default'] if isinstance(template, dict) else template
            shutil.copyfile(silent, template.replace('%(ext)s', 'mp4'))
    missing = request('/api/projects', {'url':'https://youtu.be/abcdefghijk'})
    with patch('yt_dlp.YoutubeDL', SilentDownloader):
        try:
            complete(request(f'/api/projects/{missing["id"]}/import', {'length':15}))
            raise AssertionError('Missing source audio was accepted')
        except AssertionError as exc:
            assert 'no source audio' in str(exc)
    failed = request(f'/api/projects/{missing["id"]}')
    assert not failed['media'] and 'no source audio' in failed['import_error']
    print('PASS a missing audio track fails visibly instead of silently creating an audio-free result')
    must_reject(f'/api/projects/{linked["id"]}/import', {'start':-1,'minutes':5})
    must_reject(f'/api/projects/{linked["id"]}/import', {'start':0,'minutes':17})
    try:
        request('/api/projects', {}, headers={'Origin':'https://foreign.example'})
        raise AssertionError('Foreign origin accepted')
    except urllib.error.HTTPError as exc:
        assert exc.code == 403
    print('PASS upload, audio scan, motion scan, bounded trimming, all canvases, persisted projects, byte ranges, invalid URLs/trims and origin rejection')
    print('SMOKE OUTPUT:', test_root)
finally:
    httpd.shutdown()
    fixture_httpd.shutdown()
    server.POOL.shutdown(wait=True)
