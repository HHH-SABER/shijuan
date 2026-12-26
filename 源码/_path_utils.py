# -*- coding: utf-8 -*-
"""
统一路径解析（源码直跑 / PyInstaller onefile / PyInstaller onedir 均支持）

契约（经验 1341648 / 843258 总结）：
- RESOURCE_DIR : 内置只读资源（打包后是 sys._MEIPASS 临时目录），
                 存放 --add-data 嵌入的文件（如抓取结果/占位、图标等）。
- BASE_DIR     : 可写用户目录（EXE 可执行文件所在目录），
                 用户的 TXT 输出、自定义配置、Chrome 用户数据目录
                 等持久化内容必须落在这里。

开发模式（python 源码/*.py）：
  - RESOURCE_DIR = 源码/ 目录
  - BASE_DIR     = 项目根（源码/ 的上级，即 `<REPO_ROOT>`）
"""
import os
import sys
import shutil


def is_frozen() -> bool:
    """当前是否处于 PyInstaller 打包产物中运行"""
    return bool(getattr(sys, "frozen", False))


def get_resource_dir() -> str:
    """内置只读资源目录（RESOURCE_DIR）。
    - PyInstaller : sys._MEIPASS
    - 源码模式    : 本文件所在目录（即 源码/）
    """
    if is_frozen():
        return getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.dirname(os.path.abspath(__file__))


def get_app_base_dir() -> str:
    """用户可写运行基目录（BASE_DIR）。
    - PyInstaller : sys.executable 所在目录（EXE 旁边）
    - 源码模式    : 项目根（源码/ 的上级）
    """
    if is_frozen():
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))


def get_default_output_dir() -> str:
    """抓取结果/ 默认输出目录。

    - 源码 / 绿色便携模式: 写 `BASE_DIR/抓取结果` (保持既有契约 100% 不变)
    - Windows 安装模式 (T5.1): 写 `%USERPROFILE%\\Documents\\拾卷`
      (主目录不可用时回落 `get_state_root()/抓取结果`), 规避 Program Files 只读限制。

    容错 (2026-10-03 修): 建目录失败不抛, 返回该路径让调用方在真正写入时自然报错 ——
    静默返回一个不存在的路径好过启动即崩, 且错误现场更靠近真正的写入动作。
    """
    if is_installed_mode():
        home = os.path.expanduser("~")
        if home and home != "~":
            path = os.path.join(home, "Documents", "拾卷")
        else:
            path = os.path.join(get_state_root(), "抓取结果")
    else:
        path = os.path.join(get_app_base_dir(), "抓取结果")
    try:
        os.makedirs(path, exist_ok=True)
    except OSError:
        pass  # 刻意静默: 目录不可写时不阻断启动, 由真正写入时报错
    return path


# ---- 状态数据根（跨更新/重装持久）--------------------------------------
# 历史记录/书架/风控状态/阅读进度/日志 等"使用痕迹"存到用户级稳定目录,
# 换 EXE、换安装目录、重装都不会丢; 抓取结果/站点适配/站点配置 仍留在
# EXE 旁边 (用户要直接看到、要手改)。
# 便携数据开关 (P1, 2026-10-01): EXE 旁放 便携模式.flag → 状态根改用 EXE 旁
# (数据/日志随程序走, 真·绿色便携)。仅在打包模式 (is_frozen) 生效 —— 源码/
# 测试模式的 LOCALAPPDATA 重定向隔离 (踩坑 K27/K28) 绝不受影响。启用便携
# **不自动迁移**旧数据 (避免 U 盘体积惊吓), 旧数据留在默认根, is_portable_mode()
# 供启动日志提示手动迁移路径。
_STATE_ROOT = None
# 修复(U9): 锁改为模块级直接创建。旧实现是惰性创建 (if _状态根锁 is None: ...),
# "判断-创建"本身非原子 —— 两个线程可各自 new 出一把锁并同时进入临界区,
# 触发并发 copytree 迁移 (重复复制 / 半成品目录)。
import threading as _threading
_状态根锁 = _threading.Lock()

_便携标记文件 = "便携模式.flag"
_安装标记文件们 = ("安装模式.flag", "installed.flag")


def _目录可写(path: str) -> bool:
    """探测目录是否实际可写 (用于判断 EXE 是否落于 Program Files 等只读目录)。"""
    if not path or not os.path.isdir(path):
        return False
    probe = os.path.join(
        path, f".shijuan_write_probe_{os.getpid()}_{_threading.get_ident()}"
    )
    try:
        with open(probe, "wb") as f:
            f.write(b"1")
        os.remove(probe)
        return True
    except OSError:
        return False


