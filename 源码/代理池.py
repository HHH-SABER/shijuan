# -*- coding: utf-8 -*-
"""代理池管理 (P0-1): 多代理列表 + 按域稳定分配 + 失败降权/冷却。

设计 (文档/实施计划.md §P2 §6-P0-1):
- 配置: captcha_config.json 的 "proxies" 列表 (优先), 兼容原 "request_proxy" 单点
- 默认空池 = 直连不变 (当前目标站点多数无需代理)
- get(domain): 按域名稳定取一个健康代理 (同域同代理, 避免会话跨 IP 触发风控)
- mark_failed(proxy): 失败降权 + 短冷却; 连续失败 N 次移出可用
- 线程安全; 旁路静默 (代理不可用时返回 None 走直连)

用法:
    import 代理池
    pool = 代理池.get_pool()                 # 单例
    p = pool.get('example.com')              # -> {'http':..,'https':..} 或 None
    pool.mark_failed('example.com')          # 失败反馈
"""
import importlib.util
import json
import os
import random
import socket
import threading
import time
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

_LOCK = threading.Lock()
_POOL = None

# ====================================================================
# 按域系统代理自动探活与回退 (默认直连优先，直连超时/阻断时才按域切换)
# ====================================================================
_SYS_PROXY_LOCK = threading.Lock()
_系统代理域: dict[str, dict[str, str]] = {}       # host -> {'http': ..., 'https': ...}
_系统代理失败冷却: dict[str, float] = {}          # host -> 冷却截止时间戳
_探活缓存 = {'时间': 0.0, '结果': None, '有效': False}
_探活成功缓存秒 = 15.0
_探活失败缓存秒 = 5.0


def _规范化主机(url_or_host: str) -> str:
    """将 URL 或主机名归一化为小写 host（不含端口）。"""
    s = (url_or_host or '').strip()
    if not s:
        return ''
    if '://' in s:
        try:
            return (urlparse(s).hostname or '').lower()
        except Exception:
            return ''
    host = s.split('/')[0].split('@')[-1].split(':')[0].strip().lower()
    return host


def _解析代理候选() -> list[tuple[str, str, int]]:
    """读取系统/环境代理（Windows 注册表与环境变量），返回 [(proxy_url, host, port), ...]。"""
    try:
        raw = urllib.request.getproxies() or {}
    except Exception:
        return []
    has_socks = importlib.util.find_spec('socks') is not None
    seen = set()
    candidates = []
    # 优先 http/https 代理，其次 all；若代理为 socks 且未安装 PySocks 则跳过防报错
    for key in ('https', 'http', 'all'):
        val = (raw.get(key) or '').strip()
        if not val:
            continue
        url = val if '://' in val else f'http://{val}'
        try:
            parsed = urlparse(url)
            scheme = (parsed.scheme or 'http').lower()
            host = parsed.hostname
            port = parsed.port
        except Exception:
            continue
        if not host or not port:
            continue
        if scheme.startswith('socks') and not has_socks:
            continue
        if scheme not in ('http', 'https', 'socks4', 'socks4a', 'socks5', 'socks5h'):
            continue
        norm_url = f'{scheme}://{host}:{port}'
        if norm_url not in seen:
            seen.add(norm_url)
            candidates.append((norm_url, host, int(port)))
    return candidates


def _tcp探活(host: str, port: int, timeout: float = 0.15) -> bool:
    """极速 TCP 探活，确认本地代理软件真在监听（未开启时 <1ms 拒绝，避免死代理 ProxyError）。"""
    sock = None
    try:
        sock = socket.create_connection((host, port), timeout=timeout)
        return True
    except OSError:
        return False
    finally:
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass  # 刻意静默: 探活 socket 关闭失败可忽略


def 获取可用系统代理(timeout: float = 0.15, 强制刷新: bool = False) -> dict | None:
    """探测并返回当前存活的 Windows/环境系统代理 dict；未配置或未运行则返回 None。"""
    now = time.time()
    with _SYS_PROXY_LOCK:
        if not 强制刷新 and _探活缓存['有效']:
            ttl = _探活成功缓存秒 if _探活缓存['结果'] else _探活失败缓存秒
            if now - _探活缓存['时间'] < ttl:
                res = _探活缓存['结果']
                return dict(res) if res else None

    result = None
    for proxy_url, host, port in _解析代理候选():
        if _tcp探活(host, port, timeout=timeout):
            result = {'http': proxy_url, 'https': proxy_url}
            break

    with _SYS_PROXY_LOCK:
        _探活缓存['时间'] = time.time()
        _探活缓存['结果'] = dict(result) if result else None
        _探活缓存['有效'] = True
    return dict(result) if result else None


def 取域系统代理(url_or_host: str) -> dict | None:
    """查询该域名是否已记住需走系统代理；命中时返回 proxies dict 副本。"""
    host = _规范化主机(url_or_host)
    if not host:
        return None
    with _SYS_PROXY_LOCK:
        p = _系统代理域.get(host)
        return dict(p) if p else None


def 记住域系统代理(url_or_host: str, proxies: dict) -> None:
    """记录某域名直连不可达但系统代理可达，后续同域请求直接走系统代理。"""
    host = _规范化主机(url_or_host)
    if not host or not proxies:
        return
    with _SYS_PROXY_LOCK:
        _系统代理域[host] = dict(proxies)
        _系统代理失败冷却.pop(host, None)


