# -*- coding: utf-8 -*-
"""远控 / 桌面端事件驱动推送总线 (Phase 3 · T3.2)

供后端任务线程与 HTTP 路由向所有活跃 SSE 客户端推送轻量事件,
替代旧版前端 1.5s/2s 高频轮询。

线程模型:
  - 发布() 可从任意工作线程安全调用, 经订阅方绑定的 asyncio 事件循环
    `call_soon_threadsafe` 投递进各自队列;
  - 队列满 (默认 64 条) 时丢弃最旧一帧, 防止慢客户端积压撑爆内存;
  - 客户端断开时在 finally 中调用 退订(), 零泄漏。
"""
import asyncio
import threading
import time
from typing import Any, Dict, Tuple


class 事件总线:
    """线程安全的多订阅方事件广播总线。"""

    def __init__(self, 队列上限: int = 64):
        self._锁 = threading.Lock()
        self._队列上限 = max(8, int(队列上限))
        # {sub_id: (loop, asyncio.Queue)}
        self._订阅表: Dict[int, Tuple[asyncio.AbstractEventLoop, asyncio.Queue]] = {}
        self._自增 = 0

    def 订阅(self, loop: asyncio.AbstractEventLoop = None) -> Tuple[int, asyncio.Queue]:
        """在当前协程事件循环上注册订阅, 返回 (sub_id, queue)。"""
        target_loop = loop or asyncio.get_running_loop()
        q: asyncio.Queue = asyncio.Queue(maxsize=self._队列上限)
        with self._锁:
            self._自增 += 1
            sub_id = self._自增
            self._订阅表[sub_id] = (target_loop, q)
        return sub_id, q

    def 退订(self, sub_id: int) -> None:
        with self._锁:
            self._订阅表.pop(sub_id, None)

    def 订阅数(self) -> int:
        with self._锁:
            return len(self._订阅表)

    def 发布(self, 事件名: str, 数据: Any = None) -> int:
        """向所有活跃订阅方广播一帧事件, 返回成功投递数。"""
        负载 = {
            'event': str(事件名 or 'update'),
            'ts': round(time.time(), 3),
            'data': 数据 if 数据 is not None else {},
        }
        with self._锁:
            快照 = list(self._订阅表.items())
        if not 快照:
            return 0

        成功 = 0
        失效 = []
        for sub_id, (loop, q) in 快照:
            if loop.is_closed():
                失效.append(sub_id)
                continue

            def _入队(target_q=q, item=负载):
                if target_q.full():
                    try:
                        target_q.get_nowait()
                    except asyncio.QueueEmpty:
                        pass  # 刻意静默: 并发消费已腾出空位
                try:
                    target_q.put_nowait(item)
                except asyncio.QueueFull:
                    pass  # 刻意静默: 满载时放弃旧事件, 绝不阻塞事件循环

            try:
                loop.call_soon_threadsafe(_入队)
                成功 += 1
            except RuntimeError:
                失效.append(sub_id)

        if 失效:
            with self._锁:
                for sid in 失效:
                    self._订阅表.pop(sid, None)
        return 成功


总线 = 事件总线()
