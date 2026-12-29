"""One durable attempt; no HTTP listener and no queue of its own."""
import os
import sys
import threading
import time
import server


def watch_parent(parent):
    # A vanished supervisor must not leave a renderer running indefinitely.
    if os.name == 'nt':
        import ctypes
        from ctypes import wintypes
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        handle = kernel.OpenProcess(0x100000, False, parent)
        while True:
            if not handle or kernel.WaitForSingleObject(handle, 1000) == 0:
                # Kill the entire attempt tree, including FFmpeg/yt-dlp children.
                server.subprocess.run(['taskkill', '/PID', str(os.getpid()), '/T', '/F'], capture_output=True,
                    creationflags=server.subprocess.CREATE_NO_WINDOW)
                os._exit(1)
    else:
        while True:
            time.sleep(1)
            if os.getppid() != parent:
                os._exit(1)


if __name__ == '__main__':
    threading.Thread(target=watch_parent, args=(os.getppid(),), daemon=True).start()
    server.initialize(start_scheduler=False)
    server.execute_job(sys.argv[1], sys.argv[2])
