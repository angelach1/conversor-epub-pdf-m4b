"""Limpieza y normalización de texto extraído desde documentos HTML/XHTML."""

import re
import unicodedata

from bs4 import BeautifulSoup, NavigableString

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
_INTERNAL_BREAK_RE = re.compile(r"[\r\n\t]+")
_URL_RE = re.compile(r"https?://[^\s<>\"'\)\]]+")
_HORIZONTAL_SPACE_RE = re.compile(r"[^\S\n]+")
_MULTI_NEWLINE_RE = re.compile(r"\n{3,}")


def parse_markup(html_content: str | bytes) -> BeautifulSoup:
    """Parsea HTML o XHTML usando 'xml' o 'html.parser' según corresponda."""
    if isinstance(html_content, bytes):
        head = html_content[:256].lstrip(b"\xef\xbb\xbf \t\r\n")
        is_xml = head.startswith(b"<?xml")
    else:
        head = html_content[:256].lstrip("\ufeff \t\r\n")
        is_xml = head.startswith("<?xml")

    parser = "xml" if is_xml else "html.parser"
    return BeautifulSoup(html_content, parser)


def normalize_text(text: str) -> str:
    """Normaliza espacios, URLs y caracteres Unicode preservando tildes y puntuación."""
    if not text:
        return ""

    # NFC mantiene las tildes compuestas de forma estándar en español
    cleaned = unicodedata.normalize("NFC", text)
    cleaned = _INVISIBLE_CHARS_RE.sub("", cleaned)

    # Eliminar URLs crudas para evitar que el motor TTS las deletree
    cleaned = _URL_RE.sub("", cleaned)

    # Unificar saltos de línea y espacios especiales
    cleaned = cleaned.replace("\r\n", "\n").replace("\r", "\n")
    cleaned = cleaned.replace("\t", " ").replace("\u00a0", " ")

    # Normalizar espacios por línea preservando saltos de párrafo
    lines = [_HORIZONTAL_SPACE_RE.sub(" ", line).strip() for line in cleaned.split("\n")]
    cleaned = "\n".join(lines)
    cleaned = _MULTI_NEWLINE_RE.sub("\n\n", cleaned)
    return cleaned.strip()


def clean_html_to_text(html_content: str | bytes) -> str:
    """Convierte HTML/XHTML a texto limpio preservando la estructura de párrafos."""
    if not html_content:
        return ""

    soup = parse_markup(html_content)

    for tag_name in _IGNORED_TAGS:
        for element in soup.find_all(tag_name):
            element.decompose()

    # Reemplazar saltos de línea y tabuladores internos en nodos de texto antes de
    # insertar separadores de bloque, evitando pausas antinaturales en mitad de frases.
    for text_node in list(soup.find_all(string=True)):
        if type(text_node) is NavigableString:
            collapsed = _INTERNAL_BREAK_RE.sub(" ", str(text_node))
            if collapsed != str(text_node):
                text_node.replace_with(collapsed)

    # Insertar marcadores de párrafo alrededor de bloques estructurales
    for tag_name in _BLOCK_TAGS:
        for element in soup.find_all(tag_name):
            element.insert_before("\n\n")
            element.insert_after("\n\n")

    root = soup.body if soup.body is not None else soup
    raw_text = root.get_text(separator=" ")
    return normalize_text(raw_text)
