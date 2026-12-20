"""Curated desktop and companion theme catalog backed by `superqode.theming`.

Translates SuperQode's validated TUI palettes into compact, WCAG-guarded
semantic color tokens for macOS and iOS while preserving the default
`SuperQode · System` appearance.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from superqode import design_system as ds
from superqode.theming import load_theme_file, palette_tokens, readable
from superqode.theming.library import library_theme, theme_rows

_BUNDLED_THEMES_DIR = Path(__file__).resolve().parent.parent / "data" / "themes"


def _load_theme_object(theme_id: str) -> ds.Theme:
    if theme_id in ds.THEMES:
        return ds.THEMES[theme_id]
    bundled = _BUNDLED_THEMES_DIR / f"{theme_id}.json"
    if bundled.is_file():
        return load_theme_file(bundled)
    return library_theme(theme_id)


CURATED_THEME_IDS = (
    "superqode",
    "paper-light",
    "nordic-snow",
    "ayu-light",
    "sakura-light",
    "ayu-mirage",
    "saffron-cavern",
    "tokyonight",
    "nord",
    "dracula",
)

_CURATED_DESCRIPTIONS = {
    "superqode": "Default SuperQode appearance matching macOS and iOS system light or dark mode.",
    "paper-light": "Warm paper-white workspace with crisp ink typography.",
    "nordic-snow": "Cool crisp light surface inspired by Nordic palettes.",
    "ayu-light": "Clean daylight workspace with warm amber accents.",
    "sakura-light": "Soft rose-tinted light palette with high-contrast prose.",
    "ayu-mirage": "Deep slate dark workspace with warm gold highlights.",
    "saffron-cavern": "Rich charcoal dark palette with saffron accents.",
    "tokyonight": "Midnight indigo workspace with clear syntax separation.",
    "nord": "Arctic blue-gray dark surface designed for long coding sessions.",
    "dracula": "Classic high-contrast dark theme with vivid purple accents.",
}


def _hex(value: Any, fallback: str) -> str:
    raw = str(value or "").strip()
    if len(raw) == 7 and raw.startswith("#"):
        try:
            int(raw[1:], 16)
            return raw.lower()
        except ValueError:
            pass
    return fallback


def _theme_payload(theme_id: str, *, curated: bool = False) -> dict[str, Any]:
    normalized = str(theme_id or "superqode").strip().lower() or "superqode"
    if normalized in {"superqode", "system", "default"}:
        return {
            "id": "superqode",
            "name": "SuperQode · System",
            "appearance": "system",
            "curated": True,
            "description": _CURATED_DESCRIPTIONS["superqode"],
            "tokens": {
                "bg": "#000000",
                "surface": "#0b0b0c",
                "surface2": "#161618",
                "border": "#2c2c2e",
                "text": "#f5f5f7",
                "muted": "#98989d",
                "accent": "#9c6ade",
                "code_bg": "#0a0a0c",
                "diff_add_bg": "#112b1c",
                "diff_del_bg": "#331418",
            },
        }

    theme = _load_theme_object(normalized)
    tokens = palette_tokens(theme)
    appearance = "light" if getattr(theme, "appearance", "dark") == "light" else "dark"
    bg = _hex(
        tokens.get("bg") or theme.colors.bg_void, "#ffffff" if appearance == "light" else "#0d1117"
    )
    surface = _hex(tokens.get("surface") or theme.colors.bg_surface, bg)
    surface2 = _hex(tokens.get("surface2") or theme.colors.bg_elevated, surface)
    border = _hex(
        tokens.get("border") or theme.colors.border_primary,
        "#d0d7de" if appearance == "light" else "#30363d",
    )
    text = readable(
        _hex(
            tokens.get("text") or theme.colors.text_primary,
            "#111827" if appearance == "light" else "#f3f4f6",
        ),
        [bg],
        4.5,
    )
    muted = readable(
        _hex(
            tokens.get("muted") or theme.colors.text_secondary,
            "#4b5563" if appearance == "light" else "#9ca3af",
        ),
        [bg],
        4.5,
    )
    accent = readable(
        _hex(tokens.get("accent") or theme.colors.primary, "#7c1fe8"),
        [surface],
        4.5,
    )
    code_bg = _hex(tokens.get("code_bg") or getattr(theme.colors, "code_bg", ""), surface2)
    diff_add_bg = _hex(
        tokens.get("diff_added_bg") or getattr(theme.colors, "diff_add_bg", ""),
        "#e6ffec" if appearance == "light" else "#112b1c",
    )
    diff_del_bg = _hex(
        tokens.get("diff_removed_bg") or getattr(theme.colors, "diff_del_bg", ""),
        "#ffebe9" if appearance == "light" else "#331418",
    )

    display = " ".join(
        part.capitalize() for part in normalized.replace("_", "-").split("-") if part
    )
    return {
        "id": normalized,
        "name": display or normalized,
        "appearance": appearance,
        "curated": curated or normalized in CURATED_THEME_IDS,
        "description": _CURATED_DESCRIPTIONS.get(
            normalized,
            str(getattr(theme, "description", "") or f"{appearance.capitalize()} workspace theme"),
        ),
        "tokens": {
            "bg": bg,
            "surface": surface,
            "surface2": surface2,
            "border": border,
            "text": text,
            "muted": muted,
            "accent": accent,
            "code_bg": code_bg,
            "diff_add_bg": diff_add_bg,
            "diff_del_bg": diff_del_bg,
        },
    }


def list_desktop_themes(*, include_catalog: bool = False) -> dict[str, Any]:
    """Return curated themes first, optionally followed by compatible catalog themes."""
    curated: list[dict[str, Any]] = []
    seen: set[str] = set()
    for tid in CURATED_THEME_IDS:
        try:
            curated.append(_theme_payload(tid, curated=True))
            seen.add(tid)
        except Exception:
            continue

    catalog: list[dict[str, Any]] = []
    if include_catalog:
        for entry in theme_rows():
            tid = str(entry.get("name") or "").strip().lower()
            if not tid or tid in seen or tid in {"system", "auto"}:
                continue
            try:
                catalog.append(_theme_payload(tid, curated=False))
                seen.add(tid)
            except Exception:
                continue

    return {
        "default": "superqode",
        "curated": curated,
        "catalog": catalog,
    }


def resolve_desktop_theme(theme_id: str) -> dict[str, Any]:
    """Resolve one theme ID to validated semantic colors (falls back to superqode)."""
    requested = str(theme_id or "superqode").strip().lower() or "superqode"
    try:
        return _theme_payload(requested)
    except Exception:
        return _theme_payload("superqode")
