"""Componentes visuales reutilizables y utilidades de interfaz para Book2M4B."""

from __future__ import annotations

import io
import re
import tkinter as tk
from pathlib import Path
from tkinter import filedialog
from typing import Callable

import customtkinter as ctk
from PIL import Image, ImageDraw

from book2m4b.core.models import BookMetadata, Chapter, ProgressEvent
from book2m4b.tts.kokoro_engine import DEFAULT_KOKORO_VOICE, KOKORO_VOICES
from book2m4b.tts.voice_clone_engine import CLONE_LANGUAGES

# Paleta inspirada en las capturas de referencia (tonos cálidos en claro y pizarra en oscuro)
PALETTE = {
    "bg": ("#F7F3EB", "#17181C"),
    "surface": ("#FFFFFF", "#212329"),
    "surface_alt": ("#F2ECE1", "#2A2D35"),
    "border": ("#E3D9C8", "#353944"),
    "accent": ("#B87324", "#D48C38"),
    "accent_hover": ("#9B5E1A", "#E09A48"),
    "danger": ("#B9382C", "#C94A3E"),
    "danger_hover": ("#982B21", "#B03B30"),
    "text": ("#2C2218", "#F1EFEA"),
    "text_muted": ("#6F6254", "#A4A8B3"),
    "success": ("#2E7D4F", "#48A870"),
}

# Opciones de acento / idioma para filtrar voces de Edge-TTS
ACCENT_OPTIONS: list[tuple[str, str]] = [
    ("Español europeo (es-ES)", "es-ES"),
    ("Español mexicano (es-MX)", "es-MX"),
    ("Español argentino (es-AR)", "es-AR"),
    ("Español colombiano (es-CO)", "es-CO"),
    ("Español — Todos (es-)", "es-"),
    ("Inglés EE. UU. (en-US)", "en-US"),
    ("Inglés Reino Unido (en-GB)", "en-GB"),
    ("Francés (fr-FR)", "fr-FR"),
    ("Alemán (de-DE)", "de-DE"),
    ("Italiano (it-IT)", "it-IT"),
    ("Portugués Brasil (pt-BR)", "pt-BR"),
    ("Todas las voces", ""),
]

# Voces iniciales disponibles al instante mientras se consulta el catálogo completo de edge-tts
DEFAULT_VOICES: list[dict[str, str]] = [
    {"ShortName": "es-ES-ElviraNeural", "Locale": "es-ES", "Gender": "Female"},
    {"ShortName": "es-ES-AlvaroNeural", "Locale": "es-ES", "Gender": "Male"},
    {"ShortName": "es-ES-XimenaNeural", "Locale": "es-ES", "Gender": "Female"},
    {"ShortName": "es-MX-DaliaNeural", "Locale": "es-MX", "Gender": "Female"},
    {"ShortName": "es-MX-JorgeNeural", "Locale": "es-MX", "Gender": "Male"},
    {"ShortName": "es-AR-ElenaNeural", "Locale": "es-AR", "Gender": "Female"},
    {"ShortName": "es-AR-TomasNeural", "Locale": "es-AR", "Gender": "Male"},
    {"ShortName": "es-CO-SalomeNeural", "Locale": "es-CO", "Gender": "Female"},
    {"ShortName": "es-CO-GonzaloNeural", "Locale": "es-CO", "Gender": "Male"},
    {"ShortName": "en-US-AriaNeural", "Locale": "en-US", "Gender": "Female"},
    {"ShortName": "en-US-GuyNeural", "Locale": "en-US", "Gender": "Male"},
    {"ShortName": "en-GB-SoniaNeural", "Locale": "en-GB", "Gender": "Female"},
]

BITRATE_OPTIONS: list[str] = ["64k", "96k", "128k"]

# Motores TTS soportados en la interfaz
ENGINE_OPTIONS: list[tuple[str, str]] = [
    ("Edge-TTS (Nube - Gratis)", "edge"),
    ("Kokoro TTS (Local - Offline)", "kokoro"),
    ("Clonar mi voz (Chatterbox - Local)", "chatterbox"),
]

# Idiomas disponibles para clonación de voz con Chatterbox
CLONE_LANGUAGE_OPTIONS: list[tuple[str, str]] = [
    (label, code) for code, label in CLONE_LANGUAGES.items()
]

# Opciones de idioma / acento para las voces locales de Kokoro
KOKORO_ACCENT_OPTIONS: list[tuple[str, str]] = [
    ("Español (es)", "es"),
    ("Inglés EE. UU. (en-us)", "en-us"),
    ("Inglés Reino Unido (en-gb)", "en-gb"),
    ("Francés (fr-fr)", "fr-fr"),
    ("Italiano (it)", "it"),
    ("Portugués Brasil (pt-br)", "pt-br"),
    ("Todas las voces Kokoro", ""),
]

# Caracteres prohibidos en nombres de archivo de Windows
_INVALID_WIN_CHARS_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')
_MULTISPACE_RE = re.compile(r"\s+")


def format_rate_value(rate_percent: int) -> str:
    """Convierte un porcentaje entero (ej. 10, 0, -15) al formato Edge-TTS (`+10%`, `+0%`, `-15%`)."""
    snapped = int(round(rate_percent / 5) * 5)
    snapped = max(-30, min(30, snapped))
    sign = "+" if snapped >= 0 else ""
    return f"{sign}{snapped}%"


def describe_rate(rate_percent: int) -> str:
    """Devuelve una etiqueta legible en español para la velocidad de lectura."""
    snapped = int(round(rate_percent / 5) * 5)
    snapped = max(-30, min(30, snapped))
    rate_str = format_rate_value(snapped)
    if snapped <= -20:
        label = "Muy lenta"
    elif snapped < 0:
        label = "Ligeramente lenta"
    elif snapped == 0:
        label = "Normal"
    elif snapped <= 15:
        label = "Ligeramente rápida"
    else:
        label = "Rápida"
    return f"{label} ({rate_str})"


