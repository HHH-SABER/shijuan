# -*- coding: utf-8 -*-
"""随书质检报告生成 (Phase 2 重构: 精排 Markdown + 机器可读 JSON 双产物)

将原先散落在内存/日志中的质检评分、清洗统计、过度清洗告警、跨章重复、
截断行、跨章高频去噪账单、目录一致性诊断、LLM 复核建议与章节原 URL
统一沉淀为两份原子写落盘文件:
  1. `<书名>.质检报告.md`   — 人类可读的精排报告 (中/英双语模板, 表格 + 折叠明细)
  2. `<书名>.质检报告.json` — 结构化同源数据 (供后续 Web 现代前端渲染与单章重抓)

设计约束:
  - 仅使用 Python 标准库, 无外部依赖, 无网络调用
  - 所有落盘统一走同目录 `.tmp.<uuid>` + `os.replace` 原子写
  - 绝不截断丢弃第 21 章之后的问题章或 LLM 建议 (超 50 条用 <details> 折叠)
  - 彻底区分「硬失败(已置空/抓空)」与「软性警告(保留正文)」
"""
from datetime import datetime
import json
import os
from pathlib import Path
import uuid

try:
    import 日志 as _app_log
    _log = _app_log.get('质检报告生成')
except ImportError as _ie:  # 刻意静默说明: 独立单测无日志模块时退回标准库
    import logging
    _log = logging.getLogger('质检报告生成')
    _log.debug(f'日志模块不可用, 回退标准库 logging: {_ie}')


__all__ = [
    '计算报告路径',
    '计算综合评级',
    '构建质检结构化数据',
    '渲染质检Markdown',
    '写入质检报告',
]

_单章清洗键 = (
    '关键词行', '推广行', '过短行', '符号行', '广告行',
    '附言行', '标题残片', '水印', '引号修正', '截断行',
)

_单章清洗英文名 = {
    '关键词行': 'Keyword lines',
    '推广行': 'Promo URL lines',
    '过短行': 'Short fragments',
    '符号行': 'Symbol-heavy lines',
    '广告行': 'Ad lines',
    '附言行': 'Author notes',
    '标题残片': 'Title fragments',
    '水印': 'Inline watermarks',
    '引号修正': 'Quote fixes',
    '截断行': 'Truncated lines',
    '过度清洗章数': 'Over-cleaned chapters',
}

_折叠阈值 = 50


def 计算报告路径(output_file: str) -> tuple:
    """根据成品路径计算 (md_path, json_path), 去掉冗余双 `.txt` 后缀。"""
    p = Path(str(output_file)).resolve()
    raw = str(p)
    if raw.lower().endswith('.txt'):
        stem_full = raw[:-4]
    else:
        stem_full = raw
    return Path(stem_full + '.质检报告.md'), Path(stem_full + '.质检报告.json')


def 计算综合评级(平均得分: float, 有效率: float, 硬失败率: float,
           问题章比例: float = 0.0) -> str:
    """按通过率、均分、硬失败率与问题章占比计算综合评级 A / B / C / D。"""
    if (平均得分 >= 85.0 and 硬失败率 <= 0.01
            and 有效率 >= 0.95 and 问题章比例 <= 0.03):
        return 'A'
    if 平均得分 >= 75.0 and 硬失败率 <= 0.05 and 有效率 >= 0.85:
        return 'B'
    if 平均得分 >= 60.0 and 硬失败率 <= 0.20:
        return 'C'
    return 'D'


def _读字段(obj, key, default=None):
    """同时兼容 dataclass 质检报告对象与 dict。"""
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _安全数值(val, default=0):
    try:
        if val is None or isinstance(val, bool):
            return default
        return int(val)
    except (TypeError, ValueError):
        return default


def _安全浮点(val, default=0.0):
    try:
        if val is None or isinstance(val, bool):
            return default
        return float(val)
    except (TypeError, ValueError):
        return default


