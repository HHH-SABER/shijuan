# -*- coding: utf-8 -*-
"""正文抽取: DOM 净化 + 容器打分 + 保真段落提取

本模块全部为纯函数, 绝不修改调用方传入的 soup / Tag:
- 统计语种特征 / 检测文本语种: 语种判定基础
- 净化正文DOM: 去注释 / 固定非正文标签 / CSS 隐藏反爬节点 / 广告导航噪声
- 容器正文打分 / 定位最优正文容器: 选出最贴正文的内层容器 (外层 wrapper 受罚)
- 提取保真段落 / 智能抽取正文: 行内无缝拼接 + 压扁正文智能重分段

设计要点:
- 文本清洗只删零宽字符与 C0 控制符(保留 \\n \\t), 绝不触碰 \\x7f-\\xff
  (保住 café / naïve 等重音字母), 也绝不压缩省略号 `...`
- 行内标签文本无缝拼进当前段, 块级标签与 <br> 触发分段
- 大块正文防误杀护栏: class/id 噪声节点若自身即正文主体则保留
"""
import copy
import html
import math
import re

from bs4 import BeautifulSoup, Comment, NavigableString, Tag

try:
    import 日志 as _app_log
    _log = _app_log.get('正文抽取')
except ImportError:  # 日志模块不可用时退回标准库, 不影响抽取主流程
    import logging
    _log = logging.getLogger('正文抽取')


__all__ = [
    '统计语种特征',
    '检测文本语种',
    '净化正文DOM',
    '容器正文打分',
    '定位最优正文容器',
    '提取保真段落',
    '智能抽取正文',
]


# ───────────────────────────── 字符与正则 ─────────────────────────────

_中文正则 = re.compile('[\u4e00-\u9fff]')
_拉丁正则 = re.compile('[A-Za-z\u00c0-\u024f]')
_拉丁词正则 = re.compile('[A-Za-z\u00c0-\u024f]+')
_词字符正则 = re.compile('[A-Za-z0-9\u00c0-\u024f]')

# 零宽字符(不可见, 删掉不影响语义)
_零宽正则 = re.compile('[\u200b-\u200f\u202a-\u202e\u2060-\u2064\ufeff\u00ad]')
# C0 控制符, 刻意保留 \t(\x09) 与 \n(\x0a); 绝不包含 \x7f-\xff
_C0控制正则 = re.compile('[\x00-\x08\x0b\x0c\x0e-\x1f]')
# 空白类(含 nbsp / 表意空格), 仅用于"折叠", 不等于删除
_空白正则 = re.compile('[ \t\r\n\f\v\u00a0\u1680\u2000-\u200a\u2028\u2029\u3000]+')
# 中日韩文字与全角标点(用于"中文之间不乱加空格"的判定)
_中日韩正则 = re.compile(
    '[\u2e80-\u2fdf\u3000-\u303f\u3400-\u4dbf\u4e00-\u9fff'
    '\uf900-\ufaff\ufe30-\ufe4f\uff00-\uffef]')

_叙事标点集合 = frozenset('，。！？；：“”‘’…—,.;!?:;"\'—–')

_中文句末集合 = frozenset('。！？…')
_中文收尾集合 = frozenset('”’」』）】》')
_中文引号开集合 = frozenset('“‘「『')
_中文引号关集合 = frozenset('”’」』')

_英文切点正则 = re.compile(r'([.!?]+["\'\u201d\u2019)\]]*)(\s+)')
_英文词尾正则 = re.compile(r'([A-Za-z\u00c0-\u024f.]+)$')
_英文缩写集合 = frozenset({
    'mr', 'mrs', 'ms', 'dr', 'prof', 'st', 'sr', 'jr', 'vs', 'etc',
    'inc', 'ltd', 'no', 'fig', 'approx', 'e.g', 'i.e',
})

_驼峰正则 = re.compile(r'(?<=[a-z0-9])(?=[A-Z])')


# ───────────────────────────── 标签集合 ─────────────────────────────

_非正文标签 = frozenset(
    'script style noscript template iframe svg canvas form button input '
    'select textarea nav header footer aside'.split())

_忽略文本标签 = frozenset(
    'script style noscript template iframe svg canvas head title'.split())

