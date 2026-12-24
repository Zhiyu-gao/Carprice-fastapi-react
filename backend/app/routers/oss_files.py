from app.deps import get_current_user
from fastapi import APIRouter, Query, Depends

from app.storage.oss import sign_url

router = APIRouter(prefix="/files", tags=["files"], dependencies=[Depends(get_current_user)])


@router.get("/oss-url")
def get_oss_url(path: str = Query(..., description="相对 data 的路径")):
    url = sign_url(path)
    return {"url": url}
