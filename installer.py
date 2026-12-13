"""Copy only approved game assets, never extract archive paths to disk."""
import hashlib
import os
import re
import shutil
import stat
import struct
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

import py7zr
import rarfile
from py7zr.io import Py7zIO, WriterFactory

from steam import is_reparse, normal_cstrike

MAX_FILES = 8192
MAX_MEMBER = 768 * 1024**2
MAX_EXPANDED = 2 * 1024**3
ASSETS = {
    "maps": {".bsp", ".nav", ".ain", ".res"},
    "materials": {".vmt", ".vtf"},
    "sound": {".wav", ".mp3"},
    "models": {".mdl", ".vvd", ".vtx", ".phy", ".ani"},
}
RESERVED = re.compile(r"(?i)^(CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|COM[0-9¹²³]|LPT[0-9¹²³])(?:\.|$)")


def safe_parts(name):
    parts = name.replace("\\", "/").removesuffix("/").split("/")
    if (len(parts) > 36 or len(name) > 600 or any(
        not p or p in {".", ".."} or len(p) > 160 or p.endswith((".", " "))
        or p.startswith((" ", "-")) or RESERVED.match(p)
        or re.search(r'[<>:"|?*\x00-\x1f\x7f]', p) for p in parts
    )):
        raise ValueError(f"Unsicherer Archivpfad: {name!r}")
    return parts


def mapped_path(parts):
    suffix = PurePosixPath(parts[-1]).suffix.lower()
    for index, component in enumerate(parts[:-1]):
        key = component.casefold()
        if key == "sounds":
            key = "sound"
        if key in ASSETS:
            if suffix in ASSETS[key]:
                if key == "maps" and suffix in {".bsp", ".nav", ".res"}:
                    return PurePosixPath(key, parts[-1])
                return PurePosixPath(key, *parts[index + 1:])
            if key == "maps" and suffix == ".txt" and len(parts) == index + 2:
                return PurePosixPath("maps", parts[-1])
            return None
    if suffix in {".bsp", ".nav", ".res"}:
        return PurePosixPath("maps", parts[-1])
    return None


@dataclass(frozen=True)
class Member:
    name: str
    packed: object
    size: int
    directory: bool = False
    special: bool = False


@dataclass(frozen=True)
class Asset:
    relative: PurePosixPath
    staged: Path
    member: Member


def plan(members, stage):
    seen, destinations, assets = set(), set(), []
    total, ignored = 0, 0
    for index, member in enumerate(members):
        if index >= MAX_FILES:
            raise ValueError("Zu viele Archiveinträge.")
        parts = safe_parts(member.name)
        key = "/".join(parts).casefold()
        if key in seen or member.special:
            raise ValueError(f"Link, Sonderdatei oder doppelter Eintrag: {member.name}")
        seen.add(key)
        if member.directory:
            continue
        total += member.size
        if not 0 <= member.size <= MAX_MEMBER or total > MAX_EXPANDED:
            raise ValueError("Archiv überschreitet das Entpacklimit.")
        relative = mapped_path(parts)
        if relative is None:
            ignored += 1
            continue
        key = relative.as_posix().casefold()
        if key in destinations:
            raise ValueError(f"Mehrere Dateien ergeben dasselbe Installationsziel: {relative}")
        destinations.add(key)
        assets.append(Asset(relative, stage / str(index), member))
    maps = [asset.relative for asset in assets if asset.relative.suffix.lower() == ".bsp"]
    if not maps:
        raise ValueError("Das Paket enthält keine installierbare BSP-Map.")
    map_stems = {path.stem.casefold() for path in maps}
    filtered = [asset for asset in assets if asset.relative.suffix.lower() != ".txt"
                or asset.relative.stem.casefold() in map_stems]
    return filtered, ignored + len(assets) - len(filtered)


def copy_member(source, target, expected):
    count = 0
    with target.open("xb") as output:
        while chunk := source.read(256 * 1024):
            count += len(chunk)
            if count > expected:
                raise ValueError("Eine Archivdatei ist größer als angekündigt.")
            output.write(chunk)
    if count != expected:
        raise ValueError("Eine Archivdatei ist unvollständig.")