_行内标签 = frozenset(
    'span em strong b i u a small mark font ruby sub sup abbr cite q time '
    'code del ins s'.split())

_块级标签 = frozenset(
    'p div section article blockquote li h1 h2 h3 h4 h5 h6 dd dt pre tr hr '
    'td th ul ol dl table main figure figcaption address fieldset'.split())

_候选容器标签 = ('div', 'section', 'article', 'main')

_隐藏样式正则 = re.compile(
    r'display\s*:\s*none'
    r'|visibility\s*:\s*hidden'
    r'|opacity\s*:\s*0(?:\.0+)?(?:\s*;|$)'
    r'|font-size\s*:\s*0(?:px|em|rem|%)?(?![.\d])'
    r'|text-indent\s*:\s*-\d{3,}'
    r'|left\s*:\s*-\d{3,}',
    re.IGNORECASE,
)

# 长词在前, 避免短词抢先吃掉长词的前缀
_噪声词列表 = (
    'advertisement', 'advertise', 'adsense', 'chapter-nav', 'prev-next',
    'recommended', 'recommend', 'breadcrumb', 'pagination', 'copyright',
    'guanggao', 'pinglun', 'shuqian', 'tuijian', 'sponsor', 'comments',
    'comment', 'side-bar', 'sidebar', 'nav-bar', 'navbar', 'toolbar',
    'ranking', 'pop-up', 'popup', 'related', 'advert', 'footer', 'header',
    'pager', 'reply', 'share', 'banner', 'menu', 'hot', 'ads', 'ad',
)
_噪声词正则 = re.compile(
    r'(?<![a-z0-9])(?:' + '|'.join(_噪声词列表) + r')(?![a-z0-9])',
    re.IGNORECASE,
)

_语义词正则 = re.compile(
    r'(?<![a-z0-9])(?:'
    r'chapter[-_]?content|read[-_]?content|article[-_]?body|'
    r'entry[-_]?content|novel[-_]?content|chapter[-_]?body|'
    r'content[-_]?body|story[-_]?content|neirong|prose'
    r')(?![a-z0-9])',
    re.IGNORECASE,
)

# 300 词英文 ≈ 500 字中文: 词数权重取 500/300, 字符权重取约 0.28
_英文词折算系数 = 500.0 / 300.0
_英文字符折算系数 = 0.28


# ───────────────────────────── 文本基础工具 ─────────────────────────────

def _清洗文本(文本) -> str:
    """完整解码实体 + 仅删零宽与 C0 控制符(保留 \\n \\t)。"""
    if not 文本:
        return ''
    原始 = 文本 if isinstance(文本, str) else str(文本)
    try:
        结果 = html.unescape(原始)
    except Exception as e:  # 极端畸形输入不应让抽取整体失败
        _log.debug(f'实体解码失败, 回退原文: {type(e).__name__}')
        结果 = 原始
    结果 = _零宽正则.sub('', 结果)
    结果 = _C0控制正则.sub('', 结果)
    return 结果


def _规整空白(文本: str) -> str:
    """折叠空白: 两侧都是中日韩字符则整体去掉, 否则压成单个空格。"""
    if not 文本:
        return ''

    def _替换(m):
        起 = m.start()
        止 = m.end()
        前 = 文本[起 - 1] if 起 > 0 else ''
        后 = 文本[止] if 止 < len(文本) else ''
        if 前 and 后 and _中日韩正则.match(前) and _中日韩正则.match(后):
            return ''
        return ' '

    return _空白正则.sub(_替换, 文本)


def _收集文本片段(node, 跳过链接: bool = False) -> list:
    """递归收集文本片段; 跳过注释与脚本/样式类子树, 可选跳过 <a>。"""
    片段 = []
    if node is None:
        return 片段
    if isinstance(node, Comment):
        return 片段
    if isinstance(node, NavigableString):
        片段.append(str(node))
        return 片段

    def _走(n):
        for 子 in getattr(n, 'children', []):
            if isinstance(子, Comment):
                continue
            if isinstance(子, NavigableString):
                片段.append(str(子))
                continue
            if not isinstance(子, Tag):
                continue
            名 = (子.name or '').lower()
            if 名 in _忽略文本标签:
                continue
            if 跳过链接 and 名 == 'a':
                continue
            _走(子)

    _走(node)
    return 片段


