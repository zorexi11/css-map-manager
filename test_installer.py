import os
import stat
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import py7zr

from installer import install, safe_parts
from steam import installed_maps, launch_map, libraries

BSP = b"VBSP\x14\x00\x00\x00"


class InstallTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.parent = Path(self.tmp.name)
        self.root = self.parent / "cstrike"
        self.root.mkdir()
        (self.root / "gameinfo.txt").write_text("SteamAppId 240\n")

    def zip(self, entries):
        path = self.parent / "example.zip"
        with zipfile.ZipFile(path, "w") as archive:
            for name, data in entries:
                archive.writestr(name, data)
        return path

    def run_install(self, archive):
        return install(archive, archive.name, self.root, lambda _: None)

    def test_zip_install_and_repeat(self):
        path = self.zip([("wrapper/cstrike/maps/test.bsp", BSP),
                         ("wrapper/cstrike/maps/test.nav", b"nav"),
                         ("wrapper/cstrike/materials/test.vtf", b"texture"),
                         ("wrapper/cstrike/sounds/ambience/test.wav", b"sound"),
                         ("wrapper/cstrike/models/test.mdl", b"model"),
                         ("wrapper/cstrike/cfg/autoexec.cfg", b"script"),
                         ("wrapper/cstrike/maps/code.exe", b"MZ")])
        self.assertEqual(self.run_install(path), (["test"], 5, 0, 2))
        self.assertEqual(self.run_install(path), (["test"], 0, 5, 2))
        self.assertEqual(installed_maps(self.root), ["test"])
        self.assertEqual((self.root / "sound/ambience/test.wav").read_bytes(), b"sound")
        self.assertFalse((self.root / "maps/code.exe").exists())

    def test_bad_paths_rejected_before_any_write(self):
        for path in ("../x.exe", "/maps/e.bsp", "C:/test.bsp", "maps/x.bsp:evil",
                     "maps/CON.bsp", "maps/COM¹.txt", "maps/file.bsp.", "maps/dir/../../x"):
            with self.subTest(path=path):
                archive = self.zip([("valid.bsp", BSP), (path, b"no")])
                with self.assertRaises(ValueError):
                    self.run_install(archive)
                self.assertFalse((self.root / "maps").exists())

    def test_zip_symlink_rejected(self):
        info = zipfile.ZipInfo("maps/link.vtf")
        info.create_system = 3
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        archive = self.zip([("valid.bsp", BSP), (info, b"../elsewhere")])
        with self.assertRaisesRegex(ValueError, "Sonderdatei"):
            self.run_install(archive)

    def test_conflict_aborts_whole_install(self):
        maps = self.root / "maps"
        maps.mkdir()
        (maps / "test.bsp").write_bytes(BSP + b"original")
        path = self.zip([("Maps/Other.bsp", BSP), ("Maps/TEST.bsp", BSP)])
        with self.assertRaisesRegex(ValueError, "vorhandener"):
            self.run_install(path)
        self.assertFalse((maps / "Other.bsp").exists())
        self.assertEqual((maps / "test.bsp").read_bytes(), BSP + b"original")

    def test_7z_import(self):
        path = self.parent / "test.7z"
        with py7zr.SevenZipFile(path, "w") as archive:
            archive.writestr(BSP, "pack/maps/second.bsp")
            archive.writestr(b"abc", "pack/materials/test.vtf")
            archive.writestr(b"bad", "pack/install.cmd")
        self.assertEqual(self.run_install(path), (["second"], 2, 0, 1))

    def test_failure_rolls_back_new_writes(self):
        archive = self.zip([("first.bsp", BSP), ("second.bsp", BSP)])
        operation = Path.rename if os.name == "nt" else os.link
        calls = 0

        def rename(source, destination):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise PermissionError("simulated")
            return operation(source, destination)

        module, attribute = (Path, "rename") if os.name == "nt" else (os, "link")
        with patch.object(module, attribute, rename):
            with self.assertRaises(PermissionError):
                self.run_install(archive)
        self.assertFalse((self.root / "maps").exists())

    def test_steam_launch_arguments(self):
        maps = self.root / "maps"
        maps.mkdir()
        (maps / "test.bsp").write_bytes(BSP)
        exe = self.parent / "Steam.exe"
        exe.touch()
        with patch("steam.subprocess.Popen") as popen:
            launch_map(exe, self.root, "test")
            popen.assert_called_once_with([str(exe), "-applaunch", "240", "+map", "test"], shell=False)
            with self.assertRaises(ValueError):
                launch_map(exe, self.root, "test;quit")

    def test_vdf_recognizes_library_paths(self):
        library = self.parent / "Other Library"
        library.mkdir()
        (self.parent / "steamapps").mkdir()
        escaped = str(library).replace("\\", "\\\\")
        (self.parent / "steamapps/libraryfolders.vdf").write_text(
            '"libraryfolders"\n{\n"1"\n{\n"path" "' + escaped + '"\n}\n}\n')
        self.assertEqual(libraries(self.parent), [self.parent, library])


if __name__ == "__main__":
    unittest.main()
