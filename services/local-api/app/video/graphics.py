"""Pillow-based card and overlay rendering for the full-replay template.

These helpers only draw user-authored text and project-owned brand marks. No
third-party artwork is bundled with the application.
"""

from __future__ import annotations

import contextlib
import subprocess
from pathlib import Path
from typing import TYPE_CHECKING, Any

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from app.core.tooling import resolve_tool

if TYPE_CHECKING:
    from app.video.style import HudSpec, TextLine, TextStyle


_FONT_FILES = (
    r"C:\Windows\Fonts\msyhbd.ttc",
    r"C:\Windows\Fonts\msyh.ttc",
    r"C:\Windows\Fonts\simhei.ttf",
    r"C:\Windows\Fonts\arialbd.ttf",
    r"C:\Windows\Fonts\arial.ttf",
)
_FONT_ALIASES: dict[str, tuple[str, ...]] = {
    "microsoft yahei": (
        r"C:\Windows\Fonts\msyh.ttc",
        r"C:\Windows\Fonts\msyhbd.ttc",
    ),
    "microsoft yahei bold": (r"C:\Windows\Fonts\msyhbd.ttc",),
    "simhei": (r"C:\Windows\Fonts\simhei.ttf",),
}


def load_font(family: str, size: int, bold: bool = False) -> Any:
    candidates: list[str] = []
    alias = (family or "").strip().lower()
    if alias in _FONT_ALIASES:
        candidates.extend(_FONT_ALIASES[alias])
    if Path(family).is_file():
        candidates.insert(0, family)
    if bold:
        candidates.extend(_FONT_FILES[:2])
    candidates.extend(_FONT_FILES)
    for candidate in dict.fromkeys(candidates):
        if Path(candidate).is_file():
            with contextlib.suppress(OSError):
                return ImageFont.truetype(candidate, size)
    return ImageFont.load_default(size)


def _rgba(hex_color: str, alpha: float = 1.0) -> tuple[int, int, int, int]:
    value = hex_color.lstrip("#")
    if len(value) == 8:
        a = int(value[0:2], 16)
        r, g, b = (int(value[index : index + 2], 16) for index in (2, 4, 6))
        return (r, g, b, int(round(a * alpha)))
    r, g, b = (int(value[index : index + 2], 16) for index in (0, 2, 4))
    return (r, g, b, int(round(255 * alpha)))


def _wrap(draw: ImageDraw.ImageDraw, text: str, font: Any, max_width: float) -> list[str]:
    lines: list[str] = []
    current = ""
    for char in text:
        candidate = current + char
        if not current or draw.textlength(candidate, font=font) <= max_width:
            current = candidate
        else:
            lines.append(current)
            current = char
    if current:
        lines.append(current)
    return lines[:4]


def _line_width(
    draw: ImageDraw.ImageDraw, text: str, font: Any, letter_spacing: int
) -> float:
    if not text:
        return 0.0
    width = sum(draw.textlength(char, font=font) for char in text)
    return width + letter_spacing * (len(text) - 1)


def _draw_spaced(
    draw: ImageDraw.ImageDraw,
    xy: tuple[float, float],
    text: str,
    font: Any,
    fill: tuple[int, int, int, int],
    stroke_width: int,
    stroke_fill: tuple[int, int, int, int],
    letter_spacing: int,
) -> None:
    x, y = xy
    for char in text:
        draw.text(
            (x, y),
            char,
            font=font,
            fill=fill,
            stroke_width=stroke_width,
            stroke_fill=stroke_fill,
        )
        x += draw.textlength(char, font=font) + letter_spacing


def render_text_overlay(
    lines: list[TextLine],
    width: int,
    height: int,
    *,
    block_offset_y: int = 0,
    brand: Path | None = None,
    brand_position: str = "bottom-right",
    brand_width: int = 168,
    brand_opacity: float = 0.9,
    out: Path,
) -> Path:
    canvas = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)

    rendered: list[tuple[Any, str, TextStyle, float]] = []
    margin_x = width * 0.06
    for line in lines:
        font = load_font(line.font, line.size, line.bold)
        for segment in _wrap(draw, line.text, font, width - margin_x * 2):
            segment_width = _line_width(draw, segment, font, line.letter_spacing)
            rendered.append((font, segment, line, segment_width))

    heights: list[float] = []
    for font, _text, _style, _segment_width in rendered:
        bbox = font.getbbox("国Ag")
        heights.append(float(bbox[3] - bbox[1]))
    block_height = sum(heights)
    if len(rendered) > 1:
        block_height += sum(line.line_spacing for _f, _t, line, _w in rendered[:-1])
    top = (height - block_height) / 2 + block_offset_y
    top = max(margin_x, min(top, height - block_height - margin_x))

    y = top
    for index, (font, text, style, segment_width) in enumerate(rendered):
        if style.align == "left":
            x = margin_x
        elif style.align == "right":
            x = width - margin_x - segment_width
        else:
            x = (width - segment_width) / 2
        stroke = style.outline
        if style.shadow > 0:
            _draw_spaced(
                draw,
                (x + style.shadow, y + style.shadow),
                text,
                font,
                _rgba(style.shadow_color, style.opacity),
                stroke,
                _rgba(style.shadow_color, style.opacity),
                style.letter_spacing,
            )
        _draw_spaced(
            draw,
            (x, y),
            text,
            font,
            _rgba(style.color, style.opacity),
            stroke,
            _rgba(style.outline_color, style.opacity),
            style.letter_spacing,
        )
        y += heights[index] + (style.line_spacing if index < len(rendered) - 1 else 0)

    if brand is not None and brand.is_file():
        with contextlib.suppress(OSError):
            logo = Image.open(brand).convert("RGBA")
            ratio = brand_width / max(1, logo.width)
            logo = logo.resize(
                (brand_width, max(1, int(logo.height * ratio))), Image.Resampling.LANCZOS
            )
            if brand_opacity < 1.0:
                alpha = logo.getchannel("A").point(
                    lambda value: int(value * brand_opacity)
                )
                logo.putalpha(alpha)
            inset = max(24, int(width * 0.04))
            position_x = (
                inset if "left" in brand_position else width - inset - logo.width
            )
            position_y = (
                inset if "top" in brand_position else height - inset - logo.height
            )
            canvas.alpha_composite(logo, (position_x, position_y))

    out.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out, format="PNG", optimize=True)
    return out


