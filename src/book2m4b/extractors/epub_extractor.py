"""Extractor de libros en formato EPUB usando ebooklib, BeautifulSoup4 y Pillow."""

import io
import posixpath
from pathlib import Path
from typing import Any
from urllib.parse import unquote

import ebooklib
from ebooklib import epub
from PIL import Image

from book2m4b.core.exceptions import ExtractionError
from book2m4b.core.models import Book, BookMetadata, Chapter
from book2m4b.extractors.base import BaseExtractor
from book2m4b.extractors.text_cleaner import clean_html_to_text, normalize_text, parse_markup

# Longitud mínima de texto útil para considerar un documento del spine como capítulo válido
_MIN_CHAPTER_CHARS = 30


def _normalize_href(href: str) -> str:
    """Normaliza una ruta interna del EPUB eliminando fragmentos y prefijos relativos."""
    without_fragment = href.split("#", 1)[0]
    decoded = unquote(without_fragment).replace("\\", "/").strip()
    if not decoded:
        return ""
    return posixpath.normpath(decoded).lstrip("./")


def _extract_dc_value(epub_book: epub.EpubBook, field: str, default: str) -> str:
    """Extrae un metadato Dublin Core de forma segura."""
    values = epub_book.get_metadata("DC", field)
    for value, _attrs in values:
        if isinstance(value, str) and value.strip():
            return normalize_text(value)
    return default


def _build_toc_map(toc_items: Any, toc_map: dict[str, str] | None = None) -> dict[str, str]:
    """Recorre recursivamente `book.toc` y construye un mapa `{href_sin_fragmento: titulo}`."""
    if toc_map is None:
        toc_map = {}

    if not toc_items:
        return toc_map

    if isinstance(toc_items, (list, tuple)):
        # Caso especial de tupla (Section, [subitems]) en ebooklib
        if (
            len(toc_items) == 2
            and not isinstance(toc_items[0], (list, tuple))
            and isinstance(toc_items[1], (list, tuple))
        ):
            section = toc_items[0]
            subitems = toc_items[1]
            _register_toc_entry(section, toc_map)
            _build_toc_map(subitems, toc_map)
        else:
            for item in toc_items:
                _build_toc_map(item, toc_map)
    else:
        _register_toc_entry(toc_items, toc_map)

    return toc_map


def _register_toc_entry(entry: Any, toc_map: dict[str, str]) -> None:
    """Registra una entrada individual del TOC si tiene href y título válidos."""
    href = getattr(entry, "href", None)
    title = getattr(entry, "title", None)
    if isinstance(href, str) and isinstance(title, str) and title.strip():
        normalized = _normalize_href(href)
        if normalized and normalized not in toc_map:
            toc_map[normalized] = normalize_text(title)


def _convert_cover_to_jpeg(raw_bytes: bytes) -> tuple[bytes, str] | tuple[None, None]:
    """Convierte los bytes de portada a formato JPEG RGB estándar usando Pillow."""
    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            rgb_img = img.convert("RGB")
            buffer = io.BytesIO()
            rgb_img.save(buffer, format="JPEG", quality=90)
            return buffer.getvalue(), "jpg"
    except Exception:
        return None, None


def _extract_cover(epub_book: epub.EpubBook) -> tuple[bytes | None, str | None]:
    """Busca la portada en orden de prioridad y la convierte a JPEG RGB."""
    candidates: list[bytes] = []

    # 1. Ítems marcados explícitamente como ITEM_COVER
    for item in epub_book.get_items_of_type(ebooklib.ITEM_COVER):
        content = item.get_content()
        if content:
            candidates.append(content)

    # 2. Referencia <meta name="cover"> en el OPF
    for value, attrs in epub_book.get_metadata("OPF", "cover"):
        cover_id = attrs.get("content") if isinstance(attrs, dict) else None
        cover_id = cover_id or (value if isinstance(value, str) else None)
        if cover_id:
            item = epub_book.get_item_with_id(cover_id)
            if item is not None:
                content = item.get_content()
                if content:
                    candidates.append(content)

    # 3. Primera imagen cuyo nombre o id contenga "cover"
    for item in epub_book.get_items_of_type(ebooklib.ITEM_IMAGE):
        item_name = (item.get_name() or "").lower()
        item_id = (item.get_id() or "").lower()
        if "cover" in item_name or "cover" in item_id:
            content = item.get_content()
            if content:
                candidates.append(content)

    for raw_bytes in candidates:
        converted, ext = _convert_cover_to_jpeg(raw_bytes)
        if converted is not None:
            return converted, ext

    return None, None


def _lookup_toc_title(item_name: str, toc_map: dict[str, str]) -> str | None:
    """Busca el título en el mapa del TOC por ruta normalizada o nombre de archivo."""
    normalized = _normalize_href(item_name)
    if normalized in toc_map:
        return toc_map[normalized]

    basename = posixpath.basename(normalized)
    for toc_href, toc_title in toc_map.items():
        if posixpath.basename(toc_href) == basename:
            return toc_title

    return None


def _extract_heading_title(html_content: str | bytes) -> str | None:
    """Extrae el primer encabezado <h1> o <h2> del documento XHTML."""
    soup = parse_markup(html_content)
    for tag in ("h1", "h2"):
        heading = soup.find(tag)
        if heading is not None:
            text = normalize_text(" ".join(heading.get_text(separator=" ").split()))
            if text:
                return text
    return None


class EpubExtractor(BaseExtractor):
    """Extractor completo para archivos EPUB."""

    def extract(
        self,
        file_path: Path,
        read_parentheses: bool = True,
        read_brackets: bool = False,
    ) -> Book:
        """Lee un archivo EPUB y devuelve su modelo `Book` con metadatos y capítulos."""
        if not file_path.is_file():
            raise ExtractionError(f"El archivo EPUB no existe: {file_path}")

        try:
            epub_book = epub.read_epub(str(file_path))
        except Exception as exc:
            raise ExtractionError(f"No se pudo leer el archivo EPUB '{file_path}': {exc}") from exc

        title = _extract_dc_value(epub_book, "title", file_path.stem)
        author = _extract_dc_value(epub_book, "creator", "Autor desconocido")
        language = _extract_dc_value(epub_book, "language", "es")
        cover_bytes, cover_ext = _extract_cover(epub_book)

        metadata = BookMetadata(
            title=title,
            author=author,
            language=language,
            cover_bytes=cover_bytes,
            cover_ext=cover_ext,
        )

        toc_map = _build_toc_map(epub_book.toc)
        chapters: list[Chapter] = []
        chapter_counter = 0

        for spine_entry in epub_book.spine:
            item_id = spine_entry[0] if isinstance(spine_entry, tuple) else spine_entry
            item = epub_book.get_item_with_id(item_id)
            if item is None or item.get_type() != ebooklib.ITEM_DOCUMENT:
                continue

            raw_content = item.get_content()
            cleaned_text = clean_html_to_text(
                raw_content,
                read_parentheses=read_parentheses,
                read_brackets=read_brackets,
            )
            if len(cleaned_text) < _MIN_CHAPTER_CHARS:
                continue

            chapter_counter += 1
            chapter_title = (
                _lookup_toc_title(item.get_name() or "", toc_map)
                or _extract_heading_title(raw_content)
                or f"Capítulo {chapter_counter}"
            )

            chapters.append(
                Chapter(
                    index=chapter_counter,
                    title=chapter_title,
                    text=cleaned_text,
                )
            )

        if not chapters:
            raise ExtractionError(
                f"No se encontraron capítulos con texto legible en '{file_path.name}'."
            )

        return Book(metadata=metadata, chapters=chapters)
