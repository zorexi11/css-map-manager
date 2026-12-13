# CS:S Map Manager

A Windows desktop app for finding Counter-Strike: Source maps on GameBanana, installing compatible map packages, and launching loose maps through Steam. The desktop interface is in German.

## What it does

- Browse, search and rank the CS:S map catalog. Filter by category and publication year, and view screenshots and counts when GameBanana supplies them.
- Save favorites locally. The list and the last saved counts are available offline.
- Download a package through GameBanana or import a local ZIP, 7z, RAR or Source BSP.
- Detect the Steam installation for app ID 240, list loose BSPs in `cstrike/maps`, and launch a selected map through Steam.

## Run on Windows

Install Python 3.13 x64 with the Windows Python Launcher and Tcl/Tk. Open `Start.cmd` from the extracted source directory, or run these commands from PowerShell:

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
```

In the app, use **Ordner wählen …** if Steam detection misses the game. Choose the game directory or its `cstrike` directory. **Anwenden** applies the filters, **Download & installieren** installs the selected package, and **Lokales Archiv installieren …** imports a local file. Close a running game before using **Map über Steam starten**.

Keyword results follow GameBanana relevance. A filtered page can be empty while **Weiter** is still available. **Rangliste** keeps the upstream positions when the year filter hides entries. Installed maps in stock VPKs and `cstrike/custom` are outside the loose-map list.

## Tests and local build

```powershell
.\.venv\Scripts\python.exe -m unittest -v
```

The tests use temporary directories and simulated API responses. They require neither Steam nor a GameBanana account. Run `Build.cmd` to build an unsigned Windows x64 executable locally under `dist/`. The GitHub workflow tests and builds on Windows and can prepare a draft source release.

See the [technical and release guide](docs/maintenance.md) and [German documentation for 1.1](README.de.md).

## License and credits

The application source is licensed under the [MIT License](LICENSE). GameBanana submissions, Counter-Strike: Source, Steam, and third-party libraries have their own rights and terms.

This is an independent community tool for GameBanana and Counter-Strike: Source. The repository and source releases contain the application code and tests. Map creators retain credit on their submission pages, which are linked from the app.
