"""Ejecución segura de ffmpeg y ffprobe en Windows y utilidades de audio."""

import subprocess
import sys
from pathlib import Path

from book2m4b.core.exceptions import PackagingError
from book2m4b.utils.ffmpeg_locator import locate_ffmpeg


def _subprocess_kwargs() -> dict[str, object]:
    """Devuelve argumentos estándar para ocultar ventanas de consola en Windows."""
    if sys.platform == "win32":
        return {"creationflags": subprocess.CREATE_NO_WINDOW}
    return {}


def format_concat_path(path: Path) -> str:
    """Formatea una ruta absoluta para el demuxer concat de FFmpeg en Windows."""
    posix_path = path.resolve().as_posix()
    escaped = posix_path.replace("'", r"'\''")
    return f"file '{escaped}'"


def write_concat_list(audio_paths: list[Path], list_path: Path) -> Path:
    """Escribe un archivo `concat_list.txt` en UTF-8 con rutas compatibles con FFmpeg."""
    lines = [format_concat_path(p) for p in audio_paths]
    list_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return list_path


def run_ffmpeg(args: list[str], ffmpeg_path: Path | None = None) -> None:
    """Ejecuta `ffmpeg` con los argumentos dados y captura `stderr` para diagnóstico."""
    binary = ffmpeg_path or locate_ffmpeg().ffmpeg
    cmd = [str(binary), *args]
    result = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        **_subprocess_kwargs(),
    )
    if result.returncode != 0:
        stderr_tail = (result.stderr or "").strip()[-1500:]
        raise PackagingError(
            f"FFmpeg falló con código {result.returncode}.\nComando: {' '.join(cmd)}\n"
            f"Detalle:\n{stderr_tail}"
        )


def run_ffprobe(args: list[str], ffprobe_path: Path | None = None) -> str:
    """Ejecuta `ffprobe` y devuelve su salida estándar."""
    binary = ffprobe_path or locate_ffmpeg().ffprobe
    cmd = [str(binary), *args]
    result = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        **_subprocess_kwargs(),
    )
    if result.returncode != 0:
        stderr_tail = (result.stderr or "").strip()[-1500:]
        raise PackagingError(
            f"FFprobe falló con código {result.returncode}.\nComando: {' '.join(cmd)}\n"
            f"Detalle:\n{stderr_tail}"
        )
    return result.stdout.strip()


def get_audio_duration_ms(audio_path: Path, ffprobe_path: Path | None = None) -> int:
    """Obtiene la duración exacta de un archivo de audio en milisegundos."""
    if not audio_path.is_file():
        raise PackagingError(f"No existe el archivo de audio para medir duración: {audio_path}")

    output = run_ffprobe(
        [
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(audio_path),
        ],
        ffprobe_path=ffprobe_path,
    )
    try:
        seconds = float(output)
    except ValueError as exc:
        raise PackagingError(
            f"No se pudo interpretar la duración de '{audio_path}': '{output}'"
        ) from exc

    return max(1, round(seconds * 1000))


def concat_mp3_copy(
    chunk_paths: list[Path],
    output_path: Path,
    list_path: Path,
    ffmpeg_path: Path | None = None,
) -> Path:
    """Concatena múltiples fragmentos MP3 en un único archivo sin recodificar."""
    if not chunk_paths:
        raise PackagingError("Se requiere al menos un fragmento MP3 para concatenar.")

    write_concat_list(chunk_paths, list_path)
    run_ffmpeg(
        [
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(list_path),
            "-c",
            "copy",
            str(output_path),
        ],
        ffmpeg_path=ffmpeg_path,
    )
    return output_path


def normalize_voice_sample(
    input_path: Path,
    output_wav: Path,
    sample_rate: int = 24000,
    ffmpeg_path: Path | None = None,
) -> Path:
    """Convierte una muestra de voz (`.wav`, `.mp3`, `.m4a`, etc.) a WAV mono PCM 24 kHz."""
    if not input_path.is_file() or input_path.stat().st_size == 0:
        raise PackagingError(f"La muestra de voz no existe o está vacía: {input_path}")

    output_wav.parent.mkdir(parents=True, exist_ok=True)
    run_ffmpeg(
        [
            "-y",
            "-i",
            str(input_path),
            "-ac",
            "1",
            "-ar",
            str(sample_rate),
            "-c:a",
            "pcm_s16le",
            str(output_wav),
        ],
        ffmpeg_path=ffmpeg_path,
    )
    return output_wav


def convert_wav_to_mp3(
    wav_path: Path,
    mp3_path: Path,
    bitrate: str = "128k",
    ffmpeg_path: Path | None = None,
    speed: float = 1.0,
) -> Path:
    """Convierte un archivo WAV a MP3 usando libmp3lame mediante FFmpeg (con atempo opcional)."""
    if not wav_path.is_file():
        raise PackagingError(f"No existe el archivo WAV de entrada: {wav_path}")

    mp3_path.parent.mkdir(parents=True, exist_ok=True)
    args: list[str] = ["-y", "-i", str(wav_path)]
    if abs(speed - 1.0) > 1e-3:
        clamped = max(0.5, min(2.0, speed))
        args.extend(["-filter:a", f"atempo={clamped:.3f}"])
    args.extend(
        [
            "-c:a",
            "libmp3lame",
            "-b:a",
            bitrate,
            "-ar",
            "44100",
            "-ac",
            "1",
            str(mp3_path),
        ]
    )
    run_ffmpeg(args, ffmpeg_path=ffmpeg_path)
    return mp3_path
