"""Persistent serial queue. Production attempts run in disposable child processes."""
import os
import subprocess
import sys
import threading
import time


class Scheduler:
    def __init__(self, repo, execute, inline=False):
        self.repo, self.execute, self.inline = repo, execute, inline
        self.stop = threading.Event()
        self.process = None
        # Attempts from an earlier server cannot publish after recovery: tokens are fenced.
        for job in repo.list_jobs(('working',)):
            repo.finish_job(job['id'], 'interrupted', 'Server restarted. Retry from the last saved checkpoint.', error_code='RESTARTED')
        self.thread = threading.Thread(target=self.loop, daemon=True)
        self.thread.start()

    def loop(self):
        while not self.stop.wait(.3):
            try:
                claim = self.repo.claim()
                if claim:
                    self.attempt(*claim)
            except Exception as exc:
                # A launch or transient storage failure must not kill the queue thread.
                print('Queue error:', type(exc).__name__, str(exc), flush=True)
                self.stop.wait(1)

    def attempt(self, jid, token):
        try:
            if self.inline:
                self.execute(jid, token)
                return
            env = dict(os.environ, CLIPFORGE_DATA=str(self.repo.root))
            process = subprocess.Popen([sys.executable, '-B', str(__import__('pathlib').Path(__file__).with_name('worker.py')), jid, token],
                env=env, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            self.process = process
            self.repo.update_job(jid, token, worker_pid=process.pid)
            started = time.monotonic()
            while process.poll() is None:
                job = self.repo.get_job(jid)
                if self.stop.is_set() or job['cancel_requested'] or time.monotonic() - started > 1500:
                    self.kill(process)
                    self.repo.finish_job(jid, 'interrupted' if self.stop.is_set() else 'error',
                        'Processing stopped. Retry from the last safe checkpoint.', error_code='STOPPED', token=token)
                    break
                self.stop.wait(.3)
            self.process = None
            if self.repo.get_job(jid)['state'] == 'working':
                self.repo.finish_job(jid, 'interrupted', 'Worker stopped unexpectedly. Retry this job.', error_code='WORKER_EXIT', token=token)
        except Exception:
            if self.process and self.process.poll() is None:
                self.kill(self.process)
            self.process = None
            self.repo.finish_job(jid, 'error', 'The worker could not finish. Check local disk space and retry.', error_code='WORKER_FAILED', token=token)
            raise

    @staticmethod
    def kill(process):
        if os.name == 'nt':
            subprocess.run(['taskkill', '/PID', str(process.pid), '/T', '/F'], capture_output=True,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        elif process.poll() is None:
            process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()

    def shutdown(self, **_):
        self.stop.set()
        self.thread.join(timeout=15)
