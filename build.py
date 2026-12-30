#!/usr/bin/env python3
"""Build a standalone Windows executable with PyInstaller (build-time dependency only).

Usage:
    python -m pip install pyinstaller
    python build.py            # one-file dist/OpenScreenTime.exe
    python build.py --onedir   # folder build dist/OpenScreenTime/OpenScreenTime.exe
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build Open Screen Time with PyInstaller")
    parser.add_argument("--onedir", action="store_true", help="emit a folder instead of a single exe")
    args = parser.parse_args(argv)

    if shutil.which("pyinstaller") is None:
        try:
            import PyInstaller  # noqa: F401
        except ImportError:
            print("PyInstaller is not installed. Run: python -m pip install pyinstaller", file=sys.stderr)
            return 2

    icon = ROOT / "assets" / "icon.ico"
    if not icon.exists():
        subprocess.run([sys.executable, str(ROOT / "tools" / "make_icon.py")], check=True)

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
        "OpenScreenTime",
        "--icon",
        str(icon),
        "--paths",
        str(ROOT / "src"),
        "--add-data",
        f"{icon}{sep}assets",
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
        target = ROOT / "dist" / ("OpenScreenTime" if args.onedir else "OpenScreenTime.exe")
        print(f"built: {target}")
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
