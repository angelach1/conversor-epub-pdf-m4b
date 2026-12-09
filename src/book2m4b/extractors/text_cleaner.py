"""Limpieza y normalización de texto extraído desde documentos HTML/XHTML."""

import re
import unicodedata
import warnings

from bs4 import BeautifulSoup, XMLParsedAsHTMLWarning

warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)

# Etiquetas que no aportan texto narrativo útil para síntesis de voz
_IGNORED_TAGS = ("script", "style", "nav", "sup")

# Etiquetas de bloque que deben mantener separación de párrafo
_BLOCK_TAGS = (
    "p",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "li",
    "blockquote",
)

# Caracteres invisibles o de formato que suelen ensuciar la lectura TTS
_INVISIBLE_CHARS_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\ufeff\xad]")
_HORIZONTAL_SPACE_RE = re.compile(r"[^\S\n]+")
_MULTI_NEWLINE_RE = re.compile(r"\n{3,}")


def normalize_text(text: str) -> str:
    """Normaliza espacios y caracteres Unicode preservando tildes y puntuación."""
    if not text:
        return ""

    # NFC mantiene las tildes compuestas de forma estándar en español
    cleaned = unicodedata.normalize("NFC", text)
    cleaned = _INVISIBLE_CHARS_RE.sub("", cleaned)

    # Reemplazar comillas tipográficas o espacios especiales problemáticos
    cleaned = cleaned.replace("\r\n", "\n").replace("\r", "\n")
    cleaned = cleaned.replace("\u00a0", " ")

    # Normalizar espacios por línea preservando saltos de párrafo
    lines = [_HORIZONTAL_SPACE_RE.sub(" ", line).strip() for line in cleaned.split("\n")]
    cleaned = "\n".join(lines)
    cleaned = _MULTI_NEWLINE_RE.sub("\n\n", cleaned)
    return cleaned.strip()


def clean_html_to_text(html_content: str | bytes) -> str:
    """Convierte HTML/XHTML a texto limpio preservando la estructura de párrafos."""
    if not html_content:
        return ""

    soup = BeautifulSoup(html_content, "lxml")

    for tag_name in _IGNORED_TAGS:
        for element in soup.find_all(tag_name):
            element.decompose()

    # Insertar marcadores de párrafo alrededor de bloques estructurales
    for tag_name in _BLOCK_TAGS:
        for element in soup.find_all(tag_name):
            element.insert_before("\n\n")
            element.insert_after("\n\n")

    root = soup.body if soup.body is not None else soup
    raw_text = root.get_text(separator=" ")
    return normalize_text(raw_text)
