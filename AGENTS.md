## AGENTS

Proyecto: Conversor de Libros a Audiolibros (EPUB / PDF a M4B) — **Book2M4B**

Actúa como un ingeniero de software senior especialista en Python para Windows. "Book2M4B" es una aplicación de escritorio gratuita en Python 3.10+ que convierte archivos **EPUB** y **PDF** en un único audiolibro **M4B** con capítulos marcados y portada incrustada, utilizando **Edge-TTS** y **FFmpeg**.

### PREFERENCIAS DE CÓDIGO

- Código limpio, comentado y estructurado.
- Código modular, escalable y mantenible.
- Código sencillo de entender.
- Comentarios en el código en español.
- Documentación en español.
- README en español.
- Si el agente duda, debe revisar las especificaciones del proyecto y regirse por ellas; si persiste la duda, debe preguntar al usuario.

### RESTRICCIONES TÉCNICAS OBLIGATORIAS

- Sistema operativo objetivo: **Windows** (usar siempre `pathlib.Path`, codificación `utf-8` explícita en lectura/escritura de archivos y `creationflags=subprocess.CREATE_NO_WINDOW` en llamadas `subprocess` cuando `sys.platform == "win32"`).
- **NO** usar `pydub` (incompatible con Python 3.13). Usar `ffmpeg` y `ffprobe` directamente mediante `subprocess`.
- El motor de conversión debe permanecer **100% desacoplado de la consola y de la GUI** mediante callbacks de progreso (`ProgressCallback` / `ProgressEvent`) y métodos puros de servicio en `Book2M4BConverter`.
- Usar `import pymupdf as fitz` (en lugar de `import fitz`) para evitar advertencias de deprecación en PyMuPDF 2.x.

---

### ESTADO DE LAS FASES

#### Fase 1 — MVP EPUB -> M4B por CLI (COMPLETADA)
- Estructura de paquete `src/book2m4b/` con `pyproject.toml`, `requirements.txt` y entorno virtual `venv`.
- Modelos de dominio tipados (`BookMetadata`, `Chapter`, `Book`, `ConversionConfig`, `ProgressEvent`) y jerarquía de excepciones (`core/exceptions.py`).
- Localizador de `ffmpeg.exe` / `ffprobe.exe` en `assets/bin/` o `PATH` (`utils/ffmpeg_locator.py`).
- Extractor de EPUB (`extractors/epub_extractor.py`) con metadatos Dublin Core, portada convertida a JPEG RGB con Pillow, mapa recursivo del TOC y limpieza HTML/XHTML (`extractors/text_cleaner.py`).
- Segmentador de texto (`tts/chunker.py`) respetando límites de párrafo y oración (~2800 caracteres) y motor asíncrono `EdgeTTSEngine` (`tts/edge_engine.py`) con semáforo de concurrencia, reintentos con backoff exponencial y reanudación en carpeta temporal.
- Generador `;FFMETADATA1` con tiempos exactos medidos por `ffprobe` (`packaging/metadata_builder.py`) y ensamblador M4B AAC + portada `attached_pic` + `+faststart` (`packaging/m4b_builder.py`).
- Pruebas unitarias (`test_chunker.py`, `test_epub_extractor.py`) y prueba End-to-End (`test_e2e_epub_to_m4b.py`).

#### Fase 2 — Soporte PDF y opciones avanzadas del motor (COMPLETADA)
- **Modelos extendidos (`core/models.py`)**:
  - `ConversionConfig`: añade `selected_chapters: list[int] | None = None`, `read_parentheses: bool = True` y `read_brackets: bool = False`.
  - `ProgressEvent`: añade progreso granular `chunk_current: int = 0` y `chunk_total: int = 0`.
- **Limpieza avanzada (`extractors/text_cleaner.py`)**:
  - Soporte de `read_parentheses` y `read_brackets` tanto en `clean_html_to_text` como en `clean_pdf_text` colapsando espacios sin romper la puntuación.
  - Función `clean_pdf_text(...)` que elimina números de página aislados, une palabras divididas con guion al final de línea, convierte saltos simples dentro de párrafo en espacios preservando `\n\n` y elimina URLs crudas.
- **Extractor PDF (`extractors/pdf_extractor.py` y `extractors/factory.py`)**:
  - `PdfExtractor(BaseExtractor)` basado en `PyMuPDF` (`pymupdf`) + `Pillow`.
  - Extrae metadatos (`title`, `author`, `language`) con valores por defecto seguros.
  - Renderiza la primera página como portada JPEG RGB, omitiéndola automáticamente si está prácticamente en blanco.
  - Detección inteligente de capítulos: divide por rangos de páginas del TOC (`doc.get_toc()`, niveles 1 y 2) o agrupa en bloques de 15 páginas (`"Parte N (Págs. X-Y)"`) cuando no existe índice, descartando secciones con menos de 30 caracteres útiles.
  - `create_extractor()` resuelve automáticamente `.epub` y `.pdf`.
