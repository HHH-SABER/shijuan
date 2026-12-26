# -*- coding: utf-8 -*-
"""拾卷现代桌面壳 (Phase 4 · T4.1/T4.3)。

架构:
- 内嵌拉起现有 FastAPI 后端 (`远控.服务.后台启动(..., force=True)`),
  与经典桌面/手机远控共用同一套 TaskManager、书架、质检与净化引擎。
- 窗口容器优先级:
  1. `pywebview` (Windows 原生 WebView2, 约 ~1MB Python 胶水, 零冗余 Chromium 体积);
  2. Edge / Chrome `--app=` 独立无地址栏应用窗口 (未装 pywebview 时优雅降级);
  3. 系统默认浏览器 (`webbrowser.open`)。
- 面向前端的 JS Bridge (`DesktopApi`) 仅暴露安全受限的本机能力:
  目录选择、资源管理器定位、运行态元信息 (不泄露凭据)。
"""
import argparse
import atexit
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path
from typing import Any, Dict, Optional

# 兼容直接 `python 源码/desktop_shell.py` 启动
_SRC_DIR = str(Path(__file__).resolve().parent)
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

from _调试 import _dbg  # noqa: E402
from _path_utils import (  # noqa: E402
    get_app_base_dir,
    get_default_output_dir,
    get_resource_dir,
    get_state_root,
    is_frozen,
)


def _定位应用图标() -> Optional[str]:
    """查找打包或源码态下的应用图标路径 (供 pywebview 窗口与任务栏使用)。"""
    候选 = (
        Path(get_resource_dir()) / "脚本" / "图标.ico",
        Path(get_resource_dir()) / "图标.ico",
        Path(get_app_base_dir()) / "脚本" / "图标.ico",
        Path(__file__).resolve().parents[1] / "脚本" / "图标.ico",
    )
    for p in 候选:
        if p.is_file():
            return str(p)
    return None


def _读取当前版本号() -> str:
    """读取本地版本信息 (源码读 脚本/版本.json, 冻结态读 EXE 版本资源)。"""
    try:
        from 更新检查 import 取当前版本
        ver = 取当前版本()
        if ver:
            return str(ver)
    except Exception as _e:
        _dbg("桌面壳", f"读取更新检查版本号失败: {type(_e).__name__}: {_e}")
    return "0.0.0"


def 选可用端口(host: str = "127.0.0.1", preferred_port: int = 8760) -> int:
    """优先探测首选端口是否空闲, 被占用时自动分配本机空闲临时端口。"""
    bind_host = "127.0.0.1" if host in ("0.0.0.0", "::", "") else host
    family = socket.AF_INET6 if ":" in bind_host else socket.AF_INET
    for candidate in (int(preferred_port), 0):
        try:
            with socket.socket(family, socket.SOCK_STREAM) as sock:
                if sys.platform != "win32":
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                sock.bind((bind_host, candidate))
                return int(sock.getsockname()[1])
        except OSError as _e:
            _dbg("桌面壳", f"端口 {candidate} 探测不可用: {_e}")
            continue
    return int(preferred_port)


def 构造入口地址(port: int, token: str, use_modern: bool = True) -> str:
    """构造带本地认证 token 的前端入口 URL (只面向本机回环)。"""
    path = "/app" if use_modern else "/"
    q = urllib.parse.urlencode({"k": str(token or "")})
    return f"http://127.0.0.1:{int(port)}{path}?{q}"


def 等待后端就绪(port: int, timeout: float = 8.0, interval: float = 0.08) -> bool:
    """轮询本机 `/api/v1/healthz` 直到返回 HTTP 200 (绕过系统代理)。"""
    url = f"http://127.0.0.1:{int(port)}/api/v1/healthz"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    deadline = time.monotonic() + max(0.2, float(timeout))
    while time.monotonic() < deadline:
        try:
            with opener.open(url, timeout=1.0) as resp:
                if getattr(resp, "status", 0) == 200:
                    return True
        except (urllib.error.URLError, OSError, ValueError):
            pass  # 刻意静默: 启动轮询等待 uvicorn 就绪
        time.sleep(interval)
    return False


