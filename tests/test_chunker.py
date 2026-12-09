"""Pruebas unitarias para el segmentador de texto (chunker)."""

import pytest

from book2m4b.tts.chunker import chunk_text


def test_chunk_text_empty_returns_empty_list() -> None:
    """Un texto vacío o solo con espacios devuelve una lista vacía."""
    assert chunk_text("   \n\n  ") == []


def test_chunk_text_respects_paragraph_boundaries() -> None:
    """Agrupa párrafos sin superar max_chars y conservando separadores."""
    p1 = "Primer párrafo corto."
    p2 = "Segundo párrafo corto."
    p3 = "Tercer párrafo suficientemente largo como para ir aparte."
    text = f"{p1}\n\n{p2}\n\n{p3}"

    chunks = chunk_text(text, max_chars=60)
    assert chunks == [f"{p1}\n\n{p2}", p3]
    assert all(len(c) <= 60 for c in chunks)


def test_chunk_text_splits_long_paragraph_by_sentences() -> None:
    """Un párrafo que supera max_chars se divide en límites de oraciones."""
    s1 = "Primera oración completa con algo de texto."
    s2 = "¿Segunda oración con signo de pregunta?"
    s3 = "¡Tercera oración con exclamación!"
    paragraph = f"{s1} {s2} {s3}"

    chunks = chunk_text(paragraph, max_chars=90)
    assert chunks == [f"{s1} {s2}", s3]
    assert all(len(c) <= 90 for c in chunks)


def test_chunk_text_invalid_max_chars_raises() -> None:
    """Un límite menor o igual a cero lanza ValueError."""
    with pytest.raises(ValueError):
        chunk_text("Texto de prueba", max_chars=0)
