from __future__ import annotations

from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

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


def render_cover(
    document: TimelineDocument,
    path: Path,
    meta: dict[str, Any] | None = None,
) -> Path:
    meta = meta or {}
    portrait = document.orientation.value == "PORTRAIT"
    width, height = (1080, 1920) if portrait else (1280, 720)
    image = Image.new("RGB", (width, height), (12, 14, 18))
    draw = ImageDraw.Draw(image)

    top = (11, 13, 17)
    bottom = (38, 31, 22)
    for y in range(height):
        ratio = y / max(1, height - 1)
        color = tuple(
            int(top[channel] + (bottom[channel] - top[channel]) * ratio)
            for channel in range(3)
        )
        draw.line([(0, y), (width, y)], fill=color)

    pad = 92 if portrait else 72
    accent = (240, 180, 74)
    draw.rounded_rectangle(
        [pad, pad, pad + 84, pad + 84], radius=20, fill=(240, 180, 74)
    )
    brand_font = _font(54)
    draw.text((pad + 20, pad + 6), "B", font=brand_font, fill=(20, 18, 14))
    draw.text(
        (pad + 108, pad + 14),
        "BATTLEGROUNDS STUDIO",
        font=_font(26 if not portrait else 30),
        fill=(236, 232, 222),
    )

    title_font = _font(92 if portrait else 70)
    y = 300 if portrait else 230
    for line in _wrap(draw, document.title, title_font, width - pad * 2):
        draw.text((pad, y), line, font=title_font, fill=(255, 255, 255))
        y += int(title_font.size * 1.22) if hasattr(title_font, "size") else 96

    y += 18
    draw.rectangle([pad, y, pad + 132, y + 6], fill=accent)
    y += 42

    subtitle_font = _font(36 if portrait else 32)
    if document.subtitle:
        for line in _wrap(draw, document.subtitle, subtitle_font, width - pad * 2)[:3]:
            draw.text((pad, y), line, font=subtitle_font, fill=(214, 208, 196))
            y += 50

    stats: list[str] = []
    if meta.get("hero"):
        stats.append(str(meta["hero"]))
    if meta.get("rank"):
        stats.append(f"第 {meta['rank']} 名")
    if meta.get("duration"):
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
            outline=(240, 180, 74),
            width=6,
        )
        label_font = _font(34)
        label = "最终排名" if rank else "BATTLEGROUNDS"
        label_width = draw.textlength(label, font=label_font)
        draw.text(
            (cx - label_width / 2, cy - 150),
            label,
            font=label_font,
            fill=(214, 208, 196),
        )
        if rank:
            number_font = _font(150)
            number = str(rank)
            number_width = draw.textlength(number, font=number_font)
            draw.text(
                (cx - number_width / 2, cy - 90),
                number,
                font=number_font,
                fill=(240, 180, 74),
            )
            suffix_font = _font(40)
            suffix = "名"
            suffix_width = draw.textlength(suffix, font=suffix_font)
            draw.text(
                (cx - suffix_width / 2, cy + 100),
                suffix,
                font=suffix_font,
                fill=(240, 180, 74),
            )
        else:
            mark_font = _font(140)
            mark = "B"
            mark_width = draw.textlength(mark, font=mark_font)
            draw.text(
                (cx - mark_width / 2, cy - 80),
                mark,
                font=mark_font,
                fill=(240, 180, 74),
            )

    footer_font = _font(26 if not portrait else 30)
    footer = str(meta.get("date") or "")
    draw.text(
        (pad, height - pad - 36),
        footer,
        font=footer_font,
        fill=(148, 144, 136),
    )
    if meta.get("evidence"):
        draw.text(
            (pad, height - pad - 78),
            str(meta["evidence"]),
            font=footer_font,
            fill=(148, 144, 136),
        )

    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path, format="PNG", optimize=True)
    return path
