"""Locate installed AppID 240 and invoke Steam without a shell."""
import os
import re
import subprocess
from pathlib import Path

APP_ID = "240"
MAP_NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,126}")
REPARSE = 0x400


def is_reparse(info):
    import stat
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & REPARSE)


def normal_cstrike(folder):
    for path in (folder, folder / "cstrike"):
        if (path.name.casefold() == "cstrike" and path.is_dir()
                and (path / "gameinfo.txt").is_file()):
            gameinfo = (path / "gameinfo.txt").read_text(encoding="utf-8-sig", errors="replace")
            if not re.search(r'(?im)^\s*"?SteamAppId"?\s+"?240"?(?=\s|$)', gameinfo):
                raise ValueError("Die gameinfo.txt weist diesen Ordner nicht als CS:S (AppID 240) aus.")
            return path.resolve(strict=True)
    raise ValueError("Bitte den CS:S-Spielordner oder seinen cstrike-Ordner auswählen.")


def steam_roots():
    candidates = []
    if os.name == "nt":
        import winreg
        for hive, subkey, value in (
            (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath"),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam", "InstallPath"),
        ):
            try:
                with winreg.OpenKey(hive, subkey) as key:
                    candidates.append(Path(winreg.QueryValueEx(key, value)[0]))
            except OSError:
                pass
    for var in ("ProgramFiles(x86)", "ProgramFiles"):
        if os.environ.get(var):
            candidates.append(Path(os.environ[var]) / "Steam")
    return list(dict.fromkeys(path.resolve() for path in candidates if path.is_dir()))


def vdf_unescape(value):
    return re.sub(r'\\([\\"])', r'\1', value)


def libraries(root):
    locations = [root]
    for registry in (root / "steamapps/libraryfolders.vdf", root / "config/libraryfolders.vdf"):
        try:
            data = registry.read_text(encoding="utf-8-sig", errors="replace")
        except OSError:
            continue
        for value in re.findall(r'(?im)^\s*"(?:path|[0-9]+)"\s+"((?:\\.|[^"\\])*)"', data):
            path = Path(vdf_unescape(value))
            if path.is_absolute() and path.is_dir():
                locations.append(path)
    return list(dict.fromkeys(locations))


def detect():
    roots = steam_roots()
    found = []
    for root in roots:
        for library in libraries(root):
            apps = library / "steamapps"
            try:
                data = (apps / f"appmanifest_{APP_ID}.acf").read_text(encoding="utf-8-sig")
                match = re.search(r'(?im)^\s*"installdir"\s+"([^"\\/:]+)"', data)
                if match and match[1] not in {".", ".."}:
                    found.append(normal_cstrike(apps / "common" / match[1]))
            except (OSError, ValueError):
                continue
    exe = next((root / "steam.exe" for root in roots if (root / "steam.exe").is_file()), None)
    return list(dict.fromkeys(found)), exe


def installed_maps(root):
    directory = root / "maps"
    if not directory.exists():
        return []
    if is_reparse(directory.lstat()):
        raise ValueError("maps ist eine Verknüpfung und wird nicht eingelesen.")
    return sorted((p.stem for p in directory.glob("*.bsp")
                   if p.is_file() and not is_reparse(p.lstat())), key=str.casefold)


def launch_map(steam_exe, root, name):
    if not MAP_NAME.fullmatch(name) or name.endswith("."):
        raise ValueError("Dieser Mapname lässt sich nicht sicher als Startargument übergeben.")
    if name not in installed_maps(root):
        raise ValueError("Die ausgewählte BSP liegt nicht im maps-Ordner.")
    if steam_exe and steam_exe.is_file():
        subprocess.Popen([str(steam_exe), "-applaunch", APP_ID, "+map", name], shell=False)
    elif os.name == "nt":
        from urllib.parse import quote
        os.startfile(f"steam://run/{APP_ID}//{quote('+map ' + name, safe='')}/")
    else:
        raise ValueError("Steam wurde nicht gefunden.")
