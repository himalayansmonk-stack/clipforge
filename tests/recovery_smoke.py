"""Exercise the actual server/worker processes using only synthetic video and noise."""
import array
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import server


def wait_for(fn, timeout=90):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = fn()
        if result:
            return result
        time.sleep(.08)
    raise AssertionError('Timed out waiting for condition')


with tempfile.TemporaryDirectory(prefix='clipforge-recovery-') as temp:
    data = Path(temp) / 'projects'
    fixture = Path(temp) / 'fixture.mp4'
    server.run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=size=320x180:rate=15:duration=60',
        '-f', 'lavfi', '-i', 'anoisesrc=duration=60:sample_rate=16000:amplitude=0.1',
        '-c:v', 'libx264', '-preset', 'ultrafast', '-c:a', 'aac', '-shortest', str(fixture)])
    sock = socket.socket()
    sock.bind(('127.0.0.1', 0))
    port = sock.getsockname()[1]
    sock.close()
    base = f'http://127.0.0.1:{port}'
    env = dict(os.environ, CLIPFORGE_DATA=str(data), PORT=str(port))
    process = None
    log = (Path(temp) / 'server.log').open('wb')

    def request(path, body=None, raw=False):
        headers = {}
        if body is not None:
            if not raw:
                body = json.dumps(body).encode()
                headers['Content-Type'] = 'application/json'
            else:
                headers['Content-Type'] = 'application/octet-stream'
        try:
            with urllib.request.urlopen(urllib.request.Request(base + path, data=body, headers=headers), timeout=30) as response:
                return json.load(response)
        except urllib.error.HTTPError as exc:
            raise AssertionError(exc.read().decode()) from exc

    def start():
        global process
        process = subprocess.Popen([sys.executable, '-B', str(ROOT / 'server.py')], cwd=ROOT,
            env=env, stdout=log, stderr=log, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        def ready():
            if process.poll() is not None:
                raise AssertionError('Server exited on startup')
            try:
                return request('/api/status')
            except (OSError, urllib.error.URLError):
                return False
        wait_for(ready)

    def finish(jid):
        def done():
            j = request('/api/jobs/' + jid)
            if j['state'] in ('error', 'interrupted', 'cancelled'):
                raise AssertionError(j)
            return j if j['state'] == 'done' else None
        return wait_for(done)

    def running(jid):
        def active():
            j = request('/api/jobs/' + jid)
            assert j['state'] in ('queued', 'working'), j
            return j if j.get('worker_pid') else None
        return wait_for(active)

    try:
        start()
        p = request('/api/projects', {'title':'Recovery fixture'})
        pid = p['id']
        p = request('/api/projects/' + pid + '/upload', fixture.read_bytes(), raw=True)
        original_path = data / pid / p['source_file']
        original_bytes = original_path.read_bytes()
        analysis = finish(request('/api/projects/' + pid + '/analyze', {'length':60, 'count':1})['job_id'])
        p = request('/api/projects/' + pid)
        clip = p['clips'][0]
        saved = request('/api/projects/' + pid + '/clips/' + clip['id'],
            {'start':0, 'end':59, 'format':'vertical', 'expected_revision':0})
        jid = request('/api/projects/' + pid + '/export', {'revision_id':saved['id']})['job_id']
        attempt = running(jid)
        # Terminate the HTTP process alone. The worker supervisor must also stop its tree.
        process.kill()
        process.wait(timeout=10)
        time.sleep(1.5)
        start()
        interrupted = request('/api/jobs/' + jid)
        assert interrupted['state'] == 'interrupted', interrupted
        p = request('/api/projects/' + pid)
        assert p['clips'][0]['revision_id'] == saved['id']
        assert p['exports'][0]['state'] == 'interrupted'
        print('PASS abrupt server restart preserves edits/history and marks the real render interrupted', flush=True)
        request('/api/jobs/' + jid + '/retry', {})
        result = finish(jid)
        assert result['attempt'] == 2
        p = request('/api/projects/' + pid)
        record = p['exports'][0]
        assert record['state'] == 'ready' and record['revision_id'] == saved['id']
        output = data / pid / record['filename']
        info = server.probe(output)
        assert info['has_audio'] and info['audio_duration'] >= 58.5 and info['duration'] >= 58.5
        assert (info['width'], info['height']) == (1080, 1920)
        pcm = server.run(['ffmpeg', '-v', 'error', '-ss', '40', '-i', str(output), '-t', '1', '-map', '0:a:0', '-f', 'f32le', 'pipe:1'])
        assert any(abs(x) > .001 for x in array.array('f', pcm))
        print('PASS retry finishes the pinned edit/source with audible original noise audio', flush=True)
        # Cancellation interrupts a production child process and retains a retriable record.
        jid2 = request('/api/projects/' + pid + '/export', {'revision_id':saved['id']})['job_id']
        running(jid2)
        request('/api/jobs/' + jid2 + '/cancel', {})
        cancelled = wait_for(lambda: (j if (j := request('/api/jobs/' + jid2))['state'] == 'cancelled' else None))
        assert cancelled['error_code'] == 'CANCELLED'
        assert original_path.read_bytes() == original_bytes
        p = request('/api/projects/' + pid)
        assert len(p['exports']) == 2 and p['exports'][0]['state'] == 'cancelled' and p['exports'][1]['state'] == 'ready'
        print('PASS cancellation stops real worker; previous source and completed export remain intact', flush=True)
        process.kill()
        process.wait(timeout=10)
        start()
        p = request('/api/projects/' + pid)
        assert p['clips'][0]['format'] == 'vertical' and len(p['exports']) == 2
        print('PASS saved trims, canvas and download history survive another full process restart', flush=True)
    finally:
        if process and process.poll() is None:
            server.Scheduler.kill(process)
        log.close()
        if sys.exc_info()[0]:
            print((Path(temp) / 'server.log').read_text(errors='replace')[-10000:])
