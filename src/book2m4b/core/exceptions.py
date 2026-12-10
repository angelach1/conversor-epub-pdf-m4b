"""Excepciones de dominio para Book2M4B."""


class Book2M4BError(Exception):
    """Excepción base para todos los errores controlados de Book2M4B."""


class FFmpegNotFoundError(Book2M4BError):
    """Se lanza cuando no se encuentran los binarios de ffmpeg o ffprobe."""


class UnsupportedFormatError(Book2M4BError):
    """Se lanza cuando el formato del archivo de entrada no está soportado."""


class ExtractionError(Book2M4BError):
    """Se lanza cuando falla la extracción de texto o metadatos del libro."""


class TTSError(Book2M4BError):
    """Se lanza cuando falla la síntesis de voz tras agotar los reintentos."""


class PackagingError(Book2M4BError):
    """Se lanza cuando falla el empaquetado M4B o la ejecución de FFmpeg/FFprobe."""


class ConversionCancelledError(Book2M4BError):
    """Se lanza cuando el usuario cancela explícitamente una conversión en curso."""
