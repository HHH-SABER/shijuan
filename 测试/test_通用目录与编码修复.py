# -*- coding: utf-8 -*-
"""通用目录跨前缀提取、GBK编码解码与单章跳目录回归测试 (完全离线, 仅占位域)。"""
import sys
import unittest
from pathlib import Path
from unittest import mock

from bs4 import BeautifulSoup

_ROOT = Path(__file__).resolve().parents[1]
_SRC = _ROOT / "源码"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

import 页面抓取  # noqa: E402
from 目录链接工具 import 提取候选书号, 智能提取同书章节链接, _找完整目录链接  # noqa: E402
from 爬虫 import NovelSpider  # noqa: E402


class Test字符集与页面抓取解码(unittest.TestCase):
    """验证页面抓取不再硬编码 utf-8 errors='ignore' 导致 GBK 站乱码。"""

    def test_gbk页面正确解码而非乱码(self):
        html_str = (
            '<!DOCTYPE html><html><head><meta charset="gbk" />'
            '<title>测试古风小说全文阅读 - 示例小说网</title></head>'
            '<body><a href="/files/72439/">目 录</a>'
            '<div id="content"><p>这是一段正常的中文小说正文内容，用于验证 GBK 编码页面能够准确还原汉字而不会出现乱码。</p></div>'
            '</body></html>'
        )
        raw_gbk = html_str.encode("gb18030")

        fake_resp = mock.MagicMock()
        fake_resp.status_code = 200
        fake_resp.content = raw_gbk
        fake_resp.encoding = "ISO-8859-1"

        spider = NovelSpider("https://m.example.com")
        with mock.patch.object(spider, "_get_with_js_challenge", return_value=fake_resp):
            soup = 页面抓取.检查页面(spider, "https://m.example.com/files/72439/17666003.html", polite_delay=False)

        title = soup.title.string if soup.title else ""
        self.assertIn("测试古风小说", title)
        self.assertIn("目 录", soup.get_text())
        self.assertIn("正常", soup.get_text())


class Test跨前缀同书目录提取(unittest.TestCase):
    """验证目录前缀与章节前缀不同时按书号聚类精准抽章, 拒绝侧栏推荐与 SEO 垃圾链。"""

    def test_提取候选书号覆盖多形态(self):
        self.assertEqual(提取候选书号("https://www.example.com/index/73/73830/"), "73830")
        self.assertEqual(提取候选书号("https://www.example.com/bookpage/64804/"), "64804")
        self.assertEqual(提取候选书号("https://m.example.com/files/72439/17666003.html"), "72439")
        self.assertEqual(提取候选书号("https://www.example.com/book/98765.html"), "98765")

    def test_index目录配read章节且过滤大量SEO垃圾链接(self):
        html = """
        <html><body>
          <a href="/read/73830/2024170.html">开始阅读</a>
          <a href="/books/4076719/4076719763">测试书名续集</a>
          <a href="/books/3967804/3967804711">测试书名在线观看</a>
          <a href="/books/2237954/2237954613">测试书名第三章</a>
          <div class="list">
            <a href="/read/73830/2024680.html">正文 样例故事（05）</a>
            <a href="/read/73830/2024262.html">正文 样例故事（04）</a>
            <a href="/read/73830/2024170.html">正文 样例故事（01-03）</a>
          </div>
        </body></html>
        """
        soup = BeautifulSoup(html, "lxml")
        chaps = 智能提取同书章节链接(soup, "https://www.example.com/index/73/73830/", "https://www.example.com")
        urls = [c["url"] for c in chaps]
        self.assertEqual(len(chaps), 3)
        self.assertTrue(all("/read/73830/" in u for u in urls))
        self.assertFalse(any("/books/" in u for u in urls))

    def test_bookpage目录配volume章节且拒绝侧栏他书链接(self):
        links = [f'<a href="/volume/64804/{i}.html">第{i}章 测试标题</a>' for i in range(1, 12)]
        sidebar = [
            '<a href="/bookpage/7843/">推荐书A</a>',
            '<a href="/volume/7843/68.html">第六十八章 他书最新章</a>',
            '<a href="/volume/101337/33.html">第三十三章 他书最新章</a>',
        ]
        html = "<html><body>" + "".join(links + sidebar) + "</body></html>"
        soup = BeautifulSoup(html, "lxml")
        chaps = 智能提取同书章节链接(soup, "https://www.example.com/bookpage/64804/", "https://www.example.com")
        self.assertEqual(len(chaps), 11)
        self.assertTrue(all("/volume/64804/" in c["url"] for c in chaps))


