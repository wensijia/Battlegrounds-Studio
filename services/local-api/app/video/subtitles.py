from __future__ import annotations

from pathlib import Path

from app.video.timeline import TimelineDocument


def _ass_time(ms: int) -> str:
    total_centis = max(0, int(ms)) // 10
    hours, rest = divmod(total_centis, 360000)
    minutes, rest = divmod(rest, 6000)
    seconds, centis = divmod(rest, 100)
    return f"{hours}:{minutes:02d}:{seconds:02d}.{centis:02d}"


def _escape(text: str) -> str:
    # Braces would start ASS override blocks; newlines become explicit breaks.
    return (
        text.replace("\\", "＼")
        .replace("{", "｛")
        .replace("}", "｝")
        .replace("\r", " ")
        .replace("\n", " ")
        .strip()
    )


def write_ass(document: TimelineDocument, path: Path) -> Path:
    title_size = 74 if document.orientation.value == "PORTRAIT" else 58
    body_size = 52 if document.orientation.value == "PORTRAIT" else 42
    header_lines = [
        "[Script Info]",
        "ScriptType: v4.00+",
        f"PlayResX: {document.width}",
        f"PlayResY: {document.height}",
        "WrapStyle: 2",
        "ScaledBorderAndShadow: yes",
        "YCbCr Matrix: TV.709",
        "",
        "[V4+ Styles]",
        (
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
            "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, "
            "ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
            "Alignment, MarginL, MarginR, MarginV, Encoding"
        ),
        (
            f"Style: Title,Microsoft YaHei,{title_size},&H00FFFFFF,&H00FFFFFF,"
            "&H00101010,&H80000000,-1,0,0,0,100,100,0,0,1,3,1,8,80,80,90,1"
        ),
        (
            f"Style: Event,Microsoft YaHei,{body_size},&H00FFFFFF,&H00FFFFFF,"
            "&H00101010,&H80000000,0,0,0,0,100,100,0,0,1,2,1,2,90,90,80,1"
        ),
        "",
        "[Events]",
        (
            "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, "
            "Effect, Text"
        ),
    ]
    header = "\n".join(header_lines) + "\n"
    lines: list[str] = []
    for cue in document.subtitles:
        text = _escape(cue.text)
        if not text:
            continue
        lines.append(
            f"Dialogue: 0,{_ass_time(cue.start_ms)},{_ass_time(cue.end_ms)},"
            f"{cue.style},,0,0,0,,{text}"
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(header + "\n".join(lines) + "\n", encoding="utf-8-sig")
    return path