def 清除域系统代理(url_or_host: str, 失效探活缓存: bool = True) -> None:
    """系统代理在运行中途断流/关闭时清除该域缓存，防止死锁在坏代理上。"""
    host = _规范化主机(url_or_host)
    with _SYS_PROXY_LOCK:
        if host:
            _系统代理域.pop(host, None)
        if 失效探活缓存:
            _探活缓存['有效'] = False
            _探活缓存['结果'] = None


def 标记域系统代理失败(url_or_host: str, 冷却秒: float = 60.0) -> None:
    """直连与系统代理均失败时写入短冷却，防止真死站反复翻倍重试。"""
    host = _规范化主机(url_or_host)
    if not host:
        return
    with _SYS_PROXY_LOCK:
        _系统代理失败冷却[host] = time.time() + max(0.0, float(冷却秒))


def 域系统代理冷却中(url_or_host: str) -> bool:
    """该域名是否刚试过系统代理且失败，处于短冷却期内。"""
    host = _规范化主机(url_or_host)
    if not host:
        return False
    now = time.time()
    with _SYS_PROXY_LOCK:
        until = _系统代理失败冷却.get(host, 0.0)
        if until > now:
            return True
        if host in _系统代理失败冷却:
            _系统代理失败冷却.pop(host, None)
        return False


def 重置系统代理缓存() -> None:
    """清空所有系统代理探测与按域记忆缓存（供单元测试隔离用）。"""
    with _SYS_PROXY_LOCK:
        _系统代理域.clear()
        _系统代理失败冷却.clear()
        _探活缓存['时间'] = 0.0
        _探活缓存['结果'] = None
        _探活缓存['有效'] = False


def _config_proxies():
    """从 captcha_config.json 读取 proxies 列表 (兼容 request_proxy)。"""
    try:
        import _path_utils
        path = _path_utils.resolve_data_file("captcha_config.json")
        if os.path.isfile(path):
            cfg = json.loads(Path(path).read_text(encoding="utf-8"))
        else:
            return []
    except Exception:
        return []
    items = cfg.get("proxies") or []
    if isinstance(items, str):
        items = [x.strip() for x in items.split(",") if x.strip()]
    else:
        items = list(items)
    avoidance_px = (cfg.get("avoidance") or {}).get("proxies") or []
    if isinstance(avoidance_px, str):
        avoidance_px = [x.strip() for x in avoidance_px.split(",") if x.strip()]
    for px in avoidance_px:
        if px and px not in items:
            items.append(px)
    single = cfg.get("request_proxy") or ""
    if single and single not in items:
        items.append(single)
    return items


class ProxyPool:
    """轻量代理池: 列表 + 每代理健康状态。"""

    def __init__(self, proxies=None):
        raw = proxies if proxies is not None else _config_proxies()
        self._items = {}
        for p in raw:
            if p:
                self._items[p] = {"失败": 0, "冷却截止": 0.0, "域绑定": {}}

    def __len__(self):
        return len(self._items)

    def _healthy(self, proxy):
        st = self._items.get(proxy)
        if not st:
            return False
        if st["冷却截止"] > time.time():
            return False
        return st["失败"] < 5

    def get(self, domain=""):
        """取一个健康代理 (同域优先复用已绑定代理); 无可用返回 None(直连)。"""
        with _LOCK:
            if not self._items:
                return None
            self._半开复位()   # 失败达上限的代理在恢复期后放行一次试探
            # 同域复用
            for p, st in self._items.items():
                if st["域绑定"].get(domain) and self._healthy(p):
                    return self._wrap(p)
            healthy = [p for p in self._items if self._healthy(p)]
            if not healthy:
                return None
            p = random.choice(healthy)
            if domain:
                self._items[p]["域绑定"][domain] = time.time()
            return self._wrap(p)

    def mark_failed(self, proxy=None, domain=""):
        """失败反馈: 降权 + 短冷却 (同域绑定被解除, 下次换代理)。"""
        with _LOCK:
            if proxy and proxy in self._items:
                st = self._items[proxy]
                st["失败"] += 1
                st["冷却截止"] = time.time() + 60 * (st["失败"] + 1)
                if domain:
                    st["域绑定"].pop(domain, None)
                return
            # 未指定 proxy: 解除该域所有绑定, 强制换
            for st in self._items.values():
                st["域绑定"].pop(domain, None)

    def mark_success(self, proxy=None):
        """成功反馈: 清零失败计数与冷却 (熔断器闭合)。

        修复: 旧实现只有 mark_failed、没有成功反馈, 而 `失败` 是**累计**计数
        (docstring 却写"连续失败") —— 代理累计失败 5 次即永久出池。
        现由本方法 + _半开复位() 共同保证"恢复得了"。
        """
        with _LOCK:
            if proxy and proxy in self._items:
                st = self._items[proxy]
                st["失败"] = 0
                st["冷却截止"] = 0.0

    def _半开复位(self, 阈值=5, 恢复探测秒=600):
        """熔断器半开: 失败达上限且冷却已过恢复期的代理, 放行一次试探。

        这样"累计失败 5 次"不再等于永久出池 —— 试探成功会被
        mark_success 清零, 再失败则重新累计并进入更长冷却。
        """
        now = time.time()
        for st in self._items.values():
            if st["失败"] >= 阈值 and now - st["冷却截止"] >= 恢复探测秒:
                st["失败"] = 阈值 - 1
                st["冷却截止"] = 0.0

    def _wrap(self, proxy):
        if proxy.startswith(("http://", "https://", "socks5://")):
            url = proxy
        else:
            url = "http://" + proxy
        return {"http": url, "https": url}


def get_pool() -> ProxyPool:
    global _POOL
    if _POOL is None:
        with _LOCK:
            if _POOL is None:
                _POOL = ProxyPool()
    return _POOL
