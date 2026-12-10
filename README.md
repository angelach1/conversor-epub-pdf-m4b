# Book2M4B — Conversor de EPUB y PDF a Audiolibro M4B

Aplicación en Python 3.10+ para Windows que convierte libros electrónicos **EPUB** y **PDF** en un único archivo de audiolibro **M4B** con capítulos marcados y portada incrustada, utilizando **Edge-TTS** y **FFmpeg**.

- **Fase 1 (Completada):** Motor EPUB -> M4B por CLI con capítulos y portada.
- **Fase 2 (Completada):** Soporte completo para PDF (PyMuPDF), filtrado de paréntesis/corchetes, selección de capítulos, vista previa rápida MP3 y progreso granular por fragmento.
- **Fase 3 (Próxima):** Interfaz gráfica de escritorio con CustomTkinter.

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

## Uso por consola

Convertir un archivo EPUB o PDF a M4B:

```powershell
python -m book2m4b ruta\al\libro.epub
python -m book2m4b ruta\al\libro.pdf
```

Opciones disponibles:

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

- `src/book2m4b/core/`: Modelos de dominio (`Book`, `Chapter`, `ConversionConfig`, `ProgressEvent`) y excepciones.
- `src/book2m4b/extractors/`: Extractores de formato (`epub_extractor.py`, `pdf_extractor.py`, `text_cleaner.py`, `factory.py`).
- `src/book2m4b/tts/`: Segmentación de texto (`chunker.py`) y motor asíncrono `EdgeTTSEngine` (`edge_engine.py`).
- `src/book2m4b/packaging/`: Ejecución de FFmpeg/FFprobe (`ffmpeg_runner.py`), metadatos (`metadata_builder.py`) y ensamblado M4B (`m4b_builder.py`).
- `src/book2m4b/pipeline/`: Orquestador `Book2M4BConverter` (`extract_book`, `generate_preview`, `convert`) desacoplado mediante callback de progreso.
- `src/book2m4b/cli/`: Interfaz CLI con `argparse` y `rich`.
- `src/book2m4b/gui/`: Reservado para la interfaz gráfica CustomTkinter (Fase 3).
- `tests/`: Pruebas unitarias y pruebas integrales End-to-End para EPUB y PDF.

## Pruebas

```powershell
.\venv\Scripts\python.exe -m pytest -v
```