class StageWriter(Py7zIO):
    def __init__(self, asset):
        self.file = asset.staged.open("x+b")
        self.limit = asset.member.size

    def write(self, data):
        if self.file.tell() + len(data) > self.limit:
            raise ValueError("7z-Eintrag überschreitet die angekündigte Größe.")
        return self.file.write(data)

    def read(self, size=None):
        return self.file.read(-1 if size is None else size)

    def seek(self, offset, whence=0):
        return self.file.seek(offset, whence)

    def flush(self):
        self.file.flush()

    def size(self):
        return os.fstat(self.file.fileno()).st_size

    def close(self):
        self.file.close()


class StageFactory(WriterFactory):
    def __init__(self, assets):
        self.assets = {"/".join(safe_parts(a.member.name)): a for a in assets}
        self.writers = []

    def create(self, filename):
        writer = StageWriter(self.assets[filename])
        self.writers.append(writer)
        return writer

    def close(self):
        for writer in self.writers:
            writer.close()


def rar_tools():
    candidates = []
    for name in ("ProgramFiles", "ProgramFiles(x86)"):
        if os.environ.get(name):
            root = Path(os.environ[name])
            candidates.extend((root / "WinRAR/UnRAR.exe", root / "7-Zip/7z.exe"))
    for candidate in candidates:
        if candidate.is_file():
            if candidate.name.lower() == "unrar.exe":
                rarfile.UNRAR_TOOL = str(candidate)
            else:
                rarfile.SEVENZIP_TOOL = str(candidate)
    if os.name == "nt":
        tar = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32/tar.exe"
        if tar.is_file():
            rarfile.BSDTAR_TOOL = str(tar)


def unpack(archive, display_name, stage):
    extension = Path(display_name).suffix.lower()
    if archive.stat().st_size > MAX_MEMBER:
        raise ValueError("Archiv zu groß.")
    if extension == ".bsp":
        assets, ignored = plan([Member(safe_parts(display_name)[-1], None, archive.stat().st_size)], stage)
        with archive.open("rb") as source:
            copy_member(source, assets[0].staged, assets[0].member.size)
    elif extension == ".zip":
        with zipfile.ZipFile(archive) as zf:
            members = (Member(i.orig_filename, i, i.file_size, i.is_dir(),
                              bool(i.flag_bits & 1) or stat.S_IFMT(i.external_attr >> 16)
                              not in {0, stat.S_IFDIR, stat.S_IFREG}) for i in zf.infolist())
            assets, ignored = plan(members, stage)
            for asset in assets:
                with zf.open(asset.member.packed) as source:
                    copy_member(source, asset.staged, asset.member.size)
    elif extension == ".rar":
        rar_tools()
        try:
            with rarfile.RarFile(archive, errors="strict") as rf:
                if rf.needs_password() or len(rf.volumelist()) != 1:
                    raise ValueError("Passwortgeschützte oder mehrteilige RAR-Archive werden nicht unterstützt.")
                members = (Member(i.filename, i, i.file_size, i.is_dir(),
                                  not (i.is_file() or i.is_dir()) or bool(i.file_redir)
                                  or (i.host_os == rarfile.RAR_OS_UNIX and
                                      stat.S_IFMT(i.mode) not in {0, stat.S_IFREG, stat.S_IFDIR}))
                           for i in rf.infolist())
                assets, ignored = plan(members, stage)
                for asset in assets:
                    with rf.open(asset.member.packed) as source:
                        copy_member(source, asset.staged, asset.member.size)
        except rarfile.Error as error:
            raise ValueError(f"RAR konnte nicht gelesen werden. Für manche RAR-Formate wird WinRAR oder 7-Zip benötigt. ({error})") from error
    elif extension == ".7z":
        with archive.open("rb") as source, py7zr.SevenZipFile(source, max_extract_size=MAX_EXPANDED) as zf:
            if zf.needs_password():
                raise ValueError("Passwortgeschützte 7z-Archive werden nicht unterstützt.")
            members = (Member(i.filename, None, i.uncompressed or 0, i.is_directory,
                              not (i.is_directory or i.is_file)) for i in zf.list())
            assets, ignored = plan(members, stage)
            writers = StageFactory(assets)
            try:
                zf.extract(targets=[a.member.name for a in assets], factory=writers)
            finally:
                writers.close()
    else:
        raise ValueError("Unterstützte Formate: ZIP, RAR, 7z und BSP.")
    for asset in assets:
        if asset.staged.stat().st_size != asset.member.size:
            raise ValueError(f"Unvollständig entpackt: {asset.relative}")
        if asset.relative.suffix.lower() == ".bsp":
            with asset.staged.open("rb") as source:
                header = source.read(8)
            if len(header) < 8 or header[:4] != b"VBSP" or not 17 <= struct.unpack("<I", header[4:])[0] <= 21:
                raise ValueError(f"Keine gültige Source-BSP-Kennung: {asset.relative}")
    return assets, ignored


