# -*- coding: utf-8 -*-
"""折叠目录自救 (2026-10-12) 的回归用例 (离线)。

**背景** (真机实测倒逼): 折叠站只把**头尾若干章**放目录页, 中间章节收进"全部目录"
子页 —— 实测某站页面自述**另有约 126 章未展示**。此前程序只会 `_log.warn` 告警,
用户得自己去找入口并重跑; 现在会自动跳过去重新解析一次。

本文件守两件事:
  ① 纯函数 `_找完整目录链接()` 的判定与安全边界 (同域优先 / 跳过 js 与自指 / 找不到返回空);
  ② 自救编排 `_折叠自救()`: 变多了才采用、没变多保持原结果、**最多一层**(防死循环)。

运行方式 (项目根目录):
    python -m unittest discover -s 测试 -v
"""
import sys
import unittest
from pathlib import Path

_根 = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_根 / '源码'))

from bs4 import BeautifulSoup              # noqa: E402
import 爬虫 as C                            # noqa: E402


def _汤(html: str):
    return BeautifulSoup(html, 'html.parser')


class Test找完整目录链接(unittest.TestCase):

    def test_按锚文本命中并绝对化(self):
        汤 = _汤('<a href="/book/1/all.html">全部章节</a>'
                '<a href="/book/1/2.html">第2章</a>')
        出 = C._找完整目录链接(汤, 'https://www.example.com/book/1/')
        self.assertEqual(出, 'https://www.example.com/book/1/all.html')

    def test_按href特征命中_文字很泛也能认(self):
        汤 = _汤('<a href="/book/1/indexlist.html">更多</a>')
        出 = C._找完整目录链接(汤, 'https://www.example.com/book/1/')
        self.assertTrue(出.endswith('indexlist.html'), 出)

    def test_跳过javascript与锚点与自指(self):
        汤 = _汤('<a href="javascript:void(0)">全部章节</a>'
                '<a href="#all">全部章节</a>'
                '<a href="https://www.example.com/book/1/">全部章节</a>')
        self.assertEqual(C._找完整目录链接(汤, 'https://www.example.com/book/1/'), '')

    def test_同域优先于跨域(self):
        汤 = _汤('<a href="https://other.com/all.html">全部章节</a>'
                '<a href="/book/1/all.html">全部章节</a>')
        出 = C._找完整目录链接(汤, 'https://www.example.com/book/1/')
        self.assertIn('example.com', 出)

    def test_只有跨域时也返回(self):
        汤 = _汤('<a href="https://other.com/book/1/all.html">全部章节</a>')
        出 = C._找完整目录链接(汤, 'https://www.example.com/book/1/')
        self.assertIn('other.com', 出)

    def test_找不到时返回空(self):
        for html in ('', '<a href="/book/1/2.html">第2章</a>',
                     '<p>没有链接</p>'):
            with self.subTest(html=html):
                self.assertEqual(
                    C._找完整目录链接(_汤(html), 'https://www.example.com/book/1/'), '')

    def test_相对上级路径也能绝对化(self):
        汤 = _汤('<a href="../all.html">完整目录</a>')
        出 = C._找完整目录链接(汤, 'https://www.example.com/book/1/')
        self.assertEqual(出, 'https://www.example.com/book/all.html')


class _假蜘蛛:
    """最小替身: 只提供 _折叠自救 需要的 get_chapter_list。"""

    def __init__(self, 第二轮结果):
        self.第二轮结果 = 第二轮结果
        self.调用 = []

    def get_chapter_list(self, url, sort_chapters=False, _折叠自救层=0):
        self.调用.append((url, _折叠自救层))
        return self.第二轮结果


class Test折叠自救编排(unittest.TestCase):

    _汤页 = None

    def setUp(self):
        self.汤 = _汤('<a href="/book/1/all.html">全部章节</a>')

    def test_变多了才采用(self):
        蛛 = _假蜘蛛([{'title': f'第{i}章', 'url': f'/c{i}'} for i in range(1, 51)])
        原 = [{'title': '第1章', 'url': '/c1'}]
        # 直接借用类方法 (不需要真实例状态)
        出 = C.NovelSpider._折叠自救(蛛, self.汤, 'https://www.example.com/book/1/', 原, False)
        self.assertEqual(len(出), 50, '更全的列表应被采用')
        self.assertEqual(蛛.调用, [('https://www.example.com/book/1/all.html', 1)],
                         '递归必须带 _折叠自救层=1 (防死循环)')

    def test_没变多则保持原结果(self):
        蛛 = _假蜘蛛([{'title': '第1章', 'url': '/c1'}])       # 没变多
        原 = [{'title': '第1章', 'url': '/c1'}, {'title': '第2章', 'url': '/c2'}]
        出 = C.NovelSpider._折叠自救(蛛, self.汤, 'https://www.example.com/book/1/', 原, False)
        self.assertEqual(出, 原)

    def test_第二轮抛异常也不炸_保持原结果(self):
        class _炸:
            def get_chapter_list(self, url, sort_chapters=False, _折叠自救层=0):
                raise RuntimeError('抓取失败')
        原 = [{'title': '第1章', 'url': '/c1'}]
        出 = C.NovelSpider._折叠自救(_炸(), self.汤,
                                'https://www.example.com/book/1/', 原, False)
        self.assertEqual(出, 原)

    def test_没有入口时不调用第二轮(self):
        蛛 = _假蜘蛛([{'title': 'x', 'url': '/x'}])
        原 = [{'title': '第1章', 'url': '/c1'}]
        无入口 = _汤('<a href="/book/1/2.html">第2章</a>')
        出 = C.NovelSpider._折叠自救(蛛, 无入口,
                                'https://www.example.com/book/1/', 原, False)
        self.assertEqual(出, 原)
        self.assertEqual(蛛.调用, [], '没有入口就不该发起第二次抓取')

    def test_签名带防重入参数(self):
        """防"空转通过": 自救靠 `_折叠自救层` 防递归, 参数名被改掉要响亮失败。"""
        import inspect
        参数 = inspect.signature(C.NovelSpider.get_chapter_list).parameters
        self.assertIn('_折叠自救层', 参数,
                      'get_chapter_list 必须保留 `_折叠自救层` 参数 (防自救递归死循环)')