def _规范重复章(重复章清单) -> list:
    输出 = []
    for 项 in list(重复章清单 or []):
        if isinstance(项, dict):
            输出.append({
                '序号': _安全数值(项.get('序号', 0)),
                '标题': str(项.get('标题', '') or ''),
                '首次章': _安全数值(项.get('首次章', 0)),
                '首次标题': str(项.get('首次标题', '') or ''),
                '字数': _安全数值(项.get('字数', 0)),
            })
        elif isinstance(项, (list, tuple)) and len(项) >= 5:
            输出.append({
                '序号': _安全数值(项[0]),
                '标题': str(项[1] or ''),
                '首次章': _安全数值(项[2]),
                '首次标题': str(项[3] or ''),
                '字数': _安全数值(项[4]),
            })
    return 输出


def _推断语种(质检记录: list, 指定语种: str) -> str:
    if 指定语种 in ('zh', 'en', 'mixed'):
        return 指定语种
    计数 = {'zh': 0, 'en': 0}
    for r in 质检记录:
        lang = _读字段(r, '语种', '')
        if not lang:
            cs = _读字段(r, '清洗统计', None) or {}
            if isinstance(cs, dict):
                lang = cs.get('语种', '')
        if lang in 计数:
            计数[lang] += 1
    if 计数['en'] > 0 and 计数['zh'] == 0:
        return 'en'
    if 计数['en'] > 计数['zh'] and 计数['en'] >= 2:
        return 'en'
    if 计数['en'] > 0 and 计数['zh'] > 0:
        return 'mixed'
    return 'zh'


def _构建修复建议(概览: dict, 一致性告警: list, 语种: str) -> list:
    is_en = (语种 == 'en')
    建议 = []
    if 概览['硬失败数'] > 0:
        if is_en:
            建议.append(f"Retry the {概览['硬失败数']} hard-failed/empty chapter(s) via resume mode or single-chapter retry.")
        else:
            建议.append(f"存在 {概览['硬失败数']} 章硬失败/空占位，建议启用断点续传或按上表链接复查并单独重抓。")
    if 概览['重复章数'] > 0:
        if is_en:
            建议.append(f"Detected {概览['重复章数']} duplicate chapter(s) from the source; consider switching sources to fill them.")
        else:
            建议.append(f"检测到 {概览['重复章数']} 组源站重复章（重抓同一源通常无改善），建议换源补齐对应章节。")
    if 概览['过度清洗章数'] > 0:
        if is_en:
            建议.append(f"{概览['过度清洗章数']} chapter(s) triggered over-cleaning warnings; review site ad rules for false positives.")
        else:
            建议.append(f"有 {概览['过度清洗章数']} 章触发疑似过度清洗告警，建议核对站点广告规则或检查站点是否改版。")
    if 概览['截断章数'] > 0:
        if is_en:
            建议.append(f"{概览['截断章数']} chapter(s) contain unterminated sentences; check whether multi-page chapters were truncated.")
        else:
            建议.append(f"有 {概览['截断章数']} 章检测到未收尾截断行，建议抽查该站分页正文是否漏抓后续页。")
    if 一致性告警:
        if is_en:
            建议.append(f"Output consistency check raised {len(一致性告警)} alert(s); verify catalog pagination and chapter numbering.")
        else:
            建议.append(f"目录一致性自检发现 {len(一致性告警)} 项异常（缺头/断号/重号/串书），建议检查目录分页或源站顺序。")
    if not 建议:
        if is_en:
            建议.append("All quality checks look healthy. Ready for reading or EPUB export.")
        else:
            建议.append("整书质量良好，无明显硬伤，可直接阅读或导出 EPUB。")
    return 建议


