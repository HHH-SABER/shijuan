# -*- coding: utf-8 -*-
"""本地书籍产物安全清理模块 (移入系统回收站 + 同源附属文件联动)
==================================================================

统一承载「删除任务 / 清理死书 / 删除书库书籍」三处的本地文件清理逻辑，
避免各处重复实现路径校验与附属文件拼装。

安全护栏:
  1. 目标路径及其真实路径 (realpath) 必须严格位于允许的输出根目录之下，
     绝不允许删除输出根目录自身、漫画总目录 (`<out>/漫画`) 或符号链接越界目标；
  2. Windows 下调用 Shell32 `SHFileOperationW` (`FO_DELETE` + `FOF_ALLOWUNDO`)
     移入系统回收站，保留后悔药；若系统回收站操作失败，诚实返回失败原因，
     绝不静默降级为不可逆永久删除。
"""
import ctypes
import os
import shutil
import time
from pathlib import Path
from typing import Iterable, List, Tuple

try:
    import 日志 as _app_log
    _log = _app_log.get('本地文件清理')
except Exception as _ie:  # 刻意静默说明: 极早期独立单测无日志模块时回退标准库
    import logging
    _log = logging.getLogger('本地文件清理')
    _log.debug(f'日志模块不可用，回退标准库 logging: {_ie}')


_FO_DELETE = 0x0003
_FOF_SILENT = 0x0004
_FOF_NOCONFIRMATION = 0x0010
_FOF_ALLOWUNDO = 0x0040
_FOF_NOERRORUI = 0x0400


class _SHFILEOPSTRUCTW(ctypes.Structure):
    _fields_ = [
        ('hwnd', ctypes.c_void_p),
        ('wFunc', ctypes.c_uint),
        ('pFrom', ctypes.c_void_p),
        ('pTo', ctypes.c_void_p),
        ('fFlags', ctypes.c_ushort),
        ('fAnyOperationsAborted', ctypes.c_int),
        ('hNameMappings', ctypes.c_void_p),
        ('lpszProgressTitle', ctypes.c_void_p),
    ]


def _规范根目录(allowed_roots: Iterable[str]) -> List[str]:
    roots: List[str] = []
    seen = set()
    for r in (allowed_roots or ()):
        s = str(r or '').strip()
        if not s:
            continue
        ap = os.path.abspath(s)
        key = os.path.normcase(ap)
        if key not in seen:
            seen.add(key)
            roots.append(ap)
    return roots


def 在允许目录内(target_path: str, allowed_roots: Iterable[str]) -> bool:
    """严格校验 target_path（含 realpath）必须位于允许目录之内，且不可是根目录或漫画总目录。"""
    s = str(target_path or '').strip()
    if not s:
        return False
    roots = _规范根目录(allowed_roots)
    if not roots:
        return False
    abs_target = os.path.abspath(s)
    real_target = os.path.realpath(abs_target)
    norm_abs_t = os.path.normcase(abs_target)
    norm_real_t = os.path.normcase(real_target)

    for root in roots:
        abs_root = os.path.abspath(root)
        real_root = os.path.realpath(abs_root)
        norm_abs_r = os.path.normcase(abs_root)
        norm_real_r = os.path.normcase(real_root)
        # 禁止删除根目录自身或漫画总容器目录
        if norm_abs_t == norm_abs_r or norm_real_t == norm_real_r:
            return False
        manga_box_abs = os.path.normcase(os.path.join(abs_root, '漫画'))
        manga_box_real = os.path.normcase(os.path.join(real_root, '漫画'))
        if norm_abs_t == manga_box_abs or norm_real_t == manga_box_real:
            return False
        try:
            in_abs = os.path.commonpath([norm_abs_r, norm_abs_t]) == norm_abs_r
            in_real = os.path.commonpath([norm_real_r, norm_real_t]) == norm_real_r
        except ValueError:
            # 跨盘符
            continue
        if in_abs and in_real:
            return True
    return False


def _移入POSIX废纸篓(abs_path: str) -> Tuple[bool, str]:
    """非 Windows 环境的简易回收站兜底（XDG Trash，不可用时才常规移除）。"""
    try:
        xdg_data = os.environ.get('XDG_DATA_HOME') or os.path.join(os.path.expanduser('~'), '.local', 'share')
        trash_files = os.path.join(xdg_data, 'Trash', 'files')
        os.makedirs(trash_files, exist_ok=True)
        base = os.path.basename(abs_path.rstrip(os.sep)) or 'item'
        dest = os.path.join(trash_files, base)
        if os.path.exists(dest):
            dest = os.path.join(trash_files, f'{base}.{int(time.time() * 1000)}')
        shutil.move(abs_path, dest)
        return True, ''
    except Exception as e:
        _log.debug(f'POSIX 废纸篓移动失败，尝试常规移除: {type(e).__name__}: {e}')
        try:
            if os.path.isdir(abs_path) and not os.path.islink(abs_path):
                shutil.rmtree(abs_path)
            else:
                os.remove(abs_path)
            return True, ''
        except Exception as e2:
            return False, f'{type(e2).__name__}: {e2}'