- **Pipeline y motor desacoplado (`pipeline/converter.py` y `tts/edge_engine.py`)**:
  - `Book2M4BConverter.extract_book(input_path, read_parentheses=True, read_brackets=False) -> Book` para inspeccionar capítulos antes de convertir.
  - Filtrado por `config.selected_chapters` con renumeración consecutiva (1-based) de los marcadores finales en el `.m4b`.
  - `Book2M4BConverter.generate_preview(config, preview_output) -> Path` para sintetizar los primeros ~350 caracteres del primer capítulo seleccionado en un MP3 rápido de muestra.
  - Emisión de eventos `ProgressEvent` con avance por capítulo (`current`/`total`) y por fragmento (`chunk_current`/`chunk_total`).
- **CLI ampliada (`cli/main.py`)**:
  - Acepta `.epub` y `.pdf`.
  - Nuevas opciones: `--list-chapters`, `--chapters`, `--skip-parentheses`, `--read-brackets` y `--preview`.
- **Pruebas automatizadas PDF**:
  - Fixture `tests/fixtures/create_sample_pdf.py`, pruebas unitarias `tests/test_pdf_extractor.py` y prueba End-to-End `tests/test_e2e_pdf_to_m4b.py`.

#### Fase 3 — Interfaz gráfica de escritorio con CustomTkinter (COMPLETADA)
- Paquete `src/book2m4b/gui/` implementado con **CustomTkinter** y **Pillow**, conectado al motor desacoplado `Book2M4BConverter` sin duplicar lógica:
  - `gui/widgets.py`: componentes reutilizables (`BookMetadataCard` con portada `CTkImage` y placeholder elegante, `ChapterListPanel` scrollable con checkboxes y *Marcar/Desmarcar todos*, `AudioSettingsPanel` con filtro de acento/idioma, desplegable de voces Edge-TTS, slider de velocidad `-30%` a `+30%` en pasos de `5%`, checkboxes de paréntesis `( )` y corchetes `[ ]`, selector de bitrate `64k`/`96k`/`128k` y botón de vista previa, y `ProgressActionPanel` con barra de progreso, estado detallado `Cap. X/Y — fragmento A/B` y botones *Generar* / *Cancelar*).
  - `gui/app.py`: ventana principal `Book2M4BApp(ctk.CTk)` en español con selector de tema Claro/Oscuro, operaciones pesadas en `threading.Thread` y actualizaciones visuales seguras mediante `self.after(0, ...)`:
    - Carga asíncrona de voces (`edge_tts.list_voices()`) y extracción de libros `.epub` / `.pdf` (`Book2M4BConverter.extract_book`).
    - Vista previa instantánea MP3 en carpeta temporal reproducida con `os.startfile`.
    - Generación `.m4b` con diálogo de guardado (`<Titulo_del_libro>.m4b` sanitizado para Windows), cancelación cooperativa (`cancel_event` + `ConversionCancelledError`) y acceso directo a la carpeta de destino en el Explorador de Windows.
  - `gui/__init__.py`: exporta `Book2M4BApp` y `launch_gui()`.
- Punto de entrada gráfico `book2m4b-gui = "book2m4b.gui.app:launch_gui"` registrado bajo `[project.gui-scripts]` en `pyproject.toml`, y soporte en CLI (`python -m book2m4b --gui` o sin argumentos).
- Cancelación cooperativa en `core/exceptions.py` (`ConversionCancelledError`), `tts/edge_engine.py` y `pipeline/converter.py` (`cancel_event: threading.Event | None = None`).
- Pruebas automatizadas de GUI en `tests/test_gui_smoke.py`.

#### Fase 4 — Integración de Kokoro TTS local (`kokoro-onnx`) (COMPLETADA)
- **Dependencias y modelo (`requirements.txt`, `pyproject.toml`, `core/models.py`)**:
  - Añadidas `kokoro-onnx>=0.4.0` y `soundfile>=0.12.1` (compatibles con Python 3.10–3.13 en Windows sin PyTorch).
  - `ConversionConfig`: añade `engine: str = "edge"` (`"edge"` o `"kokoro"`).
