# Maintenance guide

## Components and local data

- `app.py` is the Tkinter desktop entry point.
- `banana.py` reads public GameBanana endpoints for the [CS:S Maps category](https://gamebanana.com/mods/cats/5535), including the [batch statistics API](https://api.gamebanana.com/docs/endpoints/Core/Item/Data). Network requests are paced at one per second. The client caches recent responses and observes `Retry-After` when supplied.
- `installer.py` stages ZIP, 7z, RAR and BSP content in temporary storage before copying supported file types to the selected game folder. Conflicting existing files abort the package. Identical files are skipped. The installer attempts to roll back new writes on failure. BSP contents still run through the game engine when a map is loaded.
- `steam.py` locates app ID 240 and launches Steam. `favorites.py` stores a local list under `%LOCALAPPDATA%\CSS Map Manager\favorites.json`. The app uses public GameBanana requests without an account or API token. Browsing and online installs send requests to GameBanana. Local paths and the favorites file stay on the device.

The maximum download and individual file size is 768 MiB. The limit on advertised unpacked content is 2 GiB. RAR extraction may require a local copy of UnRAR, 7-Zip, or Windows `tar.exe`, depending on the archive.

## Source releases

1. Update `RELEASE_NOTES.md` so its first heading matches the version and run the Windows tests.
2. Push the release commit and a tag such as `v1.1.1` after CI is green.
3. Run the workflow for the tag. For example, `gh workflow run ci.yml --ref v1.1.1`.
4. Review the resulting release draft and publish it when ready. GitHub provides ZIP and tar.gz source archives for the tag.

The source release installs dependencies separately. The direct runtime dependencies are Pillow (MIT-CMU), py7zr (LGPL-2.1-or-later), and rarfile (ISC). [PyInstaller's bundling exception](https://pyinstaller.org/en/stable/license.html) still leaves the licenses of bundled dependencies in effect. Before distributing an executable, review its full dependency set and satisfy the applicable notice, source availability, and replacement or relinking obligations. Build artifacts in CI are used to verify packaging.

For bug reports, include the Windows version, app version, steps, and the public GameBanana submission URL if relevant. Redact personal paths and any private data from logs and screenshots.