def _有效文本(node, 跳过链接: bool = False) -> str:
    """节点的有效文本(清洗 + 空白折叠 + 去首尾空白)。"""
    if node is None:
        return ''
    return _规整空白(_清洗文本(''.join(_收集文本片段(node, 跳过链接)))).strip()


def _链接文本长度(node) -> int:
    """容器内所有 <a> 的有效文本长度(嵌套 <a> 只算外层)。"""
    if node is None or not hasattr(node, 'find_all'):
        return 0
    总长 = 0
    for a in node.find_all('a'):
        祖先 = a.parent
        嵌套 = False
        while 祖先 is not None and 祖先 is not node:
            if (getattr(祖先, 'name', '') or '').lower() == 'a':
                嵌套 = True
                break
            祖先 = 祖先.parent
        if 嵌套:
            continue
        总长 += len(_有效文本(a))
    return 总长


def _字数指标(node):
    """返回 (有效字数, 非链字数, 链接密度, 全文)。"""
    全文 = _有效文本(node)
    有效字数 = len(全文)
    链文本长 = _链接文本长度(node)
    非链字数 = max(0, 有效字数 - 链文本长)
    链接密度 = (链文本长 / 有效字数) if 有效字数 else 0.0
    return 有效字数, 非链字数, 链接密度, 全文


def _归一属性(node) -> str:
    """把 id 与 class 归一成便于词边界匹配的字符串(驼峰拆成 -)。"""
    if node is None or not hasattr(node, 'get'):
        return ''
    片段 = []
    标识 = node.get('id')
    if 标识:
        片段.append(str(标识))
    类 = node.get('class')
    if 类:
        片段.append(' '.join(类) if isinstance(类, (list, tuple)) else str(类))
    if not 片段:
        return ''
    return _驼峰正则.sub('-', ' '.join(片段)).lower()


def _容器描述(node) -> str:
    """容器可读描述, 形如 div#chapter-body.content。"""
    if node is None:
        return ''
    名 = (getattr(node, 'name', '') or '').lower()
    片段 = [名 or 'node']
    标识 = node.get('id') if hasattr(node, 'get') else None
    if 标识:
        片段.append('#' + str(标识))
    类 = node.get('class') if hasattr(node, 'get') else None
    if 类:
        类文本 = ' '.join(类) if isinstance(类, (list, tuple)) else str(类)
        for c in 类文本.split()[:3]:
            片段.append('.' + c)
    return ''.join(片段)


def _节点深度(node) -> int:
    深度 = 0
    父 = getattr(node, 'parent', None)
    while 父 is not None:
        深度 += 1
        父 = getattr(父, 'parent', None)
    return 深度


def _仍在树内(节点, 根) -> bool:
    """节点是否仍挂在根下(祖先已被摘除的节点不再重复计数)。"""
    当前 = 节点
    while 当前 is not None:
        if 当前 is 根:
            return True
        当前 = getattr(当前, 'parent', None)
    return False


def _安全移除(节点, 根) -> bool:
    if 节点 is 根 or 节点 is None:
        return False
    if not _仍在树内(节点, 根):
        return False
    if getattr(节点, 'parent', None) is None:
        return False
    try:
        节点.extract()
        return True
    except Exception as e:
        _log.debug(f'移除节点失败: {type(e).__name__}')
        return False


# ───────────────────────────── 语种 ─────────────────────────────

def 统计语种特征(文本: str) -> dict:
    """统计中英文字符与词数特征。

    中文按 \\u4e00-\\u9fff, 拉丁按 [A-Za-z\\u00C0-\\u024F];
    占比以"有效字符数"(去空白后的字符数)为分母。
    """
    清洗后 = _清洗文本(文本 if isinstance(文本, str) else (str(文本) if 文本 else ''))
    有效 = _空白正则.sub('', 清洗后)
    有效字符数 = len(有效)
    中文数 = len(_中文正则.findall(有效))
    拉丁数 = len(_拉丁正则.findall(有效))
    英文词数 = len(_拉丁词正则.findall(清洗后))
    if 有效字符数:
        中文占比 = 中文数 / 有效字符数
        拉丁占比 = 拉丁数 / 有效字符数
    else:
        中文占比 = 0.0
        拉丁占比 = 0.0
    return {
        '中文数': 中文数,
        '拉丁数': 拉丁数,
        '英文词数': 英文词数,
        '有效字符数': 有效字符数,
        '中文占比': 中文占比,
        '拉丁占比': 拉丁占比,
    }


