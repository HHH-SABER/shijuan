# -*- coding: utf-8 -*-
"""可配置净化规则集与本地无损重洗内核 (Phase 1 · T1.6)

借鉴 Legado ReplaceRule 两级解耦理念, 将用户自定义正文净化规则独立为
可导入/可分享/按域或按书启停/可实时预览 diff 的纯数据规则层, 并配合
gzip 原始抽取快照实现「改规则免重爬、秒级本地无损重洗」。

设计约束:
  - 全部纯 Python 标准库 + 项目内已有模块 (内容清洗 / _path_utils / epub_exporter)
  - 持久化一律落状态根 `数据/净化规则.json`, 统一走 tmp + os.replace 原子写
  - 坏正则容错留痕不崩溃; 规则集默认为空, 绝不静默篡改未启用用户的数据
  - 合规边界: 仅提供通用规则格式引擎与 Legado 格式兼容解析, 不内置任何站源规则
"""
import difflib
import gzip
import json
import os
from pathlib import Path
import re
import shutil
import uuid

try:
    import 日志 as _app_log
    _log = _app_log.get('净化规则')
except ImportError as _ie:
    import logging
    _log = logging.getLogger('净化规则')
    _log.debug(f'日志模块不可用, 回退标准库 logging: {_ie}')


__all__ = [
    '规范化规则',
    '导入Legado规则',
    '取规则文件路径',
    '加载净化规则',
    '保存净化规则',
    '应用净化规则',
    '预览净化差异',
    '快照路径',
    '保存原始快照',
    '加载原始快照',
    '无损重洗成品',
]


def _原子写字节(目标路径: Path, 数据: bytes) -> None:
    目标路径.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = 目标路径.parent / f'{目标路径.name}.tmp.{uuid.uuid4().hex}'
    try:
        tmp_path.write_bytes(数据)
        os.replace(str(tmp_path), str(目标路径))
    except Exception as e:
        _log.debug(f'原子写文件失败 ({目标路径}): {type(e).__name__}: {e}')
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except OSError as ce:
            _log.debug(f'清理临时文件失败 ({tmp_path}): {ce}')
        raise


def 规范化规则(原始: dict, 默认序号: int = 0) -> dict:
    """将单条规则规整为标准结构, 自动补全缺省字段并校验类型。"""
    d = dict(原始) if isinstance(原始, dict) else {}
    模式 = str(d.get('模式', d.get('pattern', '')) or '')
    原始优先级 = d.get('优先级', d.get('order', None))
    try:
        优先级 = 100 if 原始优先级 is None or 原始优先级 == '' else int(原始优先级)
    except (TypeError, ValueError):
        优先级 = 100
    return {
        'id': str(d.get('id') or f'rule_{默认序号 or uuid.uuid4().hex[:8]}'),
        '名称': str(d.get('名称', d.get('name', '')) or f'规则 {默认序号 or ""}').strip(),
        '分组': str(d.get('分组', d.get('group', '通用')) or '通用').strip(),
        '模式': 模式,
        '替换': str(d.get('替换', d.get('replacement', '')) or ''),
        '是正则': bool(d.get('是正则', d.get('isRegex', True))),
        '启用': bool(d.get('启用', d.get('isEnabled', True))),
        '作用域': str(d.get('作用域', d.get('scope', '')) or '').strip(),
        '应用到标题': bool(d.get('应用到标题', d.get('scopeTitle', False))),
        '优先级': 优先级,
    }


def 导入Legado规则(json_data) -> list:
    """解析 Legado ReplaceRule 常见 JSON (str / list / dict) 并转为拾卷标准规则列表。"""
    if isinstance(json_data, str):
        obj = json.loads(json_data)
    else:
        obj = json_data
    if isinstance(obj, dict):
        items = obj.get('rules') or obj.get('规则') or [obj]
    elif isinstance(obj, list):
        items = obj
    else:
        return []
    结果 = []
    for idx, 项 in enumerate(items, 1):
        if not isinstance(项, dict):
            continue
        规则 = 规范化规则(项, 默认序号=idx)
        if 规则['模式']:
            结果.append(规则)
    结果.sort(key=lambda r: (r['优先级'], r['id']))
    return 结果