- **Arquitectura multi-motor (`src/book2m4b/tts/`)**:
  - `tts/base_engine.py`: clase abstracta `BaseTTSEngine` (`synthesize_chapters` y `synthesize_text`).
  - `tts/edge_engine.py`: refactorizado como subclase de `BaseTTSEngine` manteniendo concurrencia, reintentos, caché, progreso por chunk y `cancel_event`.
  - `tts/kokoro_engine.py`: `KokoroTTSEngine(BaseTTSEngine)` con catálogo `KOKORO_VOICES` (incluyendo `ef_dora`, `em_alex`, `em_santa` en español y voces en inglés/otros idiomas), conversión `rate_to_kokoro_speed` (`+10%` -> `1.1`), detección `detect_kokoro_lang` por prefijo, descarga automática con progreso de `kokoro-v1.0.onnx` y `voices-v1.0.bin` bajo `assets/models/kokoro/`, segmentación óptima (`max_chars=800`), concatenación WAV + conversión a MP3 vía `ffmpeg_runner.convert_wav_to_mp3(...)`, caché por capítulo y cancelación cooperativa.
  - `tts/factory.py`: `create_tts_engine(config, ffmpeg_path)` conectado desde `pipeline/converter.py` (incluyendo `engine` en la clave de caché temporal).
- **Integración CLI y GUI**:
  - `cli/main.py`: añade `--engine {edge,kokoro}`, asigna `ef_dora` por defecto cuando `--engine kokoro` no indica `-v`, y soporta `--engine kokoro --list-voices` offline.
  - `gui/widgets.py` y `gui/app.py`: selector **"Motor TTS"** (`Edge-TTS (Nube - Gratis)` vs `Kokoro TTS (Local - Offline)`) en `AudioSettingsPanel`, cambio dinámico de acentos y voces sin bloquear la UI, barra de progreso para descarga inicial de modelos (`stage="download"`) y propagación de `engine` tanto en vista previa como en generación M4B.
- **Pruebas automatizadas**: `tests/test_kokoro_engine.py` y cobertura ampliada en `tests/test_gui_smoke.py`.

#### Fase 5 — Clonación de Voz Local (`chatterbox-tts`) (COMPLETADA)
- **Dependencias opcionales (`requirements-voice-clone.txt`, `pyproject.toml`)**:
  - Archivo separado `requirements-voice-clone.txt` (`chatterbox-tts>=0.1.2` y `torchaudio`) y extra opcional `voice-clone` en `pyproject.toml`, manteniendo ligero el núcleo Edge/Kokoro.
- **Modelos y utilidades (`core/models.py`, `packaging/ffmpeg_runner.py`)**:
  - `ConversionConfig`: añade `voice_sample_path: Path | None = None`, `clone_language: str = "es"` y `clone_exaggeration: float = 0.5`, soportando `"edge"`, `"kokoro"` y `"chatterbox"`.
  - `ffmpeg_runner.py`: añade `normalize_voice_sample(...)` (normaliza `.wav`, `.mp3`, `.m4a` a WAV mono PCM 24 kHz) y soporte opcional de `speed` (`atempo`) en `convert_wav_to_mp3(...)`.
- **Motor de clonación (`tts/voice_clone_engine.py`, `tts/factory.py`)**:
  - `ChatterboxVoiceCloneEngine(BaseTTSEngine)` con importación perezosa de `chatterbox` y `torch`, detección automática `cuda`/`cpu`, caché del modelo en memoria entre vistas previas y capítulos, segmentación óptima (`max_chars=450`), validación previa de la muestra de voz, caché de `chapter_XXXX.mp3` y cancelación cooperativa.
  - `create_tts_engine(...)` y `pipeline/converter.py` actualizados para `"chatterbox"` (incluyendo `voice_sample_path`, `clone_language` y `clone_exaggeration` en la clave de carpeta temporal).
- **Integración CLI y GUI**:
  - `cli/main.py`: amplía `--engine {edge,kokoro,chatterbox}` y añade `--voice-sample`, `--clone-lang` y `--exaggeration`.
  - `gui/widgets.py` y `gui/app.py`: añade `"Clonar mi voz (Chatterbox - Local)"` al selector de motor, mostrando dinámicamente el subpanel de muestra de voz (`.wav`/`.mp3`/`.m4a`), idioma y slider de expresividad (`0.25`–`1.0`), validando la muestra antes de iniciar vista previa o generación `.m4b`.
- **Pruebas automatizadas**: `tests/test_voice_clone_engine.py` y cobertura ampliada en `tests/test_gui_smoke.py`.

---

### ARQUITECTURA ACTUAL DEL PROYECTO