def 检测文本语种(文本: str) -> str:
    """判定文本语种: 'zh' / 'en' / 'mixed'。空串按 'zh' 处理。"""
    if not 文本 or not str(文本).strip():
        return 'zh'
    特征 = 统计语种特征(文本)
    if 特征['有效字符数'] == 0:
        return 'zh'
    中文占比 = 特征['中文占比']
    拉丁占比 = 特征['拉丁占比']
    if 中文占比 < 0.08 and (特征['拉丁数'] >= 24 or 拉丁占比 >= 0.45):
        return 'en'
    if 中文占比 >= 0.30 and 拉丁占比 < 0.35:
        return 'zh'
    if 中文占比 >= 0.08 and 拉丁占比 >= 0.35:
        return 'mixed'
    return 'zh' if 中文占比 >= 拉丁占比 else 'en'


def _折算字数(文本: str) -> float:
    """把英文折算到与中文同量级: 300 词英文 ≈ 500 字中文。"""
    特征 = 统计语种特征(文本)
    拉丁折算 = max(
        特征['英文词数'] * _英文词折算系数,
        特征['拉丁数'] * _英文字符折算系数,
    )
    return 特征['中文数'] + 拉丁折算


# ───────────────────────────── DOM 净化 ─────────────────────────────

def _保留大块正文(节点, 整树有效文本长: int) -> bool:
    """大块正文防误杀护栏: 该节点自身就是正文主体时不删。"""
    有效字数, 非链字数, 链接密度, _全文 = _字数指标(节点)
    if 非链字数 <= 0:
        return False
    if 非链字数 >= 整树有效文本长 * 0.6:
        return True
    if 非链字数 >= 800 and 链接密度 < 0.35:
        return True
    return False