def _查找独立应用浏览器() -> Optional[str]:
    """查找本机 Edge / Chrome 可执行文件 (用于无 pywebview 时的 --app= 模式)。"""
    候选 = [
        shutil.which("msedge"),
        shutil.which("chrome"),
        shutil.which("chromium"),
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    ]
    for p in 候选:
        if p and os.path.isfile(p):
            return p
    return None


_有效关闭行为 = ("ask", "tray", "exit")
_旧关闭行为映射 = {
    "询问": "ask",
    "ask": "ask",
    "托盘": "tray",
    "tray": "tray",
    "退出": "exit",
    "exit": "exit",
}

_活动桌面桥: Optional["DesktopApi"] = None


def 取活动桌面桥() -> Optional["DesktopApi"]:
    """返回当前运行中的桌面壳 DesktopApi 实例 (仅本机桌面端有效)。"""
    return _活动桌面桥


def 读取关闭行为偏好() -> str:
    """读取关闭窗口行为偏好 ('ask' | 'tray' | 'exit')，兼容旧 Flet 客户端配置。"""
    try:
        import 界面偏好 as _pref
        val = _pref.取("关闭行为", None)
        if isinstance(val, str) and val.strip() in _旧关闭行为映射:
            return _旧关闭行为映射[val.strip()]
    except Exception as _e:
        _dbg("桌面壳", f"读取界面偏好关闭行为失败: {type(_e).__name__}: {_e}")
    # 兼容旧 Flet 客户端配置.json
    try:
        legacy_path = Path(get_state_root()) / "数据" / "客户端配置.json"
        if legacy_path.is_file():
            raw = json.loads(legacy_path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                lv = str(raw.get("关闭行为", "") or "").strip()
                if lv in _旧关闭行为映射:
                    return _旧关闭行为映射[lv]
    except Exception as _e:
        _dbg("桌面壳", f"读取旧关闭行为配置失败: {type(_e).__name__}: {_e}")
    return "ask"


def 保存关闭行为偏好(mode: str) -> bool:
    """持久化关闭窗口行为偏好 ('ask' | 'tray' | 'exit')。"""
    norm = _旧关闭行为映射.get(str(mode or "").strip())
    if norm not in _有效关闭行为:
        return False
    try:
        import 界面偏好 as _pref
        return bool(_pref.设置("关闭行为", norm))
    except Exception as _e:
        _dbg("桌面壳", f"保存关闭行为偏好失败: {type(_e).__name__}: {_e}")
        return False


def _统计运行中任务数() -> int:
    try:
        from 远控 import 服务 as _远控服务
        mgr = _远控服务._任务管理器()
        with mgr._lock:
            return sum(1 for t in mgr.tasks.values() if t.status in ("running", "pending"))
    except Exception as _e:
        _dbg("桌面壳", f"统计运行中任务数失败: {type(_e).__name__}: {_e}")
        return 0


class DesktopApi:
    """暴露给现代前端的受控原生能力桥 (pywebview `window.pywebview.api`)。"""

    def __init__(self, backend_origin: str, shell_mode: str = "pywebview",
                 icon_path: Optional[str] = None):
        self._backend_origin = backend_origin.rstrip("/")
        self._shell_mode = shell_mode
        self._icon_path = icon_path or _定位应用图标() or ""
        self._window = None
        self._tray_icon = None
        self._tray_notified = False
        self._tray_lock = threading.Lock()
        self._force_exit = False

    def bind_window(self, window: Any) -> None:
        self._window = window

    def get_runtime_info(self) -> Dict[str, Any]:
        """返回运行态只读摘要 (不含 token / 凭据)。"""
        try:
            from _path_utils import is_installed_mode
            installed = bool(is_installed_mode())
        except Exception:
            installed = False  # 刻意静默: 兼容尚未落地 is_installed_mode 的旧模块
        return {
            "shell": self._shell_mode,
            "version": _读取当前版本号(),
            "backend_origin": self._backend_origin,
            "output_dir": get_default_output_dir(),
            "state_root": get_state_root(),
            "base_dir": get_app_base_dir(),
            "frozen": bool(is_frozen()),
            "installed_mode": installed,
            "supports_tray": self._shell_mode == "pywebview",
            "close_behavior": 读取关闭行为偏好(),
        }

    def cleanup_tray(self) -> None:
        """幂等关闭系统托盘图标，避免退出后任务栏残留幽灵图标。"""
        with self._tray_lock:
            icon = self._tray_icon
            self._tray_icon = None
        if icon is not None:
            try:
                from gui_components.tray import 停止托盘
                停止托盘(icon)
            except Exception as _e:
                _dbg("桌面壳", f"停止托盘失败: {type(_e).__name__}: {_e}")

    def show_window(self) -> Dict[str, Any]:
        """从托盘恢复并激活主窗口。"""
        win = self._window
        if win is None:
            return {"ok": False, "error": "窗口未绑定"}
        try:
            if hasattr(win, "show"):
                win.show()
            if hasattr(win, "restore"):
                win.restore()
            return {"ok": True}
        except Exception as _e:
            _dbg("桌面壳", f"恢复主窗口失败: {type(_e).__name__}: {_e}")
            return {"ok": False, "error": str(_e)}

    def hide_to_tray(self) -> Dict[str, Any]:
        """先确保托盘图标启动成功，再隐藏主窗口（防托盘不可用时窗口失踪或重复建图标）。"""
        win = self._window
        if win is None:
            return {"ok": False, "error": "窗口未绑定"}
        with self._tray_lock:
            if self._tray_icon is None:
                try:
                    from gui_components.tray import 启动托盘
                    icon_file = self._icon_path or _定位应用图标() or ""
                    self._tray_icon = 启动托盘(
                        icon_file,
                        显示=self.show_window,
                        退出=self.exit_app,
                    )
                    _记录日志("[托盘] 已隐藏到系统托盘（双击托盘图标可恢复主窗口）")
                except Exception as _e:
                    _dbg("桌面壳", f"系统托盘启动失败，保持窗口可见: {type(_e).__name__}: {_e}")
                    return {"ok": False, "error": f"系统托盘不可用: {_e}"}
            icon = self._tray_icon
        try:
            if hasattr(win, "hide"):
                win.hide()
        except Exception as _e:
            _dbg("桌面壳", f"隐藏主窗口失败: {type(_e).__name__}: {_e}")
            return {"ok": False, "error": str(_e)}
        if not self._tray_notified and icon is not None:
            self._tray_notified = True
            try:
                icon.notify("已隐藏到系统托盘，双击托盘图标恢复主窗口", "拾卷")
            except Exception as _e:
                _dbg("桌面壳", f"发送托盘气泡提示失败(忽略): {type(_e).__name__}: {_e}")
        return {"ok": True, "action": "tray"}

    def exit_app(self) -> Dict[str, Any]:
        """彻底退出应用：标记放行 → 停托盘 → 异步销毁窗口（防阻塞 WinForms/JS 回调）。"""
        self._force_exit = True
        self.cleanup_tray()
        win = self._window
        if win is not None and hasattr(win, "destroy"):
            def _do_destroy():
                time.sleep(0.05)
                try:
                    win.destroy()
                except Exception as _e:
                    _dbg("桌面壳", f"销毁主窗口失败: {type(_e).__name__}: {_e}")
            threading.Thread(target=_do_destroy, name="桌面退出", daemon=True).start()
        return {"ok": True, "action": "exit"}

    def resolve_close(self, action: str, remember: bool = False) -> Dict[str, Any]:
        """处理用户在关闭确认弹窗中作出的选择 ('tray' | 'exit' | 'cancel')。"""
        act = str(action or "").strip().lower()
        if act == "cancel":
            return {"ok": True, "action": "cancel"}
        if act not in ("tray", "exit"):
            return {"ok": False, "error": f"不支持的关闭动作: {act}"}
        if remember:
            保存关闭行为偏好(act)
            try:
                from 远控.事件总线 import 总线 as _事件总线
                _事件总线.发布("settings_updated", {"关闭行为": act})
            except Exception as _e:
                _dbg("桌面壳", f"广播关闭行为设置更新失败: {type(_e).__name__}: {_e}")
        if act == "tray":
            return self.hide_to_tray()
        return self.exit_app()

    def on_window_closing(self) -> bool:
        """pywebview `window.events.closing` 钩子：返回 False 拦截关闭，True 放行关闭。"""
        if self._force_exit:
            self.cleanup_tray()
            return True
        behavior = 读取关闭行为偏好()
        if behavior == "exit":
            self._force_exit = True
            self.cleanup_tray()
            return True
        if behavior == "tray":
            threading.Thread(target=self.hide_to_tray, name="隐藏到托盘", daemon=True).start()
            return False
        # behavior == 'ask': 通知现代前端弹出关闭确认对话框 (非阻塞, 防 WinForms UI 线程死锁)
        running = _统计运行中任务数()
        try:
            from 远控.事件总线 import 总线 as _事件总线
            _事件总线.发布("window_close_requested", {"running": running})
        except Exception as _e:
            _dbg("桌面壳", f"SSE 推送关闭询问事件失败: {type(_e).__name__}: {_e}")
        win = self._window
        if win is not None and hasattr(win, "evaluate_js"):
            def _notify_js():
                try:
                    win.evaluate_js(
                        f"window.dispatchEvent(new CustomEvent('shijuan:close-requested', {{detail: {{running: {int(running)}}}}}));"
                    )
                except Exception as _e:
                    _dbg("桌面壳", f"evaluate_js 通知关闭弹窗失败(忽略): {type(_e).__name__}: {_e}")
            threading.Thread(target=_notify_js, name="通知关闭弹窗", daemon=True).start()
        return False

    def pick_folder(self, initial_dir: str = "") -> str:
        """调用系统原生目录选择框, 返回所选绝对路径 (取消则返回空串)。"""
        start_dir = initial_dir if (initial_dir and os.path.isdir(initial_dir)) else get_default_output_dir()
        if self._window is not None:
            try:
                import webview
                result = self._window.create_file_dialog(
                    webview.FOLDER_DIALOG,
                    directory=start_dir,
                )
                if result and isinstance(result, (list, tuple)) and result[0]:
                    return str(result[0])
                return ""
            except Exception as _e:
                _dbg("桌面壳", f"pywebview 目录选择器失败, 尝试 tkinter 回退: {type(_e).__name__}: {_e}")
        root = None
        try:
            import tkinter as tk
            from tkinter import filedialog
            root = tk.Tk()
            root.withdraw()
            root.attributes("-topmost", True)
            chosen = filedialog.askdirectory(initialdir=start_dir)
            return str(chosen or "")
        except Exception as _e:
            _dbg("桌面壳", f"tkinter 目录选择器不可用: {type(_e).__name__}: {_e}")
            return ""
        finally:
            if root is not None:
                try:
                    root.destroy()
                except Exception:
                    pass    # 刻意静默: 隐藏 Tk 窗口已销毁或退出异常不影响目录选择返回

    def open_in_explorer(self, target_path: str = "") -> Dict[str, Any]:
        """在系统文件管理器中打开本地已有目录或定位已有文件 (禁止 UNC/远程协议)。"""
        raw = (target_path or "").strip() or get_default_output_dir()
        # 拒绝 URL 协议及 Windows UNC 网络路径, 只允许本地已有路径
        if "://" in raw or raw.startswith("\\\\") or raw.startswith("//"):
            return {"ok": False, "error": "仅允许打开本地路径"}
        resolved = Path(raw).expanduser().resolve()
        if str(resolved).startswith("\\\\") or not resolved.exists():
            return {"ok": False, "error": "路径不存在或非本地路径"}
        target_dir = resolved if resolved.is_dir() else resolved.parent
        try:
            if sys.platform == "win32":
                if resolved.is_file():
                    s_path = str(resolved)
                    if "," in s_path:
                        os.startfile(str(target_dir))  # type: ignore[attr-defined]
                    else:
                        subprocess.Popen(["explorer.exe", "/select,", s_path])
                else:
                    os.startfile(str(target_dir))  # type: ignore[attr-defined]
            elif sys.platform == "darwin":
                args = ["open", "-R", str(resolved)] if resolved.is_file() else ["open", str(target_dir)]
                subprocess.Popen(args)
            else:
                subprocess.Popen(["xdg-open", str(target_dir)])
            return {"ok": True, "path": str(resolved)}
        except Exception as _e:
            _dbg("桌面壳", f"打开资源管理器失败: {type(_e).__name__}: {_e}")
            return {"ok": False, "error": str(_e)}


def _记录日志(msg: str, level: str = "info") -> None:
    """写文件日志并在有控制台时同步打印 (pythonw 无黑框模式下不会因 stdout=None 报错)。"""
    try:
        import 日志 as _alog
        logger = _alog.get("桌面壳")
        getattr(logger, level, logger.info)(msg)
    except Exception:
        pass  # 刻意静默: 日志链路兜底
    if sys.stdout is not None:
        try:
            print(msg, flush=True)
        except OSError:
            pass  # 刻意静默: 无控制台句柄时跳过打印


def _弹窗报错(标题: str, 内容: str) -> None:
    """无控制台 (pythonw) 模式下遇到致命启动错误时弹出原生提示框, 避免静默退出。"""
    _记录日志(f"[ERROR] {标题}: {内容}", level="error")
    if sys.platform == "win32" and sys.stdout is None:
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, 内容, 标题, 0x10)
        except Exception:
            pass  # 刻意静默: 弹窗兜底失败不影响返回码


