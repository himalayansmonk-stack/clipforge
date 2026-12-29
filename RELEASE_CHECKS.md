# ClipForge 0.5 release checks

Tested on Windows with Python 3.12.0, FFmpeg/FFprobe, Node.js and the pinned import requirements on 29 December 2026.

Release scope: **downloadable local beta**, version `v0.5.0-beta.1`. The server binds to `127.0.0.1`; this release is not a hosted, multi-user paid service. Source downloads and release information are available on the [GitHub release page](https://github.com/himalayansmonk-stack/clipforge/releases/tag/v0.5.0-beta.1).

The Windows installer added after the initial source release is covered separately in [WINDOWS_TEST_REPORT.md](WINDOWS_TEST_REPORT.md). It uses private runtimes and automatically downloads/configures them during setup.

## Results

| Check | Result |
| --- | --- |
| Unit tests | 42 passed: URL/window validation, selection, Wukong HUD timelines, migration, saved revisions, source snapshots and job fencing |
| JavaScript syntax and whitespace | Passed |
| Fresh dependency installation | Passed in an isolated virtual environment; `pip check` reported no broken requirements |
| Media integration | Passed with silent synthetic video and nonmusical noise fixtures, using real FFmpeg and local HTTP |
| Link acquisition mechanics | Real yt-dlp selected/downloaded separate local fixture tracks and FFmpeg merged/trimmed them; only metadata lookup was mocked |
| All export canvases | Landscape 1280x720, phone-filling vertical 1080x1920, padded vertical 1080x1920 and square 1080x1080 passed |
| Original audio | Full audio coverage and decode passed; missing or incomplete audio was rejected |
| Durable jobs | Real process termination, restart, export retry and cancellation passed; saved edits, source bytes and export history survived |
| Import recovery | Retrying after source preparation reused the saved source without downloading again |
| Existing database | SQLite quick check passed; no foreign-key violations |
| Browser | Source playback loaded, four canvas choices and history visible; no browser console errors observed |
| Responsive layout | Rechecked at 320px and 390px after fixing activity-chart overflow; no horizontal overflow remained |
| Setup launcher | Dependency preflight passed, including Python version, FFmpeg, FFprobe, Node.js and yt-dlp |
| Source archive | Unpacked into a separate directory without private configuration; all 42 unit tests passed using the clean environment, the production server started and a practice project produced three suggestions |
| Source licensing | MIT license included at the owner's request |

## Real gameplay check

Reanalyzed the existing, locally imported Black Myth: Wukong gameplay section using `wukong-hud-v3`, without AI review or another video download. Four automatic boundaries reproduced the preceding run:

| Candidate | Start in imported section | End | Duration |
| --- | --- | --- | --- |
| 1 | 89.5s | 124.5s | 35s |
| 2 | 49s | 85s | 36s |
| 3 | 228s | 240s | 12s |
| 4 | 250s | 264.5s | 14.5s |

The section covers 16:00–21:00 of the linked recording. Candidates 1 and 2 were saved and exported in landscape and phone-filling vertical, then downloaded over HTTP: **4 complete MP4 downloads, zero manual timestamp changes**. Downloaded bytes matched the stored outputs; full decode, duration and audio-coverage checks passed. Three audio windows per export matched the corresponding source windows, with waveform correlations from 0.99927 to 0.99988. Saved edits and earlier exports remained available after reanalysis.

The preceding visual review of these same automatic boundaries found buildup, combat and a reward/settling tail in all four candidates. The cinematic opening section produced no combat candidates. This is one recording used during detector development, not an independent multi-creator accuracy benchmark. The automated export check establishes file/audio integrity; it does not prove game outcomes. The Wukong profile remains experimental and expects its standard 16:9 HUD. Review every clip before posting.

## Reproduce

Install the prerequisites in README.md, then run from the source directory:

```powershell
python -B -m unittest discover -s tests -v
node --check web/app.js
python -B tests/smoke.py
python -B tests/recovery_smoke.py
./start.ps1 --check
```

For a linked Wukong project with fresh, unsaved automatic suggestions and optional AI disabled:

```powershell
python -B tests/verify_automatic_exports.py PROJECT_ID --out test-output/automatic
```

Keep private configuration, the media directory and generated exports out of a source release. The source archive excludes recordings, `.env`, the database, Git history, installed dependencies and test output. FFmpeg and Node.js must be installed separately.

## Release boundaries

- Imports use a selected 5, 15 or 30 minute window and temporarily retrieve full source tracks, limited to 750 MB combined. Full-stream analysis is not implemented. This final pass reused existing gameplay; it did not retest YouTube's live network availability. A YouTube refusal remains a visible, retriable failure.
- Phone fill uses a center crop and can crop opponents, HUD elements or facecams near the sides. Padded vertical preserves the full game frame.
- Accounts, tenant isolation, hosted storage, payments, quotas and retention/deletion controls are not implemented. Keep this build local.
- Windows is the tested platform. Broader creator recordings, alternate HUD layouts and other operating systems need evaluation after this beta.
- No new AI models were added or called during release verification.
