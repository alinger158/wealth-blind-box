from fastapi import APIRouter, Depends, Query

from ..metrics import 监控器
from ..security import get_current_user

router = APIRouter(
    prefix="/api/monitoring",
    tags=["运行监控"],
    dependencies=[Depends(get_current_user)],
)


@router.get("/overview", summary="并发 / 在线人数 / 日活 / 接口耗时")
def overview(
    day: str | None = Query(
        default=None, description="看哪一天的接口排行，格式 2026-12-26；不传就是今天"
    ),
) -> dict:
    """一次拿全管理端监控页要的数字；数据来自内存 + 落库的历史。"""
    return 监控器.快照(day)
