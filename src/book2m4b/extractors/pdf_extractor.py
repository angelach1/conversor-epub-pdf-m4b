"""Stub placeholder para el extractor de PDF (reservado para Fase 2)."""

from pathlib import Path

from book2m4b.core.exceptions import UnsupportedFormatError
from book2m4b.core.models import Book
from book2m4b.extractors.base import BaseExtractor


class PdfExtractor(BaseExtractor):
    """Extractor placeholder para documentos PDF (se implementará en la Fase 2)."""

    def extract(self, file_path: Path) -> Book:
        """Lanza un error indicando que el soporte PDF corresponde a la Fase 2."""
        raise UnsupportedFormatError(
            f"La extracción de archivos PDF ('{file_path.name}') está planificada para la Fase 2."
        )
