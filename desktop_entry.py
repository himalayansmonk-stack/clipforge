"""Private-runtime entry point used by the Windows desktop launcher."""
import json
import os
from pathlib import Path
import sys
import threading


def configure_environment():
    home = Path(os.environ.get('CLIPFORGE_USER_HOME') or
                str(Path(os.environ['LOCALAPPDATA']) / 'ClipForge'))
    home.mkdir(parents=True, exist_ok=True)
    os.environ['CLIPFORGE_ENV_FILE'] = str(home / '.env')
    os.environ.setdefault('CLIPFORGE_DATA', str(home / 'projects'))
    install = Path(__file__).resolve().parent.parent
    os.environ['PATH'] = str(install / 'bin') + os.pathsep + os.environ.get('PATH', '')
    return home


def main():
    home = configure_environment()
    import server
    httpd = server.ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
    session = home / 'desktop-session.json'
    try:
        server.initialize()
        url = f'http://127.0.0.1:{httpd.server_address[1]}/'
        temporary = session.with_suffix('.tmp')
        temporary.write_text(json.dumps(dict(url=url, pid=os.getpid(), version='0.5.0-beta.1')),
                             encoding='utf-8')
        temporary.replace(session)

        def watch_launcher():
            # EOF also stops the server when the launcher crashes or is terminated.
            try:
                while True:
                    line = sys.stdin.readline()
                    if not line or line.strip() == 'quit':
                        break
            finally:
                httpd.shutdown()

        threading.Thread(target=watch_launcher, daemon=True).start()
        print('CLIPFORGE_READY ' + url, flush=True)
        httpd.serve_forever(poll_interval=.2)
    finally:
        if server.POOL:
            server.POOL.shutdown()
        httpd.server_close()
        try:
            if json.loads(session.read_text(encoding='utf-8'))['pid'] == os.getpid():
                session.unlink()
        except (OSError, ValueError, KeyError):
            pass


if __name__ == '__main__':
    main()
