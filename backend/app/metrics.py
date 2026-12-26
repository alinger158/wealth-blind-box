"""运行监控：并发、QPS、在线人数、日活、接口耗时。

统计全在内存里做（一次请求只是加个计数器，开销可以忽略），
每 5 秒把当天汇总写进 SQLite，所以重启后历史曲线还在，日活也不会重复计。
"""

import re
import threading
import time
from collections import deque
from datetime import datetime, timedelta, timezone

北京时间 = timezone(timedelta(hours=8))
在线窗口秒 = 300        # 5 分钟内有请求就算「在线」
QPS窗口秒 = 60          # QPS 用最近 60 秒的请求数算

# /api/users/12 这种带 id 的路径归成一个接口统计，不然表格会被拆成几百行
_数字段 = re.compile(r"/\d+(?=/|$)")
# 静态资源和接口文档不统计，否则数字全被浏览器请求撑起来
_忽略前缀 = ("/assets/", "/favicon", "/docs", "/redoc", "/openapi.json", "/api/monitoring")


def _今天() -> str:
    return datetime.now(北京时间).strftime("%Y-%m-%d")


class 监控器类:
    def __init__(self) -> None:
        self._锁 = threading.Lock()
        self._进行中 = 0                  # 正在处理的请求数（并发）
        self._最近: deque = deque()       # (时刻, 耗时ms, 路径, 状态码)
        self._在线: dict[str, tuple[float, str]] = {}   # 用户标识 -> (最后活跃, 角色)
        self._日: dict[str, dict] = {}                  # 日期 -> {requests, errors, peak}
        self._日用户: dict[str, set[int]] = {}          # 日期 -> 去重用户 id
        self._日接口: dict[str, dict[str, dict]] = {}   # 日期 -> 接口 -> {count, ms, errors}
        self._ws = 0                      # 当前 WebSocket 连接数
        self._启动 = time.time()

    # ---------- 写入 ----------

    def 请求开始(self) -> float:
        with self._锁:
            self._进行中 += 1
        return time.perf_counter()

    def 请求结束(
        self,
        路径: str,
        状态码: int,
        开始时刻: float,
        用户id: int | None = None,
        角色: str = "",
    ) -> None:
        现在 = time.time()
        耗时 = (time.perf_counter() - 开始时刻) * 1000
        天 = _今天()
        with self._锁:
            self._进行中 = max(0, self._进行中 - 1)
            self._最近.append((现在, 耗时, 路径, 状态码))
            while self._最近 and 现在 - self._最近[0][0] > QPS窗口秒:
                self._最近.popleft()

            统计 = self._日.setdefault(天, {"requests": 0, "errors": 0, "peak": 0})
            统计["requests"] += 1
            if 状态码 >= 400:
                统计["errors"] += 1

            接口 = self._日接口.setdefault(天, {}).setdefault(
                路径, {"count": 0, "ms": 0.0, "errors": 0}
            )
            接口["count"] += 1
            接口["ms"] += 耗时
            if 状态码 >= 400:
                接口["errors"] += 1

            if 用户id is not None:
                self._日用户.setdefault(天, set()).add(用户id)
                self._在线[f"{用户id}"] = (现在, 角色)
                统计["peak"] = max(统计["peak"], self._在线人数(现在))

    def 连接WS(self) -> None:
        with self._锁:
            self._ws += 1

    def 断开WS(self) -> None:
        with self._锁:
            self._ws = max(0, self._ws - 1)

    # ---------- 读取 ----------

    def _在线人数(self, 现在: float) -> int:
        return sum(1 for 最后, _ in self._在线.values() if 现在 - 最后 <= 在线窗口秒)

    def 快照(self, 看哪天: str | None = None) -> dict:
        现在 = time.time()
        天 = _今天()
        with self._锁:
            while self._最近 and 现在 - self._最近[0][0] > QPS窗口秒:
                self._最近.popleft()
            最近 = list(self._最近)
            并发 = self._进行中
            ws = self._ws
            在线明细 = [
                (最后, 角色) for 最后, 角色 in self._在线.values()
                if 现在 - 最后 <= 在线窗口秒
            ]
            今日 = dict(self._日.get(天, {"requests": 0, "errors": 0, "peak": 0}))
            日活 = len(self._日用户.get(天, set()))
            内存接口 = self._日接口.get(看哪天 or 天, {})
            接口 = [
                {
                    "path": 路径,
                    "count": 数据["count"],
                    "avgMs": round(数据["ms"] / 数据["count"], 1) if 数据["count"] else 0,
                    "errors": 数据["errors"],
                }
                for 路径, 数据 in 内存接口.items()
            ]

        # 查历史某天时，接口数据从库里读（内存里只留最近两天）
        if (看哪天 or 天) != 天:
            接口 = self._读接口(看哪天)
        # 昨天及以前的汇总从库里读，今天用内存里的（更实时）
        历史 = self._读历史(30)

        耗时们 = sorted(r[1] for r in 最近)

        def 分位(比例: float) -> float:
            if not 耗时们:
                return 0.0
            return round(耗时们[min(len(耗时们) - 1, int(len(耗时们) * 比例))], 1)

        历史 = [h for h in 历史 if h["day"] != 天]
        历史.append({
            "day": 天,
            "requests": 今日["requests"],
            "errors": 今日["errors"],
            "dau": 日活,
            "peak_online": 今日["peak"],
        })
        历史.sort(key=lambda x: x["day"])

        return {
            "day": 看哪天 or 天,
            "today": 天,
            "online": len(在线明细),
            "onlinePlayers": sum(1 for _, 角色 in 在线明细 if 角色 == "PLAYER"),
            "onlineAdmins": sum(1 for _, 角色 in 在线明细 if 角色 and 角色 != "PLAYER"),
            "concurrent": 并发,
            "wsConnections": ws,
            "qps": round(len(最近) / QPS窗口秒, 2),
            "requestsToday": 今日["requests"],
            "errorsToday": 今日["errors"],
            "dau": 日活,
            "peakOnline": 今日["peak"],
            "avgMs": round(sum(耗时们) / len(耗时们), 1) if 耗时们 else 0.0,
            "p95Ms": 分位(0.95),
            "uptimeSeconds": int(现在 - self._启动),
            "endpoints": sorted(接口, key=lambda x: x["count"], reverse=True)[:10],
            "days": 历史[-7:],
            "history": 历史[-30:],
        }

    def _读历史(self, 天数: int = 7) -> list[dict]:
        import db

        try:
            c = db.连接()
            try:
                行们 = c.execute(
                    "SELECT day, requests, errors, dau, peak_online FROM traffic_daily "
                    "ORDER BY day DESC LIMIT ?",
                    (天数,),
                ).fetchall()
            finally:
                c.close()
        except Exception:  # noqa: BLE001 - 监控不能因为读库失败把管理端整挂
            return []
        return [dict(行) for 行 in 行们]

    def _读接口(self, 天: str, 上限: int | None = 10) -> list[dict]:
        import db

        try:
            c = db.连接()
            try:
                语句 = (
                    "SELECT path, count, ms, errors FROM traffic_endpoints "
                    "WHERE day = ? ORDER BY count DESC"
                )
                if 上限:
                    语句 += f" LIMIT {int(上限)}"
                行们 = c.execute(语句, (天,)).fetchall()
            finally:
                c.close()
        except Exception:  # noqa: BLE001
            return []
        return [
            {
                "path": 行["path"],
                "count": 行["count"],
                "avgMs": round(行["ms"] / 行["count"], 1) if 行["count"] else 0,
                "errors": 行["errors"],
            }
            for 行 in 行们
        ]

    def 接口明细(self, 看哪天: str | None = None) -> list[dict]:
        """导出用：某天全部接口（不截断成前 10）。今天走内存，历史走库。"""
        天 = _今天()
        目标 = 看哪天 or 天
        if 目标 == 天:
            with self._锁:
                表 = {
                    路径: dict(数据)
                    for 路径, 数据 in self._日接口.get(天, {}).items()
                }
            if 表:
                return sorted(
                    (
                        {
                            "path": 路径,
                            "count": 数据["count"],
                            "avgMs": round(数据["ms"] / 数据["count"], 1)
                            if 数据["count"]
                            else 0,
                            "errors": 数据["errors"],
                        }
                        for 路径, 数据 in 表.items()
                    ),
                    key=lambda x: x["count"],
                    reverse=True,
                )
        return self._读接口(目标, 上限=None)

    # ---------- 落库 ----------

    def 落库(self) -> None:
        import db

        with self._锁:
            快照日 = {
                天: dict(统计, dau=len(self._日用户.get(天, set())))
                for 天, 统计 in self._日.items()
            }
            用户们 = {天: set(ids) for 天, ids in self._日用户.items()}
            接口们 = {
                天: {路径: dict(数据) for 路径, 数据 in 表.items()}
                for 天, 表 in self._日接口.items()
            }
        if not 快照日:
            return
        try:
            c = db.连接()
            try:
                for 天, 统计 in 快照日.items():
                    c.execute(
                        "INSERT INTO traffic_daily (day, requests, errors, dau, peak_online)"
                        " VALUES (?,?,?,?,?) ON CONFLICT(day) DO UPDATE SET"
                        " requests=excluded.requests, errors=excluded.errors,"
                        " dau=excluded.dau, peak_online=excluded.peak_online",
                        (天, 统计["requests"], 统计["errors"], 统计["dau"], 统计["peak"]),
                    )
                    c.executemany(
                        "INSERT OR IGNORE INTO traffic_users (day, user_id) VALUES (?,?)",
                        [(天, uid) for uid in 用户们.get(天, ())],
                    )
                    for 路径, 数据 in 接口们.get(天, {}).items():
                        c.execute(
                            "INSERT INTO traffic_endpoints (day, path, count, ms, errors)"
                            " VALUES (?,?,?,?,?) ON CONFLICT(day, path) DO UPDATE SET"
                            " count=excluded.count, ms=excluded.ms, errors=excluded.errors",
                            (天, 路径, 数据["count"], 数据["ms"], 数据["errors"]),
                        )
                c.commit()
            finally:
                c.close()
        except Exception:  # noqa: BLE001
            pass
        # 只留最近两天，内存别一直涨
        旧 = sorted(快照日)[:-2]
        if 旧:
            with self._锁:
                for 天 in 旧:
                    self._日.pop(天, None)
                    self._日用户.pop(天, None)
                    self._日接口.pop(天, None)

    def 恢复(self) -> None:
        """进程重启后把「今天」已落库的数字装回内存。

        不装的话，重启后当天计数从 0 重新开始，下一次落库会把之前存的数字覆盖掉，
        当天的请求量、日活就\"缩水\"了。
        """
        import db

        天 = _今天()
        try:
            c = db.连接()
            try:
                日行 = c.execute(
                    "SELECT requests, errors, dau, peak_online FROM traffic_daily WHERE day = ?",
                    (天,),
                ).fetchone()
                用户们 = [
                    r["user_id"]
                    for r in c.execute(
                        "SELECT user_id FROM traffic_users WHERE day = ?", (天,)
                    ).fetchall()
                ]
                接口们 = c.execute(
                    "SELECT path, count, ms, errors FROM traffic_endpoints WHERE day = ?",
                    (天,),
                ).fetchall()
            finally:
                c.close()
        except Exception:  # noqa: BLE001
            return

        with self._锁:
            if 日行 is not None:
                self._日[天] = {
                    "requests": 日行["requests"],
                    "errors": 日行["errors"],
                    "peak": 日行["peak_online"],
                }
            if 用户们:
                self._日用户.setdefault(天, set()).update(用户们)
            for 行 in 接口们:
                self._日接口.setdefault(天, {})[行["path"]] = {
                    "count": 行["count"],
                    "ms": 行["ms"],
                    "errors": 行["errors"],
                }


监控器 = 监控器类()


def 路径归并(路径: str) -> str:
    return _数字段.sub("/:id", 路径)


def 该忽略(路径: str) -> bool:
    return 路径.startswith(_忽略前缀)
