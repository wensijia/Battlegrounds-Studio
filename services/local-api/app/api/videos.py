from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Query
from fastapi.responses import FileResponse

from app.analysis.speed_plan import PlaybackPlan
from app.api.deps import ActiveProfileDep, ContainerDep
from app.core.errors import NotFoundError
from app.schemas.video import (
    PlaybackPlanGenerate,
    PlaybackPlanOut,
    PlaybackPlanSave,
    VideoAssetDeleteResult,
    VideoAssetOut,
    VideoTaskCreate,
    VideoTaskList,
    VideoTaskOut,
    VideoTemplateDeleteResult,
    VideoTemplateDetail,
    VideoTemplateSummary,
)
from app.video.style import FULL_REPLAY_TEMPLATE_ID, ReplayTemplate

router = APIRouter(tags=["videos"])


def _playback_out(plan: PlaybackPlan, *, stale: bool) -> PlaybackPlanOut:
    payload = plan.model_dump(mode="json")
    payload["stale"] = stale
    return PlaybackPlanOut.model_validate(payload)


@router.get("/videos/templates", response_model=list[VideoTemplateSummary])
def list_video_templates(
    container: ContainerDep, profile: ActiveProfileDep
) -> list[VideoTemplateSummary]:
    return [
        VideoTemplateSummary.model_validate(item)
        for item in container.templates.list(profile.id)
    ]


@router.get("/videos/templates/{template_id}", response_model=VideoTemplateDetail)
def get_video_template(
    template_id: str, container: ContainerDep, profile: ActiveProfileDep
) -> VideoTemplateDetail:
    resolved = container.templates.get(profile.id, template_id)
    return VideoTemplateDetail(
        template=resolved.template, is_override=resolved.is_override
    )


@router.put("/videos/templates/{template_id}", response_model=VideoTemplateDetail)
def save_video_template(
    template_id: str,
    payload: ReplayTemplate,
    container: ContainerDep,
    profile: ActiveProfileDep,
) -> VideoTemplateDetail:
    resolved = container.templates.save(
        profile.id, template_id, payload.model_dump(mode="json")
    )
    return VideoTemplateDetail(
        template=resolved.template, is_override=resolved.is_override
    )


@router.delete(
    "/videos/templates/{template_id}", response_model=VideoTemplateDeleteResult
)
def delete_video_template(
    template_id: str, container: ContainerDep, profile: ActiveProfileDep
) -> VideoTemplateDeleteResult:
    reverted = container.templates.delete_override(profile.id, template_id)
    return VideoTemplateDeleteResult(
        message=(
            "Template override removed; built-in template restored"
            if reverted
            else "Custom template deleted"
        ),
        reverted_to_builtin=reverted,
    )


@router.get(
    "/sessions/{session_id}/playback-plan", response_model=PlaybackPlanOut
)
def get_playback_plan(
    session_id: str,
    container: ContainerDep,
    profile: ActiveProfileDep,
    template_id: str = FULL_REPLAY_TEMPLATE_ID,
) -> PlaybackPlanOut:
    plan, stale = container.plans.get(profile.id, session_id, template_id)
    return _playback_out(plan, stale=stale)


@router.post(
    "/sessions/{session_id}/playback-plan", response_model=PlaybackPlanOut
)
def generate_playback_plan(
    session_id: str,
    payload: PlaybackPlanGenerate,
    container: ContainerDep,
    profile: ActiveProfileDep,
) -> PlaybackPlanOut:
    plan, _stale = container.plans.generate(
        profile.id, session_id, payload.template_id
    )
    return _playback_out(plan, stale=False)


@router.put(
    "/sessions/{session_id}/playback-plan", response_model=PlaybackPlanOut
)
def save_playback_plan(
    session_id: str,
    payload: PlaybackPlanSave,
    container: ContainerDep,
    profile: ActiveProfileDep,
) -> PlaybackPlanOut:
    plan, _stale = container.plans.save_manual(
        profile.id,
        session_id,
        payload.template_id,
        [segment.model_dump() for segment in payload.segments],
    )
    return _playback_out(plan, stale=False)