def 取规则文件路径() -> Path:
    """默认持久化路径: `<状态根>/数据/净化规则.json`。"""
    try:
        from _path_utils import get_state_root
        return Path(get_state_root()) / '数据' / '净化规则.json'
    except Exception as e:
        _log.debug(f'获取状态根失败, 回退当前目录数据区: {type(e).__name__}: {e}')
        return Path('数据') / '净化规则.json'


def 加载净化规则(路径=None) -> list:
    """读取用户净化规则列表; 文件缺失或损坏时安全返回空列表。"""
    p = Path(路径) if 路径 else 取规则文件路径()
    if not p.is_file():
        return []
    try:
        raw = json.loads(p.read_text(encoding='utf-8'))
        return 导入Legado规则(raw)
    except Exception as e:
        _log.debug(f'加载净化规则失败 ({p}): {type(e).__name__}: {e}')
        return []


def 保存净化规则(规则列表: list, 路径=None) -> Path:
    """将规则列表规范化后原子写入 JSON 文件。"""
    p = Path(路径) if 路径 else 取规则文件路径()
    规范后 = [规范化规则(r, i) for i, r in enumerate(规则列表 or [], 1) if isinstance(r, dict) and (r.get('模式') or r.get('pattern'))]
    规范后.sort(key=lambda r: (r['优先级'], r['id']))
    payload = {'版本': 1, '规则': 规范后}
    数据 = (json.dumps(payload, ensure_ascii=False, indent=2) + '\n').encode('utf-8')
    _原子写字节(p, 数据)
    return p


def _命中作用域(作用域: str, 书名: str, 域名: str) -> bool:
    if not 作用域:
        return True
    目标 = [x.strip().lower() for x in re.split(r'[,，;；\n]+', 作用域) if x.strip()]
    if not 目标:
        return True
    书名低 = (书名 or '').lower()
    域名低 = (域名 or '').lower()
    for token in 目标:
        if (域名低 and token in 域名低) or (书名低 and token in 书名低):
            return True
    return False


def 应用净化规则(文本: str, 规则列表: list, 书名: str = '', 域名: str = '',
           仅标题: bool = False) -> tuple:
    """按优先级依次执行启用的规则, 返回 `(净化后文本, 命中统计list)`。"""
    if not 文本 or not 规则列表:
        return 文本 or '', []
    排序后 = sorted(
        (规范化规则(r, i) for i, r in enumerate(规则列表, 1) if isinstance(r, dict)),
        key=lambda x: (x['优先级'], x['id']),
    )
    当前 = str(文本)
    命中 = []
    for 规则 in 排序后:
        if not 规则['启用'] or not 规则['模式']:
            continue
        if 仅标题 and not 规则['应用到标题']:
            continue
        if not _命中作用域(规则['作用域'], 书名, 域名):
            continue
        次数 = 0
        if 规则['是正则']:
            try:
                新文本, 次数 = re.subn(规则['模式'], 规则['替换'], 当前, flags=re.MULTILINE)
                当前 = 新文本
            except re.error as e:
                _log.debug(f"忽略非法净化正则 [{规则['名称']}]: {e}")
                continue
        else:
            次数 = 当前.count(规则['模式'])
            if 次数 > 0:
                当前 = 当前.replace(规则['模式'], 规则['替换'])
        if 次数 > 0:
            命中.append({'id': 规则['id'], '名称': 规则['名称'], '次数': 次数})
    return 当前, 命中