def _独立应用配置目录() -> str:
    """给 Edge/Chrome --app= 模式提供独立 profile 目录。

    原因: 若本机已打开普通 Edge 窗口, 不传 --user-data-dir 时子进程会把窗口
    转交给已有 Edge 后立即退出, 导致 proc.wait() 提前返回并关停后端服务。
    使用独立 profile 后, 窗口生命周期与本机后端严格绑定: 关窗即停服、零残留。
    """
    profile_dir = os.path.join(get_state_root(), "web_shell_profile")
    try:
        os.makedirs(profile_dir, exist_ok=True)
    except OSError as _e:
        _dbg("桌面壳", f"创建独立应用配置目录失败: {_e}")
    return profile_dir


def _尝试导入pywebview():
    try:
        import webview  # type: ignore
        return webview
    except Exception as _e:
        _dbg("桌面壳", f"pywebview 未安装或初始化失败: {type(_e).__name__}: {_e}")
        return None


def 启动桌面端(
    host: Optional[str] = None,
    port: Optional[int] = None,
    browser_only: bool = False,
    no_open: bool = False,
    debug: bool = False,
) -> int:
    """启动内嵌 FastAPI 服务并打开现代桌面窗口; 退出时自动优雅停机。"""
    from 远控.配置 import 取配置
    from 远控 import 服务 as 远控服务

    cfg = 取配置()
    lan_enabled = bool(cfg.get("启用", True))
    bind_host = host or (str(cfg.get("绑定", "127.0.0.1")) if lan_enabled else "127.0.0.1")
    preferred_port = int(port or cfg.get("端口", 8760))
    actual_port = 选可用端口(bind_host, preferred_port)
    token = str(cfg.get("token", ""))

    # 拉起内嵌后端 (force=True 保证即使局域网远控关闭, 本机桌面壳仍可用)
    thread = 远控服务.后台启动(host=bind_host, port=actual_port, force=True)
    if thread is None and not 远控服务.运行中():
        _弹窗报错("拾卷启动失败", "无法启动内嵌后端服务，请检查端口占用或日志。")
        return 1

    def _清理():
        try:
            mgr = 远控服务._任务管理器()
            if hasattr(mgr, "stop_all_tasks"):
                mgr.stop_all_tasks()
        except Exception as _e:
            _dbg("桌面壳", f"退出停止后台任务失败(忽略): {type(_e).__name__}: {_e}")
        try:
            远控服务.停止后台()
        except Exception as _e:
            _dbg("桌面壳", f"退出清理远控服务失败: {type(_e).__name__}: {_e}")

    atexit.register(_清理)

    if not 等待后端就绪(actual_port, timeout=8.0):
        _弹窗报错("拾卷启动超时", f"后端服务在 127.0.0.1:{actual_port} 未能就绪。")
        _清理()
        return 1

    has_modern = 远控服务._现代前端构建目录() is not None
    entry_url = 构造入口地址(actual_port, token, use_modern=has_modern)
    origin = f"http://127.0.0.1:{actual_port}"

    if no_open:
        _记录日志(f"[OK] 拾卷现代后端已就绪: {origin}/app")
        try:
            while 远控服务.运行中():
                time.sleep(0.5)
        except KeyboardInterrupt:
            pass  # 刻意静默: Ctrl+C 正常退出
        finally:
            _清理()
        return 0

    webview_mod = None if browser_only else _尝试导入pywebview()
    if webview_mod is not None:
        global _活动桌面桥
        icon_path = _定位应用图标()
        api = DesktopApi(backend_origin=origin, shell_mode="pywebview", icon_path=icon_path)
        _活动桌面桥 = api
        try:
            win_kwargs = dict(
                title="拾卷 · Shijuan",
                url=entry_url,
                width=1280,
                height=820,
                min_size=(960, 640),
                js_api=api,
                background_color="#0e1015",
            )
            try:
                win = webview_mod.create_window(**win_kwargs)
            except TypeError:
                win_kwargs.pop("background_color", None)
                win = webview_mod.create_window(**win_kwargs)
            api.bind_window(win)
            events = getattr(win, "events", None)
            if events is not None and hasattr(events, "closing"):
                try:
                    events.closing += api.on_window_closing
                except Exception as _e:
                    _dbg("桌面壳", f"绑定窗口 closing 事件失败: {type(_e).__name__}: {_e}")
            try:
                webview_mod.start(debug=bool(debug), icon=icon_path)
            except TypeError:
                webview_mod.start(debug=bool(debug))
            return 0
        finally:
            api.cleanup_tray()
            if _活动桌面桥 is api:
                _活动桌面桥 = None
            _清理()

    # 降级路径: 优先 Edge/Chrome 独立应用窗口 (配独立 profile 保证关窗即停服), 否则默认浏览器
    browser_exe = _查找独立应用浏览器()
    proc = None
    try:
        if browser_exe:
            profile_dir = _独立应用配置目录()
            _记录日志(f"[INFO] 未检测到 pywebview，已使用独立应用窗口打开: {origin}/app")
            proc = subprocess.Popen([
                browser_exe,
                f"--app={entry_url}",
                f"--user-data-dir={profile_dir}",
                "--no-first-run",
                "--no-default-browser-check",
                "--window-size=1280,820",
            ])
        else:
            _记录日志(f"[INFO] 未检测到 pywebview，已在默认浏览器打开: {origin}/app")
            webbrowser.open(entry_url)
        if proc is not None:
            proc.wait()
        else:
            while 远控服务.运行中():
                time.sleep(0.5)
        return 0
    except KeyboardInterrupt:
        return 0
    finally:
        _清理()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="拾卷现代桌面壳 (WebView2 / 浏览器独立窗口)")
    parser.add_argument("--host", default=None, help="覆盖监听地址 (默认按远控配置或 127.0.0.1)")
    parser.add_argument("--port", type=int, default=None, help="覆盖监听端口 (默认 8760, 冲突自动顺延)")
    parser.add_argument("--browser-only", action="store_true", help="强制使用独立浏览器窗口而非 pywebview")
    parser.add_argument("--no-open", action="store_true", help="仅启动服务不自动弹窗")
    parser.add_argument("--debug", action="store_true", help="开启 WebView 调试工具")
    args = parser.parse_args(argv)
    return 启动桌面端(
        host=args.host,
        port=args.port,
        browser_only=args.browser_only,
        no_open=args.no_open,
        debug=args.debug,
    )


if __name__ == "__main__":
    sys.exit(main())