class Test目录列表可疑判据(unittest.TestCase):
    """`_目录列表可疑()`: 数章节数发现不了的一类脏结果 (推广链排在真章节前)。

    真机案例: 某站目录页把**别的书的推广章链接**混进来, href 与真章节同形态
    (`/read/<书号>/<大号>.html` vs 真第 1 章 `/read/<书号>/<小号>.html`),
    于是抓到的是"本章未完, 点击下一页继续阅读"的空壳页 ⇒ 正文仅 37 字节。
    """

    def test_空列表可疑(self):
        self.assertTrue(C._目录列表可疑([]))
        self.assertTrue(C._目录列表可疑(None))

    def test_同一URL重复三次即可疑(self):
        章 = [{'title': '推广章', 'url': '/read/1/999.html'}] * 3 + \
            [{'title': f'第{i}章', 'url': f'/read/1/{i}.html'} for i in range(1, 5)]
        self.assertIn('重复', C._目录列表可疑(章))

    def test_首个章节号远大于中位数即可疑(self):
        # 真章节号 1..20, 但列表开头插了一个 99999 (推广链)
        章 = [{'title': '别的书', 'url': '/read/1/99999.html'}] + \
            [{'title': f'第{i}章', 'url': f'/read/1/{i}.html'} for i in range(1, 21)]
        self.assertIn('远大于', C._目录列表可疑(章))

    def test_正常升序列表不误报(self):
        """⚠️ 误报防护: 正常目录不得被判可疑, 否则每本书都会白多抓一页。"""
        正常s = [
            [{'title': f'第{i}章', 'url': f'/book/1/{i}.html'} for i in range(1, 51)],
            [{'title': f'第{i}章', 'url': f'/read/9/{1000 + i}.html'} for i in range(1, 31)],
            [{'title': '楔子', 'url': '/book/1/1.html'},
             {'title': '第1章', 'url': '/book/1/2.html'},
             {'title': '第2章', 'url': '/book/1/3.html'}],
        ]
        for 章 in 正常s:
            with self.subTest(首个=章[0]['url']):
                self.assertEqual(C._目录列表可疑(章), '', '正常目录被判可疑 = 误报')

    def test_异常输入不抛(self):
        for 坏 in ([{'没有url': 1}], ['不是字典'], [None], [{}]):
            with self.subTest(坏=repr(坏)[:30]):
                try:
                    C._目录列表可疑(坏)
                except Exception as e:      # noqa: BLE001
                    self.fail(f'不该抛异常: {type(e).__name__}: {e}')

    def test_已接成自救的第二个触发条件(self):
        """结构守卫: 两处解析分支都要把"结果可疑"纳入触发。"""
        import ast as _ast
        源码 = (_根 / '源码' / '爬虫.py').read_text(encoding='utf-8')
        段 = ''
        for n in _ast.walk(_ast.parse(源码)):
            if isinstance(n, _ast.FunctionDef) and n.name == 'get_chapter_list':
                段 = _ast.get_source_segment(源码, n) or ''
        self.assertEqual(段.count('_目录列表可疑('), 2,
                         '两处目录解析分支都应调用 _目录列表可疑() (插件命中 + 通用解析)')


