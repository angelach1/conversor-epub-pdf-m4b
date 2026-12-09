# Book2M4B — Conversor de EPUB a Audiolibro M4B

Aplicación de escritorio (Fase 1: CLI en Python 3.10+ para Windows) que convierte libros electrónicos **EPUB** en un único archivo de audiolibro **M4B** con capítulos marcados y portada incrustada, utilizando **Edge-TTS** y **FFmpeg**.

## Requisitos

- Python 3.10 o superior (probado en Windows).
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

Convertir un archivo EPUB a M4B:

```powershell
python -m book2m4b ruta\al\libro.epub
```

Opciones disponibles:

- `-o`, `--output`: Ruta del archivo `.m4b` de salida (por defecto usa el mismo nombre del EPUB).
- `-v`, `--voice`: Voz de Edge-TTS (por defecto `es-ES-AlvaroNeural`).
- `--rate`: Velocidad de lectura (por defecto `+0%`, ej. `+15%`, `-10%`).
- `--bitrate`: Bitrate AAC de salida (por defecto `64k`).
- `--list-voices [PREFIJO]`: Lista las voces disponibles de Edge-TTS (ej. `--list-voices es-`).
- `--keep-temp`: Conserva la carpeta temporal intermedia para depuración o reanudación.

## Estructura del proyecto

- `src/book2m4b/core/`: Modelos de dominio (`Book`, `Chapter`, `ConversionConfig`, `ProgressEvent`) y excepciones.
- `src/book2m4b/extractors/`: Extractores de formato (`epub_extractor.py`, `text_cleaner.py`, `pdf_extractor.py` [stub Fase 2], `factory.py`).
- `src/book2m4b/tts/`: Segmentación de texto (`chunker.py`) y motor asíncrono `EdgeTTSEngine` (`edge_engine.py`).
- `src/book2m4b/packaging/`: Ejecución de FFmpeg/FFprobe (`ffmpeg_runner.py`), metadatos (`metadata_builder.py`) y ensamblado M4B (`m4b_builder.py`).
- `src/book2m4b/pipeline/`: Orquestador `Book2M4BConverter` desacoplado mediante callback de progreso.
- `src/book2m4b/cli/`: Interfaz CLI con `argparse` y `rich`.
- `src/book2m4b/gui/`: Reservado para la interfaz gráfica de la Fase 2.
- `tests/`: Pruebas unitarias y prueba integral End-to-End.

## Pruebas

```powershell
.\venv\Scripts\python.exe -m pytest -v
```