class Test单章跳目录与预渲染复用(unittest.TestCase):
    """验证粘贴单章页含'目 录'时真正跳去目录页解析, 以及 _预渲染HTML 不被旧缓存覆盖。"""

    def test_单章页带空格目录链接自动跳目录并抓全章(self):
        chap_html = (
            '<html><body>'
            '<a href="/files/72439/">目 录</a>'
            '<div id="content"><p>第一章正文内容。</p></div>'
            '</body></html>'
        )
        cat_html = (
            '<html><body><ul>'
            '<li><a href="/files/72439/17666003.html">第一章 启程</a></li>'
            '<li><a href="/files/72439/17666004.html">第二章 相逢</a></li>'
            '<li><a href="/files/72439/17666005.html">第三章 终局</a></li>'
            '</ul></body></html>'
        )
        spider = NovelSpider("https://m.example.com")
        spider.base_url = "https://m.example.com"

        def _fake_inspect(url, polite_delay=True):
            if url.rstrip("/").endswith("/72439"):
                return BeautifulSoup(cat_html, "lxml")
            return BeautifulSoup(chap_html, "lxml")

        with mock.patch.object(spider, "inspect_page", side_effect=_fake_inspect):
            chaps = spider.get_chapter_list("https://m.example.com/files/72439/17666003.html", sort_chapters=True)

        self.assertEqual(len(chaps), 3)
        self.assertEqual(chaps[0]["title"], "第一章 启程")
        self.assertEqual(chaps[2]["url"], "https://m.example.com/files/72439/17666005.html")

    def test_找完整目录链接识别带空格目录(self):
        soup = BeautifulSoup('<html><body><a href="/files/72439/">目 录</a></body></html>', "lxml")
        found = _找完整目录链接(soup, "https://m.example.com/files/72439/17666003.html")
        self.assertEqual(found, "https://m.example.com/files/72439/")

    def test_预渲染HTML不被inspect_page旧缓存覆盖(self):
        rendered_html = (
            '<html><body>'
            '<a href="/volume/64804/1.html">第一章 渲染后出现</a>'
            '<a href="/volume/64804/2.html">第二章 渲染后出现</a>'
            '</body></html>'
        )
        spider = NovelSpider("https://m.example.com")
        spider.base_url = "https://www.example.com"
        with mock.patch.object(spider, "inspect_page", return_value=BeautifulSoup("<html><body></body></html>", "lxml")):
            chaps = spider.get_chapter_list(
                "https://www.example.com/bookpage/64804/",
                sort_chapters=True,
                _预渲染HTML=rendered_html,
            )
        self.assertEqual(len(chaps), 2)


class TestGuard盾与扁平章节与分页缓存(unittest.TestCase):
    """验证 /_guard/auto.js 识别、适配器0章回退扁平目录、以及多页目录不重复抓取。"""

    def test_guard_auto_js被识别为WAF_JS挑战且不缓存(self):
        from 爬虫 import _is_waf_js_challenge, _含挑战特征
        from 反爬检测器 import 反爬检测器

        resp = mock.MagicMock()
        resp.status_code = 200
        resp.text = '<script src="/_guard/auto.js"></script>'
        resp.headers = {}
        resp.url = "https://www.example.com/book/100/"

        self.assertTrue(_is_waf_js_challenge(resp))
        self.assertTrue(_含挑战特征(resp.text))
        res = 反爬检测器().识别(resp)
        self.assertEqual(res.机制, "waf_js_challenge")

    def test_适配器返回0章自动回退通用并提取扁平read章节且按序排好(self):
        html = """
        <html><body>
          <a href="/">首页</a>
          <a href="/read/9001">开始阅读</a>
          <a href="/read/9010">10. 最终决战</a>
          <a href="/read/9001">1. 序幕初启</a>
          <a href="/read/9002">2. 暗流涌动</a>
          <a href="/read/9003">3. 破局而出</a>
        </body></html>
        """
        spider = NovelSpider("https://www.example.com")
        with mock.patch.object(spider, "_parse_catalog_by_site", return_value=[]), \
             mock.patch("sites_config.get_site_pattern", return_value={"chapter_url_regex": r"/old_book/\d+/[0-9a-f]+\.html"}):
            chaps = spider.get_chapter_list(
                "https://www.example.com/books/806914",
                sort_chapters=True,
                _预渲染HTML=html,
            )
        self.assertEqual(len(chaps), 4)
        self.assertEqual([c["title"] for c in chaps], ["序幕初启", "暗流涌动", "破局而出", "最终决战"])

    def test_多页目录探测复用soup不重复发请求(self):
        p1 = '<html><body><a href="/book/100/1.html">第1章</a><a href="/book/100/2.html">第2章</a><a href="/book/100/?page=2">下一页</a></body></html>'
        p2 = '<html><body><a href="/book/100/3.html">第3章</a><a href="/book/100/4.html">第4章</a></body></html>'
        spider = NovelSpider("https://www.example.com")
        calls = []

        def _fake_inspect(url, polite_delay=True):
            calls.append((url, polite_delay))
            return BeautifulSoup(p2 if "page=2" in url else p1, "lxml")

        with mock.patch.object(spider, "_parse_catalog_by_site", return_value=None), \
             mock.patch.object(spider, "inspect_page", side_effect=_fake_inspect):
            chaps = spider.get_chapter_list("https://www.example.com/book/100/", sort_chapters=True)

        self.assertEqual(len(chaps), 4)
        # 每一页都只抓取一次, 第 2 页不会被重抓
        page2_calls = [c for c in calls if "page=2" in c[0]]
        self.assertEqual(len(page2_calls), 1)
        self.assertFalse(page2_calls[0][1], "目录分页子页不应强睡 3 秒")


if __name__ == "__main__":
    unittest.main()
