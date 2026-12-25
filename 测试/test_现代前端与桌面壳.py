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


if __name__ == "__main__":
    unittest.main()