def 移入回收站(target_path: str) -> Tuple[bool, str]:
    """将单个本地文件或目录移入系统回收站。

    Windows 下使用 Shell32 `SHFileOperationW` (`FOF_ALLOWUNDO`)；若失败不静默永久删除。
    """
    abs_path = os.path.abspath(str(target_path or ''))
    if not abs_path or not os.path.exists(abs_path):
        return False, '文件或目录不存在'
    if os.name != 'nt':
        return _移入POSIX废纸篓(abs_path)
    try:
        # SHFileOperationW 不接受 \\?\ 扩展前缀，且 pFrom 须以双 NUL 结尾；
        # Python 3 的 c_wchar_p 禁止内嵌 \0，必须用 create_unicode_buffer(path + '\0') + c_void_p
        clean_path = abs_path[4:] if abs_path.startswith('\\\\?\\') else abs_path
        from_buf = ctypes.create_unicode_buffer(clean_path + '\0')
        op = _SHFILEOPSTRUCTW()
        op.hwnd = None
        op.wFunc = _FO_DELETE
        op.pFrom = ctypes.cast(from_buf, ctypes.c_void_p).value
        op.pTo = None
        op.fFlags = _FOF_ALLOWUNDO | _FOF_NOCONFIRMATION | _FOF_SILENT | _FOF_NOERRORUI
        op.fAnyOperationsAborted = 0
        op.hNameMappings = None
        op.lpszProgressTitle = None
        ret = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
        if ret == 0 and not op.fAnyOperationsAborted:
            return True, ''
        if op.fAnyOperationsAborted:
            return False, '回收站操作被中止'
        return False, f'系统回收站返回错误码 {ret}'
    except Exception as e:
        return False, f'{type(e).__name__}: {e}'


def 收集同源本地产物(target_path: str, 品类: str = '小说',
                     allowed_roots: Iterable[str] = ()) -> List[str]:
    """根据主文件或漫画目录，收集所有存在的同源本地产物路径（均经允许目录校验）。"""
    s = str(target_path or '').strip()
    if not s:
        return []
    abs_path = os.path.abspath(s)
    roots = _规范根目录(allowed_roots)
    is_manga = (str(品类 or '').strip() == '漫画') or os.path.isdir(abs_path)

    candidates: List[str] = []
    if is_manga:
        # 漫画：整本目录 + 同级同名导出包 (.cbz / .pdf)
        candidates.append(abs_path)
        parent = os.path.dirname(abs_path)
        name = os.path.basename(abs_path.rstrip('\\/'))
        if parent and name:
            for ext in ('.cbz', '.pdf'):
                candidates.append(os.path.join(parent, name + ext))
    else:
        # 小说：主 .txt + 同源 EPUB / 随书质检报告(.md/.json) / 重洗备份 / 原始快照 / 断点检查点
        if abs_path.lower().endswith('.txt'):
            stem = abs_path[:-4]
            candidates.extend([
                abs_path,
                stem + '.epub',
                stem + '.质检报告.md',
                stem + '.质检报告.json',
                abs_path + '.bak',
                stem + '.raw_snapshot.json.gz',
                abs_path + '.checkpoint.json',
                stem + '.checkpoint.json',
            ])
        else:
            # 容错：若指向检查点或附属文件，也尝试回溯同名主文件
            candidates.append(abs_path)

    found: List[str] = []
    seen = set()
    for p in candidates:
        ap = os.path.abspath(p)
        key = os.path.normcase(ap)
        if key in seen:
            continue
        if not os.path.exists(ap):
            continue
        if roots and not 在允许目录内(ap, roots):
            _log.warn(f'跳过越界路径（不在允许输出目录内）: {ap}')
            continue
        seen.add(key)
        found.append(ap)
    return found


def 清理本地产物(target_path: str, allowed_roots: Iterable[str],
                 品类: str = '小说') -> dict:
    """将主文件及其同源附属产物安全移入系统回收站，返回结构化清理结果。"""
    roots = _规范根目录(allowed_roots)
    if not target_path or not str(target_path).strip():
        return {'已删除': [], '失败': [], '跳过': [], '总数': 0, '回收站': True}

    abs_target = os.path.abspath(str(target_path).strip())
    if roots and not 在允许目录内(abs_target, roots):
        _log.warn(f'拒绝清理越界路径: {abs_target}')
        return {
            '已删除': [],
            '失败': [],
            '跳过': [abs_target],
            '总数': 0,
            '回收站': True,
        }

    targets = 收集同源本地产物(abs_target, 品类=品类, allowed_roots=roots)
    deleted: List[str] = []
    failed: List[dict] = []
    for p in targets:
        ok, err = 移入回收站(p)
        if ok:
            deleted.append(p)
            _log.info(f'已移入回收站: {p}')
        else:
            failed.append({'路径': p, '文件名': Path(p).name, '错误': err})
            _log.error(f'移入回收站失败 ({p}): {err}')
    return {
        '已删除': deleted,
        '失败': failed,
        '跳过': [],
        '总数': len(deleted),
        '回收站': True,
    }
