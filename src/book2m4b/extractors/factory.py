"""Fábrica de extractores según la extensión del archivo de entrada."""

from pathlib import Path

from book2m4b.core.exceptions import UnsupportedFormatError
from book2m4b.extractors.base import BaseExtractor
from book2m4b.extractors.epub_extractor import EpubExtractor
from book2m4b.extractors.pdf_extractor import PdfExtractor


def create_extractor(file_path: Path) -> BaseExtractor:
    """Devuelve el extractor adecuado para la extensión del archivo indicado."""
    suffix = file_path.suffix.lower()
    if suffix == ".epub":
        return EpubExtractor()
    if suffix == ".pdf":
        return PdfExtractor()
    raise UnsupportedFormatError(
        f"Formato no soportado: '{suffix or '(sin extensión)'}'. Actualmente solo se soporta .epub."
    )
