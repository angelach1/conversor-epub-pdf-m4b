"""Segmentador de texto para respetar límites de longitud del motor TTS."""

import re

# Divide tras signos de cierre de oración (con o sin comilla/paréntesis final) seguidos de espacios
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?…])\s+|(?<=[.!?…][\"'”»\)\]])\s+")


def _split_long_sentence(sentence: str, max_chars: int) -> list[str]:
    """Divide una oración excesivamente larga por límites de palabras."""
    words = sentence.split()
    if not words:
        return []

    parts: list[str] = []
    current = ""
    for word in words:
        if len(word) > max_chars:
            # Caso extremo: palabra más larga que el límite completo
            if current:
                parts.append(current)
                current = ""
            for i in range(0, len(word), max_chars):
                parts.append(word[i : i + max_chars])
            continue

        candidate = f"{current} {word}".strip() if current else word
        if len(candidate) <= max_chars:
            current = candidate
        else:
            if current:
                parts.append(current)
            current = word

    if current:
        parts.append(current)
    return parts


def _split_paragraph_by_sentences(paragraph: str, max_chars: int) -> list[str]:
    """Divide un párrafo largo respetando límites de oraciones."""
    sentences = [s.strip() for s in _SENTENCE_SPLIT_RE.split(paragraph.strip()) if s.strip()]
    chunks: list[str] = []
    current = ""

    for sentence in sentences:
        if len(sentence) > max_chars:
            if current:
                chunks.append(current)
                current = ""
            chunks.extend(_split_long_sentence(sentence, max_chars))
            continue

        candidate = f"{current} {sentence}".strip() if current else sentence
        if len(candidate) <= max_chars:
            current = candidate
        else:
            if current:
                chunks.append(current)
            current = sentence

    if current:
        chunks.append(current)
    return chunks


def chunk_text(text: str, max_chars: int = 2800) -> list[str]:
    """Divide un texto en fragmentos de hasta `max_chars` caracteres.

    Prioriza cortar por párrafos (`\\n\\n`) y, si un párrafo excede el límite,
    divide por límites de oraciones (`.`, `?`, `!`) para preservar la entonación.
    """
    if max_chars <= 0:
        raise ValueError("max_chars debe ser mayor que 0.")

    stripped = text.strip()
    if not stripped:
        return []

    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", stripped) if p.strip()]
    chunks: list[str] = []
    current = ""

    for paragraph in paragraphs:
        if len(paragraph) > max_chars:
            if current:
                chunks.append(current)
                current = ""
            chunks.extend(_split_paragraph_by_sentences(paragraph, max_chars))
            continue

        candidate = f"{current}\n\n{paragraph}" if current else paragraph
        if len(candidate) <= max_chars:
            current = candidate
        else:
            if current:
                chunks.append(current)
            current = paragraph

    if current:
        chunks.append(current)

    return chunks
