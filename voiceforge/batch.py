"""Several recordings or scripts at once, written into one ZIP."""
from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Callable, Iterable
import zipfile

from .codecs import encode, read_audio_bytes
from .dsp import AudioBuffer, AudioError, EffectOptions, apply_effects
from .store import JobControl
from .tts import Cancelled

_RESERVED = re.compile(r"(con|prn|aux|nul|com\d|lpt\d)", re.IGNORECASE)


@dataclass
class OutputOptions:
    format: str = "wav"
    bit_depth: int = 16
    kbps: int = 192
    effects: EffectOptions = field(default_factory=EffectOptions)


def safe_stem(name: str) -> str:
    """A file name without folder and ending that every system accepts. Letters of all languages stay."""
    stem = re.split(r"[/\\]", name)[-1]
    stem = re.sub(r"\.[A-Za-z0-9]{1,5}$", "", stem) or stem
    stem = re.sub(r'[\x00-\x1f\x7f<>:"/\\|?*]', "_", stem).strip(" .")[:80].rstrip(" .")
    return f"_{stem}" if _RESERVED.fullmatch(stem) else stem or "audio"


def unique_names(names: Iterable[str]) -> list[str]:
    """Number equal names, also when they differ only in upper and lower case."""
    used: set[str] = set()
    result = []
    for name in names:
        candidate, number = name, 2
        while candidate.casefold() in used:
            candidate, number = f"{name} ({number})", number + 1
        used.add(candidate.casefold())
        result.append(candidate)
    return result


def write_zip(items: list[tuple[str, Callable[[], AudioBuffer]]], options: OutputOptions, control: JobControl) -> int:
    """Create every item and put it into the ZIP. An item that fails is reported and does not stop the others."""
    names = unique_names(safe_stem(name) for name, _ in items)
    written = 0
    last: Exception | None = None
    with zipfile.ZipFile(control.output, "w", compression=zipfile.ZIP_STORED) as archive:
        for (original, make), name in zip(items, names):
            if control.should_stop():
                raise Cancelled
            try:
                audio = apply_effects(make(), options.effects)
                data = encode(audio, options.format, options.bit_depth, options.kbps)
                archive.writestr(f"{name}.{options.format}", data)
                written += 1
            except Cancelled:
                raise
            except Exception as exc:
                last = exc
                control.problem(original, exc)
            control.step()
    if last and not written:
        raise last if isinstance(last, AudioError) else AudioError("internal", str(last))
    return written


def read_file(load: Callable[[], bytes]) -> Callable[[], AudioBuffer]:
    return lambda: read_audio_bytes(load())
