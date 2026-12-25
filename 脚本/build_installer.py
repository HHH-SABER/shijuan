# -*- coding: utf-8 -*-
"""拾卷 Windows 安装包一键构建驱动 (Phase 5 · T5.3 / T5.4)。

支持从 PyInstaller `--mode onedir` 产物生成:
  - Inno Setup 6 双语向导安装程序 (`shijuan-v<VER>-x64-setup.exe`)
  - WiX Toolset v5 MSI 企业/低误报安装包 (`shijuan-v<VER>-x64.msi`)
并为每个产物生成对应 `.sha256` 校验文件。

用法示例:
  .runtime\\python314\\python.exe 脚本\\build_installer.py --target all
  .runtime\\python314\\python.exe 脚本\\build_installer.py --target inno --version 2.8.0
  .runtime\\python314\\python.exe 脚本\\build_installer.py --target msi --build-onedir
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import List, Optional

ROOT = Path(__file__).resolve().parent.parent
INSTALLER_DIR = ROOT / "脚本" / "installer"
VERSION_FILE = ROOT / "脚本" / "版本.json"


def 读取版本号(explicit: Optional[str] = None) -> str:
    if explicit:
        return str(explicit).strip().lstrip("vV")
    try:
        data = json.loads(VERSION_FILE.read_text(encoding="utf-8"))
        return str(data.get("版本", "0.0.0")).strip()
    except OSError:
        return "0.0.0"


def 规范化MSI版本(ver: str) -> str:
    """MSI Version 要求最多 3~4 段纯数字 (如 2.8.0 或 2.8.0.0), 去除后缀。"""
    import re
    nums = re.findall(r"\d+", ver or "")
    if not nums:
        return "0.0.1"
    while len(nums) < 3:
        nums.append("0")
    return ".".join(nums[:4])


def _注册表查安装目录(关键词: str) -> List[str]:
    """只读查询 Windows 卸载注册表中的已安装软件目录 (兼容 64/32 位与当前用户)。"""
    if sys.platform != "win32":
        return []
    hits: List[str] = []
    try:
        import winreg
    except ImportError:
        return hits
    roots = (
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_CURRENT_USER, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
    )
    kw = 关键词.lower()
    for hive, subkey in roots:
        try:
            with winreg.OpenKey(hive, subkey) as key:
                count = winreg.QueryInfoKey(key)[0]
                for i in range(count):
                    try:
                        name = winreg.EnumKey(key, i)
                        with winreg.OpenKey(key, name) as item:
                            display, _ = winreg.QueryValueEx(item, "DisplayName")
                            if kw not in str(display).lower():
                                continue
                            loc, _ = winreg.QueryValueEx(item, "InstallLocation")
                            loc_str = str(loc or "").strip().strip('"')
                            if loc_str and os.path.isdir(loc_str) and loc_str not in hits:
                                hits.append(loc_str)
                    except OSError:
                        continue
        except OSError:
            continue
    return hits


def 查找ISCC() -> Optional[str]:
    候选 = [
        shutil.which("ISCC"),
        shutil.which("iscc"),
        r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
        r"C:\Program Files\Inno Setup 6\ISCC.exe",
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Inno Setup 6", "ISCC.exe"),
        r"C:\Program Files (x86)\Inno Setup 7\ISCC.exe",
        r"C:\Program Files\Inno Setup 7\ISCC.exe",
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Inno Setup 7", "ISCC.exe"),
    ]
    for loc in _注册表查安装目录("Inno Setup"):
        候选.append(os.path.join(loc, "ISCC.exe"))
    for p in 候选:
        if p and os.path.isfile(p):
            return p
    return None


def 查找WiX() -> Optional[str]:
    候选 = [
        shutil.which("wix"),
        os.path.join(os.path.expanduser("~"), ".dotnet", "tools", "wix.exe"),
    ]
    for loc in _注册表查安装目录("WiX"):
        候选.append(os.path.join(loc, "wix.exe"))
        候选.append(os.path.join(loc, "bin", "wix.exe"))
    for p in 候选:
        if p and os.path.isfile(p):
            return p
    return None


def 写SHA256(artifact: Path) -> Path:
    h = hashlib.sha256()
    with artifact.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    digest = h.hexdigest().lower()
    sha_file = artifact.with_name(artifact.name + ".sha256")
    sha_file.write_text(f"{digest}  {artifact.name}\n", encoding="ascii")
    return sha_file


def 构建Inno命令(iscc_exe: str, version: str, source_dir: Path, output_dir: Path) -> List[str]:
    return [
        iscc_exe,
        f"/DMyAppVersion={version}",
        f"/DSourceDir={source_dir.resolve()}",
        f"/DOutputDir={output_dir.resolve()}",
        str((INSTALLER_DIR / "shijuan.iss").resolve()),
    ]


def 构建WiX命令(wix_exe: str, version: str, source_dir: Path, output_msi: Path) -> List[str]:
    return [
        wix_exe,
        "build",
        "-arch", "x64",
        "-pdbtype", "none",
        "-d", f"Version={规范化MSI版本(version)}",
        "-d", f"SourceDir={source_dir.resolve()}",
        "-o", str(output_msi.resolve()),
        str((INSTALLER_DIR / "shijuan.wxs").resolve()),
    ]


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="构建拾卷 Windows 安装包 (Inno Setup / WiX MSI)")
    parser.add_argument("--target", choices=["inno", "msi", "all"], default="all",
                        help="要构建的安装包类型")
    parser.add_argument("--version", default=None, help="指定版本号 (默认读取 脚本/版本.json)")
    parser.add_argument("--source-dir", default=str(ROOT / "dist" / "拾卷"),
                        help="PyInstaller --mode onedir 产物目录")
    parser.add_argument("--output-dir", default=str(ROOT / "dist" / "installers"),
                        help="安装包输出目录")
    parser.add_argument("--build-onedir", action="store_true",
                        help="先调用 build_exe.py --mode onedir --no-bump 构建底层程序目录")
    parser.add_argument("--ui", choices=["flet", "modern"], default="flet",
                        help="配合 --build-onedir 使用的界面入口")
    args = parser.parse_args(argv)

    version = 读取版本号(args.version)
    source_dir = Path(args.source_dir)
    output_dir = Path(args.output_dir)

    if args.build_onedir:
        cmd = [
            sys.executable,
            str(ROOT / "脚本" / "build_exe.py"),
            "--mode", "onedir",
            "--ui", args.ui,
            "--version", version,
            "--skip-smoke",
        ]
        print("[STEP] 正在构建 onedir 底层产物:", " ".join(cmd))
        rc = subprocess.call(cmd, cwd=str(ROOT))
        if rc != 0:
            print(f"[ERROR] build_exe.py 失败 (exit={rc})")
            return rc

    if not (source_dir / "拾卷.exe").is_file():
        print(f"[ERROR] 未找到 onedir 产物: {source_dir / '拾卷.exe'}")
        print("        请先运行: .runtime\\python314\\python.exe 脚本\\build_exe.py --mode onedir --no-bump")
        return 2

    output_dir.mkdir(parents=True, exist_ok=True)
    generated: List[Path] = []

    if args.target in ("inno", "all"):
        iscc = 查找ISCC()
        if not iscc:
            print("[ERROR] 未找到 Inno Setup 6 (ISCC.exe)。安装方式: winget install JRSoftware.InnoSetup")
            return 3
        cmd = 构建Inno命令(iscc, version, source_dir, output_dir)
        print("[STEP] 编译 Inno Setup 安装包:", " ".join(cmd))
        rc = subprocess.call(cmd, cwd=str(INSTALLER_DIR))
        if rc != 0:
            return rc
        setup_exe = output_dir / f"shijuan-v{version}-x64-setup.exe"
        if setup_exe.is_file():
            写SHA256(setup_exe)
            generated.append(setup_exe)

    if args.target in ("msi", "all"):
        wix = 查找WiX()
        if not wix:
            print("[ERROR] 未找到 WiX Toolset CLI (wix)。安装方式: dotnet tool install --global wix")
            return 4
        msi_path = output_dir / f"shijuan-v{version}-x64.msi"
        cmd = 构建WiX命令(wix, version, source_dir, msi_path)
        print("[STEP] 编译 WiX MSI 安装包:", " ".join(cmd))
        rc = subprocess.call(cmd, cwd=str(INSTALLER_DIR))
        if rc != 0:
            return rc
        if msi_path.is_file():
            写SHA256(msi_path)
            generated.append(msi_path)

    print("[OK] 安装包构建完成:")
    for item in generated:
        print(f"  - {item} ({item.stat().st_size / 1024 / 1024:.2f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
