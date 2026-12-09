## AGENTS

Proyecto: Conversor Libros a Audiolibros (EPUB / PDF a M4B)

Actúa como un ingeniero de software senior especialista en Python para Windows. Vas a construir desde cero la Fase 1 (MVP por consola) de "Book2M4B", una aplicación de escritorio gratuita en Python 3.10+ que convierte archivos EPUB a un único audiolibro M4B con capítulos marcados y portada incrustada.

PREFERENCIAS DE CÓDIGO:

- Código limpio, comentado y estructurado
- Código modular, escalable y mantenible
- Código sencillo de entender
- Comentarios en el código en español
- Documentación en español
- README en español
- si el agente duda, que revise las especificaciones del proyecto y se rija por ellas, y si no que pregunte al usuario.


RESTRICCIONES TÉCNICAS OBLIGATORIAS:

- Sistema operativo objetivo: Windows (usa siempre `pathlib.Path`, codificación `utf-8` explícita en lectura/escritura de archivos y `creationflags=subprocess.CREATE_NO_WINDOW` en llamadas `subprocess` cuando `sys.platform == "win32"`).
- NO uses `pydub` (incompatible con Python 3.13). Usa `ffmpeg` y `ffprobe` directamente mediante `subprocess`.
- Alcance estricto del MVP: implementa completamente el flujo **EPUB -> M4B por CLI**. Deja `pdf_extractor.py` y el paquete `gui/` únicamente como archivos stub/placeholder bien estructurados para la Fase 2.
- Todo el motor debe estar desacoplado de la consola mediante un callback de progreso para integrarlo después con CustomTkinter.

EJECUTA ESTOS PASOS EN ORDEN Y VERIFICA CADA UNO ANTES DE CONTINUAR:

### Paso 1: Verificación del entorno e inicialización del proyecto

1. Comprueba en la terminal que existen `python` (>=3.10), `ffmpeg` y `ffprobe` en el PATH. Si falta FFmpeg, infórmame el comando `winget install Gyan.FFmpeg` y detente solo si no puedes ejecutar las pruebas finales.
2. Crea la estructura de carpetas bajo `src/book2m4b/` separando claramente:
   - `core/` (`models.py`, `exceptions.py`)
   - `extractors/` (`base.py`, `epub_extractor.py`, `pdf_extractor.py` [stub], `text_cleaner.py`, `factory.py`)
   - `tts/` (`chunker.py`, `edge_engine.py`)
   - `packaging/` (`ffmpeg_runner.py`, `metadata_builder.py`, `m4b_builder.py`)
   - `pipeline/` (`converter.py`)
   - `cli/` (`main.py`)
   - `gui/` (`__init__.py` vacío)
   - `utils/` (`ffmpeg_locator.py`, `logger.py`)
   - `tests/`
3. Crea `requirements.txt`, `.gitignore` y un `pyproject.toml` mínimo que configure el paquete `book2m4b` bajo `src/` con punto de entrada `book2m4b = "book2m4b.cli.main:main"`.
4. Usa el entorno virtual existente `venv` (o créalo si no existe), instala `requirements.txt` e instala el proyecto en modo editable (`pip install -e .`).

### Paso 2: Modelos de dominio y utilidades base (`core/` y `utils/`)

1. En `core/models.py`, define dataclasses tipadas:
   - `BookMetadata(title: str, author: str, language: str, cover_bytes: bytes | None, cover_ext: str | None)`
   - `Chapter(index: int, title: str, text: str)`
   - `Book(metadata: BookMetadata, chapters: list[Chapter])`
   - `ConversionConfig(input_path: Path, output_path: Path, voice: str = "es-ES-AlvaroNeural", rate: str = "+0%", pitch: str = "+0Hz", bitrate: str = "64k", max_concurrency: int = 3, keep_temp: bool = False)`
   - `ProgressEvent(stage: str, current: int, total: int, message: str)`
2. En `utils/ffmpeg_locator.py`, busca `ffmpeg.exe`/`ffprobe.exe` primero en `assets/bin/` y luego con `shutil.which()`. Lanza `FFmpegNotFoundError` con un mensaje claro si no se encuentran.

