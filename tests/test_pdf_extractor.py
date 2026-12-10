"""Pruebas unitarias para limpieza PDF, PdfExtractor, fábrica y selección de capítulos."""

from pathlib import Path

import pytest

from book2m4b.cli.main import _parse_chapters_arg, main as cli_main
from book2m4b.core.exceptions import ExtractionError, UnsupportedFormatError
from book2m4b.extractors.epub_extractor import EpubExtractor
from book2m4b.extractors.factory import create_extractor
from book2m4b.extractors.pdf_extractor import PdfExtractor
from book2m4b.extractors.text_cleaner import clean_html_to_text, clean_pdf_text
from book2m4b.pipeline.converter import Book2M4BConverter, _build_preview_snippet, _select_chapters
from tests.fixtures.create_sample_pdf import (
    create_sample_pdf,
    create_sample_pdf_blank_cover,
    create_sample_pdf_without_toc,
)


def test_clean_pdf_text_joins_hyphens_newlines_and_removes_page_numbers_and_urls() -> None:
    """Verifica unión de guiones, saltos de línea simples, números de página y URLs."""
    raw = (
        "1\n"
        "Esta es una frase con palabra extraor-\n"
        "dinaria dividida en dos\n"
        "líneas del mismo párrafo.\n"
        "\n"
        "12\n"
        "\n"
        "Segundo párrafo con enlace https://ejemplo.com/info y referencia [1] (nota).\n"
        "- 13 -\n"
    )
    cleaned = clean_pdf_text(raw, read_parentheses=True, read_brackets=False)
    paragraphs = cleaned.split("\n\n")

    assert len(paragraphs) == 2
    assert (
        paragraphs[0]
        == "Esta es una frase con palabra extraordinaria dividida en dos líneas del mismo párrafo."
    )
    assert paragraphs[1] == "Segundo párrafo con enlace y referencia (nota)."
    assert "https://" not in cleaned
    assert "[1]" not in cleaned
    assert "12" not in cleaned
    assert "13" not in cleaned


def test_delimiters_flags_in_pdf_and_html_cleaners() -> None:
    """Verifica el comportamiento de `read_parentheses` y `read_brackets` sin romper puntuación."""
    raw = "Hola (aclaración breve), mundo [nota 1]. ¿Sigues ahí (sí)?"

    # Por defecto: lee paréntesis, omite corchetes
    default_cleaned = clean_pdf_text(raw, read_parentheses=True, read_brackets=False)
    assert default_cleaned == "Hola (aclaración breve), mundo. ¿Sigues ahí (sí)?"

    # Omitir paréntesis y leer corchetes
    swapped = clean_pdf_text(raw, read_parentheses=False, read_brackets=True)
    assert swapped == "Hola, mundo [nota 1]. ¿Sigues ahí?"

    # Omitir ambos en HTML también
    html = "<p>Texto inicial (comentario), frase final [ref 2].</p>"
    html_cleaned = clean_html_to_text(html, read_parentheses=False, read_brackets=False)
    assert html_cleaned == "Texto inicial, frase final."


def test_pdf_extractor_reads_metadata_cover_and_toc_chapters(tmp_path: Path) -> None:
    """Verifica metadatos, portada JPEG, TOC de 2 capítulos y limpieza por defecto."""
    pdf_path = create_sample_pdf(tmp_path / "prueba.pdf")
    book = PdfExtractor().extract(pdf_path)

    assert book.metadata.title == "Prueba PDF Book2M4B"
    assert book.metadata.author == "Autor PDF de Prueba"
    assert book.metadata.language == "es"
    assert book.metadata.cover_bytes is not None
    assert book.metadata.cover_ext == "jpg"
    assert book.metadata.cover_bytes[:2] == b"\xff\xd8"  # Cabecera JPEG válida

    assert len(book.chapters) == 2
    assert [ch.index for ch in book.chapters] == [1, 2]
    assert [ch.title for ch in book.chapters] == [
        "Capítulo 1: La llegada",
        "Capítulo 2: El hallazgo",
    ]

    # Palabras partidas con guion deben haberse unido
    assert "extraordinario" in book.chapters[0].text
    assert "descubrimiento" in book.chapters[1].text

    # Por defecto: paréntesis presentes, corchetes y URLs eliminados
    assert "(nota aclaratoria)" in book.chapters[0].text
    assert "[1]" not in book.chapters[0].text
    assert "https://" not in book.chapters[0].text
    assert "(según las crónicas)" in book.chapters[1].text
    assert "[2]" not in book.chapters[1].text


