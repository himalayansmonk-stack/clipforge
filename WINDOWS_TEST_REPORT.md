# Windows installer verification

Build: ClipForge `0.5.0-beta.1`, Windows launcher/installer build 1. Tested on Windows x64 on 29 December 2026. The installer is unsigned.

## Passed

- Per-user installation into a separate folder with spaces and a long path. Runtime archives were verified before extraction. A corrupted runtime archive was rejected.
- Private Python **3.14.11**, Node.js **v26.15.1**, FFmpeg/FFprobe **9.1 essentials**, yt-dlp **2026.12.12** and all native Python dependency wheels loaded with system Python, Node.js and FFmpeg removed from the application's PATH.
- All **45 unit tests** passed under the private Python runtime.
- The full local media/link-import integration test passed under the private runtimes, including separate track acquisition/merge, source audio, all canvases, legacy audio restoration and prepared-source retry. Metadata lookup used local fixtures; this does not establish current availability of arbitrary YouTube videos.
- Desktop startup, duplicate-instance handling, a practice project and the production child-worker process passed.
- Four HTTP MP4 downloads passed full decode, H.264/AAC codec, duration, dimensions and original fixture-audio checks: 1280x720 landscape, 1080x1920 phone crop, 1080x1920 padded vertical and 1080x1080 square. Audio waveform correlations with the source were **0.99964** for each output.
- Saved trims/canvas and export history survived desktop exit and relaunch. Exiting during an active render left a recoverable job; retry finished it after relaunch. Cancellation stopped a real worker while retaining earlier downloads.
- The ordinary network setup path downloaded all pinned runtime archives and upgraded a running test installation. It stopped the engine and preserved saved edits and export history.
- Uninstall removed the application and private runtimes while preserving the database, original source bytes, edits and exports outside the installation directory.
- The final installer was tested again after removing local build-path metadata. Its checksum matched the frozen setup executable used by the final installed-app test. Python wheel versions, source URLs and hashes are locked for rebuilding.

These checks used synthetic video and nonmusical noise. No new AI models were added or called. This was an isolated installation folder on the existing Windows host, with runtime directories removed from PATH; it was not a fresh Windows VM. Other operating systems and Windows ARM64/32-bit installations were not validated. The experimental Wukong detector and media limits are unchanged; see RELEASE_CHECKS.md and README.md.

## Repeat the opt-in installation test

Use a separate Windows test account or VM with no existing ClipForge installation:

```powershell
python -B tests/windows_installer_smoke.py --installer C:\ClipForgeBuild\output\ClipForge-0.5.0-beta.1-windows-x64-setup.exe --out C:\ClipForgeTest --runtime-cache C:\ClipForgeBuild\downloads --network-upgrade
```

The output folder must not exist. The harness freezes the setup executable, records its hash, uses a separate data folder, generates test media, performs the checks, then uninstalls the test application while retaining its verification report and data.
