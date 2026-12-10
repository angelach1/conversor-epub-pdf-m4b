"""Generador de archivos PDF de prueba con metadatos, portada y tabla de contenidos."""

from pathlib import Path

import pymupdf as fitz


def create_sample_pdf(output_path: Path) -> Path:
    """Crea un PDF de prueba con portada, metadatos, TOC de 2 capítulos y casos de limpieza.

    Incluye palabras partidas con guion al final de línea, números de página aislados,
    URLs crudas, texto entre corchetes `[1]` y aclaraciones entre paréntesis `(nota)`.
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)

    doc = fitz.open()
    doc.set_metadata(
        {
            "title": "Prueba PDF Book2M4B",
            "author": "Autor PDF de Prueba",
            "subject": "Audiolibro de prueba",
            "creator": "Book2M4B Test Suite",
        }
    )

    # Página 1: Portada visual con fondo coloreado y título (no en blanco)
    cover_page = doc.new_page(width=595, height=842)
    cover_page.draw_rect(cover_page.rect, color=(0.11, 0.19, 0.32), fill=(0.11, 0.19, 0.32))
    cover_page.draw_rect(
        fitz.Rect(36, 36, 559, 806),
        color=(0.90, 0.76, 0.43),
        width=4,
    )
    cover_page.insert_text(
        fitz.Point(90, 360),
        "Prueba PDF Book2M4B",
        fontsize=28,
        fontname="helv",
        color=(1, 1, 1),
    )
    cover_page.insert_text(
        fitz.Point(170, 420),
        "Autor PDF de Prueba",
        fontsize=18,
        fontname="helv",
        color=(0.95, 0.85, 0.6),
    )

    # Página 2: Capítulo 1 (palabras con guion, paréntesis, corchetes, URL y número de página)
    page_ch1 = doc.new_page(width=595, height=842)
    page_ch1.insert_text(
        fitz.Point(72, 90),
        "Capítulo 1: La llegada",
        fontsize=18,
        fontname="helv",
    )
    page_ch1.insert_text(
        fitz.Point(72, 140),
        "Aquella mañana comenzó un viaje extraor-\n"
        "dinario por la montaña (nota aclaratoria) [1].",
        fontsize=12,
        fontname="helv",
    )
    page_ch1.insert_text(
        fitz.Point(72, 220),
        "Consulta más detalles en https://ejemplo.com/guia antes de partir.\n"
        "El aire fresco anunciaba un día inolvidable.",
        fontsize=12,
        fontname="helv",
    )
    # Número de página aislado al pie
    page_ch1.insert_text(fitz.Point(290, 800), "2", fontsize=10, fontname="helv")

    # Página 3: Capítulo 2
    page_ch2 = doc.new_page(width=595, height=842)
    page_ch2.insert_text(
        fitz.Point(72, 90),
        "Capítulo 2: El hallazgo",
        fontsize=18,
        fontname="helv",
    )
    page_ch2.insert_text(
        fitz.Point(72, 140),
        "Al cruzar el puente hicieron un descu-\n"
        "brimiento sorprendente (según las crónicas) [2].",
        fontsize=12,
        fontname="helv",
    )
    page_ch2.insert_text(
        fitz.Point(72, 220),
        "¡Nadie esperaba encontrar aquel mapa antiguo junto al río!\n"
        "Guardaron el hallazgo con cuidado y emprendieron el regreso.",
        fontsize=12,
        fontname="helv",
    )
    page_ch2.insert_text(fitz.Point(290, 800), "3", fontsize=10, fontname="helv")

    # Tabla de contenidos (TOC) de 2 capítulos
    doc.set_toc(
        [
            [1, "Capítulo 1: La llegada", 2],
            [1, "Capítulo 2: El hallazgo", 3],
        ]
    )

    doc.save(str(output_path))
    doc.close()
    return output_path


def create_sample_pdf_without_toc(output_path: Path, num_pages: int = 17) -> Path:
    """Crea un PDF sin tabla de contenidos para probar la agrupación en bloques de 15 páginas."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc = fitz.open()
    doc.set_metadata({"title": "Libro Sin Índice", "author": "Autor Sin Índice"})

    for page_idx in range(1, num_pages + 1):
        page = doc.new_page(width=595, height=842)
        page.insert_text(
            fitz.Point(72, 100),
            f"Contenido narrativo de la página {page_idx} con texto suficiente para lectura.",
            fontsize=12,
            fontname="helv",
        )
        page.insert_text(fitz.Point(290, 800), str(page_idx), fontsize=10, fontname="helv")

    doc.save(str(output_path))
    doc.close()
    return output_path


def create_sample_pdf_blank_cover(output_path: Path) -> Path:
    """Crea un PDF cuya primera página está en blanco para verificar que se omite la portada."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc = fitz.open()
    doc.set_metadata({"title": "Portada En Blanco", "author": "Autor Prueba"})

    # Página 1 completamente en blanco
    doc.new_page(width=595, height=842)

    # Página 2 con contenido real
    page2 = doc.new_page(width=595, height=842)
    page2.insert_text(
        fitz.Point(72, 120),
        "Este capítulo contiene suficiente texto narrativo para ser extraído correctamente.",
        fontsize=12,
        fontname="helv",
    )

    doc.save(str(output_path))
    doc.close()
    return output_path


if __name__ == "__main__":
    target = Path("sample_book.pdf")
    create_sample_pdf(target)
    print(f"PDF generado en: {target.resolve()}")