def test_pdf_extractor_respects_parentheses_and_brackets_flags(tmp_path: Path) -> None:
    """Verifica que PdfExtractor aplique los flags `read_parentheses` y `read_brackets`."""
    pdf_path = create_sample_pdf(tmp_path / "prueba_flags.pdf")
    book = PdfExtractor().extract(pdf_path, read_parentheses=False, read_brackets=True)

    assert "(nota aclaratoria)" not in book.chapters[0].text
    assert "[1]" in book.chapters[0].text
    assert "(según las crónicas)" not in book.chapters[1].text
    assert "[2]" in book.chapters[1].text


def test_pdf_extractor_fallback_15_page_blocks_without_toc(tmp_path: Path) -> None:
    """Verifica agrupación en bloques de 15 páginas cuando el PDF carece de TOC."""
    pdf_path = create_sample_pdf_without_toc(tmp_path / "sin_toc.pdf", num_pages=17)
    book = PdfExtractor().extract(pdf_path)

    assert len(book.chapters) == 2
    assert book.chapters[0].title == "Parte 1 (Págs. 1-15)"
    assert book.chapters[1].title == "Parte 2 (Págs. 16-17)"
    assert "página 1 " in book.chapters[0].text
    assert "página 15 " in book.chapters[0].text
    assert "página 16 " in book.chapters[1].text
    assert "página 17 " in book.chapters[1].text


def test_pdf_extractor_skips_blank_first_page_cover(tmp_path: Path) -> None:
    """Verifica que una primera página en blanco no se use como portada."""
    pdf_path = create_sample_pdf_blank_cover(tmp_path / "portada_blanca.pdf")
    book = PdfExtractor().extract(pdf_path)

    assert book.metadata.cover_bytes is None
    assert book.metadata.cover_ext is None
    assert len(book.chapters) == 1


def test_factory_returns_expected_extractors() -> None:
    """Verifica que la fábrica devuelva EpubExtractor para .epub y PdfExtractor para .pdf."""
    assert isinstance(create_extractor(Path("libro.epub")), EpubExtractor)
    assert isinstance(create_extractor(Path("libro.pdf")), PdfExtractor)
    assert isinstance(create_extractor(Path("LIBRO.PDF")), PdfExtractor)

    with pytest.raises(UnsupportedFormatError):
        create_extractor(Path("libro.txt"))


def test_extract_book_chapter_selection_and_cli_list_chapters(tmp_path: Path) -> None:
    """Verifica `extract_book`, renumeración de capítulos seleccionados y CLI `--list-chapters`."""
    pdf_path = create_sample_pdf(tmp_path / "seleccion.pdf")
    book = Book2M4BConverter.extract_book(pdf_path)
    assert len(book.chapters) == 2

    # Seleccionar solo el capítulo 2 debe renumerarlo a índice 1
    filtered = _select_chapters(book.chapters, [2])
    assert len(filtered) == 1
    assert filtered[0].index == 1
    assert filtered[0].title == "Capítulo 2: El hallazgo"

    # Índice fuera de rango debe lanzar ExtractionError
    with pytest.raises(ExtractionError):
        _select_chapters(book.chapters, [5])

    # Parseo de argumento --chapters
    assert _parse_chapters_arg("3") == [3]
    assert _parse_chapters_arg("2,3,4") == [2, 3, 4]
    assert _parse_chapters_arg("1-3") == [1, 2, 3]

    # Recorte de vista previa sin cortar palabras
    long_text = " ".join(["palabra"] * 100)
    snippet = _build_preview_snippet(long_text, max_chars=350)
    assert len(snippet) <= 350
    assert snippet.endswith("palabra")

    # Ejecución CLI --list-chapters
    exit_code = cli_main([str(pdf_path), "--list-chapters"])
    assert exit_code == 0
