# -*- coding: utf-8 -*-
"""Phase 5 安装模式路径契约、更新形态识别与 Inno Setup / WiX MSI 安装包脚本验证 (完全离线)。"""
import hashlib
import importlib.util
import os
import shutil
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

_ROOT = Path(__file__).resolve().parents[1]
_SRC = _ROOT / "源码"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

import _path_utils as PU  # noqa: E402
import 网站清单  # noqa: E402
import 更新检查 as U  # noqa: E402


def _load_build_installer():
    p = _ROOT / "脚本" / "build_installer.py"
    spec = importlib.util.spec_from_file_location("build_installer_mod", str(p))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Test安装模式路径契约(unittest.TestCase):
    """验证 Program Files 只读安装场景下, 配置/台账/默认书库安全分离且不破坏便携与源码模式。"""

    def setUp(self):
        self._tmp = tempfile.mkdtemp(prefix="shijuan_inst_")
        self._base = os.path.join(self._tmp, "ProgramFiles", "Shijuan")
        self._res = os.path.join(self._tmp, "meipass")
        self._local = os.path.join(self._tmp, "LocalAppData")
        self._home = os.path.join(self._tmp, "UserHome")
        for d in (self._base, self._res, self._local, self._home):
            os.makedirs(d, exist_ok=True)
        self._old_state_root = PU._STATE_ROOT
        self._old_local = os.environ.get("LOCALAPPDATA")
        self._old_ledger = os.environ.get("NC_LEDGER_PATH")
        PU._STATE_ROOT = None
        os.environ["LOCALAPPDATA"] = self._local
        os.environ.pop("NC_LEDGER_PATH", None)

    def tearDown(self):
        PU._STATE_ROOT = self._old_state_root
        if self._old_local is None:
            os.environ.pop("LOCALAPPDATA", None)
        else:
            os.environ["LOCALAPPDATA"] = self._old_local
        if self._old_ledger is None:
            os.environ.pop("NC_LEDGER_PATH", None)
        else:
            os.environ["NC_LEDGER_PATH"] = self._old_ledger
        shutil.rmtree(self._tmp, ignore_errors=True)

    def test_installed_flag触发安装模式并分离配置输出与台账(self):
        Path(self._base, "installed.flag").write_text("# marker\n", encoding="utf-8")
        Path(self._res, "站点配置.json").write_text('{"sites": []}', encoding="utf-8")

        with mock.patch.object(PU, "is_frozen", return_value=True), \
             mock.patch.object(PU, "get_app_base_dir", return_value=self._base), \
             mock.patch.object(PU, "get_resource_dir", return_value=self._res), \
             mock.patch("os.path.expanduser", return_value=self._home):
            self.assertTrue(PU.is_installed_mode())
            self.assertEqual(PU.get_distribution_mode(), "installed")

            cfg_file = PU.resolve_data_file("站点配置.json")
            expected_cfg = os.path.join(self._local, "拾卷", "配置", "站点配置.json")
            self.assertEqual(os.path.normcase(cfg_file), os.path.normcase(expected_cfg))
            self.assertTrue(os.path.isfile(cfg_file))

            out_dir = PU.get_default_output_dir()
            expected_out = os.path.join(self._home, "Documents", "拾卷")
            self.assertEqual(os.path.normcase(out_dir), os.path.normcase(expected_out))
            self.assertTrue(os.path.isdir(out_dir))

            rel_out = PU.resolve_output_dir("子库")
            self.assertEqual(
                os.path.normcase(rel_out),
                os.path.normcase(os.path.join(self._local, "拾卷", "子库")),
            )

            ledger = 网站清单.文件路径()
            self.assertEqual(
                os.path.normcase(ledger),
                os.path.normcase(os.path.join(self._local, "拾卷", "网站清单.txt")),
            )

    def test_便携标记优先于安装标记且源码模式永不触发安装模式(self):
        Path(self._base, "installed.flag").write_text("# marker\n", encoding="utf-8")
        Path(self._base, "便携模式.flag").write_text("", encoding="utf-8")

        with mock.patch.object(PU, "is_frozen", return_value=True), \
             mock.patch.object(PU, "get_app_base_dir", return_value=self._base):
            self.assertTrue(PU.is_portable_mode())
            self.assertFalse(PU.is_installed_mode())
            self.assertEqual(PU.get_distribution_mode(), "portable")

        with mock.patch.object(PU, "is_frozen", return_value=False), \
             mock.patch.object(PU, "get_app_base_dir", return_value=self._base):
            self.assertFalse(PU.is_installed_mode())
            self.assertEqual(PU.get_distribution_mode(), "source")

    def test_冻结态基目录不可写时自动切换安装模式(self):
        with mock.patch.object(PU, "is_frozen", return_value=True), \
             mock.patch.object(PU, "get_app_base_dir", return_value=self._base), \
             mock.patch.object(PU, "_目录可写", return_value=False):
            self.assertTrue(PU.is_installed_mode())
            self.assertEqual(PU.get_distribution_mode(), "installed")


