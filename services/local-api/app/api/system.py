from __future__ import annotations

from fastapi import APIRouter

from app.api.deps import ContainerDep
from app.schemas.config import DirectoriesOut

router = APIRouter(prefix="/system", tags=["system"])


@router.get("/directories", response_model=DirectoriesOut)
def list_directories(container: ContainerDep) -> DirectoriesOut:
    return DirectoriesOut(
        data_root=str(container.settings.data_root),
        directories=container.system.directories(),
    )
