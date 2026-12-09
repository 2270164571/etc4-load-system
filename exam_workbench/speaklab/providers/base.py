"""Abstract provider interfaces for pluggable TTS and ASR backends."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path


class ProviderUnavailableError(RuntimeError):
    """Raised when a configured TTS or ASR provider is disabled or unreachable."""


@dataclass
class ASRResult:
    text: str
    segments: list[dict] | None = None


class TTSProvider(ABC):
    @abstractmethod
    def synthesize(self, text: str) -> bytes:
        """Synthesize standard English audio (WAV/MP3 bytes) for the given text."""

    @abstractmethod
    def health_check(self) -> dict:
        """Return provider status and latency info."""


class ASRProvider(ABC):
    @abstractmethod
    def transcribe(self, audio_path: Path) -> ASRResult:
        """Transcribe an audio file into English text."""

    @abstractmethod
    def health_check(self) -> dict:
        """Return provider status and latency info."""
