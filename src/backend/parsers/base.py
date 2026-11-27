from abc import ABC, abstractmethod
from pathlib import Path
from src.backend.models.message import ParserResult

class BaseParser(ABC):
    """Abstract base class for universal source parsers."""

    @abstractmethod
    def parse(self, file_path: Path, **kwargs) -> ParserResult:
        """Parses the given file into structured ParserResult."""
        pass
