from __future__ import annotations

from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from app.video.style import CoverSpec
from app.video.timeline import TimelineDocument

_FONT_CANDIDATES = (
    r"C:\Windows\Fonts\msyhbd.ttc",
    r"C:\Windows\Fonts\msyh.ttc",
    r"C:\Windows\Fonts\simhei.ttf",
    r"C:\Windows\Fonts\arialbd.ttf",
)


def _font(size: int) -> Any:
    for candidate in _FONT_CANDIDATES:
        if Path(candidate).is_file():
            try:
                return ImageFont.truetype(candidate, size)
            except OSError:
                continue
    return ImageFont.load_default()


def _wrap(draw: ImageDraw.ImageDraw, text: str, font: Any, width: int) -> list[str]:
    lines: list[str] = []
    current = ""
    for char in text:
        candidate = current + char
        if draw.textlength(candidate, font=font) <= width or not current:
            current = candidate
        else:
            lines.append(current)
            current = char
    if current:
        lines.append(current)
    return lines[:4]


def _rgb(value: str) -> tuple[int, int, int]:
    raw = value.lstrip("#")[-6:]
    return (int(raw[0:2], 16), int(raw[2:4], 16), int(raw[4:6], 16))


def render_cover(
    document: TimelineDocument,
    path: Path,
    meta: dict[str, Any] | None = None,
    spec: CoverSpec | None = None,
) -> Path:
    meta = meta or {}
    spec = spec or CoverSpec()
    portrait = document.orientation.value == "PORTRAIT"
    width, height = (1080, 1920) if portrait else (1280, 720)
    accent = _rgb(spec.accent_color)
    title_color = _rgb(spec.title_color)
    text_color = _rgb(spec.text_color)
    footer_color = _rgb(spec.footer_color)
    image = Image.new("RGB", (width, height), _rgb(spec.background_top))
    draw = ImageDraw.Draw(image)

    top = _rgb(spec.background_top)
    bottom = _rgb(spec.background_bottom)
    for y in range(height):
        ratio = y / max(1, height - 1)
        color = tuple(
            int(top[channel] + (bottom[channel] - top[channel]) * ratio) for channel in range(3)
        )
        draw.line([(0, y), (width, y)], fill=color)

    pad = 92 if portrait else 72
    if spec.show_brand:
        draw.rounded_rectangle([pad, pad, pad + 84, pad + 84], radius=20, fill=accent)
        brand_font = _font(54)
        draw.text((pad + 20, pad + 6), spec.brand_badge, font=brand_font, fill=(20, 18, 14))
        draw.text(
            (pad + 108, pad + 14),
            spec.brand_text,
            font=_font(26 if not portrait else 30),
            fill=title_color,
        )

    title_font = _font(92 if portrait else 70)
    title = spec.title_override.strip() or document.title
    y = 300 if portrait else 230
    for line in _wrap(draw, title, title_font, width - pad * 2):
        draw.text((pad, y), line, font=title_font, fill=title_color)
        y += int(title_font.size * 1.22) if hasattr(title_font, "size") else 96

    y += 18
    draw.rectangle([pad, y, pad + 132, y + 6], fill=accent)
    y += 42

    subtitle_font = _font(36 if portrait else 32)
    subtitle = spec.subtitle_override.strip() or document.subtitle
    if subtitle:
        for line in _wrap(draw, subtitle, subtitle_font, width - pad * 2)[:3]:
            draw.text((pad, y), line, font=subtitle_font, fill=text_color)
            y += 50

    stats: list[str] = []
    if spec.show_hero and meta.get("hero"):
        stats.append(str(meta["hero"]))
    if spec.show_rank and meta.get("rank"):
        stats.append(f"第 {meta['rank']} 名")
    if spec.show_duration and meta.get("duration"):
        stats.append(str(meta["duration"]))
    if stats:
        stat_font = _font(40 if portrait else 34)
        y += 30
        draw.text((pad, y), "   ·   ".join(stats), font=stat_font, fill=accent)

    if portrait:
        rank = meta.get("rank")
        cx = width // 2
        cy = 1180
        radius = 220
        draw.ellipse(
            [cx - radius, cy - radius, cx + radius, cy + radius],
            outline=accent,
            width=6,
        )
        label_font = _font(34)
        label = "最终排名" if rank else "BATTLEGROUNDS"
        label_width = draw.textlength(label, font=label_font)
        draw.text(
            (cx - label_width / 2, cy - 150),
            label,
            font=label_font,
            fill=text_color,
        )
        if rank:
            number_font = _font(150)
            number = str(rank)
            number_width = draw.textlength(number, font=number_font)
            draw.text(
                (cx - number_width / 2, cy - 90),
                number,
                font=number_font,
                fill=accent,
            )
            suffix_font = _font(40)
            suffix = "名"
            suffix_width = draw.textlength(suffix, font=suffix_font)
            draw.text(
                (cx - suffix_width / 2, cy + 100),
                suffix,
                font=suffix_font,
                fill=accent,
            )
        else:
            mark_font = _font(140)
            mark = "B"
            mark_width = draw.textlength(mark, font=mark_font)
            draw.text(
                (cx - mark_width / 2, cy - 80),
                mark,
                font=mark_font,
                fill=accent,
            )

    footer_font = _font(26 if not portrait else 30)
    if spec.show_date:
        footer = str(meta.get("date") or "")
        draw.text(
            (pad, height - pad - 36),
            footer,
            font=footer_font,
            fill=footer_color,
        )
    if spec.show_evidence and spec.evidence_text:
        draw.text(
            (pad, height - pad - 78),
            spec.evidence_text,
            font=footer_font,
            fill=footer_color,
        )

    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path, format="PNG", optimize=True)
    return path