def 净化正文DOM(node, 额外剔除选择器=None) -> tuple:
    """深拷贝节点并剔除注释 / 非正文标签 / 隐藏反爬节点 / 广告导航噪声。

    返回 (净化后节点, {'已删隐藏节点数': int, '已删噪声节点数': int});
    计数只统计元素节点, 注释不计入。
    """
    统计 = {'已删隐藏节点数': 0, '已删噪声节点数': 0}
    if node is None:
        return None, 统计

    根 = copy.deepcopy(node)

    # ① 注释
    try:
        for 注释 in list(根.find_all(string=lambda s: isinstance(s, Comment))):
            try:
                注释.extract()
            except Exception as e:
                _log.debug(f'移除注释失败: {type(e).__name__}')
    except Exception as e:
        _log.debug(f'收集注释失败: {type(e).__name__}')

    # ② 固定非正文标签
    for 标签 in _非正文标签:
        try:
            命中 = 根.find_all(标签)
        except Exception as e:
            _log.debug(f'查找标签失败 {标签}: {type(e).__name__}')
            continue
        for 命中节点 in 命中:
            if _安全移除(命中节点, 根):
                统计['已删噪声节点数'] += 1

    # ③ CSS 隐藏反爬节点
    整树有效文本长 = len(_有效文本(根))
    隐藏候选 = []
    try:
        全部节点 = 根.find_all(True)
    except Exception as e:
        _log.debug(f'遍历节点失败: {type(e).__name__}')
        全部节点 = []
    for 候选 in 全部节点:
        if 候选 is 根:
            continue
        try:
            if 候选.has_attr('hidden'):
                隐藏候选.append((候选, 'hidden'))
                continue
            样式 = 候选.get('style')
            if 样式 and _隐藏样式正则.search(str(样式)):
                隐藏候选.append((候选, 'style'))
                continue
            if str(候选.get('aria-hidden', '')).strip().lower() == 'true':
                隐藏候选.append((候选, 'aria'))
        except Exception as e:
            _log.debug(f'读取节点属性失败: {type(e).__name__}')

    for 候选, 原因 in 隐藏候选:
        if not _仍在树内(候选, 根):
            continue
        if 原因 == 'aria':
            # aria-hidden 只在"无大段正文"时剔除
            if _保留大块正文(候选, 整树有效文本长):
                continue
        elif 原因 == 'style':
            # 样式隐藏节点若几乎承载整页正文, 视为渲染策略而非反爬, 保留以免全页清空
            有效字数, 非链字数, 链接密度, _全文 = _字数指标(候选)
            if (非链字数 >= 200 and 链接密度 < 0.35
                    and 非链字数 >= 整树有效文本长 * 0.6):
                continue
        if _安全移除(候选, 根):
            统计['已删隐藏节点数'] += 1

    # ④ class / id 噪声节点(带大块正文护栏)
    整树有效文本长 = len(_有效文本(根))
    噪声候选 = []
    try:
        全部节点 = 根.find_all(True)
    except Exception as e:
        _log.debug(f'遍历节点失败: {type(e).__name__}')
        全部节点 = []
    for 候选 in 全部节点:
        if 候选 is 根:
            continue
        try:
            归一 = _归一属性(候选)
        except Exception as e:
            _log.debug(f'归一属性失败: {type(e).__name__}')
            continue
        if 归一 and _噪声词正则.search(归一):
            噪声候选.append(候选)

    for 候选 in 噪声候选:
        if not _仍在树内(候选, 根):
            continue
        if _保留大块正文(候选, 整树有效文本长):
            continue
        if _安全移除(候选, 根):
            统计['已删噪声节点数'] += 1

    # ⑤ 调用方指定的额外剔除选择器
    if 额外剔除选择器:
        if isinstance(额外剔除选择器, str):
            选择器列表 = [额外剔除选择器]
        else:
            选择器列表 = list(额外剔除选择器)
        for 选择器 in 选择器列表:
            if not 选择器:
                continue
            try:
                命中 = 根.select(选择器)
            except Exception as e:
                _log.debug(f'额外剔除选择器解析失败 {选择器}: {type(e).__name__}')
                continue
            for 命中节点 in 命中:
                if _安全移除(命中节点, 根):
                    统计['已删噪声节点数'] += 1

    return 根, 统计


# ───────────────────────────── 容器打分 ─────────────────────────────

def _标点计数(文本: str) -> int:
    return sum(1 for ch in 文本 if ch in _叙事标点集合)


def _段落计数(node) -> int:
    """有效 <p> 数 + <br> 数。"""
    if node is None or not hasattr(node, 'find_all'):
        return 0
    计数 = 0
    try:
        for p in node.find_all('p'):
            if _有效文本(p):
                计数 += 1
        计数 += len(node.find_all('br'))
    except Exception as e:
        _log.debug(f'统计段落数失败: {type(e).__name__}')
    return 计数


def _语义加分(node) -> float:
    归一 = _归一属性(node)
    if 归一 and _语义词正则.search(归一):
        return 12.0
    return 0.0


def _施加包装惩罚(node, 总分: float, 非链字数: int) -> float:
    """外层大 wrapper 惩罚: 让分数自然收敛到最贴正文的内层容器。"""
    名 = (getattr(node, 'name', '') or '').lower()
    if 名 in ('html', 'body'):
        return 总分 * 0.3 - 15.0
    if 非链字数 <= 0 or not hasattr(node, 'find_all'):
        return 总分

    本节点链长 = _链接文本长度(node)
    最佳子非链 = 0
    最佳子链长 = 0
    try:
        子容器 = node.find_all(_候选容器标签)
    except Exception as e:
        _log.debug(f'查找子容器失败: {type(e).__name__}')
        子容器 = []
    for 子 in 子容器:
        子有效, 子非链, _子密度, _子全文 = _字数指标(子)
        if 子非链 > 最佳子非链:
            最佳子非链 = 子非链
            最佳子链长 = max(0, 子有效 - 子非链)

    if 最佳子非链 <= 0:
        return 总分
    if 最佳子非链 < 非链字数 * 0.75:
        return 总分

    冗余非链 = 非链字数 - 最佳子非链
    冗余链 = max(0, 本节点链长 - 最佳子链长)
    if 冗余非链 < 20 and 冗余链 < 10:
        return 总分
    # 内层已承载绝大多数正文, 外层多裹的导航/推荐/杂项只应让它更不值得选
    return 总分 * 0.45 - 10.0


