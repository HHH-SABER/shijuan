# -*- coding: utf-8 -*-
"""Phase 4 现代前端托管与桌面壳回归测试 (完全离线)。"""
import os
import re
import socket
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

_ROOT = Path(__file__).resolve().parents[1]
_SRC = _ROOT / "源码"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from fastapi.testclient import TestClient  # noqa: E402
import desktop_shell  # noqa: E402
from 远控 import 服务 as 远控服务  # noqa: E402


class Test现代前端静态托管(unittest.TestCase):
    """验证 /app 与 /assets/* 托管、缓存头及路径穿越防护。"""

    def setUp(self):
        self.client = TestClient(远控服务.app)

    def test_app入口与静态资源可正常访问(self):
        dist = 远控服务._现代前端构建目录()
        if dist is None:
            self.skipTest("尚未构建 源码/远控/web_dist")

        resp = self.client.get("/app")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("text/html", resp.headers.get("content-type", ""))
        self.assertIn('name="color-scheme"', resp.text)

        # 提取编译生成的 JS / CSS 路径并验证真实可读
        refs = re.findall(r'(?:src|href)="(/assets/[^"]+)"', resp.text)
        self.assertGreaterEqual(len(refs), 2, "index.html 应至少引用 JS 与 CSS 两个资源")
        for url in refs:
            r = self.client.get(url)
            self.assertEqual(r.status_code, 200, f"静态资源读取失败: {url}")
            self.assertIn("immutable", r.headers.get("cache-control", ""))

    def test_静态资源拒绝路径穿越(self):
        resp = self.client.get("/assets/../../爬虫.py")
        self.assertIn(resp.status_code, (400, 404))
        resp2 = self.client.get("/assets/%2e%2e/%2e%2e/爬虫.py")
        self.assertIn(resp2.status_code, (400, 404))