```text
src/book2m4b/
├── core/
│   ├── exceptions.py          # Jerarquía de errores controlados (Book2M4BError y subclases)
│   └── models.py              # BookMetadata, Chapter, Book, ConversionConfig, ProgressEvent
├── extractors/
│   ├── base.py                # BaseExtractor.extract(file_path, read_parentheses, read_brackets)
│   ├── epub_extractor.py      # Extractor EPUB (ebooklib + BeautifulSoup4 + Pillow)
│   ├── pdf_extractor.py       # Extractor PDF (PyMuPDF + Pillow, TOC o bloques de 15 págs.)
│   ├── text_cleaner.py        # clean_html_to_text, clean_pdf_text, normalize_text
│   └── factory.py             # create_extractor(.epub / .pdf)
├── tts/
│   ├── __init__.py            # Re-exporta BaseTTSEngine, EdgeTTSEngine, KokoroTTSEngine, ChatterboxVoiceCloneEngine y fábrica
│   ├── base_engine.py         # Clase abstracta BaseTTSEngine
│   ├── chunker.py             # Segmentación respetando párrafos y oraciones (2800 Edge / 800 Kokoro / 450 Chatterbox)
│   ├── edge_engine.py         # EdgeTTSEngine asíncrono con semáforo, reintentos y progreso por chunk
│   ├── factory.py             # create_tts_engine(config) -> Edge | Kokoro | Chatterbox
│   ├── kokoro_engine.py       # KokoroTTSEngine local offline (kokoro-onnx + descarga automática)
│   └── voice_clone_engine.py  # ChatterboxVoiceCloneEngine local con lazy import, CUDA/CPU y normalización WAV
├── packaging/
│   ├── ffmpeg_runner.py       # FFmpeg/FFprobe en Windows (CREATE_NO_WINDOW), WAV->MP3 (atempo) y normalize_voice_sample
│   ├── metadata_builder.py    # Generador ;FFMETADATA1 con tiempos exactos por capítulo
│   └── m4b_builder.py         # Ensamblado final M4B (AAC + capítulos + portada attached_pic)
├── pipeline/
│   └── converter.py           # Book2M4BConverter: extract_book, generate_preview, convert / convert_async
├── cli/
│   └── main.py                # Interfaz CLI con argparse, rich y lanzamiento --gui
├── gui/
│   ├── __init__.py            # Exporta Book2M4BApp y launch_gui
│   ├── app.py                 # Ventana principal Book2M4BApp (CustomTkinter + hilos seguros)
│   └── widgets.py             # Tarjeta de portada, lista de capítulos, ajustes y progreso
└── utils/
    ├── ffmpeg_locator.py      # Localizador de ffmpeg/ffprobe en assets/bin/ o PATH
    └── logger.py              # Configuración de logging

tests/
├── fixtures/
│   ├── create_sample_epub.py  # Generador de EPUB de prueba con portada y 3 capítulos
│   └── create_sample_pdf.py   # Generador de PDF de prueba con portada, TOC y casos de limpieza
├── test_chunker.py            # Pruebas unitarias del segmentador de texto
├── test_epub_extractor.py     # Pruebas unitarias de limpieza HTML y extractor EPUB
├── test_pdf_extractor.py      # Pruebas unitarias de limpieza PDF, delimitadores, PdfExtractor y selección
├── test_gui_smoke.py          # Pruebas smoke de widgets, cambio de motor, clonación, --gui y cancelación
├── test_kokoro_engine.py      # Pruebas unitarias e integración simulada de Kokoro TTS -> M4B
├── test_voice_clone_engine.py # Pruebas unitarias e integración simulada de Chatterbox -> M4B
├── test_e2e_epub_to_m4b.py    # Prueba End-to-End real EPUB -> M4B (ffprobe + mutagen)
└── test_e2e_pdf_to_m4b.py     # Prueba End-to-End real PDF -> M4B, selección de capítulos y vista previa
```

### COMANDOS DE VERIFICACIÓN

```powershell
# Ejecutar toda la batería de pruebas
.\venv\Scripts\python.exe -m pytest -v

# Abrir la interfaz gráfica de escritorio en Windows (cualquiera de las 3 opciones)
.\venv\Scripts\book2m4b-gui.exe
.\venv\Scripts\python.exe -m book2m4b --gui
.\venv\Scripts\python.exe -m book2m4b

# Inspeccionar capítulos de un EPUB o PDF
.\venv\Scripts\python.exe -m book2m4b ruta\al\libro.pdf --list-chapters

# Generar una vista previa MP3 rápida
.\venv\Scripts\python.exe -m book2m4b ruta\al\libro.pdf --preview

# Convertir capítulos concretos a M4B con Edge-TTS
.\venv\Scripts\python.exe -m book2m4b ruta\al\libro.pdf --chapters 1,2 --skip-parentheses -o salida.m4b

# Listar voces locales de Kokoro TTS y convertir offline con Kokoro
.\venv\Scripts\python.exe -m book2m4b --engine kokoro --list-voices
.\venv\Scripts\python.exe -m book2m4b ruta\al\libro.pdf --engine kokoro -v ef_dora -o salida_kokoro.m4b

# Clonar voz local con Chatterbox TTS a partir de una muestra (.wav / .mp3 / .m4a)
.\venv\Scripts\python.exe -m book2m4b ruta\al\libro.pdf --engine chatterbox --voice-sample mi_voz.m4a --clone-lang es --exaggeration 0.5 -o salida_clonada.m4b
```
