from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from pydantic import ValidationError as PydanticValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.core.errors import NotFoundError, ValidationError
from app.models.video import VideoTemplate
from app.video.style import (
    AUDIO_SUFFIXES,
    IMAGE_SUFFIXES,
    VIDEO_SUFFIXES,
    ReplayTemplate,
    TemplateRegistry,
    resolve_media_path,
)


@dataclass(frozen=True, slots=True)
class ResolvedTemplate:
    template: ReplayTemplate
    is_override: bool


class TemplateService:
    """Built-in templates on disk, with validated per-profile overrides."""

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        registry: TemplateRegistry | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._registry = registry or TemplateRegistry()

    # ------------------------------------------------------------------ queries
    def _override(self, profile_id: str, template_id: str) -> VideoTemplate | None:
        with self._session_factory() as db:
            row = db.scalars(
                select(VideoTemplate).where(
                    VideoTemplate.profile_id == profile_id,
                    VideoTemplate.template_id == template_id,
                )
            ).first()
            if row is not None:
                db.expunge(row)
            return row

    def _overrides(self, profile_id: str) -> dict[str, VideoTemplate]:
        with self._session_factory() as db:
            rows = list(
                db.scalars(
                    select(VideoTemplate).where(VideoTemplate.profile_id == profile_id)
                ).all()
            )
            for row in rows:
                db.expunge(row)
        return {row.template_id: row for row in rows}

    def list(self, profile_id: str) -> list[dict[str, Any]]:
        overrides = self._overrides(profile_id)
        items: list[dict[str, Any]] = []
        seen: set[str] = set()
        for template in self._registry.list():
            seen.add(template.id)
            override = overrides.get(template.id)
            if override is not None:
                items.append(
                    {
                        **override_template_summary(override, builtin=True),
                        "is_override": True,
                    }
                )
            else:
                items.append({**template.summary(), "builtin": True, "is_override": False})
        for template_id, row in overrides.items():
            if template_id in seen:
                continue
            items.append(
                {
                    **override_template_summary(row, builtin=False),
                    "is_override": True,
                }
            )
        items.sort(key=lambda item: str(item.get("name") or ""))
        return items

    def get(self, profile_id: str, template_id: str) -> ResolvedTemplate:
        row = self._override(profile_id, template_id)
        if row is not None:
            try:
                template = ReplayTemplate.model_validate(row.config_json)
            except PydanticValidationError as exc:
                raise ValidationError(
                    f"档案内模板 {template_id} 校验失败: {exc.error_count()} 处错误",
                    code="TEMPLATE_INVALID",
                ) from exc
            return ResolvedTemplate(template=template, is_override=True)
        try:
            return ResolvedTemplate(
                template=self._registry.load(template_id), is_override=False
            )
        except (FileNotFoundError, ValueError) as exc:
            raise NotFoundError(
                f"未知模板: {template_id}", code="TEMPLATE_NOT_FOUND"
            ) from exc

    # ------------------------------------------------------------------ actions
    def save(self, profile_id: str, template_id: str, payload: dict[str, Any]) -> ResolvedTemplate:
        try:
            template = ReplayTemplate.model_validate(payload)
        except PydanticValidationError as exc:
            errors: list[dict[str, Any]] = [dict(error) for error in exc.errors()]
            first = errors[0] if errors else {}
            location = ".".join(str(part) for part in first.get("loc", ()))
            raise ValidationError(
                f"模板校验失败: {location or 'root'} {first.get('msg', '')}".strip(),
                code="TEMPLATE_INVALID",
            ) from exc
        if template.id != template_id:
            raise ValidationError(
                "模板 id 与请求路径不一致", code="TEMPLATE_ID_MISMATCH"
            )
        self._validate_media(template)
        with self._session_factory() as db:
            row = db.scalars(
                select(VideoTemplate).where(
                    VideoTemplate.profile_id == profile_id,
                    VideoTemplate.template_id == template_id,
                )
            ).first()
            if row is None:
                row = VideoTemplate(
                    profile_id=profile_id,
                    template_id=template_id,
                    name=template.name,
                    version=template.version,
                    config_json=template.model_dump(mode="json"),
                )
                db.add(row)
            else:
                row.name = template.name
                row.version = template.version
                row.config_json = template.model_dump(mode="json")
            try:
                db.commit()
            except IntegrityError:
                db.rollback()
                raise ValidationError(
                    "模板保存冲突，请重试", code="TEMPLATE_CONFLICT"
                ) from None
        return ResolvedTemplate(template=template, is_override=True)

    def delete_override(self, profile_id: str, template_id: str) -> bool:
        """Drop a per-profile override for ``template_id``.

        Returns ``True`` when a built-in template with the same id remains on
        disk (the profile simply falls back to it), ``False`` when the custom
        template ceased to exist.
        """
        with self._session_factory() as db:
            row = db.scalars(
                select(VideoTemplate).where(
                    VideoTemplate.profile_id == profile_id,
                    VideoTemplate.template_id == template_id,
                )
            ).first()
            if row is None:
                raise NotFoundError(
                    f"没有模板 {template_id} 的档案级配置",
                    code="TEMPLATE_OVERRIDE_NOT_FOUND",
                )
            db.delete(row)
            db.commit()
        return self._registry.has(template_id)

    @staticmethod
    def _validate_media(template: ReplayTemplate) -> None:
        for track in template.audio.tracks:
            if not track.enabled or not track.path:
                continue
            try:
                resolve_media_path(track.path, AUDIO_SUFFIXES)
            except ValueError as exc:
                raise ValidationError(
                    f"音轨 {track.id}: {exc}", code="AUDIO_TRACK_MISSING"
                ) from exc
        if (
            template.outro.active
            and template.outro.mode in {"image", "video"}
            and template.outro.asset_path
        ):
            suffixes = IMAGE_SUFFIXES if template.outro.mode == "image" else VIDEO_SUFFIXES
            try:
                resolve_media_path(template.outro.asset_path, suffixes)
            except ValueError as exc:
                raise ValidationError(
                    f"片尾素材: {exc}", code="OUTRO_ASSET_MISSING"
                ) from exc
        if template.opening.brand_image:
            try:
                resolve_media_path(template.opening.brand_image, IMAGE_SUFFIXES)
            except ValueError as exc:
                raise ValidationError(
                    f"品牌图片: {exc}", code="BRAND_IMAGE_MISSING"
                ) from exc


def override_template_summary(row: VideoTemplate, builtin: bool) -> dict[str, Any]:
    try:
        template = ReplayTemplate.model_validate(row.config_json)
    except PydanticValidationError:
        return {
            "id": row.template_id,
            "name": row.name,
            "version": row.version,
            "description": "档案内模板校验失败",
            "opening_ms": 0,
            "interaction_ms": 0,
            "outro_ms": 0,
            "target_lufs": 0.0,
            "true_peak_db": 0.0,
            "fps": 30,
            "encoder": "auto",
            "builtin": builtin,
        }
    return {**template.summary(), "builtin": builtin}
