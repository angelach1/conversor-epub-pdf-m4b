"""Ventana principal de escritorio (CustomTkinter) para Book2M4B."""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox
from typing import Callable

import customtkinter as ctk
import edge_tts

from book2m4b.core.exceptions import Book2M4BError, ConversionCancelledError
from book2m4b.core.models import Book, ConversionConfig, ProgressEvent
from book2m4b.gui.widgets import (
    PALETTE,
    AudioSettingsPanel,
    BookMetadataCard,
    ChapterListPanel,
    ProgressActionPanel,
    sanitize_filename,
)
from book2m4b.pipeline.converter import Book2M4BConverter


def _open_in_os(path: Path) -> None:
    """Abre un archivo o carpeta en el sistema operativo (en Windows mediante `os.startfile`)."""
    if sys.platform == "win32":
        os.startfile(str(path))  # type: ignore[attr-defined]


class Book2M4BApp(ctk.CTk):
    """Aplicación de escritorio de Book2M4B conectada al motor `Book2M4BConverter`."""

    def __init__(self, load_voices_on_start: bool = True) -> None:
        super().__init__(fg_color=PALETTE["bg"])

        self.title("Book2M4B — Conversor de EPUB y PDF a Audiolibro M4B")
        self.geometry("1040x760")
        self.minsize(900, 680)

        self._current_input_path: Path | None = None
        self._current_book: Book | None = None
        self._is_busy: bool = False
        self._is_converting: bool = False
        self._closing: bool = False
        self._cancel_event: threading.Event = threading.Event()

        self._build_layout()
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        if load_voices_on_start:
            self._load_voices_async()

    def _build_layout(self) -> None:
        """Construye la cuadrícula principal responsiva con cabecera, columnas y pie."""
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        # 1. Cabecera superior con título y selector de tema Claro / Oscuro
        header = ctk.CTkFrame(
            self,
            fg_color=PALETTE["surface"],
            border_color=PALETTE["border"],
            border_width=1,
            corner_radius=0,
        )
        header.grid(row=0, column=0, sticky="ew")
        header.grid_columnconfigure(0, weight=1)

        title_block = ctk.CTkFrame(header, fg_color="transparent")
        title_block.grid(row=0, column=0, padx=20, pady=12, sticky="w")

        ctk.CTkLabel(
            title_block,
            text="Book2M4B",
            font=ctk.CTkFont(size=22, weight="bold"),
            text_color=PALETTE["text"],
            anchor="w",
        ).grid(row=0, column=0, sticky="w")

        ctk.CTkLabel(
            title_block,
            text="Convierte tus EPUB y PDF en audiolibros M4B con capítulos y portada",
            font=ctk.CTkFont(size=12),
            text_color=PALETTE["text_muted"],
            anchor="w",
        ).grid(row=1, column=0, sticky="w")

        theme_block = ctk.CTkFrame(header, fg_color="transparent")
        theme_block.grid(row=0, column=1, padx=20, pady=12, sticky="e")

        ctk.CTkLabel(
            theme_block,
            text="Tema:",
            font=ctk.CTkFont(size=12),
            text_color=PALETTE["text_muted"],
        ).grid(row=0, column=0, padx=(0, 8))

        current_mode = ctk.get_appearance_mode()
        initial_theme = "Oscuro" if current_mode.lower() == "dark" else "Claro"
        self.theme_var = tk.StringVar(value=initial_theme)
        self.theme_selector = ctk.CTkSegmentedButton(
            theme_block,
            values=["Claro", "Oscuro"],
            variable=self.theme_var,
            command=self._on_theme_changed,
            selected_color=PALETTE["accent"],
            selected_hover_color=PALETTE["accent_hover"],
            unselected_color=PALETTE["surface_alt"],
            unselected_hover_color=PALETTE["border"],
            text_color=PALETTE["text"],
            height=30,
        )
        self.theme_selector.grid(row=0, column=1)

        # 2. Cuerpo central en dos columnas
        body = ctk.CTkFrame(self, fg_color="transparent")
        body.grid(row=1, column=0, padx=18, pady=(14, 10), sticky="nsew")
        body.grid_columnconfigure(0, weight=11)
        body.grid_columnconfigure(1, weight=9)
        body.grid_rowconfigure(0, weight=1)

        # Columna izquierda: tarjeta del libro + lista de capítulos
        left_col = ctk.CTkFrame(body, fg_color="transparent")
        left_col.grid(row=0, column=0, padx=(0, 10), sticky="nsew")
        left_col.grid_columnconfigure(0, weight=1)
        left_col.grid_rowconfigure(1, weight=1)

        self.metadata_card = BookMetadataCard(left_col, on_open_book=self._on_open_book)
        self.metadata_card.grid(row=0, column=0, pady=(0, 12), sticky="ew")

        self.chapter_panel = ChapterListPanel(
            left_col,
            on_selection_change=self._on_chapter_selection_change,
        )
        self.chapter_panel.grid(row=1, column=0, sticky="nsew")

        # Columna derecha: panel de ajustes de audio y vista previa
        self.audio_panel = AudioSettingsPanel(body, on_preview=self._on_preview)
        self.audio_panel.grid(row=0, column=1, padx=(10, 0), sticky="nsew")

        # 3. Panel inferior de progreso y acciones principales
        self.progress_panel = ProgressActionPanel(
            self,
            on_generate=self._on_generate,
            on_cancel=self._on_cancel,
        )
        self.progress_panel.grid(row=2, column=0, padx=18, pady=(0, 16), sticky="ew")

    # ------------------------------------------------------------------
    # Utilidades de hilo principal y construcción de configuración
    # ------------------------------------------------------------------
    def _run_on_ui(self, callback: Callable[[], None]) -> None:
        """Ejecuta una actualización visual de forma segura en el hilo principal de Tkinter."""
        if self._closing:
            return
        try:
            if self.winfo_exists():
                self.after(0, callback)
        except tk.TclError:
            pass

    def _on_theme_changed(self, selection: str) -> None:
        ctk.set_appearance_mode("Dark" if selection == "Oscuro" else "Light")

    def _on_close(self) -> None:
        self._closing = True
        self._cancel_event.set()
        self.destroy()

    def _can_run_actions(self) -> bool:
        return (
            self._current_book is not None
            and self._current_input_path is not None
            and len(self.chapter_panel.get_selected_chapters()) > 0
            and not self._is_busy
        )

    def _sync_action_states(self) -> None:
        can_run = self._can_run_actions()
        self.metadata_card.set_enabled(not self._is_busy)
        self.chapter_panel.set_enabled(not self._is_busy)
        self.audio_panel.set_enabled(not self._is_busy, allow_preview=can_run)
        self.progress_panel.set_converting(self._is_converting, can_generate=can_run)

    def _on_chapter_selection_change(self, _selected: int, _total: int) -> None:
        if not self._is_busy:
            self._sync_action_states()

    def load_book_model(self, input_path: Path, book: Book) -> None:
        """Carga un modelo `Book` ya extraído en la interfaz y actualiza controles."""
        self._current_input_path = input_path
        self._current_book = book
        total_chars = sum(len(ch.text) for ch in book.chapters)
        self.metadata_card.set_book_info(
            metadata=book.metadata,
            filename=input_path.name,
            chapter_count=len(book.chapters),
            total_chars=total_chars,
        )
        self.chapter_panel.set_chapters(book.chapters)
        self.progress_panel.set_status(
            f"Libro cargado: '{book.metadata.title}' ({len(book.chapters)} capítulos).",
            progress=0.0,
        )
        self._sync_action_states()

    def build_conversion_config(self, output_path: Path) -> ConversionConfig:
        """Construye un `ConversionConfig` a partir del estado actual de los controles de la UI."""
        if self._current_input_path is None or self._current_book is None:
            raise ValueError("Debes abrir primero un libro EPUB o PDF.")

        selected_chapters = self.chapter_panel.get_selected_chapters()
        if not selected_chapters:
            raise ValueError("Debes seleccionar al menos un capítulo.")

        engine = self.audio_panel.get_engine()
        voice_sample_path = self.audio_panel.get_voice_sample_path()
        if engine == "chatterbox":
            if voice_sample_path is None or not voice_sample_path.is_file():
                raise ValueError(
                    "Debes seleccionar un archivo de muestra de voz (.wav, .mp3 o .m4a) "
                    "para usar el motor de clonación."
                )

        return ConversionConfig(
            input_path=self._current_input_path,
            output_path=output_path,
            voice=self.audio_panel.get_voice(),
            rate=self.audio_panel.get_rate(),
            bitrate=self.audio_panel.get_bitrate(),
            selected_chapters=selected_chapters,
            read_parentheses=self.audio_panel.get_read_parentheses(),
            read_brackets=self.audio_panel.get_read_brackets(),
            engine=engine,
            voice_sample_path=voice_sample_path,
            clone_language=self.audio_panel.get_clone_language(),
            clone_exaggeration=self.audio_panel.get_clone_exaggeration(),
        )

    # ------------------------------------------------------------------
    # Carga asíncrona de catálogo de voces Edge-TTS
    # ------------------------------------------------------------------
    def _load_voices_async(self) -> None:
        """Descarga en segundo plano el listado completo de voces disponibles en Edge-TTS."""

        def _worker() -> None:
            try:
                voices = asyncio.run(edge_tts.list_voices())
            except Exception:
                self._run_on_ui(self.audio_panel.set_voices_fallback)
                return
            self._run_on_ui(lambda: self.audio_panel.set_voices(voices))

        threading.Thread(target=_worker, name="book2m4b-voices", daemon=True).start()

    # ------------------------------------------------------------------
    # Paso 1: Apertura y extracción del libro en hilo secundario
    # ------------------------------------------------------------------
    def _on_open_book(self) -> None:
        if self._is_busy:
            return

        selected_file = filedialog.askopenfilename(
            title="Seleccionar libro EPUB o PDF",
            filetypes=[
                ("Libros electrónicos (*.epub, *.pdf)", "*.epub *.pdf"),
                ("Libros EPUB (*.epub)", "*.epub"),
                ("Documentos PDF (*.pdf)", "*.pdf"),
                ("Todos los archivos", "*.*"),
            ],
        )
        if not selected_file:
            return

        input_path = Path(selected_file)
        self._is_busy = True
        self.metadata_card.set_loading(input_path.name)
        self.progress_panel.set_status(f"Analizando '{input_path.name}'...", progress=0.0)
        self._sync_action_states()

        def _worker() -> None:
            try:
                book = Book2M4BConverter.extract_book(input_path)
            except Exception as exc:

                def _on_error() -> None:
                    self._is_busy = False
                    self.metadata_card.reset_on_error()
                    self.progress_panel.set_status("Error al cargar el libro.", progress=0.0)
                    self._sync_action_states()
                    messagebox.showerror(
                        "Error al abrir libro",
                        f"No se pudo leer '{input_path.name}':\n\n{exc}",
                    )

                self._run_on_ui(_on_error)
                return

            def _on_loaded() -> None:
                self._is_busy = False
                self.load_book_model(input_path, book)

            self._run_on_ui(_on_loaded)

        threading.Thread(target=_worker, name="book2m4b-extract", daemon=True).start()

    # ------------------------------------------------------------------
    # Paso 3: Vista previa rápida en MP3
    # ------------------------------------------------------------------
    def _on_preview(self) -> None:
        if not self._can_run_actions() or self._current_book is None:
            return

        preview_dir = Path(tempfile.gettempdir()) / "book2m4b_previews"
        safe_title = sanitize_filename(self._current_book.metadata.title)
        preview_output = preview_dir / f"{safe_title}_preview.mp3"

        try:
            config = self.build_conversion_config(preview_output)
        except ValueError as exc:
            messagebox.showwarning("Selección incompleta", str(exc))
            return

        self._is_busy = True
        self.audio_panel.set_preview_enabled(False, label="Generando vista previa...")
        self.progress_panel.set_status("Generando muestra rápida de audio...", progress=0.15)
        self._sync_action_states()

        def _worker() -> None:
            try:
                generated_path = Book2M4BConverter.generate_preview(config, preview_output)
            except Exception as exc:

                def _on_error() -> None:
                    self._is_busy = False
                    self.audio_panel.set_preview_enabled(True, label="Escuchar vista previa")
                    self.progress_panel.set_status("Error al generar la vista previa.", progress=0.0)
                    self._sync_action_states()
                    messagebox.showerror(
                        "Error de vista previa",
                        f"No se pudo generar la vista previa:\n\n{exc}",
                    )

                self._run_on_ui(_on_error)
                return

            def _on_ready() -> None:
                self._is_busy = False
                self.audio_panel.set_preview_enabled(True, label="Escuchar vista previa")
                self.progress_panel.set_status(
                    f"Vista previa lista: {generated_path.name}",
                    progress=0.0,
                )
                self._sync_action_states()
                try:
                    _open_in_os(generated_path)
                except OSError as exc:
                    messagebox.showinfo(
                        "Vista previa generada",
                        f"Audio guardado en:\n{generated_path}\n\n"
                        f"No se pudo abrir el reproductor automáticamente: {exc}",
                    )

            self._run_on_ui(_on_ready)

        threading.Thread(target=_worker, name="book2m4b-preview", daemon=True).start()

    # ------------------------------------------------------------------
    # Paso 4: Conversión completa a M4B y cancelación limpia
    # ------------------------------------------------------------------
    def _on_generate(self) -> None:
        if not self._can_run_actions() or self._current_book is None:
            return

        # Validar requisitos previos (ej. muestra de voz si está activo Chatterbox) antes de pedir ruta
        try:
            self.build_conversion_config(Path("validacion.m4b"))
        except ValueError as exc:
            messagebox.showwarning("Selección incompleta", str(exc))
            return

        suggested_name = f"{sanitize_filename(self._current_book.metadata.title)}.m4b"
        initial_dir = (
            str(self._current_input_path.parent) if self._current_input_path is not None else ""
        )
        chosen_output = filedialog.asksaveasfilename(
            title="Guardar audiolibro M4B",
            defaultextension=".m4b",
            initialdir=initial_dir,
            initialfile=suggested_name,
            filetypes=[("Audiolibro M4B (*.m4b)", "*.m4b")],
        )
        if not chosen_output:
            return

        output_path = Path(chosen_output)
        if output_path.suffix.lower() != ".m4b":
            output_path = output_path.with_suffix(".m4b")

        try:
            config = self.build_conversion_config(output_path)
        except ValueError as exc:
            messagebox.showwarning("Selección incompleta", str(exc))
            return

        self._cancel_event = threading.Event()
        self._is_busy = True
        self._is_converting = True
        self.progress_panel.set_status("Iniciando generación del audiolibro...", progress=0.01)
        self._sync_action_states()

        def _on_progress(event: ProgressEvent) -> None:
            self._run_on_ui(lambda ev=event: self.progress_panel.update_from_event(ev))

        def _worker() -> None:
            try:
                converter = Book2M4BConverter(config)
                result_path = converter.convert(
                    progress_callback=_on_progress,
                    cancel_event=self._cancel_event,
                )
            except ConversionCancelledError:

                def _on_cancelled() -> None:
                    self._is_busy = False
                    self._is_converting = False
                    self.progress_panel.set_status(
                        "Conversión cancelada por el usuario.",
                        progress=0.0,
                    )
                    self._sync_action_states()

                self._run_on_ui(_on_cancelled)
                return
            except Book2M4BError as exc:
                self._notify_conversion_error(str(exc))
                return
            except Exception as exc:
                self._notify_conversion_error(f"Error inesperado durante la conversión:\n{exc}")
                return

            def _on_success() -> None:
                self._is_busy = False
                self._is_converting = False
                self.progress_panel.set_status(
                    f"¡Completado! Guardado en {result_path.name}",
                    progress=1.0,
                )
                self._sync_action_states()
                open_folder = messagebox.askyesno(
                    "Audiolibro generado",
                    f"Tu audiolibro se ha generado correctamente:\n\n{result_path}\n\n"
                    "¿Deseas abrir la carpeta de destino en el Explorador de Windows?",
                )
                if open_folder:
                    try:
                        _open_in_os(result_path.parent)
                    except OSError:
                        pass

            self._run_on_ui(_on_success)

        threading.Thread(target=_worker, name="book2m4b-convert", daemon=True).start()

    def _notify_conversion_error(self, error_message: str) -> None:
        def _on_error() -> None:
            self._is_busy = False
            self._is_converting = False
            self.progress_panel.set_status("Error durante la conversión.", progress=0.0)
            self._sync_action_states()
            messagebox.showerror("Error en la conversión", error_message)

        self._run_on_ui(_on_error)

    def _on_cancel(self) -> None:
        if not self._is_converting:
            return
        self._cancel_event.set()
        self.progress_panel.cancel_button.configure(state="disabled", text="Cancelando...")
        self.progress_panel.set_status("Cancelando conversión, espera un momento...")


def launch_gui() -> None:
    """Inicializa el tema visual y lanza la ventana principal de Book2M4B."""
    ctk.set_appearance_mode("Light")
    ctk.set_default_color_theme("blue")
    app = Book2M4BApp()
    app.mainloop()


if __name__ == "__main__":
    launch_gui()