def 构建质检结构化数据(
    质检记录=None,
    总章节数: int = 0,
    失败章节号=None,
    书名: str = '',
    来源URL: str = '',
    语种: str = 'auto',
    总字数: int = 0,
    耗时秒: float = 0.0,
    重复章清单=None,
    跨章去噪账单=None,
    一致性问题=None,
    反爬统计=None,
    引擎统计=None,
    爬取历史统计=None,
    增量跳过数: int = 0,
    最大退避秒: float = 0.0,
    抓取中断: bool = False,
    生成时间: str = '',
) -> dict:
    """将全部内存质检/清洗/重复/截断/对抗信息汇总为 v2 结构化字典。"""
    记录列表 = list(质检记录 or [])
    失败集合 = {_安全数值(x) for x in list(失败章节号 or []) if _安全数值(x) > 0}
    实际语种 = _推断语种(记录列表, 语种)
    时间戳 = 生成时间 or datetime.now().strftime('%Y-%m-%d %H:%M:%S')

    硬失败章节 = []
    软性警告章节 = []
    截断章明细 = []
    单章汇总 = {k: 0 for k in _单章清洗键}
    单章汇总['过度清洗章数'] = 0

    通过数 = 0
    得分总和 = 0.0
    累计字数 = 0
    已登记失败号 = set()

    for idx, r in enumerate(记录列表, 1):
        序号 = _安全数值(_读字段(r, '章序号', 0)) or idx
        标题 = str(_读字段(r, '章节', '') or f'Chapter {序号}' if 实际语种 == 'en' else _读字段(r, '章节', '') or f'第{序号}章')
        url = str(_读字段(r, '章节URL', '') or '')
        得分 = round(_安全浮点(_读字段(r, '得分', 0.0)), 1)
        有效 = bool(_读字段(r, '有效', False))
        原因列表 = [str(x) for x in list(_读字段(r, '原因', None) or []) if str(x)]
        统计 = _读字段(r, '统计', None) or {}
        清洗统计 = _读字段(r, '清洗统计', None) or {}
        过度清洗 = str(_读字段(r, '疑似过度清洗', '') or '')
        llm建议 = str(_读字段(r, 'LLM建议', '') or '')
        已置空 = bool(_读字段(r, '已置空', False))

        净字数 = _安全数值(统计.get('净字符数', 0) if isinstance(统计, dict) else 0)
        累计字数 += 净字数
        得分总和 += 得分

        # 汇总单章清洗指标
        if isinstance(清洗统计, dict):
            for k in _单章清洗键:
                单章汇总[k] += _安全数值(清洗统计.get(k, 0))
            截断数 = _安全数值(清洗统计.get('截断行', 0))
            if 截断数 > 0:
                截断章明细.append({'序号': 序号, '标题': 标题, '截断行数': 截断数})
        if 过度清洗:
            单章汇总['过度清洗章数'] += 1

        # 彻底拆分: 硬失败 vs 软警告 vs 通过
        是硬失败 = (
            已置空
            or (not 有效 and 净字数 == 0)
            or (not 有效 and 序号 in 失败集合)
        )
        if 是硬失败:
            已登记失败号.add(序号)
            硬失败章节.append({
                '序号': 序号,
                '标题': 标题,
                'URL': url,
                '得分': 得分,
                '原因': 原因列表 or ['抓取失败或正文置空'],
                'LLM建议': llm建议,
            })
        else:
            if 有效:
                通过数 += 1
            if (not 有效) or 过度清洗 or llm建议:
                软性警告章节.append({
                    '序号': 序号,
                    '标题': 标题,
                    'URL': url,
                    '得分': 得分,
                    '原因': 原因列表,
                    '疑似过度清洗': 过度清洗,
                    'LLM建议': llm建议,
                })

    # 兜底: 若 failed 里有章节根本没进入质检记录 (如网络彻底异常), 补入硬失败表
    for 缺号 in sorted(失败集合 - 已登记失败号):
        硬失败章节.append({
            '序号': 缺号,
            '标题': f'Chapter {缺号}' if 实际语种 == 'en' else f'第{缺号}章',
            'URL': '',
            '得分': 0.0,
            '原因': ['抓取失败(无质检记录)'],
            'LLM建议': '',
        })
    硬失败章节.sort(key=lambda x: x['序号'])

    重复章明细 = _规范重复章(重复章清单)
    一致性列表 = [str(x) for x in list(一致性问题 or []) if str(x)]
    去噪账单 = dict(跨章去噪账单) if isinstance(跨章去噪账单, dict) else {}

    质检章数 = len(记录列表)
    有效总章 = max(int(总章节数 or 0), 质检章数, len(硬失败章节))
    平均得分 = round(得分总和 / 质检章数, 1) if 质检章数 else (100.0 if not 硬失败章节 and not 一致性列表 else 0.0)
    通过率 = round(通过数 / 质检章数, 4) if 质检章数 else (1.0 if not 硬失败章节 else 0.0)
    硬失败率 = (len(硬失败章节) / 有效总章) if 有效总章 else 0.0
    问题章数 = len(硬失败章节) + len(重复章明细) + len(截断章明细) + 单章汇总['过度清洗章数']
    问题章比例 = (问题章数 / 有效总章) if 有效总章 else 0.0
    综合评级 = 计算综合评级(平均得分, 通过率, 硬失败率, 问题章比例)
    最终总字数 = int(总字数) if int(总字数 or 0) > 0 else 累计字数

    概览 = {
        '综合评级': 综合评级,
        '总章节数': 有效总章,
        '质检章节数': 质检章数,
        '总字数': 最终总字数,
        '平均得分': 平均得分,
        '通过数': 通过数,
        '硬失败数': len(硬失败章节),
        '软警告数': len(软性警告章节),
        '重复章数': len(重复章明细),
        '截断章数': len(截断章明细),
        '过度清洗章数': 单章汇总['过度清洗章数'],
        '增量跳过数': _安全数值(增量跳过数),
        '通过率': 通过率,
    }

    数据 = {
        '版本': 2,
        '元信息': {
            '书名': str(书名 or ''),
            '来源URL': str(来源URL or ''),
            '语种': 实际语种,
            '生成时间': 时间戳,
            '耗时秒': round(_安全浮点(耗时秒), 2),
            '抓取中断': bool(抓取中断),
        },
        '概览': 概览,
        '硬失败章节': 硬失败章节,
        '软性警告章节': 软性警告章节,
        '重复与截断章节': {
            '跨章重复': 重复章明细,
            '疑似截断': 截断章明细,
        },
        '清洗账单': {
            '单章汇总': 单章汇总,
            '跨章去噪': 去噪账单,
        },
        '一致性告警': 一致性列表,
        '抓取与对抗': {
            '反爬统计': dict(反爬统计 or {}),
            '引擎统计': dict(引擎统计 or {}),
            '爬取历史统计': dict(爬取历史统计 or {}),
            '最大退避秒': round(_安全浮点(最大退避秒), 1),
        },
        '修复建议': _构建修复建议(概览, 一致性列表, 实际语种),
    }
    return 数据


