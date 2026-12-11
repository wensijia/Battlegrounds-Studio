from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any

from app.domain.enums import RenderOrientation, VideoTaskType
from app.video.timeline import (
    ORIENTATION_SIZE,
    ClipSpec,
    SourceSpec,
    SubtitleCue,
    TimelineDocument,
)

if TYPE_CHECKING:
    from app.models.game import GameEvent, GameSession, Recording
    from app.models.video import Highlight


def _clip_range(start_ms: int, end_ms: int, duration_ms: int) -> tuple[int, int]:
    start = max(0, min(start_ms, max(0, duration_ms - 1000)))
    end = max(start + 1000, min(end_ms, duration_ms))
    return start, end


def _event_text(event: GameEvent) -> str | None:
    payload = event.payload_json or {}
    event_type = event.event_type
    if event_type == "GAME_STARTED":
        return "对局开始"
    if event_type == "COMBAT_STARTED":
        turn = payload.get("turn")
        return f"战斗开始 · 第 {turn} 回合" if turn else "战斗开始"
    if event_type == "COMBAT_ENDED":
        return "战斗结束"
    if event_type == "HERO_DAMAGED":
        damage = payload.get("delta") or payload.get("damage")
        return f"英雄受到 {damage} 点伤害" if damage else "英雄受到伤害"
    if event_type == "TRIPLE_CREATED":
        name = payload.get("hero_name")
        return f"三连！{name}" if name else "三连！"
    if event_type == "REWARD_CANDIDATES_SHOWN":
        return "奖励候选出现 · 最终选择未知"
    if event_type == "COMBAT_DAMAGE_SUMMARY":
        health = payload.get("local_hero_health_delta")
        armor = payload.get("local_hero_armor_delta")
        parts = []
        if health is not None:
            parts.append(f"生命 {int(health):+d}")
        if armor is not None:
            parts.append(f"护甲 {int(armor):+d}")
        detail = " / ".join(parts) if parts else "采样不足"
        return f"战斗伤害：{detail} · 结果暂无法确认"
    if event_type == "GAME_ENDED":
        rank = payload.get("rank")
        return f"对局结束 · 第 {rank} 名" if rank else "对局结束"
    return None


def _cues(
    events: list[GameEvent],
    *,
    clip_start: int,
    clip_end: int,
    offset_ms: int,
) -> list[SubtitleCue]:
    cues: list[SubtitleCue] = []
    for event in events:
        if not (clip_start <= event.event_time.timestamp() * 1000 <= clip_end):
            continue
        if not event.is_key:
            continue
        text = _event_text(event)
        if not text:
            continue
        relative = max(0, int(event.event_time.timestamp() * 1000) - offset_ms)
        start = min(relative, max(0, clip_end - clip_start - 900))
        cue = SubtitleCue(
            start_ms=start,
            end_ms=min(start + 2800, clip_end - clip_start),
            text=text,
            style="Event",
        )
        if cue.end_ms - cue.start_ms >= 400:
            cues.append(cue)
        if len(cues) >= 60:
            break
    return cues


def build_timeline(
    *,
    session: GameSession,
    recording: Recording,
    events: list[GameEvent],
    source: SourceSpec,
    task_type: VideoTaskType,
    orientation: RenderOrientation,
    highlight: Highlight | None = None,
) -> TimelineDocument:
    width, height = ORIENTATION_SIZE[orientation]
    duration = max(1000, source.duration_ms)
    title_hero = session.hero_name or session.hero_id or "酒馆战棋"
    if task_type == VideoTaskType.SHORT and highlight is not None:
        start, end = _clip_range(highlight.start_ms, highlight.end_ms, duration)
        title = highlight.title or "精彩时刻"
        subtitle = f"{title_hero} · {highlight.reason or '高光片段'}"
        template = VideoTaskType.SHORT
    else:
        start, end = 0, duration
        rank = f" · 第 {session.result_rank} 名" if session.result_rank else ""
        title = f"完整对局 · {title_hero}{rank}"
        subtitle = (session.started_at or datetime.now()).strftime("%Y-%m-%d %H:%M")
        template = VideoTaskType.FULL_MATCH

    clip_ms = end - start
    started = session.started_at or recording.started_at or datetime.now()
    event_time_ms = int(started.timestamp() * 1000)
    offset = event_time_ms + start
    cues = [
        SubtitleCue(
            start_ms=300,
            end_ms=min(max(2800, int(clip_ms * 0.16)), 5200),
            text=title,
            style="Title",
        )
    ]
    cues.extend(
        _cues(
            events,
            clip_start=event_time_ms + start,
            clip_end=event_time_ms + end,
            offset_ms=offset,
        )
    )
    cues.sort(key=lambda cue: cue.start_ms)
    return TimelineDocument(
        session_id=session.id,
        profile_id=session.profile_id,
        template=template,
        orientation=orientation,
        width=width,
        height=height,
        fps=60,
        source=source,
        clips=[ClipSpec(start_ms=start, end_ms=end, label=template.value)],
        subtitles=cues,
        title=title,
        subtitle=subtitle,
        created_at=datetime.now().astimezone(),
    )


def cover_meta(session: GameSession, duration_ms: int) -> dict[str, Any]:
    rank = session.result_rank
    minutes, seconds = divmod(max(0, duration_ms) // 1000, 60)
    return {
        "hero": session.hero_name or session.hero_id,
        "rank": rank,
        "duration": f"{minutes} 分 {seconds:02d} 秒",
        "date": (session.started_at or datetime.now()).strftime("%Y-%m-%d"),
        "evidence": "由 Power.log 与本地录像生成 · 事件证据分级",
    }
