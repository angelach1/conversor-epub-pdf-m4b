"""Generador de un EPUB de prueba válido con portada y capítulos en español."""

import io
from pathlib import Path

from ebooklib import epub
from PIL import Image, ImageDraw


def _create_cover_jpeg_bytes() -> bytes:
    """Genera una imagen JPEG de portada de 600x900 px con Pillow."""
    image = Image.new("RGB", (600, 900), color=(28, 48, 82))
    draw = ImageDraw.Draw(image)
    draw.rectangle([30, 30, 570, 870], outline=(230, 195, 110), width=6)
    draw.text((150, 420), "Prueba Book2M4B", fill=(255, 255, 255))

    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=90)
    return buffer.getvalue()


def create_sample_epub(output_path: Path) -> Path:
    """Crea un libro EPUB de ejemplo con 3 capítulos en español y portada incrustada."""
    output_path.parent.mkdir(parents=True, exist_ok=True)

    book = epub.EpubBook()
    book.set_identifier("book2m4b-sample-001")
    book.set_title("Prueba Book2M4B")
    book.set_language("es")
    book.add_author("Autor de Prueba")

    cover_bytes = _create_cover_jpeg_bytes()
    book.set_cover("cover.jpg", cover_bytes, create_page=False)

    chapters_data = [
        (
            "chap_01.xhtml",
            "Capítulo 1: El comienzo",
            "<p>¡Qué mañana tan tranquila hacía en la ciudad! "
            "Lucía abrió la ventana y respiró hondo.</p>"
            "<p>«Hoy empezaremos el viaje», pensó mientras recogía su cuaderno.</p>",
        ),
        (
            "chap_02.xhtml",
            "Capítulo 2: El camino",
            "<p>El sendero subía entre pinos altos y húmedos. "
            "Cada paso resonaba con claridad sobre la grava.</p>"
            "<p>¡Nadie imaginaba lo rápido que cambiaría el tiempo!</p>",
        ),
        (
            "chap_03.xhtml",
            "Capítulo 3: El regreso",
            "<p>Al caer la tarde, las luces del valle brillaban a lo lejos. "
            "«Hemos llegado a tiempo», dijo con alivio.</p>"
            "<p>La historia terminaba justo donde había comenzado.</p>",
        ),
    ]

    epub_chapters: list[epub.EpubHtml] = []
    for file_name, title, body_html in chapters_data:
        chapter = epub.EpubHtml(title=title, file_name=file_name, lang="es")
        chapter.content = (
            f"<html><head><title>{title}</title></head>"
            f"<body><h1>{title}</h1>{body_html}</body></html>"
        )
        book.add_item(chapter)
        epub_chapters.append(chapter)

    book.toc = tuple(
        epub.Link(ch.file_name, ch.title, f"toc_{idx}")
        for idx, ch in enumerate(epub_chapters, start=1)
    )
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.spine = ["nav", *epub_chapters]

    epub.write_epub(str(output_path), book)
    return output_path


if __name__ == "__main__":
    target = Path("sample_book.epub")
    create_sample_epub(target)
    print(f"EPUB generado en: {target.resolve()}")