class TestSPA折叠目录与Cookie注入(unittest.TestCase):
    """通用 SPA 折叠目录检测/自动展开、Cookie 注入与登录墙止损的离线回归用例。"""

    def test_目录折叠提示识别全N章与SPA元数据(self):
        html_full = '<html><body><h2>章节目录 全 93 章</h2><a href="/read/1">第01章</a></body></html>'
        提示 = C._目录折叠提示(_汤(html_full), 9)
        self.assertIsNotNone(提示)
        self.assertIn('84', 提示)

        html_rsc = (
            '<html><body><script>self.__next_f.push([1,"{\\"initialChapterTotal\\":93}"])'
            '</script><a href="/read/1">第01章</a></body></html>'
        )
        提示2 = C._目录折叠提示(_汤(html_rsc), 9)
        self.assertIsNotNone(提示2)
        self.assertIn('84', 提示2)

        # 已完整解析时不误报
        self.assertIsNone(C._目录折叠提示(_汤(html_full), 93))
        # 普通句子里的 "安全50章" 不误触发 "全N章"
        self.assertIsNone(C._目录折叠提示(_汤('<html><body>安全50章</body></html>'), 5))

    def test_疑似SPA折叠目录识别与人机校验护栏(self):
        spa_html = (
            '<html><body><div id="__next"><button aria-expanded="true">第一卷 9 章</button>'
            '<button aria-expanded="false">第二卷 9 章</button>'
            '<button aria-expanded="false">第三卷 75 章</button></div>'
            '<script>self.__next_f.push([1,"initialVolumes"])</script></body></html>'
        )
        self.assertTrue(C._疑似SPA折叠目录(_汤(spa_html)))

        # 普通静态 Bootstrap 导航栏折叠按钮不得误判为 SPA 目录
        nav_html = (
            '<html><body><nav><button class="navbar-toggler" aria-expanded="false">Menu</button></nav>'
            '<div class="list">' + '<a href="/c/1.html">第1章</a>' * 5 + '</div></body></html>'
        )
        self.assertFalse(C._疑似SPA折叠目录(_汤(nav_html)))

        # 命中人机验证/Turnstile 页必须拦截返回 False
        cf_html = (
            '<html><body><div id="__next" class="cf-turnstile">Verify you are human</div>'
            '<button aria-expanded="false">第二卷 9 章</button></body></html>'
        )
        self.assertFalse(C._疑似SPA折叠目录(_汤(cf_html)))

    def test_折叠自救无静态入口时回退SPA自动展开(self):
        class _SPA假蜘蛛:
            def __init__(self, expanded):
                self.expanded = expanded
                self.spa_calls = []

            def _驱动展开折叠目录(self, url, sort_chapters=False):
                self.spa_calls.append((url, sort_chapters))
                return self.expanded

        spa_soup = _汤(
            '<html><body><div id="__next"><button aria-expanded="false">第二卷 9 章</button>'
            '<script>self.__next_f.push([1,"initialChapterTotal:93"])</script></div></body></html>'
        )
        原 = [{'title': f'第{i}章', 'url': f'https://www.example.com/read/{i}'} for i in range(1, 10)]
        全 = [{'title': f'第{i}章', 'url': f'https://www.example.com/read/{i}'} for i in range(1, 94)]
        蛛 = _SPA假蜘蛛(全)
        出 = C.NovelSpider._折叠自救(蛛, spa_soup, 'https://www.example.com/books/100', 原, False)
        self.assertEqual(len(出), 93)
        self.assertEqual(蛛.spa_calls, [('https://www.example.com/books/100', False)])

    def test_收集域浏览器Cookies与驱动注入幂等(self):
        from requests.cookies import RequestsCookieJar
        jar = RequestsCookieJar()
        jar.set('waf_tok', 'v1', domain='www.example.com')
        jar.set('session_id', 'old', domain='.example.com')
        jar.set('other_site', 'ignore', domain='unrelated.test')

        cookies = C._收集域浏览器Cookies(
            jar, 'session_id=user_logged_in; auth=abc123', 'https://www.example.com/books/100'
        )
        by_name = {c['name']: c for c in cookies}
        self.assertNotIn('other_site', by_name)
        self.assertEqual(by_name['waf_tok']['value'], 'v1')
        self.assertEqual(by_name['session_id']['value'], 'user_logged_in')
        self.assertEqual(by_name['auth']['url'], 'https://www.example.com/')

        class _假驱动:
            def __init__(self):
                self.added = []

            def add_cookies(self, items):
                self.added.append(items)

        class _假蛛:
            def __init__(self):
                self.session = type('_S', (), {'cookies': jar})()

        drv = _假驱动()
        from unittest import mock
        with mock.patch('请求引擎.注入COOKIE', return_value={'Cookie': 'auth=abc123'}):
            n1 = C.NovelSpider._注入Cookie到驱动(_假蛛(), drv, 'https://www.example.com/read/1')
            n2 = C.NovelSpider._注入Cookie到驱动(_假蛛(), drv, 'https://www.example.com/read/2')
        self.assertEqual(n1, 3)
        self.assertEqual(n2, 3)
        self.assertEqual(len(drv.added), 1, '同域同签名 Cookie 复用驱动时不应重复注入')

    def test_SPA登录墙判定(self):
        self.assertTrue(C._疑似SPA登录墙('登录后继续阅读 · 本作品前 30 章可免登录阅读'))
        self.assertTrue(C._疑似SPA登录墙('Please Sign In to Continue Reading this chapter'))
        self.assertFalse(C._疑似SPA登录墙('导航栏：首页 书架 登录 注册 正文第一段开始了……'))


if __name__ == '__main__':
    unittest.main(verbosity=2)