def is_portable_mode() -> bool:
    """当前是否处于便携数据模式 (EXE 旁存在 便携模式.flag)。

    仅供启动日志/GUI 提示用; 状态根解析以 get_state_root() 为准。
    注意: 与 get_state_root 的判定一致 —— 仅打包模式生效。
    """
    return bool(is_frozen()) and os.path.isfile(
        os.path.join(get_app_base_dir(), _便携标记文件))


def is_installed_mode() -> bool:
    """当前是否处于 Windows 安装版运行模式 (T5.1)。

    触发条件 (仅打包模式生效, 源码与便携模式永为 False):
      1. EXE 同目录存在 `安装模式.flag` 或 `installed.flag` (由 Inno Setup / WiX MSI 安装器写入);
      2. 或无 `便携模式.flag` 且 EXE 所在目录不可写 (例如装在 C:\\Program Files\\拾卷)。

    安装模式下, 可写配置/网站清单落到 `%LOCALAPPDATA%\\拾卷`, 默认抓书输出落到
    `%USERPROFILE%\\Documents\\拾卷`, 彻底规避 Program Files 权限报错。
    """
    if not is_frozen():
        return False
    if is_portable_mode():
        return False
    base = get_app_base_dir()
    if any(os.path.isfile(os.path.join(base, fn)) for fn in _安装标记文件们):
        return True
    if os.path.isdir(base) and not _目录可写(base):
        return True
    return False


def get_distribution_mode() -> str:
    """返回当前分发运行形态: source / portable / installed / standalone。"""
    if not is_frozen():
        return "source"
    if is_portable_mode():
        return "portable"
    if is_installed_mode():
        return "installed"
    return "standalone"


def get_config_root() -> str:
    """用户可编辑配置文件根目录 (站点配置.json / captcha_config.json 等)。

    - 安装模式: `%LOCALAPPDATA%\\拾卷\\配置` (用户可写, 升级/重装不丢)
    - 源码/便携/绿色单文件: 仍为 BASE_DIR (保持既有契约 100% 不变)
    """
    if is_installed_mode():
        cfg_dir = os.path.join(get_state_root(), "配置")
        try:
            os.makedirs(cfg_dir, exist_ok=True)
        except OSError:
            pass  # 刻意静默: 建目录失败时由实际写入阶段报错
        return cfg_dir
    return get_app_base_dir()


def get_state_root() -> str:
    """状态数据根目录。

    优先级:
      1. 便携数据开关 (仅打包模式): EXE 旁存在 便携模式.flag → root = EXE 旁
         (BASE_DIR), 数据/日志 随程序走; **不做自动迁移**, 旧数据留在默认根
         (启动日志经 is_portable_mode() 提示手动迁移路径)。
      2. 默认 %LOCALAPPDATA%/拾卷 (无该变量时回退 BASE_DIR)。

    首次调用执行一次性迁移: 旧位置 BASE_DIR/数据、BASE_DIR/日志 → 新根
    (复制而非移动, 迁移失败也不影响旧数据继续可用)。幂等、线程安全。
    便携模式下 root == BASE_DIR, 数据/日志 本就在旁边, 跳过迁移只建目录。
    """
    global _STATE_ROOT
    if _STATE_ROOT:
        return _STATE_ROOT
    with _状态根锁:
        if _STATE_ROOT:
            return _STATE_ROOT
        base = get_app_base_dir()
        便携 = is_frozen() and os.path.isfile(os.path.join(base, _便携标记文件))
        if 便携:
            root = base
        else:
            local = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
            root = os.path.join(local, "拾卷") if local else base
            # 更名迁移 (2026-11-09): 更名前的状态根是 %LOCALAPPDATA%\小说爬虫。
            # 新根不存在而旧根存在时整体**复制**（不移动、旧目录保留），
            # 让 Cookie/任务/配置/历史一次带走；失败则用空的新根，旧数据不丢。
            if local:
                旧根 = os.path.join(local, "小说爬虫")
                if root != 旧根 and not os.path.exists(root) and os.path.isdir(旧根):
                    try:
                        shutil.copytree(旧根, root)
                    except OSError:
                        pass  # 刻意静默: 迁移失败不影响新根可用 (旧数据仍在旧目录)
        try:
            os.makedirs(root, exist_ok=True)
        except OSError:
            pass  # 建目录失败 → 仍然返回 root
        for name in ("数据", "日志"):
            old = os.path.join(base, name)
            new = os.path.join(root, name)
            if 便携:
                # root == base: 数据/日志已在旁边, 只保证目录存在 (不迁移)
                try:
                    os.makedirs(new, exist_ok=True)
                except OSError:
                    pass  # 刻意静默: 本模块被 日志.py 依赖, 引入日志会循环导入
                continue
            if os.path.isdir(old) and not os.path.exists(new):
                try:
                    shutil.copytree(old, new)
                except OSError:
                    pass  # 迁移失败不影响新根可用 (旧数据留在原处)
            # 防回归加固: 无旧数据可迁 (如 LOCALAPPDATA 被外部重定向到空目录)
            # 或迁移失败时, 也必须保证子目录存在 —— 否则爬取历史等直接 open
            # 落盘会报 No such file or directory
            try:
                os.makedirs(new, exist_ok=True)
            except OSError:
                pass  # 刻意静默: 本模块被 日志.py 依赖, 引入日志会循环导入; 失败回退默认路径即可
        _STATE_ROOT = root
        return _STATE_ROOT


