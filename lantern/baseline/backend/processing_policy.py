"""Operational budgets, separate from unchanged detection thresholds."""
from dataclasses import dataclass

@dataclass(frozen=True)
class ProcessingLimits:
    max_frames: int = 50_000
    max_seconds: float = 15
    max_packet_bytes: int = 262_144
    max_episodes: int = 1_000
    max_evidence_per_episode: int = 512
    max_evidence_per_session: int = 20_000

class ProcessingLimit(ValueError):
    pass

class EventTimeError(ValueError):
    pass

def safe_failure(error):
    # Never persist exception text: it may contain paths or untrusted payloads.
    if isinstance(error, ProcessingLimit):
        return 'resource_limit', 'Обработка остановлена по лимиту ресурсов. Результат частичный; исходный файл сохранён.'
    if isinstance(error, EventTimeError):
        return 'event_time', 'В записи некорректные или убывающие временные метки. Обработка остановлена; результаты могут быть частичными.'
    if isinstance(error, OSError):
        return 'file_io', 'Не удалось прочитать или сохранить данные. Проверьте доступность файла и свободное место.'
    if isinstance(error, (ValueError, EOFError)) or type(error).__name__ == 'Scapy_Exception':
        return 'capture_format', 'Не удалось разобрать запись PCAP/PCAPNG: формат или данные повреждены либо не поддерживаются.'
    return 'processing_error', 'Не удалось завершить обработку записи. Результат может быть частичным; исходный файл сохранён.'
