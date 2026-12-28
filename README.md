# Phone capture bridge

Import camera files over Wi-Fi without deleting the originals. The importer checks the folder twice before copying a file. It checks size and modification time again after transfer.

Follow [the install guide](AGENT-INSTALL.md). On your own Android device, enable Wireless debugging on a trusted network. Pair through Android Studio or run `adb pair HOST:PAIRING_PORT` and enter the code at the prompt. In bridge.json set endpoint to the host and connection port shown on the main Wireless debugging screen. That port can change after reconnecting.

Run `python bridge.py once` for two scans or `python bridge.py follow` to keep polling. Stop with Ctrl+C. Turn off debugging when finished. The default imports all eligible files in the camera folder, including older takes. Check disk space first, or limit the import with `--since`.

## Skip older files

| Option | What it imports |
| --- | --- |
| `--since 24h` | Files modified in the last 24 hours. Use `s`, `m`, `h`, `d` or `w`. |
| `--since 2026-01-31T09:00` | Files modified at or after that time. Without an offset it means local time on this computer. |
| `--since baseline` | Only files that appear or change after the first scan. Works with `follow`. |

Ages and times use the modification time reported by the phone, so a wrong phone clock shifts the cutoff. An age is measured once, when the command starts. A baseline is kept in memory. Restarting takes a new one, so takes recorded while the importer was stopped are skipped. Use an ISO time when that matters.

## Import

Use a local destination subfolder on a filesystem with hard links. Run one importer. MP4, MOV, JPG and JPEG names may contain ASCII letters, digits, spaces, dots, underscores and hyphens. Start names with a letter, digit, underscore or hyphen. Other names and nested folders are skipped. A take name comes from the endpoint, remote path, size, modification time and strip mode. Changing endpoints or modes can import duplicates. A replacement with identical size and time can be missed.

With strip enabled, FFmpeg re-encodes the first picture or video and optional first audio track, dropping source metadata and chapters. Quality can change. Temporary originals touch local disk. Inspect results before sharing. Visible details and speech can still identify people. Set strip to false for original bytes including location data.

For large takes, set `"strip_mode": "copy"` in bridge.json or pass `--strip-mode copy`. It overrides strip:

| Mode | Video | Speed and quality |
| --- | --- | --- |
| `reencode` | Same as `"strip": true`. Writes H.264 MP4. | Slow on 4K60. Some quality loss. |
| `copy` | Copies the first video and optional first audio track unchanged into a new file, dropping container metadata, chapters and other tracks. Keeps MP4 or MOV. | Fast. No quality loss. |
| `none` | Same as `"strip": false`. Keeps the original bytes and all metadata. | Fastest. |

Copy mode keeps anything the camera wrote inside the video or audio stream itself. Use reencode if that matters. Photos are re-encoded in both copy and reencode modes, because EXIF location data sits inside the JPEG.

For a home screen shortcut, copy launcher/links.example.json to launcher/links.json and set trusted HTTPS links. Serve only launcher/ on your own private HTTPS site. Open it on mobile and choose Add to Home Screen if supported. The shortcut opens links. It cannot control the importer or reach a desktop loopback address.

MIT covers this source. FFmpeg and Android SDK tools are separate installs with their own licenses.

The FFmpeg build needs libx264. Tests use pytest. Both are external dependencies with their own licenses. No binaries are included.
