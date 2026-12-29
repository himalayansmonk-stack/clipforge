# ClipForge v0.5.0-beta.1

First open-source local beta, released under the MIT license.

[Download the source ZIP](https://github.com/himalayansmonk-stack/clipforge/releases/download/v0.5.0-beta.1/clipforge-0.5.0-beta.1-source.zip) · [Setup instructions](https://github.com/himalayansmonk-stack/clipforge#run) · [Test report](https://github.com/himalayansmonk-stack/clipforge/blob/main/RELEASE_CHECKS.md)

## Included

- Paste a supported, accessible YouTube link to import a selected section with its original source audio. No separate video upload is required.
- Local motion/audio highlight suggestions and an experimental Black Myth: Wukong combat profile. No API key is required for these features.
- Preview, adjust and save clip edits; keep downloadable export history.
- Landscape, phone-filling 9:16 crop, padded 9:16 and square H.264/AAC MP4 exports.
- Persistent jobs with cancellation, restart recovery and retry.

## Setup

This is source code, not a packaged desktop installer. Windows is the tested platform. Install Python 3.12+, FFmpeg/FFprobe and Node.js first, then extract the source ZIP and open PowerShell inside `clipforge-0.5.0-beta.1`:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -B server.py
```

Open http://127.0.0.1:8787 and keep the terminal running. See the README for prerequisite links, optional configuration and troubleshooting. `SHA256SUMS.txt` accompanies the release ZIP.

## Verification

42 unit tests passed. A clean dependency install, real FFmpeg integration, all four canvases, saved edits/history and actual worker restart/retry/cancellation checks passed. Four fresh exports from existing linked gameplay downloaded successfully in landscape and phone-filling vertical with unchanged automatic timestamps and matching source audio. Mobile layout overflow was fixed and rechecked at 320px and 390px widths. No new AI models were added or called during release verification.

## Beta limits

- Keep this server local. Accounts, payments and hosted multi-user operation are not included.
- Imports analyze a selected 5, 15 or 30 minute section. Full source tracks are temporarily downloaded, with a 750 MB combined limit. YouTube can refuse access; universal link support is not guaranteed.
- The Wukong selector was developed and checked on one recording with the standard 16:9 HUD. It remains experimental; review suggested boundaries and outcomes before posting.
- Phone fill is a static center crop. Padded vertical retains the whole game image.
- Recordings, private configuration, credentials, databases and installed third-party binaries are not included in the source archive.

Please report reproducible bugs through [GitHub Issues](https://github.com/himalayansmonk-stack/clipforge/issues). Include the operating system, relevant tool versions, job error and steps to reproduce. Keep credentials and private footage out of public issue reports.
