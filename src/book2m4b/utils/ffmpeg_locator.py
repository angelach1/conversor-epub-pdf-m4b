"""Localizador de los binarios ffmpeg y ffprobe en Windows y sistemas compatibles."""

import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

from book2m4b.core.exceptions import FFmpegNotFoundError


@dataclass(frozen=True, slots=True)
class FFmpegPaths:
    """Rutas absolutas a los ejecutables de ffmpeg y ffprobe."""

    ffmpeg: Path
    ffprobe: Path


def _candidate_bin_dirs() -> list[Path]:
    """Devuelve posibles carpetas `assets/bin` donde buscar ejecutables locales."""
    candidates: list[Path] = [Path.cwd() / "assets" / "bin"]

    # En ejecución empaquetada (PyInstaller) o desde src/
    if getattr(sys, "frozen", False):
        candidates.append(Path(sys.executable).resolve().parent / "assets" / "bin")
    else:
        # <repo>/src/book2m4b/utils/ffmpeg_locator.py -> <repo>/assets/bin
        repo_root = Path(__file__).resolve().parents[3]
        candidates.append(repo_root / "assets" / "bin")

    return candidates


def _find_binary(name: str) -> Path | None:
    """Busca un binario primero en `assets/bin/` y luego en el PATH del sistema."""
    exe_name = f"{name}.exe" if sys.platform == "win32" else name

    for bin_dir in _candidate_bin_dirs():
        local_path = bin_dir / exe_name
        if local_path.is_file():
            return local_path.resolve()

    system_path = shutil.which(exe_name) or shutil.which(name)
    if system_path:
        return Path(system_path).resolve()

    return None


def locate_ffmpeg() -> FFmpegPaths:
    """Localiza `ffmpeg` y `ffprobe` o lanza `FFmpegNotFoundError` si falta alguno."""
    ffmpeg_path = _find_binary("ffmpeg")
    ffprobe_path = _find_binary("ffprobe")

    missing: list[str] = []
    if ffmpeg_path is None:
        missing.append("ffmpeg")
    if ffprobe_path is None:
        missing.append("ffprobe")

    if missing:
        missing_str = " y ".join(missing)
        raise FFmpegNotFoundError(
            f"No se encontró {missing_str} en 'assets/bin/' ni en el PATH del sistema. "
            "En Windows puedes instalarlo ejecutando: winget install Gyan.FFmpeg"
        )

    return FFmpegPaths(ffmpeg=ffmpeg_path, ffprobe=ffprobe_path)
