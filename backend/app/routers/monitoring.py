import csv
import io

from fastapi import APIRouter, Depends, Query, Response

from ..metrics import 监控器, _今天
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


@router.get("/export", summary="导出监控数据 CSV")
def export(
    kind: str = Query(
        default="daily",
        pattern="^(daily|endpoints)$",
        description="daily=每天汇总（最近 30 天），endpoints=某天的接口明细",
    ),
    day: str | None = Query(default=None, description="接口明细看哪天，默认今天"),
) -> Response:
    缓冲 = io.StringIO()
    写 = csv.writer(缓冲)
    if kind == "daily":
        写.writerow(["日期", "请求量", "错误数", "日活", "在线峰值"])
        for 行 in 监控器.快照()["history"]:
            写.writerow(
                [行["day"], 行["requests"], 行["errors"], 行["dau"], 行["peak_online"]]
            )
        文件名 = f"monitor-daily-{_今天()}.csv"
    else:
        目标 = day or _今天()
        写.writerow(["日期", "接口", "调用次数", "平均耗时(ms)", "错误数"])
        for 行 in 监控器.接口明细(目标):
            写.writerow(
                [目标, 行["path"], 行["count"], 行["avgMs"], 行["errors"]]
            )
        文件名 = f"monitor-endpoints-{目标}.csv"

    # BOM 让 Excel / WPS 直接按 UTF-8 打开，中文不乱码
    内容 = ("\ufeff" + 缓冲.getvalue()).encode("utf-8")
    return Response(
        content=内容,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{文件名}"'},
    )
