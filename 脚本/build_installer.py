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
MIN_INSTALLER_BYTES = 10 * 1024 * 1024

_通用排除目录 = {"抓取结果", "__pycache__"}
_通用排除文件 = {"网站清单.txt", "便携模式.flag", "installed.flag", "安装模式.flag"}
_公开排除目录 = {"站点适配_本地"}
_公开排除文件 = {"站点配置.json"}


def _准备分级源目录(source_dir: Path, edition: str, stage_dir: Path) -> Path:
    """按 edition ('public' | 'local') 用硬链接构造洁净暂存目录。

    既保证 Inno 与 WiX v5 接收完全一致的输入树、杜绝 WiX v5 因不存在子目录触发 WIX8601 产空包，
    又在公开版彻底剥离任意深度的 站点适配_本地 与 站点配置.json。
    """
    is_local = edition == "local"
    if stage_dir.exists():
        shutil.rmtree(stage_dir, ignore_errors=True)
    stage_dir.mkdir(parents=True, exist_ok=True)
    skip_dirs = set(_通用排除目录) | (set() if is_local else _公开排除目录)
    skip_files = set(_通用排除文件) | (set() if is_local else _公开排除文件)

    src_root = source_dir.resolve()
    for cur_root, dirs, files in os.walk(src_root):
        dirs[:] = [
            d for d in dirs
            if d not in skip_dirs and not d.startswith("browser_profile_")
        ]
        rel = os.path.relpath(cur_root, src_root)
        dst_dir = stage_dir if rel == "." else (stage_dir / rel)
        dst_dir.mkdir(parents=True, exist_ok=True)
        for fn in files:
            if fn in skip_files or fn.endswith(".checkpoint.json"):
                continue
            src_f = Path(cur_root) / fn
            dst_f = dst_dir / fn
            try:
                os.link(src_f, dst_f)
            except OSError:
                shutil.copy2(src_f, dst_f)

    if not is_local:
        for cur_root, dirs, files in os.walk(stage_dir):
            if "站点适配_本地" in dirs or "站点配置.json" in files:
                raise RuntimeError(f"公开版暂存目录仍存在私有文件: {cur_root}")
    return stage_dir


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


def 构建Inno命令(
    iscc_exe: str,
    version: str,
    source_dir: Path,
    output_dir: Path,
    edition: str = "public",
) -> List[str]:
    is_local = edition == "local"
    suffix = "-local" if is_local else ""
    extra_excludes = (
        ""
        if is_local
        else r",站点适配_本地\*,_internal\站点适配_本地\*,站点配置.json,_internal\站点配置.json"
    )
    return [
        iscc_exe,
        f"/DMyAppVersion={version}",
        f"/DSourceDir={source_dir.resolve()}",
        f"/DOutputDir={output_dir.resolve()}",
        f"/DEditionSuffix={suffix}",
        f"/DExtraExcludes={extra_excludes}",
        str((INSTALLER_DIR / "shijuan.iss").resolve()),
    ]


