"""Opt-in Windows setup/update/uninstall and installed-runtime media check.

Uses only synthetic video and nonmusical noise. The app process gets a PATH
containing Windows system tools only, not a system Python, Node or FFmpeg.
"""
import argparse
import array
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import shutil
import time
import urllib.error
import urllib.request


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--installer', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--runtime-cache', type=Path, required=True)
    parser.add_argument('--network-upgrade', action='store_true')
    args = parser.parse_args()
    if os.name != 'nt':
        raise SystemExit('This opt-in installer check requires Windows.')
    import winreg
    install_key = r'Software\Microsoft\Windows\CurrentVersion\Uninstall\{FD2C7B21-318E-41CE-A207-B4BA935109EA}_is1'
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(hive, install_key):
                raise SystemExit('A ClipForge installation already exists. Run installer tests in a separate Windows user account or VM.')
        except FileNotFoundError:
            pass
    root = args.out.resolve()
    root.mkdir(parents=True, exist_ok=False)
    frozen_setup = root / 'setup-under-test.exe'
    shutil.copy2(args.installer, frozen_setup)
    args.installer = frozen_setup
    install = root / 'Installed ClipForge'
    home = root / 'User data'
    env = {k: v for k, v in os.environ.items() if not k.startswith(('CLIPFORGE_', 'PYTHON')) and k != 'OPENAI_API_KEY'}
    env['CLIPFORGE_USER_HOME'] = str(home)
    env['PATH'] = str(Path(os.environ['SYSTEMROOT']) / 'System32')
    flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
    launcher = None
    base = None
    report = dict(installer_sha256=hashlib.sha256(frozen_setup.read_bytes()).hexdigest(),
                  system_runtime_path_removed=True, checks=[], exports=[])

    def check(message):
        report['checks'].append(message)
        (root / 'verification.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
        print('PASS ' + message, flush=True)

    def command(argv, timeout=90):
        result = subprocess.run([str(a) for a in argv], env=env, capture_output=True, timeout=timeout, creationflags=flags)
        assert result.returncode == 0, (argv[0], result.returncode, result.stderr.decode(errors='replace')[-3000:])
        return result.stdout

    def setup(network=False):
        argv = [args.installer, '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/DIR=' + str(install),
                '/LOG=' + str(root / ('network-upgrade.log' if network else 'install.log'))]
        if not network:
            argv.append('/RUNTIMECACHE=' + str(args.runtime_cache.resolve()))
        command(argv, 600)

    def api(path, body=None, raw=False):
        headers = {}
        if body is not None:
            if raw:
                headers['Content-Type'] = 'application/octet-stream'
            else:
                headers['Content-Type'] = 'application/json'
                body = json.dumps(body).encode()
        with urllib.request.urlopen(urllib.request.Request(base + path, data=body, headers=headers), timeout=30) as response:
            return json.load(response)

    def wait(fn, timeout=90):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            result = fn()
            if result:
                return result
            time.sleep(.1)
        raise AssertionError('Timed out waiting for desktop app/job; inspect ' + str(home / 'logs'))

    def start():
        nonlocal launcher, base
        launcher = subprocess.Popen([str(install / 'ClipForge.exe'), '--no-browser'], env=env, creationflags=flags)
        def ready():
            nonlocal base
            if launcher.poll() is not None:
                raise AssertionError('Desktop launcher exited; inspect its logs.')
            session = home / 'desktop-session.json'
            if not session.exists():
                return None
            base = json.loads(session.read_text())['url'].rstrip('/')
            try:
                return api('/api/status')
            except (OSError, urllib.error.URLError):
                return None
        return wait(ready, 65)

    def stop():
        command([install / 'ClipForge.exe', '--stop'], 40)
        launcher.wait(timeout=10)
        assert not (home / 'desktop-session.json').exists()

    def finished(jid):
        def done():
            job = api('/api/jobs/' + jid)
            assert job['state'] not in ('error', 'interrupted', 'cancelled'), job
            return job if job['state'] == 'done' else None
        return wait(done, 180)

    def working(jid):
        return wait(lambda: (j if (j := api('/api/jobs/' + jid)).get('worker_pid') else None))

    def pcm(path, offset):
        raw = command([install / 'bin/ffmpeg.exe', '-v', 'error', '-ss', str(offset), '-i', path,
                       '-t', '2', '-vn', '-ac', '1', '-ar', '8000', '-f', 'f32le', 'pipe:1'])
        return array.array('f', raw)

    try:
        setup()
        assert (install / 'ClipForge.exe').exists()
        check('setup installs without global Python, Node.js or FFmpeg on PATH')
        private_python = install / 'runtime/python.exe'
        versions = command([private_python, '-I', '-B', '-c',
            'import sys, json, sqlite3, ssl, yt_dlp, yt_dlp_ejs, brotli, requests, Cryptodome.Cipher.AES; '
            'print(json.dumps({"python":sys.version.split()[0],"yt_dlp":yt_dlp.version.__version__}))'])
        report['runtime_versions'] = json.loads(versions)
        report['runtime_versions']['node'] = command([install / 'bin/node.exe', '--version']).decode().strip()
        check('private Python, native dependency wheels, yt-dlp and Node.js load successfully')
        status = start()
        assert status['ffmpeg'] and status['youtube_import'] and not status['ai'] and len(status['export_canvases']) == 4
        command([install / 'ClipForge.exe', '--no-browser'])
        assert len(api('/api/projects')) == 0
        check('desktop engine becomes ready and duplicate launch keeps one workspace')
        practice = finished(api('/api/demo', {})['job_id'])['result']
        assert practice['demo'] and practice['clips']
        check('practice project and production child worker run with installed runtimes')
        fixture = root / 'fixture.mp4'
        command([install / 'bin/ffmpeg.exe', '-y', '-v', 'error', '-threads', '2', '-filter_threads', '1',
            '-f', 'lavfi', '-i', 'testsrc2=duration=12:size=320x180:rate=12', '-f', 'lavfi',
            '-i', 'anoisesrc=duration=12:sample_rate=16000:amplitude=0.08', '-c:v', 'libx264',
            '-preset', 'ultrafast', '-c:a', 'aac', '-shortest', fixture])
        p = api('/api/projects', {'title': 'Windows installer fixture'})
        pid = p['id']
        path = '/api/projects/' + pid
        api(path + '/upload', fixture.read_bytes(), raw=True)
        finished(api(path + '/analyze', {'length':15, 'count':1, 'profile':'activity', 'ai':False})['job_id'])
        p = api(path)
        clip = p['clips'][0]
        source = home / 'projects' / pid / p['source_file']
        source_hash = hashlib.sha256(source.read_bytes()).hexdigest()
        for canvas, dims in [('landscape',(1280,720)),('vertical_crop',(1080,1920)),('vertical',(1080,1920)),('square',(1080,1080))]:
            current = next(c for c in api(path)['clips'] if c['id'] == clip['id'])
            saved = api(path + '/clips/' + clip['id'], dict(start=1.5,end=4.5,format=canvas,expected_revision=current['revision']))
            result = finished(api(path + '/export', {'revision_id':saved['id']})['job_id'])['result']
            output = root / (canvas + '.mp4')
            with urllib.request.urlopen(base + result['url'], timeout=30) as response:
                body = response.read()
                assert len(body) == int(response.headers['Content-Length'])
                assert response.headers.get_content_type() == 'video/mp4'
                output.write_bytes(body)
            info = json.loads(command([install / 'bin/ffprobe.exe','-v','error','-show_format','-show_streams','-of','json',output]))
            video = next(s for s in info['streams'] if s['codec_type'] == 'video')
            audio = next(s for s in info['streams'] if s['codec_type'] == 'audio')
            assert (video['width'],video['height']) == dims and video['codec_name'] == 'h264'
            assert audio['codec_name'] == 'aac' and float(audio['duration']) >= 2.9
            command([install / 'bin/ffmpeg.exe','-v','error','-xerror','-i',output,'-f','null','-'])
            a, b = pcm(source, 1.7), pcm(output, .2)
            n = min(len(a),len(b))
            assert n >= 15900
            correlation = sum(x*y for x,y in zip(a[:n],b[:n])) / math.sqrt(sum(x*x for x in a[:n])*sum(y*y for y in b[:n]))
            assert correlation > .95
            report['exports'].append(dict(canvas=canvas,width=dims[0],height=dims[1],source_audio_correlation=round(correlation,5)))
            check(canvas + ' download fully decodes with matching original fixture audio')
        before = api(path)
        assert len(before['exports']) == 4
        stop()
        start()
        assert len(api(path)['exports']) == 4 and api(path)['clips'][0]['revision_id'] == saved['id']
        check('saved edits and export history survive desktop exit and relaunch')
        jid = api(path + '/export', {'start':0,'end':11.5,'format':'vertical_crop'})['job_id']
        working(jid)
        stop()
        start()
        state = api('/api/jobs/' + jid)['state']
        assert state in ('interrupted','done'), state
        if state == 'interrupted':
            api('/api/jobs/' + jid + '/retry', {})
            finished(jid)
            check('desktop exit interrupts active render safely; saved job retries after relaunch')
        else:
            check('render finished during exit; its completed download survived relaunch')
        jid = api(path + '/export', {'start':0,'end':11.5,'format':'vertical_crop'})['job_id']
        working(jid)
        api('/api/jobs/' + jid + '/cancel', {})
        wait(lambda: api('/api/jobs/' + jid)['state'] == 'cancelled')
        check('cancellation stops an installed production worker and retains prior downloads')
        if args.network_upgrade:
            old_launcher = launcher
            setup(network=True)
            old_launcher.wait(timeout=10)
            start()
            after = api(path)
            assert len(after['exports']) == 6 and after['clips'][0]['revision_id'] == saved['id']
            check('normal network setup downloads verified runtimes and upgrades a running installation without losing edits/history')
        assert hashlib.sha256(source.read_bytes()).hexdigest() == source_hash
        stop()
        command([install / 'unins000.exe','/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART'],90)
        assert not (install / 'ClipForge.exe').exists() and not (install / 'runtime').exists()
        assert source.exists() and hashlib.sha256(source.read_bytes()).hexdigest() == source_hash
        assert (home / 'projects/clipforge.sqlite3').exists()
        check('uninstall removes application/runtimes and preserves all project data')
        report['result'] = 'PASS'
        (root / 'verification.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    finally:
        if launcher and launcher.poll() is None:
            try:
                command([install / 'ClipForge.exe','--stop'],40)
            except Exception:
                subprocess.run(['taskkill','/PID',str(launcher.pid),'/T','/F'],capture_output=True,creationflags=flags)


if __name__ == '__main__':
    main()
