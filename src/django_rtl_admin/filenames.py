"""Inspect upload names, make portable storage names, and isolate names for display."""

from __future__ import annotations

import posixpath
import unicodedata
from dataclasses import dataclass

from ._filename_admin import SafeFileNameAdminMixin, SafeFileNameValidator
from ._filename_upload import SafeUploadTo
from .bidi import BIDI_CONTROL_CHARS, FSI, PDI
from .truncate import _graphemes

__all__ = [
    "FileNameInfo",
    "SafeFileNameAdminMixin",
    "SafeFileNameValidator",
    "SafeUploadTo",
    "display_filename",
    "inspect_filename",
    "safe_filename",
]

_ILLEGAL = frozenset('<>:"/\\|?*')
_DEVICE_NAMES = frozenset(
    {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$", "CLOCK$"}
    | {prefix + digit for prefix in ("COM", "LPT") for digit in "123456789¹²³"}
)


def _leaf(name: str | None) -> str:
    # The client's path syntax need not be the server's.
    if name is None:
        return ""
    return name.replace("\\", "/").rsplit("/", 1)[-1]


def _control(char: str) -> bool:
    # ZWNJ and ZWJ shape Persian words and join emoji, but cannot reorder a
    # filename or close a directional isolate. Keep them for segmentation.
    if char in {"\u200c", "\u200d"}:
        return False
    return unicodedata.category(char) in {"Cc", "Cf", "Cs", "Zl", "Zp"}


def _reserved(name: str) -> bool:
    # Device aliases remain reserved even with multiple extensions, or a space
    # immediately before the first dot. Use the same rules on every platform.
    return name.partition(".")[0].rstrip(" ").upper() in _DEVICE_NAMES


@dataclass(frozen=True)
class FileNameInfo:
    """Facts about the input, before normalization, truncation, or sanitization."""

    base: str
    ext: str
    has_bidi_override: bool
    has_control_chars: bool
    reserved_on_windows: bool
    byte_length: int
    spoof_risk: bool


def inspect_filename(name: str | None) -> FileNameInfo:
    """Split the leaf at its last extension (including the dot) in logical order.

    ``has_bidi_override`` covers *all* Unicode Bidi_Control characters, not
    only RLO and LRO. ``spoof_risk`` flags controls, not ordinary RTL letters,
    mixed scripts or the join controls ZWNJ and ZWJ. Flags for controls and
    UTF-8 byte length cover the whole input. ``None`` denotes the empty name.
    A lone surrogate is counted with surrogatepass and flagged unsafe.
    """
    if name is None:
        name = ""
    leaf = _leaf(name)
    base, ext = posixpath.splitext(leaf)
    bidi = not BIDI_CONTROL_CHARS.isdisjoint(name)
    controls = any(map(_control, name))
    return FileNameInfo(
        base=base,
        ext=ext,
        has_bidi_override=bidi,
        has_control_chars=controls,
        reserved_on_windows=_reserved(leaf),
        byte_length=len(name.encode("utf-8", errors="surrogatepass")),
        spoof_risk=bidi or controls,
    )


def _fit(text: str, chars: int, size: int) -> str:
    """Longest whole-cluster prefix within both budgets."""
    if len(text) <= chars and len(text.encode("utf-8")) <= size:
        return text
    result = []
    # One code point past the budget is enough to see a cluster straddle the
    # cut. Avoid segmenting an arbitrarily long discarded tail.
    for cluster in _graphemes(text[: min(chars, size) + 1]):
        chars -= len(cluster)
        size -= len(cluster.encode("utf-8"))
        if chars < 0 or size < 0:
            break
        result.append(cluster)
    return "".join(result)


def safe_filename(
    name: str | None,
    *,
    max_length: int = 100,
    max_bytes: int = 255,
    replacement: str = "_",
    keep_arabic: bool = True,
) -> str:
    """Return one NFC storage component, preserving its complete final suffix.

    Discard client directories and controls; replace Windows-illegal punctuation.
    By default keep legal Unicode text (including Arabic marks and emoji);
    ``keep_arabic=False`` selects ASCII-only output. Empty and dot-only names
    become ``file``. Both limits include the suffix. If the limits cannot hold
    even a one-character base plus the extension, raise ``ValueError`` rather
    than silently changing the type suggested by the extension.
    """
    if not all(isinstance(n, int) and n > 0 for n in (max_length, max_bytes)):
        raise ValueError("Filename limits must be positive integers.")
    if any(c in _ILLEGAL or _control(c) for c in replacement) or (
        not keep_arabic and not replacement.isascii()
    ):
        raise ValueError("The replacement must contain only legal filename characters.")

    leaf = unicodedata.normalize("NFC", _leaf(name))
    cleaned = "".join(
        replacement if c in _ILLEGAL or (not keep_arabic and not c.isascii()) else c
        for c in leaf
        if not _control(c)
    )
    # Deleting a control can reunite a letter with its combining mark.
    cleaned = unicodedata.normalize("NFC", cleaned).rstrip(" .") or "file"
    base, ext = posixpath.splitext(cleaned)
    chars = max_length - len(ext)
    size = max_bytes - len(ext.encode("utf-8"))
    if min(chars, size) < 1:
        raise ValueError("Filename limits leave no room for a base and the complete extension.")
    stem = _fit(base, chars, size)
    # The cut itself can expose a device name (e.g. CONtractor -> CON).
    if _reserved(stem):
        stem = "_" + _fit(stem, chars - 1, size - 1)
    if not ext:
        stem = stem.rstrip(" .")
    # A prefix of dots alone would turn the suffix into a suffix-less dotfile.
    return (stem if stem.strip(" .") else "_") + ext


def display_filename(name: str | None) -> str:
    """Isolate the leaf's base with FSI/PDI; leave the real extension outside.

    This is plain text for display, not an HTML-safe string or a storage name.
    """
    leaf = "".join(c for c in _leaf(name) if not _control(c))
    if not leaf:
        return ""
    base, ext = posixpath.splitext(leaf)
    return FSI + base + PDI + ext
