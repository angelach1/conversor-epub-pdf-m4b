"""Interfaz de línea de comandos (CLI) para Book2M4B."""

import argparse
import asyncio
from pathlib import Path
from typing import Sequence

import edge_tts
from rich.console import Console
from rich.progress import BarColumn, Progress, SpinnerColumn, TaskProgressColumn, TextColumn
from rich.table import Table

from book2m4b.core.exceptions import Book2M4BError
from book2m4b.core.models import ConversionConfig, ProgressEvent
from book2m4b.pipeline.converter import Book2M4BConverter

console = Console()


async def _fetch_voices(prefix_filter: str) -> list[dict[str, str]]:
    """Obtiene las voces disponibles de edge-tts filtrando opcionalmente por prefijo."""
    voices = await edge_tts.list_voices()
    needle = prefix_filter.strip().lower()
    if not needle:
        return voices
    return [
        v
        for v in voices
        if needle in str(v.get("ShortName", "")).lower()
        or needle in str(v.get("Locale", "")).lower()
    ]


def _print_voices(prefix_filter: str) -> int:
    """Muestra en una tabla Rich las voces disponibles de edge-tts."""
    voices = asyncio.run(_fetch_voices(prefix_filter))
    if not voices:
        console.print(f"[yellow]No se encontraron voces con el filtro '{prefix_filter}'.[/yellow]")
        return 0

    table = Table(title=f"Voces disponibles ({len(voices)})")
    table.add_column("Nombre corto", style="cyan", no_wrap=True)
    table.add_column("Idioma", style="green")
    table.add_column("Género", style="magenta")

    for voice in sorted(voices, key=lambda v: str(v.get("ShortName", ""))):
        table.add_row(
            str(voice.get("ShortName", "")),
            str(voice.get("Locale", "")),
            str(voice.get("Gender", "")),
        )

    console.print(table)
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Construye el parser de argumentos CLI."""
    parser = argparse.ArgumentParser(
        prog="book2m4b",
        description="Convierte libros EPUB a audiolibros M4B con capítulos y portada.",
    )
    parser.add_argument(
        "input_file",
        nargs="?",
        type=Path,
        help="Ruta al archivo .epub de entrada.",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=None,
        help="Ruta del archivo .m4b de salida (por defecto mismo nombre con extensión .m4b).",
    )
    parser.add_argument(
        "-v",
        "--voice",
        default="es-ES-AlvaroNeural",
        help="Voz de Edge-TTS a utilizar (por defecto: es-ES-AlvaroNeural).",
    )
    parser.add_argument(
        "--rate",
        default="+0%",
        help="Velocidad de lectura (por defecto: +0%%).",
    )
    parser.add_argument(
        "--bitrate",
        default="64k",
        help="Bitrate de audio AAC para el M4B (por defecto: 64k).",
    )
    parser.add_argument(
        "--list-voices",
        nargs="?",
        const="",
        default=None,
        metavar="FILTRO",
        help="Lista las voces disponibles de edge-tts (ej. --list-voices es-).",
    )
    parser.add_argument(
        "--keep-temp",
        action="store_true",
        help="Conserva la carpeta temporal de audio para depuración.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Punto de entrada principal de la CLI."""
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.list_voices is not None:
        return _print_voices(args.list_voices)

    if args.input_file is None:
        parser.error("Debes indicar la ruta a un archivo .epub o usar --list-voices.")

    input_path = args.input_file.resolve()
    output_path = (
        args.output.resolve() if args.output is not None else input_path.with_suffix(".m4b")
    )

    config = ConversionConfig(
        input_path=input_path,
        output_path=output_path,
        voice=args.voice,
        rate=args.rate,
        bitrate=args.bitrate,
        keep_temp=args.keep_temp,
    )

    console.print(f"[bold cyan]Book2M4B[/bold cyan] -> Convirtiendo [white]{input_path.name}[/white]")

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TaskProgressColumn(),
        console=console,
    ) as progress:
        task_id = progress.add_task("Iniciando...", total=1)

        def on_progress(event: ProgressEvent) -> None:
            total = max(1, event.total)
            progress.update(
                task_id,
                total=total,
                completed=event.current,
                description=f"[{event.stage}] {event.message}",
            )

        try:
            converter = Book2M4BConverter(config)
            result_path = converter.convert(progress_callback=on_progress)
        except Book2M4BError as exc:
            console.print(f"\n[bold red]Error:[/bold red] {exc}")
            return 1

    console.print(f"\n[bold green]Listo:[/bold green] {result_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
