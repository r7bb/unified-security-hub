from fastapi import APIRouter, Depends

from .. import store
from ..deps import require_api_key

router = APIRouter(dependencies=[Depends(require_api_key)])


@router.get("/api/projects")
def list_projects():
    """Projects and branches that have a scan, for the console's pickers."""
    return store.list_projects()