def 构建WiX命令(
    wix_exe: str,
    version: str,
    source_dir: Path,
    output_msi: Path,
    edition: str = "public",
) -> List[str]:
    exclude_private = "0" if edition == "local" else "1"
    return [
        wix_exe,
        "build",
        "-arch", "x64",
        "-pdbtype", "none",
        "-d", f"Version={规范化MSI版本(version)}",
        "-d", f"SourceDir={source_dir.resolve()}",
        "-d", f"ExcludePrivate={exclude_private}",
        "-o", str(output_msi.resolve()),
        str((INSTALLER_DIR / "shijuan.wxs").resolve()),
    ]


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="构建拾卷 Windows 安装包 (Inno Setup / WiX MSI)")
    parser.add_argument("--target", choices=["inno", "msi", "all"], default="all",
                        help="要构建的安装包类型")
    parser.add_argument("--edition", choices=["public", "local", "both"], default="public",
                        help="发行形态: public(公开干净版, 默认) / local(含 站点适配_本地) / both(同时产出两版)")
    parser.add_argument("--version", default=None, help="指定版本号 (默认读取 脚本/版本.json)")
    parser.add_argument("--source-dir", default=str(ROOT / "dist" / "拾卷"),
                        help="PyInstaller --mode onedir 产物目录")
    parser.add_argument("--output-dir", default=str(ROOT / "dist" / "installers"),
                        help="安装包输出目录")
    parser.add_argument("--build-onedir", action="store_true",
                        help="先调用 build_exe.py --mode onedir --no-bump --no-sync-docs 构建底层程序目录")
    parser.add_argument("--ui", choices=["flet", "modern"], default="modern",
                        help="配合 --build-onedir 使用的界面入口 (默认 modern)")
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
            "--no-sync-docs",
            "--skip-smoke",
        ]
        print("[STEP] 正在构建 onedir 底层产物:", " ".join(cmd))
        rc = subprocess.call(cmd, cwd=str(ROOT))
        if rc != 0:
            print(f"[ERROR] build_exe.py 失败 (exit={rc})")
            return rc

    if not (source_dir / "拾卷.exe").is_file():
        print(f"[ERROR] 未找到 onedir 产物: {source_dir / '拾卷.exe'}")
        print("        请先运行: .runtime\\python314\\python.exe 脚本\\build_exe.py --mode onedir --ui modern --no-bump --no-sync-docs")
        return 2

    editions = ["public", "local"] if args.edition == "both" else [args.edition]
    has_private = (source_dir / "站点适配_本地").is_dir()
    if "local" in editions and not has_private:
        print(f"[WARN] {source_dir / '站点适配_本地'} 不存在; local 版将与 public 版内容一致")

    output_dir.mkdir(parents=True, exist_ok=True)
    generated: List[Path] = []

    iscc = 查找ISCC() if args.target in ("inno", "all") else None
    if args.target in ("inno", "all") and not iscc:
        print("[ERROR] 未找到 Inno Setup 6/7 (ISCC.exe)。安装方式: winget install JRSoftware.InnoSetup")
        return 3

    wix = 查找WiX() if args.target in ("msi", "all") else None
    if args.target in ("msi", "all") and not wix:
        print("[ERROR] 未找到 WiX Toolset CLI (wix)。安装方式: dotnet tool install --global wix")
        return 4

    for ed in editions:
        suffix = "-local" if ed == "local" else ""
        label = "本机全功能版 (含站点适配_本地)" if ed == "local" else "公开干净版 (不含私有适配器)"
        stage_dir = output_dir / f".stage_{ed}_{os.getpid()}"
        try:
            _准备分级源目录(source_dir, ed, stage_dir)
            if iscc:
                cmd = 构建Inno命令(iscc, version, stage_dir, output_dir, edition=ed)
                print(f"[STEP] 编译 Inno Setup 安装包 [{label}]:", " ".join(cmd))
                rc = subprocess.call(cmd, cwd=str(INSTALLER_DIR))
                if rc != 0:
                    return rc
                setup_exe = output_dir / f"shijuan-v{version}-x64{suffix}-setup.exe"
                if not setup_exe.is_file() or setup_exe.stat().st_size < MIN_INSTALLER_BYTES:
                    print(f"[ERROR] Inno 安装包体积异常 (< 10 MB): {setup_exe}")
                    return 5
                写SHA256(setup_exe)
                generated.append(setup_exe)

            if wix:
                msi_path = output_dir / f"shijuan-v{version}-x64{suffix}.msi"
                cmd = 构建WiX命令(wix, version, stage_dir, msi_path, edition=ed)
                print(f"[STEP] 编译 WiX MSI 安装包 [{label}]:", " ".join(cmd))
                rc = subprocess.call(cmd, cwd=str(INSTALLER_DIR))
                if rc != 0:
                    return rc
                if not msi_path.is_file() or msi_path.stat().st_size < MIN_INSTALLER_BYTES:
                    print(f"[ERROR] WiX MSI 体积异常 (< 10 MB，疑似文件收集被跳过): {msi_path}")
                    return 6
                写SHA256(msi_path)
                generated.append(msi_path)
        finally:
            shutil.rmtree(stage_dir, ignore_errors=True)

    print("[OK] 安装包构建完成:")
    for item in generated:
        print(f"  - {item} ({item.stat().st_size / 1024 / 1024:.2f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
