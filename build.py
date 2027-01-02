#!/usr/bin/env python3
"""Build a standalone app with PyInstaller (build-time dependency only).

Usage:
    python -m pip install pyinstaller
    python build.py            # one-file: dist/OpenScreenTime.exe | .app | OpenScreenTime
    python build.py --onedir   # folder build under dist/
    python build.py --target-arch arm64   # macOS only; needs python.org universal2 Python
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BIN_NAME = "OpenScreenTime"
ASSETS = ("icon.ico", "icon.png", "icon.icns")


def platform_icon() -> Path | None:
    if sys.platform == "win32":
        return ROOT / "assets" / "icon.ico"
    if sys.platform == "darwin":
        return ROOT / "assets" / "icon.icns"
    return None


def built_target(onedir: bool) -> Path:
    if sys.platform == "win32":
        return ROOT / "dist" / BIN_NAME / f"{BIN_NAME}.exe" if onedir else ROOT / "dist" / f"{BIN_NAME}.exe"
    if sys.platform == "darwin":
        return ROOT / "dist" / f"{BIN_NAME}.app"
    return ROOT / "dist" / BIN_NAME / BIN_NAME if onedir else ROOT / "dist" / BIN_NAME


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build Open Screen Time with PyInstaller")
    parser.add_argument("--onedir", action="store_true", help="emit a folder instead of a single executable")
    parser.add_argument(
        "--target-arch",
        choices=("x86_64", "arm64", "universal2"),
        help="macOS only: build for another architecture from a universal2 Python installation",
    )
    args = parser.parse_args(argv)
    if args.target_arch and sys.platform != "darwin":
        parser.error("--target-arch is only valid on macOS")

    if shutil.which("pyinstaller") is None:
        try:
            import PyInstaller  # noqa: F401
        except ImportError:
            print("PyInstaller is not installed. Run: python -m pip install pyinstaller", file=sys.stderr)
            return 2

    if not all((ROOT / "assets" / name).exists() for name in ASSETS):
        subprocess.run([sys.executable, str(ROOT / "tools" / "make_icon.py")], check=True)

    icon = platform_icon()
    sep = ";" if sys.platform == "win32" else ":"
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--windowed",
        "--onefile" if not args.onedir else "--onedir",
        "--name",
        BIN_NAME,
    ]
    if icon is not None:
        cmd += ["--icon", str(icon)]
    if sys.platform == "darwin":
        cmd += ["--osx-bundle-identifier", "com.openscreentime.app"]
        if args.target_arch:
            cmd += ["--target-arch", args.target_arch]
    cmd += [
        "--paths",
        str(ROOT / "src"),
        "--add-data",
        f"{ROOT / 'assets' / 'icon.ico'}{sep}assets",
        "--add-data",
        f"{ROOT / 'assets' / 'icon.png'}{sep}assets",
        "--distpath",
        str(ROOT / "dist"),
        "--workpath",
        str(ROOT / "build"),
        "--specpath",
        str(ROOT / "build"),
        str(ROOT / "run.pyw"),
    ]
    print("running:", " ".join(cmd))
    result = subprocess.run(cmd, cwd=str(ROOT))
    if result.returncode == 0:
        print(f"built: {built_target(args.onedir)}")
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