def checked_destination(root, relative, create=False, directories=None):
    current = root
    for index, part in enumerate(relative.parts):
        if current.is_dir():
            candidates = [p for p in current.iterdir() if p.name.casefold() == part.casefold()]
        else:
            candidates = []
        if len(candidates) > 1:
            raise ValueError(f"Mehrdeutiger Zielpfad: {relative}")
        current = candidates[0] if candidates else current / part
        is_parent = index < len(relative.parts) - 1
        try:
            info = current.lstat()
        except FileNotFoundError:
            if create and is_parent:
                try:
                    current.mkdir()
                    directories.append(current)
                except FileExistsError:
                    pass
                info = current.lstat()
            else:
                continue
        if is_reparse(info) or not (stat.S_ISDIR(info.st_mode) if is_parent else stat.S_ISREG(info.st_mode)):
            raise ValueError(f"Unsicheres oder ungeeignetes Ziel: {current}")
    return current


def same_file(left, right):
    if left.stat().st_size != right.stat().st_size:
        return False
    with left.open("rb") as a, right.open("rb") as b:
        return hashlib.file_digest(a, "sha256").digest() == hashlib.file_digest(b, "sha256").digest()


def commit(root, assets):
    pending, identical, conflicts = [], 0, []
    for asset in assets:
        target = checked_destination(root, asset.relative)
        if not target.exists():
            pending.append(asset)
        elif same_file(target, asset.staged):
            identical += 1
        else:
            conflicts.append(str(asset.relative))
    if conflicts:
        raise ValueError("Installation wegen vorhandener, anderer Dateien abgebrochen:\n"
                         + "\n".join(conflicts[:12]) + (f"\n… und {len(conflicts)-12} weitere" if len(conflicts) > 12 else ""))
    written, directories = [], []
    try:
        for asset in pending:
            target = checked_destination(root, asset.relative, True, directories)
            with tempfile.NamedTemporaryFile(dir=target.parent, prefix=".css-map-", delete=False) as temp:
                temporary = Path(temp.name)
                try:
                    with asset.staged.open("rb") as source:
                        shutil.copyfileobj(source, temp, 256 * 1024)
                    temp.close()
                    identity = temporary.stat()
                    if os.name == "nt":
                        temporary.rename(target)  # Windows rename refuses an existing destination.
                    else:
                        os.link(temporary, target)
                    written.append((target, identity))
                finally:
                    temp.close()
                    temporary.unlink(missing_ok=True)
    except (OSError, ValueError) as error:
        leftovers = []
        for target, identity in reversed(written):
            try:
                if os.path.samestat(target.lstat(), identity):
                    target.unlink()
            except FileNotFoundError:
                pass
            except OSError:
                leftovers.append(str(target))
        for directory in reversed(directories):
            try:
                directory.rmdir()
            except OSError:
                pass
        if leftovers:
            raise ValueError(f"{error}\nRücknahme fehlgeschlagen:\n" + "\n".join(leftovers)) from error
        raise
    return len(written), identical


def install(archive, display_name, root, status):
    root = normal_cstrike(root)
    with tempfile.TemporaryDirectory(prefix="css-map-stage-") as folder:
        status("Archiv prüfen und entpacken …")
        assets, ignored = unpack(archive, display_name, Path(folder))
        status("Dateikonflikte prüfen und installieren …")
        written, identical = commit(root, assets)
    map_names = [a.relative.stem for a in assets if a.relative.suffix.lower() == ".bsp"]
    return map_names, written, identical, ignored
