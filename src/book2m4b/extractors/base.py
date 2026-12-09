"""Clase base abstracta para extractores de libros electrónicos."""

from abc import ABC, abstractmethod
from pathlib import Path

from book2m4b.core.models import Book


class BaseExtractor(ABC):
    """Interfaz común que deben implementar todos los extractores de formatos."""

    @abstractmethod
    def extract(self, file_path: Path) -> Book:
        """Extrae metadatos y capítulos de un archivo de libro electrónico.

        Args:
            file_path: Ruta al archivo de entrada.

        Returns:
            Instancia de `Book` con metadatos y capítulos ordenados.
        """
        raise NotImplementedError