def 容器正文打分(node, 语种: str = 'auto') -> dict:
    """给候选容器打正文分, 返回分项明细。"""
    if node is None:
        return {
            '总分': 0.0, '有效字数': 0, '非链字数': 0, '链接密度': 0.0,
            '标点密度': 0.0, '段落数': 0, '语种': 'zh', '语义加分': 0.0,
        }

    有效字数, 非链字数, 链接密度, 全文 = _字数指标(node)
    非链文本 = _有效文本(node, 跳过链接=True)
    if 语种 is None or 语种 == 'auto':
        语种判定 = 检测文本语种(全文)
    else:
        语种判定 = str(语种)

    折算字数 = _折算字数(非链文本)
    标点密度 = (_标点计数(非链文本) / 有效字数) if 有效字数 else 0.0
    段落数 = _段落计数(node)
    语义加分 = _语义加分(node)

    长度分 = math.log1p(折算字数) * 12.0
    标点分 = (min(标点密度, 0.12) / 0.12) * 18.0
    段落分 = min(段落数, 40) * 0.9
    总分 = 长度分 + 标点分 + 段落分 + 语义加分

    if 链接密度 > 0.55:
        总分 = 总分 * 0.05 - 25.0
    elif 链接密度 > 0.35:
        总分 = 总分 * 0.35 - 12.0
    elif 链接密度 > 0.25:
        总分 = 总分 - (链接密度 - 0.25) * 40.0

    总分 = _施加包装惩罚(node, 总分, 非链字数)

    return {
        '总分': float(总分),
        '有效字数': int(有效字数),
        '非链字数': int(非链字数),
        '链接密度': float(链接密度),
        '标点密度': float(标点密度),
        '段落数': int(段落数),
        '语种': 语种判定,
        '语义加分': float(语义加分),
    }


# ───────────────────────────── 容器定位 ─────────────────────────────

def 定位最优正文容器(soup, 优先选择器=None, 语种: str = 'auto', 已净化: bool = False) -> tuple:
    """净化后全量打分, 返回 (最优节点, 评分dict); 不合格时返回 (None, {})。"""
    if soup is None:
        return None, {}

    if 已净化:
        净化后 = soup
        统计 = {'已删隐藏节点数': 0, '已删噪声节点数': 0}
    else:
        净化后, 统计 = 净化正文DOM(soup)
    if 净化后 is None:
        return None, {}

    候选 = []
    已见 = set()

    def _加入(节点):
        键 = id(节点)
        if 键 in 已见:
            return
        已见.add(键)
        候选.append(节点)

    for 标签 in ('article', 'main', 'div', 'section'):
        try:
            for 节点 in 净化后.find_all(标签):
                _加入(节点)
        except Exception as e:
            _log.debug(f'收集候选失败 {标签}: {type(e).__name__}')

    if 优先选择器:
        try:
            for 节点 in 净化后.select(优先选择器):
                _加入(节点)
        except Exception as e:
            _log.debug(f'优先选择器解析失败 {优先选择器}: {type(e).__name__}')

    if not 候选:
        return None, {}

    最佳节点 = None
    最佳评分 = None
    最佳键 = None
    for 节点 in 候选:
        评分 = 容器正文打分(节点, 语种)
        键 = (评分['总分'], 评分['非链字数'], _节点深度(节点))
        if 最佳键 is None or 键 > 最佳键:
            最佳键 = 键
            最佳节点 = 节点
            最佳评分 = 评分

    if 最佳节点 is None or 最佳评分 is None:
        return None, {}
    if 最佳评分['非链字数'] < 40 or 最佳评分['总分'] <= 0 or 最佳评分['链接密度'] > 0.65:
        return None, {}

    最佳评分['已删隐藏节点数'] = 统计['已删隐藏节点数']
    最佳评分['已删噪声节点数'] = 统计['已删噪声节点数']
    最佳评分['容器描述'] = _容器描述(最佳节点)
    return 最佳节点, 最佳评分


# ───────────────────────────── 保真段落 ─────────────────────────────

