"""Extractor de libros en formato PDF usando PyMuPDF (fitz) y Pillow."""

import io
from pathlib import Path

import pymupdf as fitz
from PIL import Image, ImageStat

from book2m4b.core.exceptions import ExtractionError
from book2m4b.core.models import Book, BookMetadata, Chapter
from book2m4b.extractors.base import BaseExtractor
from book2m4b.extractors.text_cleaner import clean_pdf_text, normalize_text

# Longitud mínima de texto útil para considerar una sección como capítulo válido
_MIN_CHAPTER_CHARS = 30

# Tamaño de bloque por defecto cuando el PDF no contiene tabla de contenidos (TOC)
_PAGES_PER_FALLBACK_PART = 15

# Umbral mínimo de desviación estándar en escala de grises para no descartar una portada en blanco
_MIN_COVER_STDDEV = 2.0

# Dimensión máxima en píxeles para la imagen de portada renderizada
_MAX_COVER_DIMENSION = 1200


def _extract_cover_from_first_page(doc: fitz.Document) -> tuple[bytes | None, str | None]:
    """Renderiza la primera página del PDF a JPEG RGB si no está prácticamente en blanco."""
    if len(doc) == 0:
        return None, None

    try:
        page = doc[0]
        # Escalar a ~144 DPI limitando el tamaño máximo para portadas ligeras y nítidas
        rect = page.rect
        max_side = max(rect.width, rect.height, 1.0)
        scale = min(2.0, _MAX_COVER_DIMENSION / max_side)
        pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)

        img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        gray = img.convert("L")
        stat = ImageStat.Stat(gray)

        # Descartar portada si la página es prácticamente uniforme/en blanco
        if stat.stddev[0] < _MIN_COVER_STDDEV:
            return None, None

        buffer = io.BytesIO()
        img.save(buffer, format="JPEG", quality=90)
        return buffer.getvalue(), "jpg"
    except Exception:
        return None, None


def _extract_page_range_text(
    doc: fitz.Document,
    start_page: int,
    end_page: int,
    read_parentheses: bool = True,
    read_brackets: bool = False,
) -> str:
    """Extrae y limpia el texto de un rango de páginas 1-based inclusivo `[start_page, end_page]`."""
    page_chunks: list[str] = []
    for page_num in range(start_page, end_page + 1):
        page = doc[page_num - 1]
        blocks = page.get_text("blocks")
        # Conservar solo bloques de texto (block_type == 0)
        text_blocks = [
            str(block[4]).strip()
            for block in blocks
            if len(block) >= 7 and block[6] == 0 and str(block[4]).strip()
        ]
        if text_blocks:
            page_chunks.append("\n\n".join(text_blocks))

    raw_text = "\n\n".join(page_chunks)
    return clean_pdf_text(
        raw_text,
        read_parentheses=read_parentheses,
        read_brackets=read_brackets,
    )


def _build_toc_ranges(doc: fitz.Document) -> list[tuple[str, int, int]]:
    """Calcula rangos `(titulo, pagina_inicio, pagina_fin)` 1-based a partir del TOC del PDF."""
    total_pages = len(doc)
    raw_toc = doc.get_toc()
    if not raw_toc:
        return []

    # Filtrar entradas válidas de nivel 1 o 2 dentro del rango de páginas del documento
    valid_entries: list[tuple[int, str, int]] = []
    for entry in raw_toc:
        if len(entry) < 3:
            continue
        level, raw_title, page_num = entry[0], entry[1], entry[2]
        if level not in (1, 2):
            continue
        if not isinstance(page_num, int) or page_num < 1 or page_num > total_pages:
            continue
        title = normalize_text(str(raw_title))
        if not title:
            continue
        valid_entries.append((level, title, page_num))

    if not valid_entries:
        return []

    # Si varias entradas apuntan exactamente a la misma página inicial, conservar la más específica
    # (última que aparece para esa página, por ejemplo nivel 2 bajo un contenedor de nivel 1).
    deduped: list[tuple[str, int]] = []
    for _level, title, page_num in valid_entries:
        if deduped and deduped[-1][1] == page_num:
            deduped[-1] = (title, page_num)
        elif not deduped or page_num > deduped[-1][1]:
            deduped.append((title, page_num))

    ranges: list[tuple[str, int, int]] = []
    for idx, (title, start_page) in enumerate(deduped):
        if idx + 1 < len(deduped):
            end_page = deduped[idx + 1][1] - 1
        else:
            end_page = total_pages
        if end_page >= start_page:
            ranges.append((title, start_page, end_page))

    return ranges


def _build_fallback_ranges(total_pages: int) -> list[tuple[str, int, int]]:
    """Agrupa las páginas en bloques lógicos de 15 páginas cuando no hay índice TOC."""
    ranges: list[tuple[str, int, int]] = []
    part_num = 1
    for start_page in range(1, total_pages + 1, _PAGES_PER_FALLBACK_PART):
        end_page = min(start_page + _PAGES_PER_FALLBACK_PART - 1, total_pages)
        title = f"Parte {part_num} (Págs. {start_page}-{end_page})"
        ranges.append((title, start_page, end_page))
        part_num += 1
    return ranges


class PdfExtractor(BaseExtractor):
    """Extractor completo para archivos PDF basado en PyMuPDF (fitz)."""

    def extract(
        self,
        file_path: Path,
        read_parentheses: bool = True,
        read_brackets: bool = False,
    ) -> Book:
        """Lee un archivo PDF y devuelve su modelo `Book` con metadatos, portada y capítulos."""
        if not file_path.is_file():
            raise ExtractionError(f"El archivo PDF no existe: {file_path}")

        try:
            doc = fitz.open(str(file_path))
        except Exception as exc:
            raise ExtractionError(f"No se pudo leer el archivo PDF '{file_path}': {exc}") from exc

        with doc:
            total_pages = len(doc)
            if total_pages == 0:
                raise ExtractionError(f"El archivo PDF está vacío: '{file_path.name}'.")

            raw_meta = doc.metadata or {}
            title = normalize_text(str(raw_meta.get("title") or "")) or file_path.stem
            author = normalize_text(str(raw_meta.get("author") or "")) or "Autor desconocido"
            language = normalize_text(str(raw_meta.get("language") or "")) or "es"
            cover_bytes, cover_ext = _extract_cover_from_first_page(doc)

            metadata = BookMetadata(
                title=title,
                author=author,
                language=language,
                cover_bytes=cover_bytes,
                cover_ext=cover_ext,
            )

            section_ranges = _build_toc_ranges(doc)
            if not section_ranges:
                section_ranges = _build_fallback_ranges(total_pages)

            chapters: list[Chapter] = []
            chapter_counter = 0

            for section_title, start_page, end_page in section_ranges:
                cleaned_text = _extract_page_range_text(
                    doc,
                    start_page=start_page,
                    end_page=end_page,
                    read_parentheses=read_parentheses,
                    read_brackets=read_brackets,
                )
                if len(cleaned_text) < _MIN_CHAPTER_CHARS:
                    continue

                chapter_counter += 1
                chapters.append(
                    Chapter(
                        index=chapter_counter,
                        title=section_title,
                        text=cleaned_text,
                    )
                )

            if not chapters:
                raise ExtractionError(
                    f"No se encontraron capítulos con texto legible en '{file_path.name}'."
                )

            return Book(metadata=metadata, chapters=chapters)