### Paso 3: Extractor de EPUB y limpieza de texto (`extractors/`)

1. En `extractors/base.py`, crea la clase abstracta `BaseExtractor` con método `extract(self, file_path: Path) -> Book`.
2. En `extractors/text_cleaner.py`, implementa la limpieza del texto extraído de HTML:
   - Usa el parser `"html.parser"` o `"xml"` según corresponda en BeautifulSoup para evitar `XMLParsedAsHTMLWarning`.
   - Elimina etiquetas `<script>`, `<style>`, `<nav>`, `<sup>` (notas al pie numéricas molestas al leerse en voz alta).
   - Sustituye cualquier salto de línea interno (`\r`, `\n`) y tabulador dentro de cada bloque HTML (`<p>`, `<h1>`-`<h6>`, `<li>`, `<blockquote>`) por un espacio simple y colapsa espacios múltiples en uno solo, evitando pausas antinaturales en mitad de las frases, uniendo después los distintos bloques/párrafos con `\n\n`.
   - Elimina URLs crudas (`http://...` o `https://...`) para que el motor TTS no las deletree.
   - Normaliza espacios en blanco múltiples y caracteres Unicode problemáticos sin alterar tildes ni signos de puntuación.
3. En `extractors/epub_extractor.py`, implementa `EpubExtractor` con `ebooklib` + `BeautifulSoup4` (`lxml`):
   - Extrae título, autor e idioma desde los metadatos Dublin Core del EPUB (con valores por defecto seguros si faltan).
   - Extrae la portada comprobando en orden: ítems `ITEM_COVER`, referencia `<meta name="cover">` en el OPF, o primera imagen cuyo nombre/id contenga `cover`. Convierte la portada con `Pillow` a formato JPEG estándar RGB para evitar errores de incrustación en FFmpeg.
   - Construye un mapa `{href_sin_fragmento: titulo}` recorriendo el TOC (`book.toc` recursivamente) para nombrar los capítulos correctamente.
   - Recorre el `spine` en orden de lectura. Para cada documento XHTML, extrae el título del TOC (o primer `<h1>`/`<h2>`, o fallback `Capítulo N`). Descarta secciones vacías o puramente técnicas con menos de 30 caracteres de texto útil.

### Paso 4: Segmentación de texto y motor Edge-TTS (`tts/`)

1. En `tts/chunker.py`, implementa un segmentador que divida textos largos en fragmentos de máximo ~2800 caracteres respetando límites de párrafos y, si un párrafo excede el límite, límites de oraciones (`.`, `?`, `!`) para no cortar palabras ni entonación.
2. En `tts/edge_engine.py`, implementa `EdgeTTSEngine` de forma asíncrona con `edge_tts.Communicate`:
   - Usa `asyncio.Semaphore(config.max_concurrency)` para evitar bloqueos por exceso de peticiones simultáneas.
   - Implementa reintentos con backoff exponencial (mínimo 3 intentos) ante fallos de red o archivos de audio vacíos (0 bytes).
   - Genera los fragmentos MP3 de cada capítulo y, si un capítulo tiene múltiples fragmentos, concaténalos en un único archivo `chapter_XXXX.mp3` por capítulo usando FFmpeg (`-f concat -safe 0 -c copy`).
   - Reutiliza el archivo si ya existe y es válido (>0 bytes) en la carpeta temporal para soportar reanudación.

### Paso 5: Generador de metadatos y empaquetador M4B (`packaging/`)