class Test桌面壳逻辑(unittest.TestCase):
    """离线验证端口挑选、入口 URL 构造、DesktopApi 与双容器启动/降级流程。"""

    def test_启动现代界面bat必须纯ASCII且CRLF换行(self):
        """Windows cmd.exe 对 LF 换行与 UTF-8 中文偏移敏感, 必须锁死纯 ASCII + CRLF。"""
        bat = _ROOT / "启动现代界面.bat"
        raw = bat.read_bytes()
        # 纯 7-bit ASCII
        raw.decode("ascii")
        self.assertIn(b"\r\n", raw, "启动现代界面.bat 必须使用 CRLF 换行")
        # 去掉合法 CRLF 后不应残留孤立 LF
        self.assertNotIn(b"\n", raw.replace(b"\r\n", b""), "启动现代界面.bat 存在裸 LF 换行")

    def test_无控制台模式下后台启动uvicorn不因isatty崩溃(self):
        """回归锁死: pythonw.exe / PyInstaller --noconsole 下 stdout/stderr 为 None 也能配置 uvicorn。"""
        port = desktop_shell.选可用端口("127.0.0.1", 18795)
        with mock.patch.object(sys, "stdout", None), \
             mock.patch.object(sys, "stderr", None):
            thread = 远控服务.后台启动(host="127.0.0.1", port=port, force=True)
            try:
                self.assertIsNotNone(thread, "无控制台模式下后台启动不得失败")
                self.assertTrue(desktop_shell.等待后端就绪(port, timeout=6.0))
            finally:
                远控服务.停止后台()

    def test_构造入口地址编码token(self):
        url = desktop_shell.构造入口地址(8760, "abc+123/=", use_modern=True)
        self.assertTrue(url.startswith("http://127.0.0.1:8760/app?k="))
        self.assertIn("abc%2B123%2F%3D", url)

        legacy = desktop_shell.构造入口地址(9000, "tok", use_modern=False)
        self.assertEqual(legacy, "http://127.0.0.1:9000/?k=tok")

    def test_首选端口被占时自动顺延空闲端口(self):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as holder:
            holder.bind(("127.0.0.1", 0))
            holder.listen(1)
            busy_port = holder.getsockname()[1]
            picked = desktop_shell.选可用端口("127.0.0.1", busy_port)
            self.assertGreater(picked, 0)
            self.assertNotEqual(picked, busy_port)

    def test_DesktopApi运行态摘要不泄露凭据且拒绝协议路径(self):
        api = desktop_shell.DesktopApi("http://127.0.0.1:8760", shell_mode="pywebview")
        info = api.get_runtime_info()
        self.assertEqual(info["shell"], "pywebview")
        self.assertEqual(info["backend_origin"], "http://127.0.0.1:8760")
        self.assertNotIn("token", info)

        bad = api.open_in_explorer("https://example.com")
        self.assertFalse(bad["ok"])
        missing = api.open_in_explorer(os.path.join(tempfile.gettempdir(), "shijuan_nonexistent_xyz_999"))
        self.assertFalse(missing["ok"])

    def test_有pywebview时走原生窗口并在关闭后停服(self):
        fake_webview = mock.MagicMock()
        fake_win = mock.MagicMock()
        fake_webview.create_window.return_value = fake_win

        with mock.patch("远控.配置.取配置", return_value={"启用": False, "绑定": "0.0.0.0", "端口": 8760, "token": "secret123"}), \
             mock.patch("远控.服务.后台启动", return_value=mock.MagicMock()) as m_start, \
             mock.patch("远控.服务.停止后台") as m_stop, \
             mock.patch("远控.服务._现代前端构建目录", return_value=Path(".")), \
             mock.patch.object(desktop_shell, "选可用端口", return_value=18760), \
             mock.patch.object(desktop_shell, "等待后端就绪", return_value=True), \
             mock.patch.object(desktop_shell, "_尝试导入pywebview", return_value=fake_webview):
            rc = desktop_shell.启动桌面端()

        self.assertEqual(rc, 0)
        # 局域网远控关闭时应强制仅绑定 127.0.0.1 且传 force=True
        m_start.assert_called_once_with(host="127.0.0.1", port=18760, force=True)
        fake_webview.create_window.assert_called_once()
        kwargs = fake_webview.create_window.call_args.kwargs
        self.assertEqual(kwargs["url"], "http://127.0.0.1:18760/app?k=secret123")
        fake_webview.start.assert_called_once()
        m_stop.assert_called()

    def test_无pywebview时降级为独立应用浏览器窗口(self):
        fake_proc = mock.MagicMock()
        with mock.patch("远控.配置.取配置", return_value={"启用": True, "绑定": "127.0.0.1", "端口": 8760, "token": "tok99"}), \
             mock.patch("远控.服务.后台启动", return_value=mock.MagicMock()), \
             mock.patch("远控.服务.停止后台") as m_stop, \
             mock.patch("远控.服务._现代前端构建目录", return_value=Path(".")), \
             mock.patch.object(desktop_shell, "选可用端口", return_value=18761), \
             mock.patch.object(desktop_shell, "等待后端就绪", return_value=True), \
             mock.patch.object(desktop_shell, "_尝试导入pywebview", return_value=None), \
             mock.patch.object(desktop_shell, "_查找独立应用浏览器", return_value=r"C:\fake\msedge.exe"), \
             mock.patch("desktop_shell.subprocess.Popen", return_value=fake_proc) as m_popen:
            rc = desktop_shell.启动桌面端()

        self.assertEqual(rc, 0)
        cmd = m_popen.call_args.args[0]
        self.assertEqual(cmd[0], r"C:\fake\msedge.exe")
        self.assertEqual(cmd[1], "--app=http://127.0.0.1:18761/app?k=tok99")
        self.assertTrue(any(str(a).startswith("--user-data-dir=") for a in cmd), "应使用独立应用配置目录以绑定关窗生命周期")
        fake_proc.wait.assert_called_once()
        m_stop.assert_called()

    def test_窗口关闭拦截按偏好分流询问托盘与退出(self):
        fake_win = mock.MagicMock()
        api = desktop_shell.DesktopApi("http://127.0.0.1:8760")
        api.bind_window(fake_win)

        # 1) ask: 取消直接关闭并推送 window_close_requested 事件
        with mock.patch.object(desktop_shell, "读取关闭行为偏好", return_value="ask"), \
             mock.patch.object(desktop_shell, "_统计运行中任务数", return_value=2), \
             mock.patch("远控.事件总线.总线.发布") as m_pub:
            self.assertFalse(api.on_window_closing())
            m_pub.assert_called_once_with("window_close_requested", {"running": 2})

        # 2) tray: 取消关闭并异步隐藏到托盘
        with mock.patch.object(desktop_shell, "读取关闭行为偏好", return_value="tray"), \
             mock.patch.object(api, "hide_to_tray") as m_hide:
            self.assertFalse(api.on_window_closing())
            import time as _t
            _t.sleep(0.08)
            m_hide.assert_called_once()

        # 3) exit: 放行关闭
        with mock.patch.object(desktop_shell, "读取关闭行为偏好", return_value="exit"):
            self.assertTrue(api.on_window_closing())

    def test_托盘隐藏先建托盘失败时不隐藏窗口并支持恢复与记住偏好(self):
        fake_win = mock.MagicMock()
        api = desktop_shell.DesktopApi("http://127.0.0.1:8760")
        api.bind_window(fake_win)

        # 托盘启动失败时严禁隐藏窗口
        with mock.patch("gui_components.tray.启动托盘", side_effect=RuntimeError("no tray")):
            res_fail = api.hide_to_tray()
            self.assertFalse(res_fail["ok"])
            fake_win.hide.assert_not_called()

        # 托盘启动成功后隐藏窗口、发气泡，并支持显示恢复与彻底退出
        fake_icon = mock.MagicMock()
        with mock.patch("gui_components.tray.启动托盘", return_value=fake_icon) as m_start_tray, \
             mock.patch("gui_components.tray.停止托盘") as m_stop_tray, \
             mock.patch.object(desktop_shell, "保存关闭行为偏好", return_value=True) as m_save:
            res_ok = api.resolve_close("tray", remember=True)
            self.assertTrue(res_ok["ok"])
            m_save.assert_called_once_with("tray")
            m_start_tray.assert_called_once()
            fake_win.hide.assert_called_once()
            fake_icon.notify.assert_called_once()

            res_show = api.show_window()
            self.assertTrue(res_show["ok"])
            fake_win.show.assert_called_once()
            fake_win.restore.assert_called_once()

            res_exit = api.resolve_close("exit", remember=False)
            self.assertTrue(res_exit["ok"])
            self.assertTrue(api._force_exit)
            m_stop_tray.assert_called_once_with(fake_icon)
            import time as _t
            _t.sleep(0.1)
            fake_win.destroy.assert_called_once()

    def test_关闭行为偏好兼容旧配置并支持后端设置校验与解析路由(self):
        import json as _json
        import shutil as _shutil
        import tempfile as _tf
        from fastapi.testclient import TestClient
        import 界面偏好
        from 远控 import 服务, 管理路由, 配置

        tmp_dir = Path(_tf.mkdtemp(prefix="shijuan_close_pref_"))
        try:
            data_dir = tmp_dir / "数据"
            data_dir.mkdir(parents=True, exist_ok=True)
            (data_dir / "客户端配置.json").write_text(
                _json.dumps({"关闭行为": "托盘"}, ensure_ascii=False), encoding="utf-8"
            )
            cfg_val = {"启用": True, "端口": 8760, "绑定": "127.0.0.1", "token": "testtoken"}
            界面偏好.清空缓存()
            with mock.patch("_path_utils.get_state_root", return_value=str(tmp_dir)), \
                 mock.patch.object(desktop_shell, "get_state_root", return_value=str(tmp_dir)), \
                 mock.patch.object(管理路由, "get_state_root", return_value=str(tmp_dir)), \
                 mock.patch.object(配置, "取配置", return_value=cfg_val), \
                 mock.patch.object(服务, "取配置", return_value=cfg_val), \
                 mock.patch.object(管理路由, "取配置", return_value=cfg_val):
                界面偏好.清空缓存()
                self.assertEqual(desktop_shell.读取关闭行为偏好(), "tray")

                client = TestClient(服务.app)
                r_bad = client.put(
                    "/api/v1/admin/settings?k=testtoken",
                    json={"偏好": {"关闭行为": "invalid"}},
                )
                self.assertEqual(r_bad.status_code, 400)

                r_ok = client.put(
                    "/api/v1/admin/settings?k=testtoken",
                    json={"偏好": {"关闭行为": "ask"}},
                )
                self.assertEqual(r_ok.status_code, 200)
                self.assertEqual(r_ok.json()["偏好"]["关闭行为"], "ask")

                fake_bridge = mock.MagicMock()
                fake_bridge.resolve_close.return_value = {"ok": True, "action": "tray"}
                with mock.patch.object(desktop_shell, "取活动桌面桥", return_value=fake_bridge):
                    r_res = client.post(
                        "/api/v1/admin/local/window-close-resolve?k=testtoken",
                        json={"action": "tray", "remember": True},
                    )
                    self.assertEqual(r_res.status_code, 200)
                    fake_bridge.resolve_close.assert_called_once_with("tray", remember=True)
        finally:
            界面偏好.清空缓存()
            _shutil.rmtree(tmp_dir, ignore_errors=True)

    def test_现代前端构建产物包含关闭隐藏托盘弹窗与设置文案(self):
        assets_dir = Path(__file__).resolve().parents[1] / "源码" / "远控" / "web_dist" / "assets"
        if not assets_dir.is_dir():
            self.skipTest("未构建现代前端产物 源码/远控/web_dist/assets")
        js_files = list(assets_dir.glob("*.js"))
        self.assertTrue(js_files)
        bundle = "\n".join(p.read_text(encoding="utf-8", errors="ignore") for p in js_files)
        for marker in ("window_close_requested", "隐藏到托盘", "记住我的选择", "关闭主窗口时"):
            self.assertIn(marker, bundle)


if __name__ == "__main__":
    unittest.main()