def _缓冲末尾字符(缓冲: list) -> str:
    for 片 in reversed(缓冲):
        if 片:
            return 片[-1]
    return ''


def _中文切句(文本: str) -> list:
    """按句末标点切句, 引号配对守卫: 不拆断一对引号内的对白。"""
    def _扫描(守卫: bool) -> list:
        句列表 = []
        深度 = 0
        起 = 0
        i = 0
        长 = len(文本)
        while i < 长:
            ch = 文本[i]
            if ch in _中文引号开集合:
                深度 += 1
            elif ch in _中文引号关集合:
                深度 = max(0, 深度 - 1)
            elif ch in _中文句末集合 and (深度 == 0 or not 守卫):
                j = i + 1
                while j < 长 and (文本[j] in _中文句末集合 or 文本[j] in _中文收尾集合):
                    j += 1
                句列表.append(文本[起:j])
                起 = j
                i = j
                continue
            elif ch in '.!?' and (深度 == 0 or not 守卫) and i + 1 < 长 and 文本[i + 1] in ' \t\r\n':
                j = i + 1
                while j < 长 and 文本[j] in _中文收尾集合:
                    j += 1
                句列表.append(文本[起:j])
                起 = j
                i = j
                continue
            i += 1
        if 起 < 长:
            句列表.append(文本[起:])
        return [s for s in (x.strip() for x in 句列表) if s]

    句列表 = _扫描(True)
    if len(句列表) < 2:
        # 引号不配对时守卫会一路不切, 退回无守卫切分
        句列表 = _扫描(False)
    return 句列表


def _中文重组(句列表: list) -> list:
    输出 = []
    累计 = ''
    for 句 in 句列表:
        if 累计 and len(累计) >= 40:
            输出.append(累计)
            累计 = ''
        累计 += 句
    if 累计:
        输出.append(累计)
    return 输出


def _是缩写(前文: str, 标点: str) -> bool:
    if not 标点.startswith('.'):
        return False
    词 = _英文词尾正则.search(前文.strip())
    if not 词:
        return False
    令牌 = 词.group(1).lower().rstrip('.')
    return 令牌 in _英文缩写集合


def _英文切句(文本: str) -> list:
    句列表 = []
    起 = 0
    for m in _英文切点正则.finditer(文本):
        标点 = m.group(1)
        前文 = 文本[起:m.start()]
        if _是缩写(前文, 标点):
            continue
        结束 = m.end()
        if 结束 < len(文本) and 文本[结束].islower():
            continue
        句 = 文本[起:结束].strip()
        if 句:
            句列表.append(句)
        起 = 结束
    尾 = 文本[起:].strip()
    if 尾:
        句列表.append(尾)
    return 句列表


def _英文重组(句列表: list) -> list:
    """按双引号对白边界 / 每 3~4 句切段。"""
    输出 = []
    段 = []
    计数 = 0
    长度 = 0
    for 句 in 句列表:
        首字符 = 句.lstrip()[:1]
        起始引号 = 首字符 in ('"', '“', '‘')
        if 段 and (起始引号 or 计数 >= 4 or (计数 >= 3 and 长度 >= 300)):
            输出.append(' '.join(段))
            段 = []
            计数 = 0
            长度 = 0
        段.append(句)
        计数 += 1
        长度 += len(句)
    if 段:
        输出.append(' '.join(段))
    return 输出


def _智能重分段(文本: str, 语种: str) -> list:
    if not 文本:
        return []
    if 语种 == 'en':
        return _英文重组(_英文切句(文本))
    return _中文重组(_中文切句(文本))