class Test更新检查分发形态匹配(unittest.TestCase):
    """验证更新检查按安装版 / 便携版区分推荐下载资产。"""

    def test_安装版优先推荐Setup与MSI_便携版推荐单文件(self):
        assets = [
            {"name": "novel-crawler-v3.0.0.exe", "browser_download_url": "https://dl/portable.exe", "size": 100},
            {"name": "novel-crawler-v3.0.0.exe.sha256", "browser_download_url": "https://dl/p.sha256", "size": 1},
            {"name": "shijuan-v3.0.0-x64-setup.exe", "browser_download_url": "https://dl/setup.exe", "size": 90},
            {"name": "shijuan-v3.0.0-x64.msi", "browser_download_url": "https://dl/app.msi", "size": 95},
        ]
        fake_resp = mock.Mock()
        fake_resp.json.return_value = {
            "tag_name": "v3.0.0",
            "html_url": "https://github.com/HHH-SABER/shijuan/releases/tag/v3.0.0",
            "assets": assets,
        }
        fake_resp.raise_for_status.return_value = None

        with mock.patch.object(U.socket, "getaddrinfo", return_value=[(2, 1, 6, "", ("140.82.112.6", 443))]), \
             mock.patch("requests.get", return_value=fake_resp), \
             mock.patch.object(U, "取当前版本", return_value="2.8.0"), \
             mock.patch.object(U, "获取分发形态", return_value="installed"):
            res = U.检查更新()
        self.assertEqual(res["分发形态"], "installed")
        self.assertEqual(res["推荐资产"]["名称"], "shijuan-v3.0.0-x64-setup.exe")

        with mock.patch.object(U.socket, "getaddrinfo", return_value=[(2, 1, 6, "", ("140.82.112.6", 443))]), \
             mock.patch("requests.get", return_value=fake_resp), \
             mock.patch.object(U, "取当前版本", return_value="2.8.0"), \
             mock.patch.object(U, "获取分发形态", return_value="portable"):
            res2 = U.检查更新()
        self.assertEqual(res2["分发形态"], "portable")
        self.assertEqual(res2["推荐资产"]["名称"], "novel-crawler-v3.0.0.exe")


class Test安装包脚本与构建驱动(unittest.TestCase):
    """静态校验 Inno Setup (.iss / .isl)、WiX MSI (.wxs) 与 build_installer.py 契约。"""

    def test_Inno脚本结构完整且双语与安装标记齐备(self):
        iss = (_ROOT / "脚本" / "installer" / "shijuan.iss").read_text(encoding="utf-8")
        isl = (_ROOT / "脚本" / "installer" / "ChineseSimplified.isl").read_text(encoding="utf-8")
        self.assertIn("AppId={{8F6C4B2A-7D31-4E9B-9C52-4A7E2D1B8F05}}", iss)
        self.assertIn("PrivilegesRequired=lowest", iss)
        self.assertIn("PrivilegesRequiredOverridesAllowed=dialog", iss)
        self.assertIn('Name: "chinesesimplified"', iss)
        self.assertIn('Name: "english"', iss)
        self.assertIn('Source: "installed.flag"', iss)
        self.assertIn("抓取结果\\*", iss)
        self.assertIn("LanguageName=简体中文", isl)
        self.assertTrue((_ROOT / "脚本" / "installer" / "installed.flag").is_file())

    def test_WiX_MSI脚本XML合法且包含MajorUpgrade与固定UpgradeCode(self):
        wxs_path = _ROOT / "脚本" / "installer" / "shijuan.wxs"
        tree = ET.parse(str(wxs_path))
        root = tree.getroot()
        ns = {"w": "http://wixtoolset.org/schemas/v4/wxs"}
        pkg = root.find("w:Package", ns)
        self.assertIsNotNone(pkg)
        self.assertEqual(pkg.attrib.get("UpgradeCode"), "7B2E9A41-5C83-4F1D-A6E0-3D9C1F482B19")
        self.assertIsNotNone(pkg.find("w:MajorUpgrade", ns))
        raw = wxs_path.read_text(encoding="utf-8")
        self.assertIn('Source="installed.flag"', raw)
        self.assertIn("便携模式.flag", raw)

    def test_build_installer辅助函数行为正确(self):
        mod = _load_build_installer()
        self.assertEqual(mod.规范化MSI版本("v2.8.3-beta"), "2.8.3")
        self.assertEqual(mod.规范化MSI版本("2.9"), "2.9.0")
        self.assertTrue(callable(mod._注册表查安装目录))
        with tempfile.TemporaryDirectory() as td:
            sample = Path(td) / "demo.msi"
            sample.write_bytes(b"shijuan-msi-payload")
            sha_path = mod.写SHA256(sample)
            expected = hashlib.sha256(b"shijuan-msi-payload").hexdigest().lower()
            self.assertEqual(sha_path.read_text(encoding="ascii").strip(), f"{expected}  demo.msi")

    def test_浏览器插件包含DOM中继权限与按钮(self):
        manifest = (_ROOT / "插件" / "manifest.json").read_text(encoding="utf-8")
        popup_html = (_ROOT / "插件" / "popup.html").read_text(encoding="utf-8")
        popup_js = (_ROOT / "插件" / "popup.js").read_text(encoding="utf-8")
        bg_js = (_ROOT / "插件" / "background.js").read_text(encoding="utf-8")
        self.assertIn('"scripting"', manifest)
        self.assertIn('id="pushDom"', popup_html)
        self.assertIn("type: 'pushDom'", popup_js)
        self.assertIn("调接口('/dom'", bg_js)


if __name__ == "__main__":
    unittest.main()