1. En `packaging/ffmpeg_runner.py`, implementa funciones para ejecutar `ffmpeg` y `ffprobe` capturando `stderr` para diagnósticos claros en caso de error, y una función `get_audio_duration_ms(audio_path: Path) -> int` usando `ffprobe -v error -show_entries format=duration -of default=noprint_wrappers=1:nokey=1`.
2. En `packaging/metadata_builder.py`, genera el archivo `ffmetadata.txt` en formato `;FFMETADATA1`:
   - Escapa correctamente los caracteres especiales (`\`, `=`, `;`, `#`, saltos de línea) según la especificación de FFmpeg.
   - Incluye metadatos globales (`title`, `artist`, `album`, `album_artist`, `genre=Audiobook`).
   - Calcula los bloques `[CHAPTER]` con `TIMEBASE=1/1000`, `START` y `END` acumulados exactamente a partir de la duración real en milisegundos medida por `ffprobe` para cada capítulo (evitando cualquier desfase de tiempos).
3. En `packaging/m4b_builder.py`, ensambla el archivo `.m4b` final con FFmpeg:
   - Crea `concat_list.txt` con rutas absolutas en formato compatible con FFmpeg en Windows (barras `/` y comillas simples escapadas).
   - Ejecuta FFmpeg combinando:
     - Entrada 0: `-f concat -safe 0 -i concat_list.txt`
     - Entrada 1: `-i ffmetadata.txt`
     - Entrada 2 (si hay portada): `-i cover.jpg`
   - Mapea audio a AAC (`-c:a aac -b:a <bitrate> -ar 44100 -ac 1`), aplica `-map_metadata 1`, y si existe portada añade `-map 0:a -map 2:v -c:v mjpeg -disposition:v:0 attached_pic`.
   - Usa contenedor MP4 con `-f mp4 -movflags +faststart` escribiendo la extensión `.m4b`.

### Paso 6: Orquestador e interfaz CLI (`pipeline/` y `cli/`)

1. En `pipeline/converter.py`, crea `Book2M4BConverter` que coordine Extracción -> TTS -> Empaquetado M4B, gestionando una carpeta temporal dedicada y limpiándola al final salvo que `keep_temp=True`. Emite eventos `ProgressEvent` al callback opcional.
2. En `cli/main.py`, crea la CLI usando `argparse` y `rich` con argumentos:
   - `input_file` (ruta al `.epub`)
   - `-o`, `--output` (opcional; por defecto mismo nombre con extensión `.m4b`)
   - `-v`, `--voice` (por defecto `es-ES-AlvaroNeural`)
   - `--rate` (por defecto `+0%`)
   - `--bitrate` (por defecto `64k`)
   - `--list-voices` (opcional: filtra y muestra voces disponibles de `edge-tts`, ej. `--list-voices es-`)
   - `--keep-temp` (flag booleano para depuración)

### Paso 7: Pruebas automatizadas y prueba real End-to-End (OBLIGATORIO)

1. Crea `tests/fixtures/create_sample_epub.py` usando `ebooklib` y `Pillow` para generar automáticamente un libro EPUB real de prueba con:
   - Título: "Prueba Book2M4B", Autor: "Autor de Prueba", Idioma: "es".
   - Una imagen de portada válida de 600x900 px generada con Pillow.
   - 3 capítulos breves en español (2-3 frases cada uno, incluyendo caracteres con tildes, signos de exclamación y comillas) debidamente registrados en `spine` y `toc`.
2. Crea pruebas unitarias en `tests/test_epub_extractor.py` y `tests/test_chunker.py`.
3. Crea la prueba integral `tests/test_e2e_epub_to_m4b.py` que:
   - Genere el EPUB de prueba.
   - Ejecute el conversor completo hasta obtener un `.m4b` real usando `edge-tts` y `ffmpeg`.
   - Verifique automáticamente usando `ffprobe` (en JSON) y `mutagen.mp4.MP4` que:
     1. El archivo `.m4b` existe y tiene tamaño > 10 KB.
     2. Contiene exactamente 1 stream de audio en códec `aac`.
     3. Contiene exactamente 3 capítulos con los títulos esperados y timestamps crecientes válidos (`end > start`).
     4. Contiene la portada incrustada (`covr` en `mutagen`) y los tags de título y autor correctos.
4. Ejecuta `pytest -v` y también ejecuta una prueba manual real del comando `python -m book2m4b ...` sobre el EPUB de ejemplo.
5. Si algún test o comando falla, corrige el código y vuelve a ejecutar hasta que todos los tests pasen al 100%. Al terminar, entrégame un resumen de los resultados de las pruebas y el comando exacto para convertir cualquier EPUB desde consola.

