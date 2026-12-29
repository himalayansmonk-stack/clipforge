# ClipForge for Windows

The Windows installer is for Windows 10 (version 2004 or newer) and Windows 11, x64. It installs private Python, FFmpeg and Node.js runtimes automatically. You do not need to install or configure those tools separately. Internet is required during setup and for YouTube imports. The runtimes are downloaded from their upstream distributors and checked against pinned SHA-256 hashes before use.

1. Download `ClipForge-0.5.0-beta.1-windows-x64-setup.exe` from the [beta release](https://github.com/himalayansmonk-stack/clipforge/releases/tag/v0.5.0-beta.1).
2. Run setup for your Windows user, then open **ClipForge** from the Start menu or the optional desktop shortcut.
3. Your browser opens the local studio. Paste your YouTube link, select a section and find highlights. Original source audio is included. No API key is required.
4. Use the ClipForge icon in the Windows notification area to reopen the studio or choose **Exit ClipForge**. Closing the browser alone leaves the local engine running.

The application runs on a loopback address with an automatically assigned port. It does not deploy a public website or change your global PATH. Only one desktop instance runs for each data folder; launching the shortcut again reopens it.

## Data and updates

Projects, saved edits, exports and job history live in `%LOCALAPPDATA%\ClipForge\projects`. Logs are in `%LOCALAPPDATA%\ClipForge\logs`. These folders are preserved on update and uninstall. Uninstall through Windows **Installed apps**. Quit ClipForge before backing up the entire data folder.

Advanced optional settings can be placed in `%LOCALAPPDATA%\ClipForge\.env`; see `.env.example` in the source distribution. The source-code edition keeps using its existing configuration and data directory. The desktop edition starts with its own workspace; it does not move or remove older source-edition projects.

This beta installer is unsigned. The application source remains MIT-licensed; third-party runtimes and packages retain their own licenses. See `THIRD_PARTY_NOTICES.md` and the installed `licenses` directory. This is a local beta with the selection and import limits described in the README.

## Build from source

On Windows, with Python 3.12+ and the Windows .NET Framework compiler available:

```powershell
.\installer\build.ps1 -BuildRoot C:\ClipForgeBuild
```

The build downloads pinned runtime archives and a verified Inno Setup compiler, installs hash-locked Windows Python wheels, compiles the launcher and emits the setup executable under `C:\ClipForgeBuild\output`. Build outside a protected or synced source folder. Downloads and generated files stay outside the source tree.

The installer supports standard Inno Setup silent switches. `RUNTIMECACHE` is a developer/test option for a folder containing all three exact archives from `installer/runtimes.lock.json`; their hashes are still verified. It is not required for normal users.

The opt-in test in `tests/windows_installer_smoke.py` exercises setup, installed media processing, lifecycle and uninstall with system runtimes removed from PATH. Use a separate Windows test account or VM; the test refuses to run when ClipForge is already installed. Add `--network-upgrade` to check the ordinary internet download/update path. See [WINDOWS_TEST_REPORT.md](WINDOWS_TEST_REPORT.md) for this build's results and scope.
