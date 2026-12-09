"""Pruebas unitarias para el extractor de EPUB y limpieza de texto."""

from pathlib import Path

from book2m4b.extractors.epub_extractor import EpubExtractor
from book2m4b.extractors.text_cleaner import clean_html_to_text
from tests.fixtures.create_sample_epub import create_sample_epub


def test_clean_html_removes_ignored_tags_and_preserves_paragraphs() -> None:
    """Verifica que se eliminen script/style/nav/sup y se conserven párrafos y tildes."""
    html = """
    <html>
      <head><style>body { color: red; }</style></head>
      <body>
        <nav>Índice oculto</nav>
        <script>console.log("x");</script>
        <h1>Título con tilde: Canción</h1>
        <p>Primer párrafo<sup>1</sup> con   espacios   múltiples.</p>
        <p>Segundo párrafo: «¡Hola, mundo!»</p>
      </body>
    </html>
    """
    cleaned = clean_html_to_text(html)
    assert "Índice oculto" not in cleaned
    assert "console.log" not in cleaned
    assert "color: red" not in cleaned
    assert "1" not in cleaned
    assert "Canción" in cleaned
    assert "«¡Hola, mundo!»" in cleaned
    assert "\n\n" in cleaned


def test_clean_html_joins_internal_newlines_and_removes_urls() -> None:
    """Verifica que los saltos de línea internos en un <p> no corten la frase y se limpien URLs."""
    html = """<?xml version="1.0" encoding="utf-8"?>
    <html xmlns="http://www.w3.org/1999/xhtml">
      <body>
        <p>Esta frase tiene
        un salto de línea\ty varios   espacios
        en mitad de la oración.</p>
        <p>Descargado desde https://www.textos.info/el-encaje-roto para lectura.</p>
      </body>
    </html>
    """
    cleaned = clean_html_to_text(html)
    paragraphs = cleaned.split("\n\n")
    assert len(paragraphs) == 2
    assert (
        paragraphs[0]
        == "Esta frase tiene un salto de línea y varios espacios en mitad de la oración."
    )
    assert "\n" not in paragraphs[0]
    assert paragraphs[1] == "Descargado desde para lectura."
    assert "https://" not in cleaned


def test_epub_extractor_reads_metadata_cover_and_chapters(tmp_path: Path) -> None:
    """Verifica extracción completa de metadatos, portada JPEG y 3 capítulos del EPUB."""
    epub_path = create_sample_epub(tmp_path / "prueba.epub")
    book = EpubExtractor().extract(epub_path)

    assert book.metadata.title == "Prueba Book2M4B"
    assert book.metadata.author == "Autor de Prueba"
    assert book.metadata.language == "es"
    assert book.metadata.cover_bytes is not None
    assert book.metadata.cover_ext == "jpg"
    assert book.metadata.cover_bytes[:2] == b"\xff\xd8"  # Cabecera JPEG

    assert len(book.chapters) == 3
    assert [ch.title for ch in book.chapters] == [
        "Capítulo 1: El comienzo",
        "Capítulo 2: El camino",
        "Capítulo 3: El regreso",
    ]
    assert "«Hoy empezaremos el viaje»" in book.chapters[0].text
    assert "¡Nadie imaginaba" in book.chapters[1].text