def 预览净化差异(原文: str, 规则列表: list, 书名: str = '', 域名: str = '',
           上下文行: int = 2) -> dict:
    """实时预览净化前后变化与 unified diff (供 Web UI 规则编辑器直接消费)。"""
    原 = str(原文 or '')
    后, 命中 = 应用净化规则(原, 规则列表, 书名=书名, 域名=域名, 仅标题=False)
    diff_lines = list(difflib.unified_diff(
        原.splitlines(), 后.splitlines(),
        fromfile='before', tofile='after',
        n=max(0, int(上下文行)), lineterm='',
    ))
    变更行 = sum(1 for l in diff_lines if (l.startswith('+') and not l.startswith('+++'))
              or (l.startswith('-') and not l.startswith('---')))
    return {
        '净化后': 后,
        '有变化': (原 != 后),
        '变更行数': 变更行,
        '命中规则': 命中,
        'unified_diff': '\n'.join(diff_lines),
    }


def 快照路径(output_file: str) -> Path:
    """计算与成品 TXT 对应的 gzip 原始抽取快照路径 (非 .txt 后缀, 不污染书架)。"""
    p = Path(str(output_file)).resolve()
    raw = str(p)
    stem_full = raw[:-4] if raw.lower().endswith('.txt') else raw
    return Path(stem_full + '.raw_snapshot.json.gz')


def 保存原始快照(output_file: str, 书名: str, 章节列表: list,
           来源URL: str = '', 语种: str = 'auto') -> Path:
    """将各章原始抽取文本以 gzip+JSON 原子保存, 支撑日后无损重洗。"""
    目标 = 快照路径(output_file)
    规范章 = []
    for idx, ch in enumerate(章节列表 or [], 1):
        if isinstance(ch, dict):
            规范章.append({
                '序号': int(ch.get('序号', ch.get('index', idx)) or idx),
                '标题': str(ch.get('标题', ch.get('title', '')) or ''),
                'URL': str(ch.get('URL', ch.get('url', '')) or ''),
                '原文': str(ch.get('原文', ch.get('content', '')) or ''),
            })
        elif isinstance(ch, (list, tuple)) and len(ch) >= 2:
            规范章.append({
                '序号': idx,
                '标题': str(ch[0] or ''),
                'URL': str(ch[2] or '') if len(ch) >= 3 else '',
                '原文': str(ch[1] or ''),
            })
    payload = {
        '版本': 1,
        '书名': str(书名 or ''),
        '来源URL': str(来源URL or ''),
        '语种': str(语种 or 'auto'),
        '章节': 规范章,
    }
    raw_bytes = gzip.compress(json.dumps(payload, ensure_ascii=False).encode('utf-8'))
    _原子写字节(目标, raw_bytes)
    return 目标


def 加载原始快照(output_file: str) -> dict:
    """读取 gzip 原始快照; 不存在或损坏返回空 dict。"""
    p = 快照路径(output_file)
    if not p.is_file():
        return {}
    try:
        text = gzip.decompress(p.read_bytes()).decode('utf-8')
        data = json.loads(text)
        return data if isinstance(data, dict) else {}
    except Exception as e:
        _log.debug(f'加载原始快照失败 ({p}): {type(e).__name__}: {e}')
        return {}


def _从成品解析章节(txt_path: Path) -> tuple:
    """无快照时从已有成品 TXT 按 `## ` 解析出 `(文件头, 章节列表)`。"""
    raw = txt_path.read_text(encoding='utf-8', errors='replace')
    文件头行 = []
    章节 = []
    当前标题 = None
    当前内容 = []
    for line in raw.splitlines():
        if line.startswith('## '):
            if 当前标题 is not None:
                章节.append({'序号': len(章节) + 1, '标题': 当前标题, 'URL': '', '原文': '\n'.join(当前内容).strip()})
            当前标题 = line[3:].strip()
            当前内容 = []
        else:
            if 当前标题 is None:
                文件头行.append(line)
            else:
                当前内容.append(line)
    if 当前标题 is not None:
        章节.append({'序号': len(章节) + 1, '标题': 当前标题, 'URL': '', '原文': '\n'.join(当前内容).strip()})
    return '\n'.join(文件头行).strip(), 章节


