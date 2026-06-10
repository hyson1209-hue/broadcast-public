"""ffmpeg/ffprobe 실행 파일 경로 탐색 (PATH 우선, winget 설치 경로 폴백)."""

import os
import shutil
from pathlib import Path


def find_tool(name: str) -> str:
    found = shutil.which(name)
    if found:
        return found
    packages = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Packages"
    if packages.exists():
        for exe in packages.glob(f"Gyan.FFmpeg*/**/bin/{name}.exe"):
            return str(exe)
    raise RuntimeError(f"{name} 실행 파일을 찾을 수 없습니다. ffmpeg 설치 및 PATH를 확인하세요.")