def resolve_output_dir(output_dir) -> str:
    """对调用方传入的 output_dir 做规范化。
    相对路径默认相对于 BASE_DIR (安装模式下相对于状态根) 解析，创建并返回绝对路径。

    容错 (2026-10-03 修): 同 get_default_output_dir —— 建目录失败不抛,
    返回路径让调用方在真正写入时自然报错 (静默返回不存在路径好过启动即崩)。
    """
    if not output_dir:
        return get_default_output_dir()
    if os.path.isabs(output_dir):
        resolved = output_dir
    else:
        anchor = get_state_root() if is_installed_mode() else get_app_base_dir()
        resolved = os.path.normpath(os.path.join(anchor, output_dir))
    try:
        os.makedirs(resolved, exist_ok=True)
    except OSError:
        pass  # 刻意静默: 同 get_default_output_dir, 建目录失败交由写入时报错
    return resolved


def resolve_data_file(filename: str, copy_default_from_resource_if_missing: bool = True) -> str:
    """**读写配置用**：返回可写配置目录下的数据文件路径（用户可编辑、持久化）。

    - 普通/源码/便携模式: 目标目录 = `BASE_DIR`
    - 安装模式 (T5.1): 目标目录 = `%LOCALAPPDATA%\\拾卷\\配置`

    当目标文件不存在时：
      1. 若内置模板（RESOURCE_DIR / BASE_DIR / BASE_DIR/配置/）有同名文件，则复制一份到目标目录；
      2. 否则直接返回目标路径（由调用方决定是否生成默认内容）。
    """
    target_root = get_config_root()
    base_path = os.path.join(target_root, filename)
    if os.path.exists(base_path):
        return base_path

    if copy_default_from_resource_if_missing:
        # --add-data 可能把配置文件放到 RESOURCE_DIR 或 RESOURCE_DIR/源码/ 下，两处都查
        # 同时也检查 BASE_DIR 与 BASE_DIR/配置/ 目录（安装目录预设或源码模板位置）
        candidates = [
            os.path.join(get_resource_dir(), filename),
            os.path.join(get_resource_dir(), "源码", filename),
            os.path.join(get_app_base_dir(), filename),
            os.path.join(get_app_base_dir(), "配置", filename),
        ]
        for src in candidates:
            if os.path.abspath(src) == os.path.abspath(base_path):
                continue
            if os.path.isfile(src):
                try:
                    os.makedirs(os.path.dirname(base_path), exist_ok=True)
                    shutil.copy2(src, base_path)
                    return base_path
                except OSError:
                    # 复制失败（权限/磁盘满）时继续返回 base_path，调用方会尝试写入生成
                    break
    return base_path


def 托盘图标候选(资源根, 基根):
    """托盘图标 .ico 的候选路径（按优先级，去重保序）。

    2026-10-24 修「托盘图标显示为纯色块」：原实现把路径算成
    ``<源码目录>/../脚本/图标.ico``（= ``源码/脚本/图标.ico``，不存在），
    且 build_exe 的 add_data_list 未把 图标.ico 写进 EXE —— 两者叠加使
    ``Image.open`` 必然失败，tray.py 只好退化成纯色占位方块。

    参数:
        资源根: 只读资源根（EXE 下为 sys._MEIPASS；开发态为源码目录）
        基根:   程序基目录（EXE 所在目录 / 项目根）

    返回: 候选路径列表（调用方取第一个存在的文件）
    """
    import os
    候选 = []
    for 根 in (资源根, 基根):
        if not 根:
            continue
        for 子 in (os.path.join('脚本', '图标.ico'), '图标.ico'):
            p = os.path.normpath(os.path.join(根, 子))
            if p not in 候选:
                候选.append(p)
    if not 候选:                 # 极端兜底：调用方直接取 [0] 也不会 IndexError
        候选.append('图标.ico')
    return 候选
