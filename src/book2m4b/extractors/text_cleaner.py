"""Limpieza y normalización de texto extraído desde documentos HTML/XHTML y PDF."""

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
_URL_RE = re.compile(r"(?:https?://|www\.)[^\s<>\"'\)\]]*[^\s<>\"'\)\].,;:!?]")
_HORIZONTAL_SPACE_RE = re.compile(r"[^\S\n]+")
_MULTI_NEWLINE_RE = re.compile(r"\n{3,}")

# Bloques delimitados por paréntesis y corchetes (se aplican iterativamente para anidados)
_PARENTHESES_RE = re.compile(r"\([^()]*\)")
_BRACKETS_RE = re.compile(r"\[[^\[\]]*\]")

# Espacios sobrantes antes de signos de puntuación o tras signos de apertura
_SPACE_BEFORE_PUNCT_RE = re.compile(r"[ \t]+([.,;:!?…])")
_SPACE_AFTER_OPEN_PUNCT_RE = re.compile(r"([¿¡«])[ \t]+")

# Patrones específicos de limpieza de texto PDF
_HYPHEN_LINEBREAK_RE = re.compile(r"[-\u2010\u2011\xad][ \t]*\n[ \t]*")
_SINGLE_NEWLINE_RE = re.compile(r"(?<!\n)\n(?!\n)")
_ISOLATED_PAGE_NUM_RE = re.compile(
    r"^\s*(?:"
    r"[-–—]?\s*\d{1,5}\s*[-–—]?"
    r"|(?:pág\.?|página|page|p\.)\s*\d{1,5}(?:\s*(?:de|of|/)\s*\d{1,5})?"
    r")\s*$",
    re.IGNORECASE,
)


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


def _strip_enclosed(text: str, pattern: re.Pattern[str]) -> str:
    """Elimina bloques delimitados (incluso anidados) sustituyéndolos por un espacio."""
    previous = None
    current = text
    while previous != current:
        previous = current
        current = pattern.sub(" ", current)
    return current


def _apply_delimiters_filter(
    text: str,
    read_parentheses: bool = True,
    read_brackets: bool = False,
) -> str:
    """Aplica el filtrado de texto entre paréntesis `(...)` y corchetes `[...]`."""
    cleaned = text
    if not read_brackets:
        cleaned = _strip_enclosed(cleaned, _BRACKETS_RE)
    if not read_parentheses:
        cleaned = _strip_enclosed(cleaned, _PARENTHESES_RE)
    return cleaned


def normalize_text(
    text: str,
    read_parentheses: bool = True,
    read_brackets: bool = False,
) -> str:
    """Normaliza espacios, URLs, delimitadores y Unicode preservando tildes y puntuación."""
    if not text:
        return ""

    # NFC mantiene las tildes compuestas de forma estándar en español
    cleaned = unicodedata.normalize("NFC", text)
    cleaned = _INVISIBLE_CHARS_RE.sub("", cleaned)

    # Eliminar URLs crudas para evitar que el motor TTS las deletree
    cleaned = _URL_RE.sub("", cleaned)

    # Aplicar filtrado de texto entre paréntesis y/o corchetes según configuración
    cleaned = _apply_delimiters_filter(
        cleaned,
        read_parentheses=read_parentheses,
        read_brackets=read_brackets,
    )

    # Unificar saltos de línea y espacios especiales
    cleaned = cleaned.replace("\r\n", "\n").replace("\r", "\n")
    cleaned = cleaned.replace("\t", " ").replace("\u00a0", " ")

    # Normalizar espacios por línea preservando saltos de párrafo y puntuación limpia
    normalized_lines: list[str] = []
    for line in cleaned.split("\n"):
        collapsed = _HORIZONTAL_SPACE_RE.sub(" ", line).strip()
        collapsed = _SPACE_BEFORE_PUNCT_RE.sub(r"\1", collapsed)
        collapsed = _SPACE_AFTER_OPEN_PUNCT_RE.sub(r"\1", collapsed)
        normalized_lines.append(collapsed)

    cleaned = "\n".join(normalized_lines)
    cleaned = _MULTI_NEWLINE_RE.sub("\n\n", cleaned)
    return cleaned.strip()


def clean_html_to_text(
    html_content: str | bytes,
    read_parentheses: bool = True,
    read_brackets: bool = False,
) -> str:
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
    return normalize_text(
        raw_text,
        read_parentheses=read_parentheses,
        read_brackets=read_brackets,
    )


def clean_pdf_text(
    raw_text: str,
    read_parentheses: bool = True,
    read_brackets: bool = False,
) -> str:
    """Limpia texto extraído de páginas PDF para una narración fluida en TTS.

    - Elimina números de página aislados en líneas sueltas.
    - Une palabras cortadas por guion al final de línea.
    - Convierte saltos de línea simples dentro de un mismo párrafo en espacios,
      conservando los saltos dobles (`\\n\\n`) entre párrafos.
    - Elimina URLs crudas y aplica el filtrado de paréntesis y corchetes.
    """
    if not raw_text:
        return ""

    cleaned = unicodedata.normalize("NFC", raw_text)
    cleaned = cleaned.replace("\r\n", "\n").replace("\r", "\n")
    cleaned = cleaned.replace("\u00a0", " ")

    # 1. Eliminar números de página aislados en líneas sueltas antes de unir líneas
    filtered_lines: list[str] = []
    for line in cleaned.split("\n"):
        if _ISOLATED_PAGE_NUM_RE.match(line):
            continue
        filtered_lines.append(line.strip())
    cleaned = "\n".join(filtered_lines)

    # 2. Unir palabras divididas por guion al final de línea
    cleaned = _HYPHEN_LINEBREAK_RE.sub("", cleaned)

    # 3. Colapsar bloques de múltiples saltos a doble salto para identificar párrafos
    cleaned = _MULTI_NEWLINE_RE.sub("\n\n", cleaned)

    # 4. Convertir saltos simples dentro de un párrafo en espacios simples
    cleaned = _SINGLE_NEWLINE_RE.sub(" ", cleaned)

    # 5. Normalización final (URLs, paréntesis, corchetes, espacios y puntuación)
    return normalize_text(
        cleaned,
        read_parentheses=read_parentheses,
        read_brackets=read_brackets,
    )