def 无损重洗成品(
    output_file: str,
    规则列表=None,
    启用跨章去噪: bool = True,
    语种: str = 'auto',
    同时导出EPUB: bool = False,
    备份原文件: bool = True,
    规则路径=None,
) -> dict:
    """免重爬本地无损重洗整本小说 (优先走原始快照, 无快照则回退成品 TXT)。

    流程: 读取快照/TXT → 逐章 `内容清洗.清洗` → 用户自定义 `应用净化规则`
          → 可选 `跨章去噪` → 备份原件 + 原子写回 TXT → 可选重导 EPUB。
    """
    from urllib.parse import urlparse
    import 内容清洗 as _clean

    txt_path = Path(str(output_file)).resolve()
    快照 = 加载原始快照(str(txt_path))
    文件头 = ''
    if 快照 and 快照.get('章节'):
        来源 = 'snapshot'
        书名 = str(快照.get('书名') or txt_path.stem)
        来源URL = str(快照.get('来源URL') or '')
        目标语种 = 快照.get('语种', 'auto') if 语种 == 'auto' else 语种
        章节列表 = list(快照['章节'])
    elif txt_path.is_file():
        来源 = 'txt'
        书名 = txt_path.stem
        来源URL = ''
        目标语种 = 语种
        文件头, 章节列表 = _从成品解析章节(txt_path)
    else:
        raise FileNotFoundError(f'找不到原始快照或成品 TXT: {txt_path}')

    if 规则列表 is None:
        规则列表 = 加载净化规则(规则路径)
    域名 = urlparse(来源URL).netloc if 来源URL else ''

    标题列表 = []
    正文列表 = []
    累计规则命中 = 0
    for ch in 章节列表:
        原题 = str(ch.get('标题', '') or '')
        新题, 命中题 = 应用净化规则(原题, 规则列表, 书名=书名, 域名=域名, 仅标题=True)
        累计规则命中 += sum(m['次数'] for m in 命中题)

        原文 = str(ch.get('原文', '') or '')
        if 原文.strip():
            洗后, _统计 = _clean.清洗(原文, site_url=来源URL or None, 语种=目标语种)
            再洗, 命中文 = 应用净化规则(洗后, 规则列表, 书名=书名, 域名=域名, 仅标题=False)
            累计规则命中 += sum(m['次数'] for m in 命中文)
        else:
            再洗 = ''
        标题列表.append(新题 or 原题)
        正文列表.append(再洗.strip())

    去噪账单 = {}
    if 启用跨章去噪 and 正文列表:
        正文列表, 去噪账单 = _clean.跨章去噪(正文列表)

    # 写回前备份原成品 TXT (可反悔)
    备份路径 = ''
    if 备份原文件 and txt_path.is_file():
        bak = txt_path.parent / f'{txt_path.name}.bak'
        shutil.copy2(str(txt_path), str(bak))
        备份路径 = str(bak)

    # 拼装标准成品格式并原子写回
    输出块 = []
    if 文件头:
        输出块.append(文件头)
    else:
        输出块.append(书名)
    for 题, 文 in zip(标题列表, 正文列表):
        输出块.append(f'## {题}\n\n{文}' if 文 else f'## {题}')
    最终文本 = '\n\n'.join(输出块) + '\n'
    _原子写字节(txt_path, 最终文本.encode('utf-8'))

    epub结果 = ''
    if 同时导出EPUB:
        try:
            from epub_exporter import txt_to_epub
            epub_out = txt_to_epub(str(txt_path), title=书名, source_url=来源URL, language=目标语种)
            epub结果 = str(epub_out or '')
        except Exception as e:
            _log.debug(f'无损重洗后导出 EPUB 失败: {type(e).__name__}: {e}')

    return {
        '来源': 来源,
        '书名': 书名,
        '章节数': len(标题列表),
        '规则命中总次数': 累计规则命中,
        '跨章去噪账单': 去噪账单,
        '备份路径': 备份路径,
        '输出路径': str(txt_path),
        'EPUB路径': epub结果,
    }
