from typing import Any, Literal

from app.deps import get_current_user
from app.services.cookie_health_service import get_cookie_health, get_recent_cookie_health
from app.services.cookie_pool_service import get_cookie_pool_stats
from app.services.crawl_task_service import (
    cancel_task,
    delete_task,
    get_task,
    list_tasks,
    read_task_log,
    start_task,
)
from app.services.dongchedi_login_service import (
    LoginFlowError,
    cancel_dongchedi_login,
    import_cookie_file,
    start_dongchedi_login,
    submit_dongchedi_captcha,
    verify_dongchedi_login,
)
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

router = APIRouter(prefix="/crawl-tasks", tags=["crawl"], dependencies=[Depends(get_current_user)])


class StartTaskIn(BaseModel):
    city_code: str = Field(..., description="例如 110000")
    city_name: str = Field(..., description="例如 北京")
    start_page: int = 1
    end_page: int = 1
    write_local_db: bool = True
    write_cloud_db: bool = False
    headless: bool = True
    use_cookie_pool: bool = True
    cookie_pool_dir: str | None = None
    use_cookie_json: bool = False
    cookie_json_path: str | None = None


class DongchediLoginStartIn(BaseModel):
    phone: str = Field(..., min_length=11, max_length=11)


class DongchediLoginVerifyIn(BaseModel):
    session_id: str = Field(..., min_length=1, max_length=64)
    code: str = Field(..., min_length=4, max_length=6)


class DongchediLoginCancelIn(BaseModel):
    session_id: str = Field(..., min_length=1, max_length=64)


class DongchediLoginCaptchaIn(BaseModel):
    session_id: str = Field(..., min_length=1, max_length=64)
    action: Literal["drag", "refresh"] = "drag"
    distance: float = Field(default=0, ge=0, le=400)


class CookieImportIn(BaseModel):
    content: str | list[Any] | dict[str, Any]


@router.get("")
def list_crawl_tasks():
    return list_tasks()


@router.post("/start")
def start_crawl_task(payload: StartTaskIn):
    if payload.start_page < 1 or payload.end_page < payload.start_page:
        raise HTTPException(status_code=400, detail="页码范围不合法")
    if not payload.write_local_db and not payload.write_cloud_db:
        raise HTTPException(status_code=400, detail="至少选择一个数据库写入目标")
    if payload.use_cookie_pool:
        health = get_recent_cookie_health(payload.cookie_pool_dir, max_age_seconds=60.0)
        if health.get("valid_count", 0) < 1:
            raise HTTPException(
                status_code=400,
                detail=str(
                    health.get("message")
                    or "没有可用的懂车帝登录 Cookie，请先在页面登录懂车帝"
                ),
            )
    return start_task(
        city_code=payload.city_code,
        city_name=payload.city_name,
        start_page=payload.start_page,
        end_page=payload.end_page,
        write_local_db=payload.write_local_db,
        write_cloud_db=payload.write_cloud_db,
        headless=payload.headless,
        use_cookie_pool=payload.use_cookie_pool,
        cookie_pool_dir=payload.cookie_pool_dir,
        use_cookie_json=payload.use_cookie_json,
        cookie_json_path=payload.cookie_json_path,
    )


@router.get("/cookie-pool/status")
def get_cookie_pool_status(cookie_pool_dir: str | None = Query(default=None)):
    return get_cookie_pool_stats(cookie_pool_dir)


@router.get("/cookie-pool/health")
def get_cookie_pool_health(
    cookie_pool_dir: str | None = Query(default=None),
    probe: bool = Query(default=True),
):
    return get_cookie_health(probe=probe, pool_dir=cookie_pool_dir)


@router.post("/dongchedi-login/start")
def start_dongchedi_login_flow(payload: DongchediLoginStartIn):
    try:
        return start_dongchedi_login(payload.phone)
    except LoginFlowError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/dongchedi-login/verify")
def verify_dongchedi_login_flow(payload: DongchediLoginVerifyIn):
    try:
        return verify_dongchedi_login(payload.session_id, payload.code)
    except LoginFlowError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/dongchedi-login/captcha")
def submit_dongchedi_captcha_flow(payload: DongchediLoginCaptchaIn):
    try:
        return submit_dongchedi_captcha(
            payload.session_id,
            distance=payload.distance,
            action=payload.action,
        )
    except LoginFlowError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/dongchedi-login/cancel")
def cancel_dongchedi_login_flow(payload: DongchediLoginCancelIn):
    cancel_dongchedi_login(payload.session_id)
    return {"ok": True}


@router.post("/cookie-pool/import")
def import_cookie_pool_file(payload: CookieImportIn):
    try:
        return import_cookie_file(payload.content)
    except LoginFlowError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/{task_id}")
def get_crawl_task(task_id: str):
    task = get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")
    return task


@router.get("/{task_id}/log")
def get_crawl_task_log(task_id: str):
    task = get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")
    return {"task_id": task_id, "log": read_task_log(task_id)}


@router.post("/{task_id}/cancel")
def cancel_crawl_task(task_id: str):
    task = cancel_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")
    return task


@router.delete("/{task_id}")
def delete_crawl_task(task_id: str):
    ok = delete_task(task_id)
    if not ok:
        raise HTTPException(status_code=404, detail="任务不存在")
    return {"ok": True}
