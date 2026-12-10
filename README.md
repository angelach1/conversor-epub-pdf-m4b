# Book2M4B — Conversor de EPUB y PDF a Audiolibro M4B

Aplicación de escritorio y línea de comandos en Python 3.10+ para Windows que convierte libros electrónicos **EPUB** y **PDF** en un único archivo de audiolibro **M4B** con capítulos marcados y portada incrustada, utilizando **Edge-TTS**, **FFmpeg** y **CustomTkinter**.

- **Fase 1 (Completada):** Motor EPUB -> M4B por CLI con capítulos y portada.
- **Fase 2 (Completada):** Soporte completo para PDF (PyMuPDF), filtrado de paréntesis/corchetes, selección de capítulos, vista previa rápida MP3 y progreso granular por fragmento.
- **Fase 3 (Completada):** Interfaz gráfica de escritorio en Windows con CustomTkinter, vista previa instantánea, tema Claro/Oscuro y cancelación cooperativa.

## Requisitos

- Python 3.10 o superior (probado en Windows con Python 3.13).
- `ffmpeg` y `ffprobe` disponibles en el `PATH` o colocados en `assets/bin/`.
  - Instalación recomendada en Windows:
    ```powershell
    winget install Gyan.FFmpeg
    ```

## Instalación

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
pip install -e .
```

## Interfaz gráfica de escritorio (Windows)

Puedes abrir la aplicación visual de cualquiera de estas formas:

```powershell
# Mediante el ejecutable gráfico instalado en el entorno virtual (sin consola)
.\venv\Scripts\book2m4b-gui.exe

# Desde el módulo Python con --gui
.\venv\Scripts\python.exe -m book2m4b --gui

# O ejecutando el módulo sin argumentos
.\venv\Scripts\python.exe -m book2m4b
```

Funciones disponibles en la ventana principal:

- Apertura de archivos `.epub` y `.pdf` con previsualización de portada y metadatos.
- Selección individual o masiva de capítulos (*Marcar todos* / *Desmarcar todos*).
- Filtro de acento/idioma, selección de voces neuronales de Edge-TTS, control deslizante de velocidad (`-30%` a `+30%`), opciones para leer o omitir paréntesis `( )` y corchetes `[ ]`, y selector de bitrate (`64k` / `96k` / `128k`).
- Botón **Escuchar vista previa** para reproducir una muestra rápida MP3 antes de convertir el libro completo.
- Generación en segundo plano con progreso por capítulo y fragmento, botón **Cancelar** y apertura directa de la carpeta de destino en el Explorador de Windows.
- Selector de tema **Claro / Oscuro** en la cabecera.

## Uso por consola (CLI)

Convertir un archivo EPUB o PDF a M4B:

```powershell
python -m book2m4b ruta\al\libro.epub
python -m book2m4b ruta\al\libro.pdf
```

Opciones disponibles:

- `--gui`: Abre la interfaz gráfica de escritorio.
- `-o`, `--output`: Ruta del archivo de salida (`.m4b`, o `.mp3` si se usa `--preview`).
- `-v`, `--voice`: Voz de Edge-TTS (por defecto `es-ES-AlvaroNeural`).
- `--rate`: Velocidad de lectura (por defecto `+0%`, ej. `+15%`, `-10%`).
- `--bitrate`: Bitrate AAC de salida (por defecto `64k`).
- `--list-voices [PREFIJO]`: Lista las voces disponibles de Edge-TTS (ej. `--list-voices es-`).
- `--list-chapters`: Muestra los capítulos detectados (índice, título y caracteres) y sale sin convertir.
- `--chapters LISTA`: Lista de capítulos 1-based a incluir separados por comas o rangos (ej. `--chapters 3` o `--chapters 2,3,4`).
- `--skip-parentheses`: Omite el texto entre paréntesis `( )` (por defecto se lee).
- `--read-brackets`: Lee el texto entre corchetes `[ ]` (por defecto se omite).
- `--preview`: Genera únicamente un archivo MP3 rápido de muestra (~350 caracteres) y sale.
- `--keep-temp`: Conserva la carpeta temporal intermedia para depuración o reanudación.

## Estructura del proyecto

- `src/book2m4b/core/`: Modelos de dominio (`Book`, `Chapter`, `ConversionConfig`, `ProgressEvent`) y excepciones (`ConversionCancelledError`, etc.).
- `src/book2m4b/extractors/`: Extractores de formato (`epub_extractor.py`, `pdf_extractor.py`, `text_cleaner.py`, `factory.py`).
- `src/book2m4b/tts/`: Segmentación de texto (`chunker.py`) y motor asíncrono `EdgeTTSEngine` (`edge_engine.py`).
- `src/book2m4b/packaging/`: Ejecución de FFmpeg/FFprobe (`ffmpeg_runner.py`), metadatos (`metadata_builder.py`) y ensamblado M4B (`m4b_builder.py`).
- `src/book2m4b/pipeline/`: Orquestador `Book2M4BConverter` (`extract_book`, `generate_preview`, `convert`) desacoplado mediante callback de progreso y `cancel_event`.
- `src/book2m4b/cli/`: Interfaz CLI con `argparse` y `rich`.
- `src/book2m4b/gui/`: Interfaz gráfica de escritorio con CustomTkinter (`app.py`, `widgets.py`).
- `tests/`: Pruebas unitarias, pruebas smoke de GUI y pruebas integrales End-to-End para EPUB y PDF.

## Pruebas

```powershell
.\venv\Scripts\python.exe -m pytest -v
```