def sanitize_filename(title: str, fallback: str = "audiolibro") -> str:
    """Limpia un título para usarlo como nombre de archivo seguro en Windows."""
    cleaned = _INVALID_WIN_CHARS_RE.sub(" ", title or "")
    cleaned = _MULTISPACE_RE.sub(" ", cleaned).strip(" .")
    if not cleaned:
        return fallback
    return cleaned[:120].strip(" .") or fallback


def format_voice_label(voice: dict[str, str]) -> str:
    """Construye una etiqueta legible para el desplegable de voces a partir de un registro edge-tts."""
    short_name = str(voice.get("ShortName", "")).strip()
    locale = str(voice.get("Locale", "")).strip()
    gender_raw = str(voice.get("Gender", "")).strip().lower()
    gender = "Mujer" if gender_raw == "female" else ("Hombre" if gender_raw == "male" else "")

    # Extraer el nombre corto amigable (ej. "es-ES-ElviraNeural" -> "Elvira")
    friendly = short_name
    parts = short_name.split("-")
    if len(parts) >= 3:
        friendly = parts[2].removesuffix("Neural").removesuffix("Multilingual") or short_name

    details = " · ".join(p for p in (locale, gender) if p)
    return f"{friendly} ({details})" if details else short_name


def create_placeholder_cover(size: tuple[int, int] = (120, 180)) -> Image.Image:
    """Genera una imagen de portada elegante por defecto cuando el libro no incluye portada."""
    width, height = size
    img = Image.new("RGB", (width, height), color=(58, 46, 35))
    draw = ImageDraw.Draw(img)

    # Marco interior decorativo
    margin = 10
    draw.rectangle(
        [margin, margin, width - margin, height - margin],
        outline=(212, 165, 92),
        width=2,
    )
    # Lomo sutil a la izquierda
    draw.rectangle([0, 0, 12, height], fill=(42, 33, 25))
    # Icono minimalista de ondas/auriculares en el centro
    cx, cy = width // 2 + 4, height // 2 - 14
    draw.arc([cx - 22, cy - 22, cx + 22, cy + 22], start=180, end=360, fill=(235, 200, 138), width=3)
    draw.rounded_rectangle([cx - 26, cy - 2, cx - 16, cy + 16], radius=4, fill=(235, 200, 138))
    draw.rounded_rectangle([cx + 16, cy - 2, cx + 26, cy + 16], radius=4, fill=(235, 200, 138))

    draw.text((width // 2 - 26, height - 42), "Book2M4B", fill=(235, 224, 206))
    return img


def load_cover_image(cover_bytes: bytes | None, size: tuple[int, int] = (120, 180)) -> ctk.CTkImage:
    """Convierte los bytes de portada (o el placeholder si faltan) a un `CTkImage` escalado."""
    pil_img: Image.Image | None = None
    if cover_bytes:
        try:
            with Image.open(io.BytesIO(cover_bytes)) as opened:
                pil_img = opened.convert("RGB")
                pil_img.thumbnail(size, Image.Resampling.LANCZOS)
        except Exception:
            pil_img = None

    if pil_img is None:
        pil_img = create_placeholder_cover(size=size)

    return ctk.CTkImage(light_image=pil_img, dark_image=pil_img, size=pil_img.size)


class BookMetadataCard(ctk.CTkFrame):
    """Tarjeta superior con botón de carga, portada y metadatos principales del libro."""

    def __init__(
        self,
        master: ctk.CTkBaseClass,
        on_open_book: Callable[[], None],
    ) -> None:
        super().__init__(
            master,
            fg_color=PALETTE["surface"],
            border_color=PALETTE["border"],
            border_width=1,
            corner_radius=12,
        )
        self.grid_columnconfigure(1, weight=1)

        # Portada a la izquierda
        self._cover_image = load_cover_image(None, size=(108, 162))
        self.cover_label = ctk.CTkLabel(
            self,
            text="",
            image=self._cover_image,
            width=112,
            height=166,
            fg_color=PALETTE["surface_alt"],
            corner_radius=8,
        )
        self.cover_label.grid(row=0, column=0, rowspan=4, padx=14, pady=14, sticky="nw")

        # Metadatos y botón de apertura a la derecha
        self.title_label = ctk.CTkLabel(
            self,
            text="Ningún libro cargado",
            font=ctk.CTkFont(size=17, weight="bold"),
            text_color=PALETTE["text"],
            anchor="w",
            justify="left",
            wraplength=340,
        )
        self.title_label.grid(row=0, column=1, padx=(0, 14), pady=(14, 2), sticky="ew")

        self.author_label = ctk.CTkLabel(
            self,
            text="Selecciona un archivo .epub o .pdf para comenzar",
            font=ctk.CTkFont(size=13),
            text_color=PALETTE["text_muted"],
            anchor="w",
            justify="left",
            wraplength=340,
        )
        self.author_label.grid(row=1, column=1, padx=(0, 14), pady=(0, 4), sticky="ew")

        self.details_label = ctk.CTkLabel(
            self,
            text="",
            font=ctk.CTkFont(size=12),
            text_color=PALETTE["text_muted"],
            anchor="w",
            justify="left",
        )
        self.details_label.grid(row=2, column=1, padx=(0, 14), pady=(0, 10), sticky="ew")

        self.open_button = ctk.CTkButton(
            self,
            text="Abrir libro (.epub / .pdf)",
            command=on_open_book,
            fg_color=PALETTE["accent"],
            hover_color=PALETTE["accent_hover"],
            text_color="#FFFFFF",
            font=ctk.CTkFont(size=13, weight="bold"),
            height=36,
            corner_radius=8,
        )
        self.open_button.grid(row=3, column=1, padx=(0, 14), pady=(0, 14), sticky="w")

    def set_loading(self, filename: str) -> None:
        """Muestra estado temporal mientras se analiza un libro en segundo plano."""
        self.title_label.configure(text=f"Analizando {filename}...")
        self.author_label.configure(text="Extrayendo metadatos, portada y capítulos...")
        self.details_label.configure(text="")
        self.open_button.configure(state="disabled")

    def set_book_info(
        self,
        metadata: BookMetadata,
        filename: str,
        chapter_count: int,
        total_chars: int,
    ) -> None:
        """Actualiza portada y metadatos tras extraer un libro."""
        self._cover_image = load_cover_image(metadata.cover_bytes, size=(108, 162))
        self.cover_label.configure(image=self._cover_image)
        self.title_label.configure(text=metadata.title)
        self.author_label.configure(text=f"Autor: {metadata.author}")
        est_minutes = max(1, round(total_chars / 950))
        self.details_label.configure(
            text=(
                f"Archivo: {filename} · Idioma: {metadata.language} · "
                f"{chapter_count} capítulos (~{est_minutes} min)"
            )
        )
        self.open_button.configure(state="normal")

    def reset_on_error(self) -> None:
        """Reactiva el botón de apertura tras un error de carga."""
        self.open_button.configure(state="normal")

    def set_enabled(self, enabled: bool) -> None:
        """Habilita o deshabilita el botón de abrir libro durante una conversión."""
        self.open_button.configure(state="normal" if enabled else "disabled")


class ChapterListPanel(ctk.CTkFrame):
    """Lista scrollable de capítulos con casillas de verificación y selección masiva."""

    def __init__(
        self,
        master: ctk.CTkBaseClass,
        on_selection_change: Callable[[int, int], None] | None = None,
    ) -> None:
        super().__init__(
            master,
            fg_color=PALETTE["surface"],
            border_color=PALETTE["border"],
            border_width=1,
            corner_radius=12,
        )
        self._on_selection_change = on_selection_change
        self._chapter_vars: list[tuple[int, tk.BooleanVar, ctk.CTkCheckBox]] = []

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        # Cabecera del panel de capítulos
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, padx=14, pady=(12, 6), sticky="ew")
        header.grid_columnconfigure(0, weight=1)

        self.header_label = ctk.CTkLabel(
            header,
            text="Capítulos (0/0 seleccionados)",
            font=ctk.CTkFont(size=15, weight="bold"),
            text_color=PALETTE["text"],
            anchor="w",
        )
        self.header_label.grid(row=0, column=0, sticky="w")

        self.select_all_btn = ctk.CTkButton(
            header,
            text="Marcar todos",
            command=self.select_all,
            width=105,
            height=28,
            fg_color=PALETTE["surface_alt"],
            hover_color=PALETTE["border"],
            text_color=PALETTE["text"],
            font=ctk.CTkFont(size=12),
            state="disabled",
        )
        self.select_all_btn.grid(row=0, column=1, padx=(8, 4))

        self.deselect_all_btn = ctk.CTkButton(
            header,
            text="Desmarcar todos",
            command=self.deselect_all,
            width=118,
            height=28,
            fg_color=PALETTE["surface_alt"],
            hover_color=PALETTE["border"],
            text_color=PALETTE["text"],
            font=ctk.CTkFont(size=12),
            state="disabled",
        )
        self.deselect_all_btn.grid(row=0, column=2, padx=(4, 0))

        # Contenedor scrollable de casillas
        self.scroll_frame = ctk.CTkScrollableFrame(
            self,
            fg_color=PALETTE["surface_alt"],
            corner_radius=8,
        )
        self.scroll_frame.grid(row=1, column=0, padx=14, pady=(0, 14), sticky="nsew")
        self.scroll_frame.grid_columnconfigure(0, weight=1)

        self.empty_label = ctk.CTkLabel(
            self.scroll_frame,
            text="Abre un archivo EPUB o PDF para ver y seleccionar sus capítulos.",
            font=ctk.CTkFont(size=13),
            text_color=PALETTE["text_muted"],
            wraplength=380,
        )
        self.empty_label.grid(row=0, column=0, padx=12, pady=24, sticky="ew")

    def set_chapters(self, chapters: list[Chapter]) -> None:
        """Puebla la lista de capítulos marcándolos todos por defecto."""
        for child in self.scroll_frame.winfo_children():
            child.destroy()
        self._chapter_vars.clear()

        if not chapters:
            self.empty_label = ctk.CTkLabel(
                self.scroll_frame,
                text="No se encontraron capítulos en este archivo.",
                font=ctk.CTkFont(size=13),
                text_color=PALETTE["text_muted"],
            )
            self.empty_label.grid(row=0, column=0, padx=12, pady=24, sticky="ew")
            self.select_all_btn.configure(state="disabled")
            self.deselect_all_btn.configure(state="disabled")
            self._notify_count()
            return

        for row_idx, chapter in enumerate(chapters):
            var = tk.BooleanVar(value=True)
            chars_fmt = f"{len(chapter.text):,}".replace(",", ".")
            title_short = chapter.title if len(chapter.title) <= 58 else f"{chapter.title[:55]}..."
            label = f"{chapter.index}. {title_short}  ({chars_fmt} car.)"

            cb = ctk.CTkCheckBox(
                self.scroll_frame,
                text=label,
                variable=var,
                command=self._notify_count,
                fg_color=PALETTE["accent"],
                hover_color=PALETTE["accent_hover"],
                text_color=PALETTE["text"],
                font=ctk.CTkFont(size=12),
                checkbox_width=18,
                checkbox_height=18,
            )
            cb.grid(row=row_idx, column=0, padx=8, pady=4, sticky="w")
            self._chapter_vars.append((chapter.index, var, cb))

        self.select_all_btn.configure(state="normal")
        self.deselect_all_btn.configure(state="normal")
        self._notify_count()

    def get_selected_chapters(self) -> list[int]:
        """Devuelve la lista ordenada de índices 1-based de capítulos marcados."""
        return [index for index, var, _cb in self._chapter_vars if var.get()]

    def select_all(self) -> None:
        """Marca todos los capítulos de la lista."""
        for _index, var, _cb in self._chapter_vars:
            var.set(True)
        self._notify_count()

    def deselect_all(self) -> None:
        """Desmarca todos los capítulos de la lista."""
        for _index, var, _cb in self._chapter_vars:
            var.set(False)
        self._notify_count()

    def set_enabled(self, enabled: bool) -> None:
        """Habilita o deshabilita las casillas y botones de selección."""
        has_items = len(self._chapter_vars) > 0
        state = "normal" if (enabled and has_items) else "disabled"
        self.select_all_btn.configure(state=state)
        self.deselect_all_btn.configure(state=state)
        for _index, _var, cb in self._chapter_vars:
            cb.configure(state=state)

    def _notify_count(self) -> None:
        total = len(self._chapter_vars)
        selected = sum(1 for _idx, var, _cb in self._chapter_vars if var.get())
        self.header_label.configure(text=f"Capítulos ({selected}/{total} seleccionados)")
        if self._on_selection_change is not None:
            self._on_selection_change(selected, total)


class AudioSettingsPanel(ctk.CTkFrame):
    """Panel derecho de ajustes de motor, voz, velocidad, filtrado de texto, bitrate y vista previa."""

    def __init__(
        self,
        master: ctk.CTkBaseClass,
        on_preview: Callable[[], None],
    ) -> None:
        super().__init__(
            master,
            fg_color=PALETTE["surface"],
            border_color=PALETTE["border"],
            border_width=1,
            corner_radius=12,
        )
        self.grid_columnconfigure(0, weight=1)

        self._edge_voices: list[dict[str, str]] = list(DEFAULT_VOICES)
        self._edge_catalog_loaded: bool = False
        self._edge_catalog_fallback: bool = False
        self._label_to_voice_id: dict[str, str] = {}
        self._engine_label_to_id: dict[str, str] = dict(ENGINE_OPTIONS)
        self._engine_id_to_label: dict[str, str] = {eid: lbl for lbl, eid in ENGINE_OPTIONS}
        self._accent_label_to_prefix: dict[str, str] = dict(ACCENT_OPTIONS)
        self._clone_label_to_code: dict[str, str] = dict(CLONE_LANGUAGE_OPTIONS)
        self._voice_sample_path: Path | None = None

        # Título del panel
        ctk.CTkLabel(
            self,
            text="Ajustes de audio",
            font=ctk.CTkFont(size=16, weight="bold"),
            text_color=PALETTE["text"],
            anchor="w",
        ).grid(row=0, column=0, padx=16, pady=(14, 2), sticky="ew")

        ctk.CTkLabel(
            self,
            text="Configura motor TTS, voz, velocidad y reglas de lectura",
            font=ctk.CTkFont(size=12),
            text_color=PALETTE["text_muted"],
            anchor="w",
        ).grid(row=1, column=0, padx=16, pady=(0, 10), sticky="ew")

        # 0. Selector de motor TTS
        ctk.CTkLabel(
            self,
            text="MOTOR TTS",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color=PALETTE["text_muted"],
            anchor="w",
        ).grid(row=2, column=0, padx=16, pady=(0, 4), sticky="ew")

        engine_labels = [label for label, _eid in ENGINE_OPTIONS]
        self.engine_var = tk.StringVar(value=engine_labels[0])
        self.engine_menu = ctk.CTkOptionMenu(
            self,
            variable=self.engine_var,
            values=engine_labels,
            command=self._on_engine_changed,
            fg_color=PALETTE["surface_alt"],
            button_color=PALETTE["accent"],
            button_hover_color=PALETTE["accent_hover"],
            text_color=PALETTE["text"],
            height=34,
        )
        self.engine_menu.grid(row=3, column=0, padx=16, pady=(0, 10), sticky="ew")

        # 1 y 2. Contenedor estándar (acento + voz) para Edge-TTS y Kokoro TTS
        self.standard_voice_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.standard_voice_frame.grid(row=4, column=0, padx=16, pady=(0, 12), sticky="ew")
        self.standard_voice_frame.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            self.standard_voice_frame,
            text="ACENTO / IDIOMA",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color=PALETTE["text_muted"],
            anchor="w",
        ).grid(row=0, column=0, pady=(0, 4), sticky="ew")

        accent_labels = [label for label, _prefix in ACCENT_OPTIONS]
        self.accent_var = tk.StringVar(value=accent_labels[0])
        self.accent_menu = ctk.CTkOptionMenu(
            self.standard_voice_frame,
            variable=self.accent_var,
            values=accent_labels,
            command=self._on_accent_changed,
            fg_color=PALETTE["surface_alt"],
            button_color=PALETTE["accent"],
            button_hover_color=PALETTE["accent_hover"],
            text_color=PALETTE["text"],
            height=34,
        )
        self.accent_menu.grid(row=1, column=0, pady=(0, 10), sticky="ew")

        voice_header = ctk.CTkFrame(self.standard_voice_frame, fg_color="transparent")
        voice_header.grid(row=2, column=0, pady=(0, 4), sticky="ew")
        voice_header.grid_columnconfigure(0, weight=1)

        self.voice_title_label = ctk.CTkLabel(
            voice_header,
            text="VOZ (EDGE-TTS)",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color=PALETTE["text_muted"],
            anchor="w",
        )
        self.voice_title_label.grid(row=0, column=0, sticky="w")

        self.voice_status_label = ctk.CTkLabel(
            voice_header,
            text="Cargando catálogo...",
            font=ctk.CTkFont(size=11),
            text_color=PALETTE["text_muted"],
            anchor="e",
        )
        self.voice_status_label.grid(row=0, column=1, sticky="e")

        self.voice_var = tk.StringVar(value="")
        self.voice_menu = ctk.CTkOptionMenu(
            self.standard_voice_frame,
            variable=self.voice_var,
            values=["Cargando..."],
            fg_color=PALETTE["surface_alt"],
            button_color=PALETTE["accent"],
            button_hover_color=PALETTE["accent_hover"],
            text_color=PALETTE["text"],
            height=34,
        )
        self.voice_menu.grid(row=3, column=0, sticky="ew")

        # Subpanel dinámico de clonación de voz (oculto por defecto hasta elegir Chatterbox)
        self.clone_panel_frame = ctk.CTkFrame(
            self,
            fg_color=PALETTE["surface_alt"],
            border_color=PALETTE["border"],
            border_width=1,
            corner_radius=8,
        )
        self.clone_panel_frame.grid(row=4, column=0, padx=16, pady=(0, 12), sticky="ew")
        self.clone_panel_frame.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            self.clone_panel_frame,
            text="MUESTRA DE VOZ PARA CLONACIÓN",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color=PALETTE["text_muted"],
            anchor="w",
        ).grid(row=0, column=0, padx=12, pady=(10, 4), sticky="ew")

        self.sample_button = ctk.CTkButton(
            self.clone_panel_frame,
            text="Seleccionar muestra de voz (.wav / .mp3 / .m4a)",
            command=self._on_select_voice_sample,
            fg_color=PALETTE["surface"],
            hover_color=PALETTE["border"],
            border_color=PALETTE["accent"],
            border_width=1,
            text_color=PALETTE["text"],
            font=ctk.CTkFont(size=12, weight="bold"),
            height=32,
        )
        self.sample_button.grid(row=1, column=0, padx=12, pady=(0, 4), sticky="ew")

        self.sample_file_label = ctk.CTkLabel(
            self.clone_panel_frame,
            text="Ninguna muestra seleccionada",
            font=ctk.CTkFont(size=11),
            text_color=PALETTE["text_muted"],
            anchor="w",
        )
        self.sample_file_label.grid(row=2, column=0, padx=12, pady=(0, 8), sticky="ew")

        ctk.CTkLabel(
            self.clone_panel_frame,
            text="IDIOMA DE LECTURA",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color=PALETTE["text_muted"],
            anchor="w",
        ).grid(row=3, column=0, padx=12, pady=(0, 4), sticky="ew")

        clone_lang_labels = [label for label, _code in CLONE_LANGUAGE_OPTIONS]
        self.clone_lang_var = tk.StringVar(value=clone_lang_labels[0])
        self.clone_lang_menu = ctk.CTkOptionMenu(
            self.clone_panel_frame,
            variable=self.clone_lang_var,
            values=clone_lang_labels,
            fg_color=PALETTE["surface"],
            button_color=PALETTE["accent"],
            button_hover_color=PALETTE["accent_hover"],
            text_color=PALETTE["text"],
            height=32,
        )
        self.clone_lang_menu.grid(row=4, column=0, padx=12, pady=(0, 8), sticky="ew")

        exag_header = ctk.CTkFrame(self.clone_panel_frame, fg_color="transparent")
        exag_header.grid(row=5, column=0, padx=12, pady=(0, 2), sticky="ew")
        exag_header.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            exag_header,
            text="EXPRESIVIDAD",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color=PALETTE["text_muted"],
            anchor="w",
        ).grid(row=0, column=0, sticky="w")

        self.exaggeration_value_label = ctk.CTkLabel(
            exag_header,
            text="0.50",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color=PALETTE["text"],
            anchor="e",
        )
        self.exaggeration_value_label.grid(row=0, column=1, sticky="e")

        self.exaggeration_slider = ctk.CTkSlider(
            self.clone_panel_frame,
            from_=0.25,
            to=1.0,
            number_of_steps=15,
            command=self._on_exaggeration_changed,
            progress_color=PALETTE["accent"],
            button_color=PALETTE["accent"],
            button_hover_color=PALETTE["accent_hover"],
        )
        self.exaggeration_slider.set(0.50)
        self.exaggeration_slider.grid(row=6, column=0, padx=12, pady=(0, 10), sticky="ew")

        self.clone_panel_frame.grid_remove()

        # 3. Slider de velocidad (-30% a +30% en pasos de 5%)
        rate_header = ctk.CTkFrame(self, fg_color="transparent")
        rate_header.grid(row=5, column=0, padx=16, pady=(0, 4), sticky="ew")
        rate_header.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            rate_header,
            text="VELOCIDAD DE LECTURA",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color=PALETTE["text_muted"],
            anchor="w",
        ).grid(row=0, column=0, sticky="w")

        self.rate_value_label = ctk.CTkLabel(
            rate_header,
            text=describe_rate(0),
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color=PALETTE["text"],
            anchor="e",
        )
        self.rate_value_label.grid(row=0, column=1, sticky="e")

        self.rate_slider = ctk.CTkSlider(
            self,
            from_=-30,
            to=30,
            number_of_steps=12,
            command=self._on_rate_changed,
            progress_color=PALETTE["accent"],
            button_color=PALETTE["accent"],
            button_hover_color=PALETTE["accent_hover"],
        )
        self.rate_slider.set(0)
        self.rate_slider.grid(row=6, column=0, padx=16, pady=(2, 2), sticky="ew")

        rate_ticks = ctk.CTkFrame(self, fg_color="transparent")
        rate_ticks.grid(row=7, column=0, padx=16, pady=(0, 12), sticky="ew")
        rate_ticks.grid_columnconfigure((0, 1, 2), weight=1)
        ctk.CTkLabel(
            rate_ticks, text="-30%", font=ctk.CTkFont(size=10), text_color=PALETTE["text_muted"]
        ).grid(row=0, column=0, sticky="w")
        ctk.CTkLabel(
            rate_ticks, text="0%", font=ctk.CTkFont(size=10), text_color=PALETTE["text_muted"]
        ).grid(row=0, column=1)
        ctk.CTkLabel(
            rate_ticks, text="+30%", font=ctk.CTkFont(size=10), text_color=PALETTE["text_muted"]
        ).grid(row=0, column=2, sticky="e")

        # 4. Opciones de lectura de paréntesis y corchetes
        delimiters_box = ctk.CTkFrame(
            self,
            fg_color=PALETTE["surface_alt"],
            border_color=PALETTE["border"],
            border_width=1,
            corner_radius=8,
        )
        delimiters_box.grid(row=8, column=0, padx=16, pady=(0, 12), sticky="ew")
        delimiters_box.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            delimiters_box,
            text="Texto entre paréntesis y corchetes",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color=PALETTE["text"],
            anchor="w",
        ).grid(row=0, column=0, padx=12, pady=(10, 6), sticky="ew")

        self.read_parentheses_var = tk.BooleanVar(value=True)
        self.parentheses_cb = ctk.CTkCheckBox(
            delimiters_box,
            text="Leer texto entre paréntesis ( )",
            variable=self.read_parentheses_var,
            fg_color=PALETTE["accent"],
            hover_color=PALETTE["accent_hover"],
            text_color=PALETTE["text"],
            font=ctk.CTkFont(size=12),
            checkbox_width=18,
            checkbox_height=18,
        )
        self.parentheses_cb.grid(row=1, column=0, padx=12, pady=(0, 6), sticky="w")

        self.read_brackets_var = tk.BooleanVar(value=False)
        self.brackets_cb = ctk.CTkCheckBox(
            delimiters_box,
            text="Leer texto entre corchetes [ ]",
            variable=self.read_brackets_var,
            fg_color=PALETTE["accent"],
            hover_color=PALETTE["accent_hover"],
            text_color=PALETTE["text"],
            font=ctk.CTkFont(size=12),
            checkbox_width=18,
            checkbox_height=18,
        )
        self.brackets_cb.grid(row=2, column=0, padx=12, pady=(0, 6), sticky="w")

        ctk.CTkLabel(
            delimiters_box,
            text=(
                "Por defecto se leen los paréntesis y se omiten los corchetes "
                "(notas y referencias)."
            ),
            font=ctk.CTkFont(size=11),
            text_color=PALETTE["text_muted"],
            anchor="w",
            justify="left",
            wraplength=310,
        ).grid(row=3, column=0, padx=12, pady=(0, 10), sticky="ew")

        # 5. Calidad de audio (Bitrate AAC)
        ctk.CTkLabel(
            self,
            text="CALIDAD DE SALIDA (M4B AAC)",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color=PALETTE["text_muted"],
            anchor="w",
        ).grid(row=9, column=0, padx=16, pady=(0, 6), sticky="ew")

        self.bitrate_var = tk.StringVar(value="64k")
        self.bitrate_selector = ctk.CTkSegmentedButton(
            self,
            values=BITRATE_OPTIONS,
            variable=self.bitrate_var,
            selected_color=PALETTE["accent"],
            selected_hover_color=PALETTE["accent_hover"],
            unselected_color=PALETTE["surface_alt"],
            unselected_hover_color=PALETTE["border"],
            text_color=PALETTE["text"],
            height=32,
        )
        self.bitrate_selector.grid(row=10, column=0, padx=16, pady=(0, 12), sticky="ew")

        # 6. Vista previa rápida
        preview_box = ctk.CTkFrame(
            self,
            fg_color=PALETTE["surface_alt"],
            border_color=PALETTE["border"],
            border_width=1,
            corner_radius=8,
        )
        preview_box.grid(row=11, column=0, padx=16, pady=(0, 16), sticky="ew")
        preview_box.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            preview_box,
            text="Vista previa de lectura (~350 caracteres)",
            font=ctk.CTkFont(size=12),
            text_color=PALETTE["text"],
            anchor="w",
        ).grid(row=0, column=0, padx=12, pady=10, sticky="w")

        self.preview_button = ctk.CTkButton(
            preview_box,
            text="Escuchar vista previa",
            command=on_preview,
            fg_color=PALETTE["surface"],
            hover_color=PALETTE["border"],
            border_color=PALETTE["accent"],
            border_width=1,
            text_color=PALETTE["text"],
            font=ctk.CTkFont(size=12, weight="bold"),
            height=32,
            width=155,
            state="disabled",
        )
        self.preview_button.grid(row=0, column=1, padx=10, pady=8, sticky="e")

        # Poblar desplegable inmediatamente con las voces predefinidas de es-ES
        self._refresh_voice_menu(preferred_voice="es-ES-ElviraNeural")

    def _on_rate_changed(self, value: float) -> None:
        self.rate_value_label.configure(text=describe_rate(int(round(value))))

    def _on_exaggeration_changed(self, value: float) -> None:
        self.exaggeration_value_label.configure(text=f"{float(value):.2f}")

    def _on_select_voice_sample(self) -> None:
        selected = filedialog.askopenfilename(
            title="Seleccionar muestra de voz (.wav / .mp3 / .m4a)",
            filetypes=[
                ("Archivos de audio (*.wav, *.mp3, *.m4a)", "*.wav *.mp3 *.m4a"),
                ("WAV (*.wav)", "*.wav"),
                ("MP3 (*.mp3)", "*.mp3"),
                ("M4A (*.m4a)", "*.m4a"),
                ("Todos los archivos", "*.*"),
            ],
        )
        if selected:
            self.set_voice_sample_path(Path(selected))

    def _on_engine_changed(self, _choice: str) -> None:
        engine = self.get_engine()
        if engine == "chatterbox":
            self.standard_voice_frame.grid_remove()
            self.clone_panel_frame.grid()
            return

        self.clone_panel_frame.grid_remove()
        self.standard_voice_frame.grid()
        if engine == "kokoro":
            self._accent_label_to_prefix = dict(KOKORO_ACCENT_OPTIONS)
            accent_labels = [label for label, _prefix in KOKORO_ACCENT_OPTIONS]
            self.accent_menu.configure(values=accent_labels)
            self.accent_var.set(accent_labels[0])
            self.voice_title_label.configure(text="VOZ (KOKORO LOCAL)")
            self._refresh_voice_menu(preferred_voice=DEFAULT_KOKORO_VOICE)
        else:
            self._accent_label_to_prefix = dict(ACCENT_OPTIONS)
            accent_labels = [label for label, _prefix in ACCENT_OPTIONS]
            self.accent_menu.configure(values=accent_labels)
            self.accent_var.set(accent_labels[0])
            self.voice_title_label.configure(text="VOZ (EDGE-TTS)")
            self._refresh_voice_menu(preferred_voice="es-ES-ElviraNeural")

    def _on_accent_changed(self, _choice: str) -> None:
        self._refresh_voice_menu()

    def set_voices(self, voices: list[dict[str, str]]) -> None:
        """Actualiza el catálogo completo de voces obtenido de `edge_tts.list_voices()`."""
        if voices:
            self._edge_voices = list(voices)
            self._edge_catalog_loaded = True
            self._edge_catalog_fallback = False
        if self.get_engine() == "edge":
            current_voice = self.get_voice()
            self._refresh_voice_menu(preferred_voice=current_voice)

    def set_voices_fallback(self) -> None:
        """Indica que se usa el catálogo local por defecto si falló la consulta remota."""
        self._edge_catalog_fallback = True
        if self.get_engine() == "edge":
            self.voice_status_label.configure(text="Voces locales")

    def _refresh_voice_menu(self, preferred_voice: str | None = None) -> None:
        if self.get_engine() == "kokoro":
            self._refresh_kokoro_voice_menu(preferred_voice=preferred_voice)
            return

        prefix = self._accent_label_to_prefix.get(self.accent_var.get(), "").lower()
        filtered = [
            v
            for v in self._edge_voices
            if not prefix
            or str(v.get("Locale", "")).lower().startswith(prefix)
            or str(v.get("ShortName", "")).lower().startswith(prefix)
        ]
        if not filtered:
            filtered = list(self._edge_voices)

        # Ordenar priorizando Elvira y Alvaro cuando se muestra es-ES
        def _sort_key(v: dict[str, str]) -> tuple[int, str]:
            short = str(v.get("ShortName", ""))
            if short == "es-ES-ElviraNeural":
                return (0, short)
            if short == "es-ES-AlvaroNeural":
                return (1, short)
            return (2, short)

        filtered.sort(key=_sort_key)

        self._label_to_voice_id.clear()
        labels: list[str] = []
        selected_label: str | None = None

        for voice in filtered:
            short_name = str(voice.get("ShortName", "")).strip()
            if not short_name:
                continue
            label = format_voice_label(voice)
            # Evitar colisiones de etiquetas duplicadas añadiendo ShortName si hiciera falta
            if label in self._label_to_voice_id:
                label = f"{label} [{short_name}]"
            self._label_to_voice_id[label] = short_name
            labels.append(label)
            if preferred_voice and short_name == preferred_voice:
                selected_label = label

        if not labels:
            labels = ["es-ES-AlvaroNeural"]
            self._label_to_voice_id[labels[0]] = "es-ES-AlvaroNeural"

        self.voice_menu.configure(values=labels)
        self.voice_var.set(selected_label or labels[0])
        if self._edge_catalog_loaded:
            self.voice_status_label.configure(text=f"{len(labels)} voces")
        elif self._edge_catalog_fallback:
            self.voice_status_label.configure(text="Voces locales")

    def _refresh_kokoro_voice_menu(self, preferred_voice: str | None = None) -> None:
        lang_filter = self._accent_label_to_prefix.get(self.accent_var.get(), "").lower()
        items = [
            (voice_id, info)
            for voice_id, info in KOKORO_VOICES.items()
            if not lang_filter or info["lang"].lower() == lang_filter
        ]
        if not items:
            items = list(KOKORO_VOICES.items())

        self._label_to_voice_id.clear()
        labels: list[str] = []
        selected_label: str | None = None

        for voice_id, info in items:
            label = f"{info['label']} [{voice_id}]"
            self._label_to_voice_id[label] = voice_id
            labels.append(label)
            if preferred_voice and voice_id == preferred_voice:
                selected_label = label

        self.voice_menu.configure(values=labels)
        self.voice_var.set(selected_label or labels[0])
        self.voice_status_label.configure(text=f"Offline ({len(labels)} voces)")

    def get_engine(self) -> str:
        """Devuelve el identificador del motor seleccionado (`'edge'`, `'kokoro'` o `'chatterbox'`)."""
        return self._engine_label_to_id.get(self.engine_var.get(), "edge")

    def set_engine(self, engine_id: str) -> None:
        """Cambia programáticamente el motor TTS y refresca los desplegables dependientes."""
        target_label = self._engine_id_to_label.get(engine_id.strip().lower())
        if target_label is None:
            raise ValueError(f"Motor TTS desconocido: '{engine_id}'")
        self.engine_var.set(target_label)
        self._on_engine_changed(target_label)

    def get_voice_sample_path(self) -> Path | None:
        """Devuelve la ruta de la muestra de voz seleccionada para clonación."""
        return self._voice_sample_path

    def set_voice_sample_path(self, path: Path | None) -> None:
        """Asigna la ruta de la muestra de voz y actualiza la etiqueta informativa."""
        self._voice_sample_path = path
        if path is None:
            self.sample_file_label.configure(text="Ninguna muestra seleccionada")
        else:
            self.sample_file_label.configure(text=f"Muestra: {path.name}")

    def get_clone_language(self) -> str:
        """Devuelve el código de idioma seleccionado para Chatterbox (`'es'`, `'en'`, etc.)."""
        return self._clone_label_to_code.get(self.clone_lang_var.get(), "es")

    def get_clone_exaggeration(self) -> float:
        """Devuelve el valor actual del deslizador de expresividad (`0.25` a `1.0`)."""
        return round(float(self.exaggeration_slider.get()), 2)

    def get_voice(self) -> str:
        """Devuelve el identificador de la voz seleccionada para el motor actual."""
        label = self.voice_var.get()
        default_voice = DEFAULT_KOKORO_VOICE if self.get_engine() == "kokoro" else "es-ES-AlvaroNeural"
        return self._label_to_voice_id.get(label, default_voice)

    def get_rate(self) -> str:
        """Devuelve la velocidad actual en formato Edge-TTS (ej. `+10%`)."""
        return format_rate_value(int(round(self.rate_slider.get())))

    def get_bitrate(self) -> str:
        """Devuelve el bitrate AAC seleccionado (`64k`, `96k` o `128k`)."""
        return self.bitrate_var.get() or "64k"

    def get_read_parentheses(self) -> bool:
        """Indica si se debe leer el texto entre paréntesis `( )`."""
        return bool(self.read_parentheses_var.get())

    def get_read_brackets(self) -> bool:
        """Indica si se debe leer el texto entre corchetes `[ ]`."""
        return bool(self.read_brackets_var.get())

    def set_preview_enabled(self, enabled: bool, label: str = "Escuchar vista previa") -> None:
        """Actualiza estado y texto del botón de vista previa."""
        self.preview_button.configure(state="normal" if enabled else "disabled", text=label)

    def set_enabled(self, enabled: bool, allow_preview: bool = False) -> None:
        """Habilita o bloquea todos los controles del panel de ajustes."""
        state = "normal" if enabled else "disabled"
        self.engine_menu.configure(state=state)
        self.accent_menu.configure(state=state)
        self.voice_menu.configure(state=state)
        self.sample_button.configure(state=state)
        self.clone_lang_menu.configure(state=state)
        self.exaggeration_slider.configure(state=state)
        self.rate_slider.configure(state=state)
        self.parentheses_cb.configure(state=state)
        self.brackets_cb.configure(state=state)
        self.bitrate_selector.configure(state=state)
        self.preview_button.configure(state="normal" if (enabled and allow_preview) else "disabled")


