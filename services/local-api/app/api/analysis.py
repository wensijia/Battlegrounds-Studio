from __future__ import annotations

from typing import cast

from fastapi import APIRouter

from app.api.deps import ActiveProfileDep, ContainerDep
from app.schemas.analysis import (
    AnalysisOut,
    AnalysisRequest,
    AnalysisRunOut,
    HighlightOut,
    HighlightUpdate,
    ScoringRulesOut,
    TimelineEventOut,
)
from app.services.analysis_service import AnalysisService

router = APIRouter(tags=["analysis"])


@router.get("/sessions/{session_id}/analysis", response_model=AnalysisOut)
def get_analysis(
    session_id: str, container: ContainerDep, profile: ActiveProfileDep
) -> AnalysisOut:
    game = container.sessions.get_session(profile.id, session_id)
    service: AnalysisService = container.analysis
    run = service.latest_run(profile.id, session_id)
    highlights = service.list_highlights(profile.id, session_id)
    return AnalysisOut(
        session_id=session_id,
        analysis_status=game.analysis_status,
        highlight_score=float(game.highlight_score or 0.0),
        summary=dict(game.summary_json or {}),
        run=AnalysisRunOut.model_validate(run) if run is not None else None,
        highlights=[HighlightOut.model_validate(row) for row in highlights],
    )


@router.get("/sessions/{session_id}/timeline", response_model=list[TimelineEventOut])
def get_timeline(
    session_id: str, container: ContainerDep, profile: ActiveProfileDep
) -> list[TimelineEventOut]:
    events = container.analysis.list_timeline(profile.id, session_id)
    return [TimelineEventOut.model_validate(event) for event in events]


@router.get("/sessions/{session_id}/highlights", response_model=list[HighlightOut])
def get_highlights(
    session_id: str, container: ContainerDep, profile: ActiveProfileDep
) -> list[HighlightOut]:
    return [
        HighlightOut.model_validate(row)
        for row in container.analysis.list_highlights(profile.id, session_id)
    ]


@router.post("/sessions/{session_id}/analyze", response_model=AnalysisRunOut)
def analyze_session(
    session_id: str,
    body: AnalysisRequest,
    container: ContainerDep,
    profile: ActiveProfileDep,
) -> AnalysisRunOut:
    run = container.analysis.analyze_session(
        session_id,
        trigger="MANUAL",
        force=body.force,
        profile_id=profile.id,
    )
    return AnalysisRunOut.model_validate(run)


@router.get("/analysis/runs/{run_id}", response_model=AnalysisRunOut)
def get_analysis_run(
    run_id: str, container: ContainerDep, profile: ActiveProfileDep
) -> AnalysisRunOut:
    return AnalysisRunOut.model_validate(container.analysis.get_run(profile.id, run_id))


@router.get("/analysis/rules", response_model=ScoringRulesOut)
def get_scoring_rules(container: ContainerDep) -> ScoringRulesOut:
    rules = container.analysis.rules()
    return ScoringRulesOut(
        weights=cast(dict[str, float], rules["weights"]),
        options=cast(dict[str, float], rules["options"]),
    )


@router.get("/events/{event_id}", response_model=TimelineEventOut)
def get_event(
    event_id: str, container: ContainerDep, profile: ActiveProfileDep
) -> TimelineEventOut:
    return TimelineEventOut.model_validate(container.analysis.get_event(profile.id, event_id))


@router.patch("/highlights/{highlight_id}", response_model=HighlightOut)
def update_highlight(
    highlight_id: str,
    body: HighlightUpdate,
    container: ContainerDep,
    profile: ActiveProfileDep,
) -> HighlightOut:
    row = container.analysis.update_highlight(
        profile.id,
        highlight_id,
        start_ms=body.start_ms,
        end_ms=body.end_ms,
        status=body.status,
    )
    return HighlightOut.model_validate(row)