def _转义单元格(val) -> str:
    s = str(val if val is not None else '').replace('\r\n', ' ').replace('\n', ' ').strip()
    return s.replace('|', '\\|')


def _渲染链接(url: str, is_en: bool) -> str:
    if not url:
        return '—'
    标签 = 'Open' if is_en else '原页'
    return f'[{标签}]({url})'


def _渲染表格(表头: list, 行列表: list, 折叠提示模板: str) -> list:
    out = []

    def _加表(rows):
        out.append('| ' + ' | '.join(表头) + ' |')
        out.append('| ' + ' | '.join('---' for _ in 表头) + ' |')
        for row in rows:
            out.append('| ' + ' | '.join(_转义单元格(c) if not str(c).startswith('[') else str(c) for c in row) + ' |')

    if len(行列表) <= _折叠阈值:
        _加表(行列表)
    else:
        _加表(行列表[:_折叠阈值])
        剩余 = len(行列表) - _折叠阈值
        out.append('')
        out.append('<details>')
        out.append(f'<summary>{折叠提示模板.format(n=剩余)}</summary>')
        out.append('')
        _加表(行列表[_折叠阈值:])
        out.append('')
        out.append('</details>')
    return out


def 渲染质检Markdown(数据: dict, 报告语言: str = 'auto') -> str:
    """把 v2 结构化质检数据渲染为精排 Markdown 报告 (支持中/英双语模板)。"""
    元 = 数据.get('元信息') or {}
    概 = 数据.get('概览') or {}
    语种 = 元.get('语种', 'zh')
    if 报告语言 == 'en' or (报告语言 == 'auto' and 语种 == 'en'):
        is_en = True
    else:
        is_en = False

    评级 = 概.get('综合评级', 'C')
    徽章表 = {
        'A': '🟢 A (Excellent)' if is_en else '🟢 A（优秀）',
        'B': '🔵 B (Good)' if is_en else '🔵 B（良好）',
        'C': '🟡 C (Needs Review)' if is_en else '🟡 C（需复核）',
        'D': '🔴 D (Degraded)' if is_en else '🔴 D（严重缺损）',
    }
    徽章 = 徽章表.get(评级, 评级)
    书名 = 元.get('书名') or ('Untitled Book' if is_en else '未命名书目')
    通过率文本 = f"{_安全浮点(概.get('通过率', 0.0)) * 100:.1f}%"

    lines = []
    if is_en:
        lines.append(f'# Quality Audit Report · {书名}')
        lines.append('')
        lines.append(f'> **Overall Grade**: {徽章} · **Language**: `{语种}` · **Generated**: `{元.get("生成时间", "")}`'
                     + (' · **Interrupted Run**' if 元.get('抓取中断') else ''))
        lines.append('')
        lines.append('## Overview')
        lines.append('')
        lines.append('| Metric | Value | Metric | Value |')
        lines.append('| --- | --- | --- | --- |')
        lines.append(f"| Source URL | {_转义单元格(元.get('来源URL') or '—')} | Duration | {元.get('耗时秒', 0)}s |")
        lines.append(f"| Chapters Audited | {概.get('质检章节数', 0)} / {概.get('总章节数', 0)} | Pass Rate | {通过率文本} ({概.get('通过数', 0)} passed) |")
        lines.append(f"| Average Score | {概.get('平均得分', 0)} / 100 | Total Characters | {概.get('总字数', 0):,} |")
        lines.append(f"| Hard Failures (Empty) | {概.get('硬失败数', 0)} | Soft Warnings | {概.get('软警告数', 0)} |")
        lines.append(f"| Duplicate Chapters | {概.get('重复章数', 0)} | Truncated / Over-cleaned | {概.get('截断章数', 0)} / {概.get('过度清洗章数', 0)} |")
    else:
        lines.append(f'# 拾卷质检汇总报告 · {书名}')
        lines.append('')
        lines.append(f'> **综合评级**：{徽章} ｜ **识别语种**：`{语种}` ｜ **生成时间**：`{元.get("生成时间", "")}`'
                     + (' ｜ **本次抓取中途停止**' if 元.get('抓取中断') else ''))
        lines.append('')
        lines.append('## 一、核心概览')
        lines.append('')
        lines.append('| 指标 | 数值 | 指标 | 数值 |')
        lines.append('| --- | --- | --- | --- |')
        lines.append(f"| 来源地址 | {_转义单元格(元.get('来源URL') or '—')} | 抓取耗时 | {元.get('耗时秒', 0)} 秒 |")
        lines.append(f"| 质检章节 | {概.get('质检章节数', 0)} / {概.get('总章节数', 0)} | 通过率 | {通过率文本}（通过 {概.get('通过数', 0)} 章） |")
        lines.append(f"| 平均得分 | {概.get('平均得分', 0)} / 100 | 累计字数 | {概.get('总字数', 0):,} |")
        lines.append(f"| 🔴 硬失败（空章） | {概.get('硬失败数', 0)} | 🟡 软性警告（保留正文） | {概.get('软警告数', 0)} |")
        lines.append(f"| 🟠 跨章重复 | {概.get('重复章数', 0)} | 截断 / 疑似过度清洗 | {概.get('截断章数', 0)} / {概.get('过度清洗章数', 0)} |")

    # 硬失败章节
    硬失败 = 数据.get('硬失败章节') or []
    lines.append('')
    lines.append(f"## {'🔴 Hard Failures / Empty Chapters' if is_en else '二、🔴 硬失败与空章清单'} ({len(硬失败)})")
    lines.append('')
    if 硬失败:
        行 = []
        for 项 in 硬失败:
            原因文 = '; '.join(项.get('原因') or []) or ('Empty' if is_en else '正文为空')
            行.append([
                f"#{项.get('序号', '')}",
                项.get('标题', ''),
                项.get('得分', 0),
                原因文,
                _渲染链接(项.get('URL', ''), is_en),
                项.get('LLM建议') or '—',
            ])
        表头 = (['#', 'Title', 'Score', 'Reasons', 'Source', 'LLM Review'] if is_en
              else ['章号', '标题', '得分', '失败原因', '原章链接', 'LLM 复核'])
        提示 = 'Expand remaining {n} failed chapter(s)' if is_en else '展开其余 {n} 条硬失败章节'
        lines.extend(_渲染表格(表头, 行, 提示))
    else:
        lines.append('None.' if is_en else '无硬失败章节。')

    # 重复与截断
    重复截断 = 数据.get('重复与截断章节') or {}
    重复表 = 重复截断.get('跨章重复') or []
    截断表 = 重复截断.get('疑似截断') or []
    if 重复表 or 截断表:
        lines.append('')
        lines.append(f"## {'🟠 Duplicate & Truncated Chapters' if is_en else '三、🟠 跨章重复与疑似截断清单'}")
        if 重复表:
            lines.append('')
            lines.append(f"### {'Duplicate Chapters' if is_en else '跨章重复'} ({len(重复表)})")
            lines.append('')
            行 = [[f"#{x.get('序号')}", x.get('标题', ''), f"#{x.get('首次章')} {x.get('首次标题', '')}", x.get('字数', 0)]
                 for x in 重复表]
            表头 = (['#', 'Title', 'Duplicate Of', 'Chars'] if is_en
                  else ['章号', '本章标题', '重复来源章', '字数'])
            lines.extend(_渲染表格(表头, 行, 'Expand remaining {n} duplicate(s)' if is_en else '展开其余 {n} 条重复章'))
        if 截断表:
            lines.append('')
            lines.append(f"### {'Suspected Truncated Chapters' if is_en else '疑似截断章'} ({len(截断表)})")
            lines.append('')
            行 = [[f"#{x.get('序号')}", x.get('标题', ''), x.get('截断行数', 0)] for x in 截断表]
            表头 = ['#', 'Title', 'Unterminated Lines'] if is_en else ['章号', '标题', '疑似截断行数']
            lines.extend(_渲染表格(表头, 行, 'Expand remaining {n} truncated chapter(s)' if is_en else '展开其余 {n} 条截断章'))

    # 软性警告与过度清洗
    软警告 = 数据.get('软性警告章节') or []
    lines.append('')
    lines.append(f"## {'🟡 Soft Warnings & Over-Cleaning Alerts' if is_en else '四、🟡 软性警告与疑似过度清洗'} ({len(软警告)})")
    lines.append('')
    if 软警告:
        行 = []
        for 项 in 软警告:
            详情片段 = []
            if 项.get('原因'):
                详情片段.append('; '.join(项['原因']))
            if 项.get('疑似过度清洗'):
                详情片段.append(项['疑似过度清洗'])
            行.append([
                f"#{项.get('序号', '')}",
                项.get('标题', ''),
                项.get('得分', 0),
                ' | '.join(详情片段) or '—',
                _渲染链接(项.get('URL', ''), is_en),
                项.get('LLM建议') or '—',
            ])
        表头 = (['#', 'Title', 'Score', 'Notes', 'Source', 'LLM Review'] if is_en
              else ['章号', '标题', '得分', '警告说明', '原章链接', 'LLM 复核'])
        lines.extend(_渲染表格(表头, 行, 'Expand remaining {n} soft warning(s)' if is_en else '展开其余 {n} 条软性警告'))
    else:
        lines.append('None.' if is_en else '无软性警告或过度清洗异常。')

    # 清洗与跨章去噪透明账单
    清洗账 = 数据.get('清洗账单') or {}
    单章 = 清洗账.get('单章汇总') or {}
    跨章 = 清洗账.get('跨章去噪') or {}
    lines.append('')
    lines.append(f"## {'🧹 Cleaning & Cross-Chapter Denoising Ledger' if is_en else '五、🧹 清洗与跨章去噪透明账单'}")
    lines.append('')
    有效单章项 = [(k, v) for k, v in 单章.items() if _安全数值(v) > 0]
    if 有效单章项:
        行 = [[_单章清洗英文名.get(k, k) if is_en else k, v] for k, v in 有效单章项]
        lines.extend(_渲染表格(['Rule Dimension', 'Count'] if is_en else ['清洗维度', '累计计数'],
                           行, 'Expand remaining {n} item(s)' if is_en else '展开其余 {n} 项'))
    else:
        lines.append('No single-chapter cleaning deletions recorded.' if is_en else '单章清洗无显著删除记录。')

    模板明细 = 跨章.get('模板明细') or []
    if 模板明细 or _安全数值(跨章.get('累计剥离段数', 0)) > 0:
        lines.append('')
        if is_en:
            lines.append(f"### Cross-Chapter High-Frequency Noise Stripped ({跨章.get('命中模板数', len(模板明细))} templates, {跨章.get('累计剥离段数', 0)} paragraphs)")
        else:
            lines.append(f"### 跨章高频网站噪声自动剥离（命中 {跨章.get('命中模板数', len(模板明细))} 个模板，共剥离 {跨章.get('累计剥离段数', 0)} 段）")
        lines.append('')
        行 = [[t.get('位置', ''), f"{t.get('命中章数', 0)} ({_安全浮点(t.get('命中率', 0.0))*100:.0f}%)", t.get('样例', '')[:80]]
             for t in 模板明细]
        if 行:
            lines.extend(_渲染表格(['Position', 'Hit Chapters', 'Template Sample'] if is_en
                               else ['位置', '命中章数', '剥离模板样例'],
                               行, 'Expand remaining {n} template(s)' if is_en else '展开其余 {n} 个模板'))

    # 目录一致性自检 & 抓取对抗统计
    一致性 = 数据.get('一致性告警') or []
    抓取对抗 = 数据.get('抓取与对抗') or {}
    lines.append('')
    lines.append(f"## {'📋 Output Consistency & Crawl Telemetry' if is_en else '六、📋 输出一致性告警与抓取对抗统计'}")
    lines.append('')
    if 一致性:
        lines.append(f"### {'Consistency Alerts' if is_en else '输出一致性告警'} ({len(一致性)})")
        lines.append('')
        for 条 in 一致性:
            lines.append(f'- ⚠️ {条}')
        lines.append('')
    else:
        lines.append('- ✅ ' + ('No numbering gaps, duplicates, or mixed-book issues detected.' if is_en
                              else '未发现缺头、断号、重号或混入其它书等一致性问题。'))

    反爬 = 抓取对抗.get('反爬统计') or {}
    引擎 = 抓取对抗.get('引擎统计') or {}
    历史 = 抓取对抗.get('爬取历史统计') or {}
    退避 = _安全浮点(抓取对抗.get('最大退避秒', 0.0))
    增量 = _安全数值(概.get('增量跳过数', 0))
    if 反爬:
        s = ', '.join(f'{k}×{v}' for k, v in sorted(反爬.items()))
        lines.append(f"- **{'Anti-bot Events' if is_en else '反爬对抗统计'}**: {s}")
    if 退避 > 0:
        lines.append(f"- **{'Max Rate-Limit Backoff' if is_en else '频率限制最大退避'}**: {退避:.0f}s")
    if 引擎:
        s = ', '.join(f'{k}×{v}' for k, v in sorted(引擎.items()))
        lines.append(f"- **{'Request Engines' if is_en else '多引擎使用统计'}**: {s}")
    if 历史:
        s = ', '.join(f'{k}×{v}' for k, v in 历史.items() if v)
        if s:
            lines.append(f"- **{'Crawl History' if is_en else '爬取历史统计'}**: {s}")
    if 增量 > 0:
        lines.append(f"- **{'Incremental Skipped' if is_en else '增量跳过章节'}**: {增量}")

    # 修复建议
    建议 = 数据.get('修复建议') or []
    lines.append('')
    lines.append(f"## {'💡 Next-Step Recommendations' if is_en else '七、💡 下一步修复建议'}")
    lines.append('')
    for 条 in 建议:
        lines.append(f'- {条}')
    lines.append('')
    return '\n'.join(lines)


def _原子写文本(目标路径: Path, 内容: str) -> None:
    目标路径.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = 目标路径.parent / f'{目标路径.name}.tmp.{uuid.uuid4().hex}'
    try:
        tmp_path.write_text(内容, encoding='utf-8')
        os.replace(str(tmp_path), str(目标路径))
    except Exception as e:
        _log.debug(f'原子写质检报告失败 ({目标路径}): {type(e).__name__}: {e}')
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except OSError as ce:
            _log.debug(f'清理质检报告临时文件失败 ({tmp_path}): {ce}')
        raise


def 写入质检报告(output_file: str, 数据: dict, 报告语言: str = 'auto') -> tuple:
    """原子写出 `.质检报告.md` 与 `.质检报告.json` 双产物, 返回 `(md_path, json_path)`。"""
    md_path, json_path = 计算报告路径(output_file)
    md_text = 渲染质检Markdown(数据, 报告语言=报告语言)
    json_text = json.dumps(数据, ensure_ascii=False, indent=2) + '\n'
    _原子写文本(md_path, md_text)
    _原子写文本(json_path, json_text)
    return md_path, json_path