class ProgressActionPanel(ctk.CTkFrame):
    """Panel inferior con barra de progreso granular y botones de generar y cancelar."""

    def __init__(
        self,
        master: ctk.CTkBaseClass,
        on_generate: Callable[[], None],
        on_cancel: Callable[[], None],
    ) -> None:
        super().__init__(
            master,
            fg_color=PALETTE["surface"],
            border_color=PALETTE["border"],
            border_width=1,
            corner_radius=12,
        )
        self.grid_columnconfigure(0, weight=1)

        # Fila superior de estado y porcentaje
        status_row = ctk.CTkFrame(self, fg_color="transparent")
        status_row.grid(row=0, column=0, columnspan=3, padx=16, pady=(12, 6), sticky="ew")
        status_row.grid_columnconfigure(0, weight=1)

        self.status_label = ctk.CTkLabel(
            status_row,
            text="Listo. Abre un libro EPUB o PDF para empezar.",
            font=ctk.CTkFont(size=13),
            text_color=PALETTE["text"],
            anchor="w",
        )
        self.status_label.grid(row=0, column=0, sticky="w")

        self.percent_label = ctk.CTkLabel(
            status_row,
            text="0%",
            font=ctk.CTkFont(size=13, weight="bold"),
            text_color=PALETTE["accent"],
            anchor="e",
        )
        self.percent_label.grid(row=0, column=1, padx=(12, 0), sticky="e")

        # Barra de progreso
        self.progress_bar = ctk.CTkProgressBar(
            self,
            height=10,
            progress_color=PALETTE["accent"],
            fg_color=PALETTE["surface_alt"],
        )
        self.progress_bar.set(0.0)
        self.progress_bar.grid(row=1, column=0, columnspan=3, padx=16, pady=(0, 12), sticky="ew")

        # Botones de acción
        self.cancel_button = ctk.CTkButton(
            self,
            text="Cancelar",
            command=on_cancel,
            fg_color=PALETTE["danger"],
            hover_color=PALETTE["danger_hover"],
            text_color="#FFFFFF",
            font=ctk.CTkFont(size=13, weight="bold"),
            height=40,
            width=130,
            corner_radius=8,
            state="disabled",
        )
        self.cancel_button.grid(row=2, column=1, padx=(0, 10), pady=(0, 14), sticky="e")

        self.generate_button = ctk.CTkButton(
            self,
            text="Generar Audiolibro (.m4b)",
            command=on_generate,
            fg_color=PALETTE["accent"],
            hover_color=PALETTE["accent_hover"],
            text_color="#FFFFFF",
            font=ctk.CTkFont(size=14, weight="bold"),
            height=40,
            width=230,
            corner_radius=8,
            state="disabled",
        )
        self.generate_button.grid(row=2, column=2, padx=(0, 16), pady=(0, 14), sticky="e")

    def set_status(self, message: str, progress: float | None = None) -> None:
        """Actualiza el texto de estado y opcionalmente el progreso (0.0 a 1.0)."""
        self.status_label.configure(text=message)
        if progress is not None:
            clamped = max(0.0, min(1.0, progress))
            self.progress_bar.set(clamped)
            self.percent_label.configure(text=f"{int(round(clamped * 100))}%")

    def update_from_event(self, event: ProgressEvent) -> None:
        """Traduce un `ProgressEvent` del motor a progreso visual y etiqueta detallada."""
        if event.stage == "extraction":
            ratio = 0.05 if event.current >= event.total else 0.02
            text = event.message
        elif event.stage == "download":
            ratio = 0.02 + 0.06 * min(1.0, event.current / max(1, event.total))
            text = event.message
        elif event.stage == "tts":
            total_ch = max(1, event.total)
            if event.chunk_total > 0 and event.chunk_current < event.chunk_total:
                chapter_fraction = (event.current + event.chunk_current / event.chunk_total) / total_ch
            else:
                chapter_fraction = event.current / total_ch
            ratio = 0.05 + 0.85 * min(1.0, chapter_fraction)
            if event.chunk_total > 0:
                text = (
                    f"Cap. {min(event.current + (0 if event.chunk_current == event.chunk_total else 1), total_ch)}"
                    f"/{total_ch} — fragmento {event.chunk_current}/{event.chunk_total} · {event.message}"
                )
            else:
                text = f"Cap. {event.current}/{total_ch} · {event.message}"
        elif event.stage == "packaging":
            ratio = 1.0 if event.current >= event.total else 0.92
            text = event.message
        else:
            ratio = event.current / max(1, event.total)
            text = event.message

        self.set_status(text, progress=ratio)

    def set_converting(self, is_converting: bool, can_generate: bool = False) -> None:
        """Alterna los botones entre modo inactivo y modo conversión en curso."""
        if is_converting:
            self.generate_button.configure(state="disabled")
            self.cancel_button.configure(state="normal", text="Cancelar")
        else:
            self.generate_button.configure(state="normal" if can_generate else "disabled")
            self.cancel_button.configure(state="disabled", text="Cancelar")
