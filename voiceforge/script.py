"""The small notation for scripts: paragraphs, speakers and pauses."""
from __future__ import annotations

from dataclasses import dataclass
import re

from .dsp import AudioError

MAX_SCRIPT_CHARS = 200_000
MAX_PIECE_CHARS = 1500
MAX_PAUSE_MS = 10_000

_PAUSE = r"\[(?:pause|duraklama)\s+(\d{1,5})\]"
_SPEAKER = re.compile(r"^\s*\[([^\[\]\n]{1,40})\]\s*")


@dataclass(frozen=True)
class Speech:
    speaker: str  # Empty for text before the first speaker mark
    text: str
    paragraph: int


@dataclass(frozen=True)
class Pause:
    ms: int
    paragraph: int


def _pieces(text: str) -> list[str]:
    """Long paragraphs are spoken in parts that end with a sentence where possible."""
    pieces = []
    text = re.sub(r"\s+", " ", text).strip()
    while len(text) > MAX_PIECE_CHARS:
        ends = [m.end() for m in re.finditer(r"[.!?…]+[\"'”’)]*\s", text[:MAX_PIECE_CHARS])]
        cut = ends[-1] if ends else text.rfind(" ", 0, MAX_PIECE_CHARS) + 1 or MAX_PIECE_CHARS
        pieces.append(text[:cut].strip())
        text = text[cut:].strip()
    return [*pieces, text] if text else pieces


def parse_script(text: str) -> list[Speech | Pause]:
    """An empty line starts a new paragraph, `[Name]` at the start of a line changes the speaker
    until the next mark, and `[pause 800]` or `[duraklama 800]` waits that many milliseconds."""
    if len(text) > MAX_SCRIPT_CHARS:
        raise AudioError("script_too_long", f"A script can have at most {MAX_SCRIPT_CHARS} characters.")
    parts: list[Speech | Pause] = []
    speaker, paragraph = "", 0
    for block in re.split(r"\n\s*\n", text.replace("\r\n", "\n").replace("\r", "\n")):
        if not block.strip():
            continue
        spoken: list[tuple[str, str]] = []
        for line in block.split("\n"):
            mark = _SPEAKER.match(line)
            if mark and not re.match(rf"\s*{_PAUSE}", line, re.IGNORECASE):
                speaker, line = mark.group(1).strip(), line[mark.end() :]
            if spoken and spoken[-1][0] == speaker:
                spoken[-1] = (speaker, f"{spoken[-1][1]} {line}")
            else:
                spoken.append((speaker, line))
        for name, words in spoken:
            # The pattern has one group, so every second item is the length of a pause.
            for i, item in enumerate(re.split(_PAUSE, words, flags=re.IGNORECASE)):
                if i % 2:
                    parts.append(Pause(min(MAX_PAUSE_MS, int(item)), paragraph))
                else:
                    # Punctuation alone cannot be spoken; some engines answer it with an error
                    parts += [Speech(name, p, paragraph) for p in _pieces(item) if re.search(r"\w", p)]
        paragraph += 1
    if not any(isinstance(part, Speech) for part in parts):
        raise AudioError("script_empty", "The script has no text to speak.")
    return parts


def split_paragraphs(parts: list[Speech | Pause]) -> list[list[Speech | Pause]]:
    groups: dict[int, list[Speech | Pause]] = {}
    for part in parts:
        groups.setdefault(part.paragraph, []).append(part)
    return [group for group in groups.values() if any(isinstance(p, Speech) for p in group)]
