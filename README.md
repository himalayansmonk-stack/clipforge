# ClipForge

A local, open-source beta for turning gaming recordings into short highlight candidates with their original audio.

Source code is available under the [MIT license](LICENSE). Test recordings and exported game footage are not included in the source distribution.

## Download the beta

**Windows users:** [download the Windows x64 installer](https://github.com/himalayansmonk-stack/clipforge/releases/download/v0.5.0-beta.1/ClipForge-0.5.0-beta.1-windows-x64-setup.exe). Run setup, then open **ClipForge** from the Start menu. Setup automatically downloads and configures private Python, FFmpeg and Node.js runtimes; you do not need to set them up separately. Internet is required during installation. See the [Windows guide](WINDOWS.md) for data locations, updates, uninstall and beta limitations.

**Source edition:** get the [v0.5.0-beta.1 source ZIP](https://github.com/himalayansmonk-stack/clipforge/releases/download/v0.5.0-beta.1/clipforge-0.5.0-beta.1-source.zip), extract it and open a terminal inside `clipforge-0.5.0-beta.1`. The instructions below run the source edition. The [Windows build source](https://github.com/himalayansmonk-stack/clipforge/releases/download/v0.5.0-beta.1/clipforge-0.5.0-beta.1-windows-build-source.zip) also includes the launcher and installer code. Both editions run locally; neither deploys a hosted service. Read the [release notes](https://github.com/himalayansmonk-stack/clipforge/releases/tag/v0.5.0-beta.1).

## Run

Install [Python 3.12 or newer](https://www.python.org/downloads/), [FFmpeg with FFprobe](https://ffmpeg.org/download.html), and [Node.js](https://nodejs.org/en/download). Add FFmpeg, FFprobe and Node.js to PATH. No API key is required for local highlight selection and export.

From the extracted source folder, run these commands in Windows PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -B server.py
```

Open [http://127.0.0.1:8787](http://127.0.0.1:8787). Keep the terminal running while using the app. Stop it with Ctrl+C. The commands above use the virtual environment directly and do not require an activation script. Only a loopback address is exposed.

For an activated virtual environment, or a Python installation with the requirements already installed, `python -B server.py` also works. Alternatively, run `./start.ps1` from PowerShell. The launcher checks the dependencies needed for YouTube link import; `./start.ps1 --check` checks setup without starting another server.

If Python is available as `py`, use `py -3 -m venv .venv` for the first command. If an external tool is missing, reopen the terminal after adding its directory to PATH. Uploads, analysis and export still work without the optional yt-dlp import dependency.

## Use

1. Paste a YouTube link and click **Find highlights**. The app imports video **and original source audio**, extracts the selected section and analyzes it automatically. No separate upload is needed. Existing silent projects show **Restore original audio**, which downloads only their audio and synchronizes it with the previously imported section.
2. Choose a target of 15, 30 or 60 seconds and up to six suggestions.
3. Click **Find highlights**. The local engine groups connected motion/audio bursts, keeps context before them, waits for activity or a delayed audio response to settle, and favors quieter trim points. Sustained sequences rank ahead of isolated flashes. It returns fewer suggestions when there is less evidence, and retains saved edits after reanalysis.
4. Preview a candidate, adjust its start/end timestamps, choose an export canvas, and click **Save edits**. Saved revisions survive reloading and reanalysis. Unsaved changes are labelled. A stale save from another tab is rejected so it cannot silently overwrite a newer edit.
5. Click **Export MP4**, then **Download clip**. Export also saves the current edit first. Landscape exports are 1280×720; square exports are 1080×1080; both vertical options are 1080×1920. Choose **Fill phone screen (crop)** for edge-to-edge vertical, or **Keep full game frame (padding)** to retain the whole image. **Export history** retains downloads and their settings after reloading.
6. Use **Cancel processing** to stop a job. Failed, cancelled or interrupted jobs appear under **Processing jobs** with **Retry**. After a server restart, reopen the project to recover its state. An interrupted upload requires selecting the file again.

Use **Try a practice project** to verify everything without supplying footage. It generates a silent, synthetic FFmpeg test video. This demonstrates the pipeline, not gaming highlight quality.

Clip length is a target: the selector can extend a 15/30/60-second target up to 27/48/96 seconds to keep a sequence together. Long continuous action and source boundaries are marked **Review boundaries**; they do not establish a complete payoff. Scores reflect signal context, not knowledge of kills, wins, dialogue or a finished fight. Review each candidate. A flat long recording can yield no suggestions; a short source is kept whole for manual review. Existing motion and audio measurements drive this algorithm without adding a model, transcribing speech, or sending footage to another service. Optional existing frame review remains available as before.

### Black Myth: Wukong combat profile

**Auto-detect game** selects the Wukong profile when the video title contains “Black Myth” and “Wukong.” You can also choose it explicitly, or keep **General activity** for other games. The profile reads two frames per second locally, using the standard 16:9 HUD layout, player/enemy health bars, transient impact cues, screen-stable reward text and a settling interval. It excludes no-HUD cinematics, avoids calling an active boss fight finished, and rejects encounters with missing setup or an unresolved ending. No OCR engine, downloaded model or new package is required.

The profile is experimental. Alternate HUD layouts, hidden HUDs, overlays, letterboxing, languages/font sizes and unusual effects can cause missed or false detections. It returns fewer clips, including none, when its evidence is insufficient; it does not fall back to cinematic audio peaks. “Combat evidence” is a ranking signal, not a probability or proof of a kill. Review outcomes before publishing. Cached visual measurements are tied to the immutable source and detector version. Saved edits and earlier exports retain their original source references.

### Mobile export

Choose **9:16 — Fill phone screen (crop)** for a centered, edge-to-edge 1080×1920 H.264/AAC MP4 for mobile editing and posting. It crops the sides of a landscape recording; it does not track opponents or reposition a facecam. **9:16 — Keep full game frame (padding)** preserves the whole game image with padding. Both retain source audio. Landscape and square remain separate options. The chosen canvas is stored with the saved edit and export recipe, so retries and history downloads use the same format.

Limits: 750 MB upload, 30-minute source or imported section, 1–180 seconds per export, one heavy processing worker with bounded FFmpeg threads. Processing requires at least 512 MB free on the media drive; large imports may require substantially more. For long completed livestreams, choose the start time and import a 5, 15 or 30 minute section. Whole-stream analysis is future work.

YouTube imports select a video track and its original audio track, merge them, and extract the selected section into H.264/AAC MP4. Preview, highlight analysis and exports use that source audio. Audio is encoded to AAC for MP4 compatibility; “original” means the recording's source sound, not an untouched audio bitstream. No replacement soundtrack is added. If the audio track cannot be imported, the app reports an error instead of presenting a silent import as successful.

The importer temporarily retrieves the full source tracks, with a combined 750 MB limit, before extracting the section; it does not stream only the selected window. Completed source downloads are reused after interrupted preparation. The importer does not read browser cookies, access private accounts, or handle DRM or sign-in barriers. Public videos can still be refused or unavailable; the failure stays visible on the project with a retry action. An embedded preview is not treated as a successful import.

## Optional AI review

Create `.env` using `.env.example` as a guide, add an API key, and restart the server:

```dotenv
OPENAI_API_KEY=your-key
OPENAI_MODEL=gpt-4.1-mini
PORT=8787
```

The optional OpenAI Responses API integration sends **two reduced-resolution frames per candidate** plus measured activity metadata. It requests grounded titles, reasons and ranking. It does not send the whole recording or audio and does not transcribe speech. API usage can incur charges. Keys stay on the server, are never returned by the API, and `.env` is excluded from Git. The model is configurable to match your account's access.

Without a key, the app still analyzes motion/audio and exports. The UI calls these activity suggestions, not AI. AI titles/reasons are rendered as text, never as HTML. AI ranking is a sampled-frame review, not full-video understanding. Neither mode predicts virality or reliably detects game events. Evaluate on real creator recordings before making marketing claims.

## Storage

By default, originals, thumbnails, projects and exports live in `.data/` in this repository, excluded from Git. `CLIPFORGE_DATA` can set an alternative directory. If a protected or synced folder blocks writes, choose a writable local directory in `.env`; see `.env.example`.

SQLite (`clipforge.sqlite3`, WAL mode) stores project state, immutable source versions, edit revisions, export recipes, job attempts, checkpoints and transition events. Existing `project.json` files and media are imported once without modifying their bytes. Earlier exports remain downloadable and are labelled as having unavailable settings. Migration can resume if interrupted. New source versions use new filenames; the browser can keep playing an earlier source while restored audio is published. Saved edits follow an audio-only restoration through a new revision; older export recipes keep their original source reference.

Each queued export pins its edit revision and source version. A completed export is published only after duration, expected audio coverage and a full decode check pass. “Original audio” means the source sound encoded as AAC, including genuine silence where present. The application does not invent sound for a silent upload or the synthetic demo.

One child process runs each processing attempt. Cancelling or exceeding the 25-minute attempt deadline stops its process tree on Windows. A parent-process watchdog stops abandoned Windows workers after abrupt server exit. SQLite ownership tokens fence late writes from superseded attempts. On startup, unfinished attempts become **interrupted** and remain available for explicit retry; queued attempts resume automatically. A retry after publishing a valid imported source resumes at analysis without downloading it again. Interrupted download fragments restart; a completed cached source download can be reused. Export retries retain their recipe and history record and render through a fresh temporary file.

No automatic cleanup or delete interface exists yet. Immutable sources, previous exports and interrupted temporary files can consume disk space. Back up the whole media directory with the server stopped, including SQLite and all media; do not copy only the database while WAL writes are active. Recovery covers process interruption, not disk loss or filesystem corruption.

## Verify

```powershell
python -B -m unittest discover -s tests -v
python -B tests/smoke.py
python -B tests/recovery_smoke.py
./start.ps1 --check
```

After analyzing a real linked Wukong project, contributors can verify untouched suggestions and both landscape/phone exports:

```powershell
python -B tests/verify_automatic_exports.py PROJECT_ID --out test-output/automatic
```

This opt-in check uses fresh, unsaved Wukong suggestions, freezes their timestamps, changes only the export canvas, downloads the resulting MP4s and compares their audio with the imported source. It does not fetch another video or call a model. The report verifies media integrity; visual review is still needed to judge combat context and outcomes. No game footage is bundled with the source or automated unit tests.

The smoke script starts isolated local servers, generates synthetic video and nonmusical noise audio, uploads, analyzes, exports, checks output with FFprobe, and checks HTTP byte ranges and invalid inputs. Only YouTube metadata lookup is mocked: real yt-dlp format selection and downloads retrieve separate local HTTP tracks, and FFmpeg performs the actual merge, trim and export. This test uses an in-process serial runner so its fixtures remain local. The separate recovery script launches the production server and child workers, kills the server during a real export, restarts it, retries and cancels jobs, and verifies saved edits, download history and audible audio. Repository tests exercise migration, revision conflicts, source snapshots and stale-worker fencing. They make no external video, music or AI calls. Install the requirements first. Set `CLIPFORGE_TEST_DIR` to retain smoke output in a chosen folder. Node can check the browser JavaScript with `node --check web/app.js`.

See [RELEASE_CHECKS.md](RELEASE_CHECKS.md) for the tested release scope, results and remaining launch requirements.

## Before a paid public launch

This is a local prototype. It now has a durable local queue, saved edits and export history. Accounts, payments, cloud storage, request rate limits, tenant isolation, captions and automatic facecam placement remain future work. YouTube access can still be refused; universal link access is not guaranteed. No new analysis models were introduced in this milestone. See [PRODUCT.md](PRODUCT.md) for the paid-beta proposal and launch criteria.

Technical references: [YouTube embedded player](https://developers.google.com/youtube/iframe_api_reference), [yt-dlp](https://github.com/yt-dlp/yt-dlp) and [OpenAI Responses API](https://developers.openai.com/api/reference/python/resources/responses/methods/create).