def 提取保真段落(node, 语种: str = 'auto', 智能重分段: bool = True) -> str:
    """递归遍历 DOM 提取段落文本。

    行内标签无缝拼进当前段(英文词边界补单空格, 中文不乱加空格);
    <br> 与块级标签触发分段; 段间以 \\n\\n 拼接。
    """
    if node is None:
        return ''

    段落 = []
    缓冲 = []

    def _落段():
        if not 缓冲:
            return
        文本 = _规整空白(''.join(缓冲)).strip()
        缓冲.clear()
        if 文本:
            段落.append(文本)

    def _追加片段(片段: str):
        if not 片段:
            return
        清洗后 = _清洗文本(片段)
        if not 清洗后:
            return
        末尾 = _缓冲末尾字符(缓冲)
        if 末尾 and _词字符正则.match(末尾) and _词字符正则.match(清洗后[0]):
            缓冲.append(' ')
        缓冲.append(清洗后)

    def _走(n):
        for 子 in getattr(n, 'children', []):
            if isinstance(子, Comment):
                continue
            if isinstance(子, NavigableString):
                _追加片段(str(子))
                continue
            if not isinstance(子, Tag):
                continue
            名 = (子.name or '').lower()
            if 名 in _忽略文本标签:
                continue
            if 名 == 'br':
                _落段()
                continue
            if 名 in _行内标签:
                _走(子)
                continue
            if 名 in _块级标签:
                _落段()
                _走(子)
                _落段()
                continue
            _走(子)  # 未登记的标签按行内处理, 避免过度切段

    _走(node)
    _落段()

    if not 段落:
        return ''

    if 智能重分段 and len(段落) <= 2 and sum(len(p) for p in 段落) >= 400:
        if 语种 is None or 语种 == 'auto':
            语种判定 = 检测文本语种('\n'.join(段落))
        else:
            语种判定 = str(语种)
        新段落 = []
        for 段 in 段落:
            if len(段) >= 200:
                新段落.extend(_智能重分段(段, 语种判定))
            else:
                新段落.append(段)
        if 新段落:
            段落 = 新段落

    return '\n\n'.join(段落)


# ───────────────────────────── 一站式入口 ─────────────────────────────

def _解析输入(html_or_soup):
    if isinstance(html_or_soup, (BeautifulSoup, Tag)):
        return html_or_soup
    文本 = html_or_soup if isinstance(html_or_soup, str) else str(html_or_soup or '')
    if not 文本.strip():
        return None
    try:
        return BeautifulSoup(文本, 'lxml')
    except Exception as e:
        _log.debug(f'lxml 解析失败, 回退 html.parser: {type(e).__name__}')
        try:
            return BeautifulSoup(文本, 'html.parser')
        except Exception as e2:
            _log.debug(f'html.parser 解析失败: {type(e2).__name__}')
            return None


def 智能抽取正文(html_or_soup, 优先选择器=None, 额外剔除选择器=None,
             语种: str = 'auto', 智能重分段: bool = True) -> tuple:
    """一站式抽取: 净化 → 定位容器 → 保真段落, 返回 (正文文本, 元信息dict)。"""
    soup = _解析输入(html_or_soup)
    if soup is None:
        return '', {
            '语种': 'zh', '评分': {}, '段落数': 0, '有效字数': 0,
            '链接密度': 0.0, '容器描述': '', '已删隐藏节点数': 0, '已删噪声节点数': 0,
        }

    净化后, 净化统计 = 净化正文DOM(soup, 额外剔除选择器)
    节点, 评分 = 定位最优正文容器(净化后, 优先选择器, 语种, 已净化=True)

    if 节点 is None:
        # 定位判不合格 (404 / 纯导航 / 极短垃圾页) 时直接返回空串, 避免把菜单或报错当正文
        _log.debug('未定位到合格正文容器, 返回空串')
        return '', {
            '语种': 'zh' if (语种 is None or 语种 == 'auto') else str(语种),
            '评分': {}, '段落数': 0, '有效字数': 0, '链接密度': 0.0, '容器描述': '',
            '已删隐藏节点数': 净化统计['已删隐藏节点数'],
            '已删噪声节点数': 净化统计['已删噪声节点数'],
        }

    正文 = 提取保真段落(节点, 语种, 智能重分段)
    元信息 = {
        '语种': 评分.get('语种', 'zh'),
        '评分': 评分,
        '段落数': len([p for p in 正文.split('\n\n') if p.strip()]),
        '有效字数': 评分.get('有效字数', len(正文)),
        '链接密度': 评分.get('链接密度', 0.0),
        '容器描述': 评分.get('容器描述', ''),
        '已删隐藏节点数': 净化统计['已删隐藏节点数'] + 评分.get('已删隐藏节点数', 0),
        '已删噪声节点数': 净化统计['已删噪声节点数'] + 评分.get('已删噪声节点数', 0),
    }
    return 正文, 元信息
