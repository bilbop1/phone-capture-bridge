# Phone capture bridge

Import camera files over Wi-Fi without deleting the originals. The importer checks the folder twice before copying a file. It checks size and modification time again after transfer.

Follow [the install guide](AGENT-INSTALL.md). On your own Android device, enable Wireless debugging on a trusted network. Pair through Android Studio or run `adb pair HOST:PAIRING_PORT` and enter the code at the prompt. In bridge.json set endpoint to the host and connection port shown on the main Wireless debugging screen. That port can change after reconnecting.

Run `python bridge.py once` for two scans or `python bridge.py follow` to keep polling. Stop with Ctrl+C. Turn off debugging when finished. The default imports all eligible files in the camera folder, including older takes. Check disk space first.

Use a local destination subfolder on a filesystem with hard links. Run one importer. MP4, MOV, JPG and JPEG names may contain ASCII letters, digits, spaces, dots, underscores and hyphens. Start names with a letter, digit, underscore or hyphen. Other names and nested folders are skipped. A take name comes from the endpoint, remote path, size, modification time and strip setting. Changing endpoints can import duplicates. A replacement with identical size and time can be missed.

With strip enabled, FFmpeg re-encodes the first picture or video and optional first audio track, dropping source metadata and chapters. Quality can change. Temporary originals touch local disk. Inspect results before sharing. Visible details and speech can still identify people. Set strip to false for original bytes including location data.

For a home screen shortcut, copy launcher/links.example.json to launcher/links.json and set trusted HTTPS links. Serve only launcher/ on your own private HTTPS site. Open it on mobile and choose Add to Home Screen if supported. The shortcut opens links. It cannot control the importer or reach a desktop loopback address.

MIT covers this source. FFmpeg and Android SDK tools are separate installs with their own licenses.

The FFmpeg build needs libx264. Tests use pytest. Both are external dependencies with their own licenses. No binaries are included.