@router.post("/videos/tasks", response_model=VideoTaskOut, status_code=201)
def create_video_task(
    payload: VideoTaskCreate,
    container: ContainerDep,
    profile: ActiveProfileDep,
) -> VideoTaskOut:
    task = container.videos.create_task(
        profile_id=profile.id,
        session_id=payload.session_id,
        task_type=payload.task_type,
        orientation=payload.orientation,
        template_id=payload.template_id,
        highlight_id=payload.highlight_id,
        bgm_paths=payload.bgm_paths,
        force=payload.force,
        time_splice=payload.time_splice,
    )
    return VideoTaskOut.model_validate(task)


@router.get("/videos/tasks", response_model=VideoTaskList)
def list_video_tasks(
    container: ContainerDep,
    profile: ActiveProfileDep,
    session_id: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
) -> VideoTaskList:
    tasks = container.videos.list_tasks(profile.id, session_id=session_id, limit=limit)
    return VideoTaskList(
        items=[VideoTaskOut.model_validate(task) for task in tasks],
        total=len(tasks),
    )


@router.get("/videos/tasks/{task_id}", response_model=VideoTaskOut)
def get_video_task(
    task_id: str, container: ContainerDep, profile: ActiveProfileDep
) -> VideoTaskOut:
    return VideoTaskOut.model_validate(container.videos.get_task(profile.id, task_id))


@router.post("/videos/tasks/{task_id}/retry", response_model=VideoTaskOut)
def retry_video_task(
    task_id: str, container: ContainerDep, profile: ActiveProfileDep
) -> VideoTaskOut:
    return VideoTaskOut.model_validate(
        container.videos.retry_task(profile.id, task_id)
    )


@router.post("/videos/tasks/{task_id}/cancel", response_model=VideoTaskOut)
def cancel_video_task(
    task_id: str, container: ContainerDep, profile: ActiveProfileDep
) -> VideoTaskOut:
    return VideoTaskOut.model_validate(
        container.videos.cancel_task(profile.id, task_id)
    )


@router.get("/videos/assets", response_model=list[VideoAssetOut])
def list_video_assets(
    container: ContainerDep,
    profile: ActiveProfileDep,
    session_id: str | None = None,
    limit: int = Query(default=100, ge=1, le=300),
) -> list[VideoAssetOut]:
    return [
        VideoAssetOut.model_validate(asset)
        for asset in container.videos.list_assets(
            profile.id, session_id=session_id, limit=limit
        )
    ]


@router.get("/videos/assets/{asset_id}", response_model=VideoAssetOut)
def get_video_asset(
    asset_id: str, container: ContainerDep, profile: ActiveProfileDep
) -> VideoAssetOut:
    return VideoAssetOut.model_validate(
        container.videos.get_asset(profile.id, asset_id)
    )


@router.delete(
    "/videos/assets/{asset_id}", response_model=VideoAssetDeleteResult
)
def delete_video_asset(
    asset_id: str,
    container: ContainerDep,
    profile: ActiveProfileDep,
    delete_files: bool = Query(default=False),
) -> VideoAssetDeleteResult:
    files_deleted, file_errors = container.videos.delete_asset(
        profile.id, asset_id, delete_files=delete_files
    )
    return VideoAssetDeleteResult(
        message="Video asset deleted",
        files_deleted=files_deleted,
        file_errors=file_errors,
    )


@router.get("/videos/assets/{asset_id}/file")
def video_asset_file(
    asset_id: str, container: ContainerDep, profile: ActiveProfileDep
) -> FileResponse:
    asset = container.videos.get_asset(profile.id, asset_id)
    path = Path(asset.file_path)
    if not path.is_file():
        raise NotFoundError("Video file is missing", code="VIDEO_FILE_MISSING")
    return FileResponse(path, media_type="video/mp4", filename=path.name)


@router.get("/videos/assets/{asset_id}/cover")
def video_asset_cover(
    asset_id: str, container: ContainerDep, profile: ActiveProfileDep
) -> FileResponse:
    asset = container.videos.get_asset(profile.id, asset_id)
    if not asset.cover_path:
        raise NotFoundError("Cover is missing", code="COVER_MISSING")
    path = Path(asset.cover_path)
    if not path.is_file():
        raise NotFoundError("Cover is missing", code="COVER_MISSING")
    return FileResponse(path, media_type="image/png", filename=path.name)