def _cover(image: Image.Image, width: int, height: int) -> Image.Image:
    ratio = max(width / image.width, height / image.height)
    resized = image.resize(
        (max(1, int(image.width * ratio)), max(1, int(image.height * ratio))),
        Image.Resampling.LANCZOS,
    )
    left = (resized.width - width) // 2
    top = (resized.height - height) // 2
    return resized.crop((left, top, left + width, top + height))


def render_background(
    frame: Path | None,
    width: int,
    height: int,
    *,
    dim: float,
    blur: float,
    color: str,
    out: Path,
) -> Path:
    if frame is not None and frame.is_file():
        with contextlib.suppress(OSError):
            with Image.open(frame) as source:
                background = _cover(source.convert("RGB"), width, height)
            if blur > 0:
                background = background.filter(ImageFilter.GaussianBlur(radius=blur))
            canvas = background.convert("RGBA")
    else:
        canvas = Image.new("RGBA", (width, height), _rgba(color))
    if dim > 0:
        overlay = Image.new("RGBA", (width, height), (0, 0, 0, int(round(dim * 255))))
        canvas.alpha_composite(overlay)
    out.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(out, format="PNG", optimize=True)
    return out


def render_gradient(width: int, height: int, out: Path) -> Path:
    """Project-owned brand gradient used for generated end cards."""
    top = (11, 13, 17)
    bottom = (34, 24, 30)
    image = Image.new("RGB", (width, height))
    draw = ImageDraw.Draw(image)
    for y in range(height):
        ratio = y / max(1, height - 1)
        draw.line(
            [(0, y), (width, y)],
            fill=tuple(
                int(top[channel] + (bottom[channel] - top[channel]) * ratio)
                for channel in range(3)
            ),
        )
    out.parent.mkdir(parents=True, exist_ok=True)
    image.save(out, format="PNG", optimize=True)
    return out


def combine_layers(bottom: Path, top: Path, out: Path) -> Path:
    with Image.open(bottom) as base, Image.open(top) as overlay:
        canvas = base.convert("RGBA")
        layer = overlay.convert("RGBA")
        if layer.size != canvas.size:
            layer = layer.resize(canvas.size, Image.Resampling.LANCZOS)
        canvas.alpha_composite(layer)
    out.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(out, format="PNG", optimize=True)
    return out


def render_hud(
    width: int,
    height: int,
    spec: HudSpec,
    lines: list[str],
    *,
    out: Path,
) -> Path:
    canvas = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)
    font = load_font(spec.font, spec.size, bold=False)
    margin = spec.margin_px
    line_height = int(spec.size * 1.45)
    total_height = line_height * max(1, len(lines))
    top = margin if "top" in spec.position else height - margin - total_height
    y = max(0, top)
    for text in lines:
        text_width = draw.textlength(text, font=font)
        x = margin if "left" in spec.position else width - margin - text_width
        draw.text(
            (x, y),
            text,
            font=font,
            fill=_rgba(spec.color, spec.opacity),
            stroke_width=spec.outline,
            stroke_fill=_rgba("#000000", spec.opacity),
        )
        y += line_height
    out.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out, format="PNG", optimize=True)
    return out


def extract_frame(
    source: Path, at_ms: int, out: Path, timeout_seconds: float = 60.0
) -> Path | None:
    """Extract a single frame; returns ``None`` when the source cannot be read."""
    ffmpeg = resolve_tool("ffmpeg")
    if ffmpeg is None or not source.is_file():
        return None
    out.parent.mkdir(parents=True, exist_ok=True)
    command = [
        ffmpeg,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-ss",
        f"{max(0, at_ms) / 1000:.3f}",
        "-i",
        str(source),
        "-frames:v",
        "1",
        "-q:v",
        "2",
        str(out),
    ]
    try:
        completed = subprocess.run(
            command, capture_output=True, text=True, timeout=timeout_seconds, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if completed.returncode != 0 or not out.is_file():
        return None
    return out
