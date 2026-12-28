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

    def test_查询参数目录提取书号与移动端连字符扁平章节(self):
        from 目录链接工具 import 提取候选书号, 智能提取同书章节链接

        cat_url = "https://www.example.com/m/chapter.php?id=1285"
        self.assertEqual(提取候选书号(cat_url), "1285")
        html = """
        <html><body>
          <a href="index.php">首页</a>
          <a href="/m/chapter.php?p=1&amp;id=1285&amp;ob=asc">正序</a>
          <ul class="list">
            <li><a href="read-9103.html">第03章 山谷夜雨</a></li>
            <li><a href="read-9102.html">第02章 迷雾初现</a></li>
            <li><a href="read-9101.html">第01章 启程之日</a></li>
          </ul>
          <a href="book-1285.html">推荐书A</a>
          <a href="https://ads.other.test/go">广告</a>
        </body></html>
        """
        soup = BeautifulSoup(html, "lxml")
        chaps = 智能提取同书章节链接(soup, cat_url, "https://www.example.com")
        self.assertEqual(len(chaps), 3)
        self.assertEqual(
            [c["url"] for c in chaps],
            [
                "https://www.example.com/m/read-9103.html",
                "https://www.example.com/m/read-9102.html",
                "https://www.example.com/m/read-9101.html",
            ],
        )

    def test_REST十六进制书号目录路径推断与章节提取(self):
        from 爬虫 import _resolve_novel_paths

        cat_url = "https://www.example.com/fiction/5fdc7fa36cb9b"
        np, _ = _resolve_novel_paths(cat_url)
        self.assertEqual(np, "/fiction/5fdc7fa36cb9b/")
        # 纯英文普通路径不应被误判为 REST 书号
        np_plain, _ = _resolve_novel_paths("https://www.example.com/novel/detail")
        self.assertEqual(np_plain, "")

        html = """
        <html><body>
          <a href="/login?return=%2Ffiction%2F5fdc7fa36cb9b">登录</a>
          <a href="/fiction/5fdc7fa36cb9b/1">1.第一章 启程</a>
          <a href="/fiction/5fdc7fa36cb9b/2">2.第二章 归途</a>
          <a href="/fiction/5fdc7fa36cb9b/3">3.第三章 尾声</a>
        </body></html>
        """
        spider = NovelSpider("https://www.example.com")
        try:
            with mock.patch.object(spider, "_parse_catalog_by_site", return_value=None):
                chaps = spider.get_chapter_list(cat_url, sort_chapters=True, _预渲染HTML=html)
            self.assertEqual(len(chaps), 3)
            self.assertTrue(all("/fiction/5fdc7fa36cb9b/" in c["url"] for c in chaps))
        finally:
            spider.close()

    def test_拦截作者认领功能路径并落入扁平章节全量提取(self):
        html = """
        <html><body>
          <a href="/author/claims?book_no=797538">申请</a>
          <a href="/read/89006197">开始阅读</a>
          <a href="/read/89006197">第01章 序幕</a>
          <a href="/read/18456309">第02章 冲突</a>
          <a href="/read/32178637">第03章 结局</a>
        </body></html>
        """
        spider = NovelSpider("https://www.example.com")
        try:
            with mock.patch.object(spider, "_parse_catalog_by_site", return_value=None):
                chaps = spider.get_chapter_list(
                    "https://www.example.com/books/797538",
                    sort_chapters=True,
                    _预渲染HTML=html,
                )
            self.assertEqual(len(chaps), 3)
            self.assertFalse(any("/author/claims" in c["url"] for c in chaps))
            self.assertEqual(
                [c["url"] for c in chaps],
                [
                    "https://www.example.com/read/89006197",
                    "https://www.example.com/read/18456309",
                    "https://www.example.com/read/32178637",
                ],
            )
        finally:
            spider.close()


class TestSPA正文兜底与代理直连重试(unittest.TestCase):
    """验证 SPA 无 JS 壳识别合规护栏、正文渲染兜底触发、以及 JS 盾代理超时直连重试。"""

    def test_SPA壳识别命中客户端水合且排除人机验证(self):
        from 爬虫 import _疑似SPA缺JS壳

        nextjs_html = '<html><body><div>正在加载章节</div><script>self.__next_f.push([])</script></body></html>'
        self.assertTrue(_疑似SPA缺JS壳(nextjs_html, ''))
        # 已有足够正文时不再触发
        self.assertFalse(_疑似SPA缺JS壳(nextjs_html, '正' * 150))
        # Cloudflare / 人机验证页严禁触发无头渲染
        cf_html = '<html><title>Just a moment...</title><body>cf-turnstile __next_f</body></html>'
        self.assertFalse(_疑似SPA缺JS壳(cf_html, ''))

    def test_JS盾代理超时时自动切换bypass_proxy直连并记住主机(self):
        spider = NovelSpider("https://www.example.com")
        seen_bypass = []

        def _fake_create_driver(engine='playwright', visible=False, timeout=15000, bypass_proxy=False):
            seen_bypass.append(bypass_proxy)
            drv = mock.MagicMock()
            if not bypass_proxy:
                drv.last_nav_error = 'TimeoutError: net::ERR_PROXY_CONNECTION_FAILED'
                drv.current_url = 'chrome-error://chromewebdata/'
            else:
                drv.last_nav_error = ''
                drv.current_url = 'https://www.example.com/book/1/'
                drv.page_source = '<html><title>正常书页</title><body>ok</body></html>'
                drv.get_cookies.return_value = [{'name': 'guardok', 'value': '1', 'domain': 'www.example.com', 'path': '/'}]
                drv.execute_script.return_value = 'Mozilla/5.0 TestBrowser'
            return drv

        with mock.patch("browser_driver.create_driver", side_effect=_fake_create_driver), \
             mock.patch("爬虫.time.sleep"):
            ok = spider._solve_waf_js_challenge("https://www.example.com/book/1/", max_wait=4)
        self.assertTrue(ok)
        self.assertEqual(seen_bypass, [False, True])
        self.assertIn("www.example.com", getattr(spider, "_js_shield_direct_hosts", set()))
        self.assertEqual(spider.session.cookies.get("guardok"), "1")

    def test_正文提取命中SPA壳时自动触发浏览器渲染兜底(self):
        spider = NovelSpider("https://www.example.com")
        spa_html = '<html><body><div>正在加载章节</div><script>self.__next_f.push([1,"x"])</script></body></html>'
        fake_resp = mock.MagicMock()
        fake_resp.status_code = 200
        fake_resp.content = spa_html.encode('utf-8')
        fake_resp.text = spa_html
        fake_resp.headers = {'Content-Type': 'text/html; charset=utf-8'}
        fake_resp.url = 'https://www.example.com/read/1001'

        rendered_body = '第一段真实的章节正文内容，经过客户端脚本渲染后完整呈现出丰富细腻的故事情节。' * 4
        with mock.patch.object(spider, "_get_with_js_challenge", return_value=fake_resp), \
             mock.patch.object(spider, "_detect_content_pattern", return_value=None), \
             mock.patch.object(spider, "inspect_page", return_value=BeautifulSoup(spa_html, "lxml")), \
             mock.patch.object(spider, "_playwright_render_chapter_content", return_value=rendered_body) as m_spa:
            content = spider.get_chapter_content("https://www.example.com/read/1001", max_pages=1)
        m_spa.assert_called_once_with("https://www.example.com/read/1001")
        self.assertIn("第一段真实的章节正文内容", content)


if __name__ == "__main__":
    unittest.main()
