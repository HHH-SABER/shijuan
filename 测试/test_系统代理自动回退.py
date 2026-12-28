# -*- coding: utf-8 -*-
"""系统代理按域自动探活回退 + 目录空页短路离线回归测试（全 mock，零外网）。"""
import os
import sys
import unittest
from unittest.mock import MagicMock, patch

import requests
from bs4 import BeautifulSoup

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, '源码')
if SRC not in sys.path:
    sys.path.insert(0, SRC)

import 代理池  # noqa: E402
import 爬虫  # noqa: E402


def _make_resp(status=200, text='<html><body>ok</body></html>', url='https://example.test/book/1'):
    r = MagicMock()
    r.status_code = status
    r.text = text
    r.content = text.encode('utf-8')
    r.url = url
    r.headers = {'Content-Type': 'text/html; charset=utf-8'}
    r.apparent_encoding = 'utf-8'
    r.encoding = 'utf-8'
    return r


class Test系统代理探活与缓存(unittest.TestCase):
    def setUp(self):
        代理池.重置系统代理缓存()

    def tearDown(self):
        代理池.重置系统代理缓存()

    def test_无系统代理返回None(self):
        with patch('代理池.urllib.request.getproxies', return_value={}):
            self.assertIsNone(代理池.获取可用系统代理(强制刷新=True))

    def test_死代理TCP探活拒绝返回None(self):
        with patch('代理池.urllib.request.getproxies', return_value={'https': 'http://127.0.0.1:12334'}), \
             patch('代理池.socket.create_connection', side_effect=ConnectionRefusedError('refused')):
            self.assertIsNone(代理池.获取可用系统代理(强制刷新=True))

    def test_存活代理探活成功且走缓存(self):
        fake_sock = MagicMock()
        with patch('代理池.urllib.request.getproxies', return_value={'http': 'http://127.0.0.1:7897', 'https': 'http://127.0.0.1:7897'}), \
             patch('代理池.socket.create_connection', return_value=fake_sock) as mock_conn:
            p1 = 代理池.获取可用系统代理(强制刷新=True)
            p2 = 代理池.获取可用系统代理()
            self.assertEqual(p1, {'http': 'http://127.0.0.1:7897', 'https': 'http://127.0.0.1:7897'})
            self.assertEqual(p2, p1)
            self.assertEqual(mock_conn.call_count, 1)
            fake_sock.close.assert_called_once()

    def test_按域记忆与清除与冷却(self):
        px = {'http': 'http://127.0.0.1:7897', 'https': 'http://127.0.0.1:7897'}
        代理池.记住域系统代理('https://Site-A.example/m/chapter?id=1', px)
        self.assertEqual(代理池.取域系统代理('https://site-a.example/other'), px)
        self.assertIsNone(代理池.取域系统代理('https://site-b.example/'))

        代理池.清除域系统代理('https://site-a.example/')
        self.assertIsNone(代理池.取域系统代理('site-a.example'))

        代理池.标记域系统代理失败('https://site-a.example/', 冷却秒=60.0)
        self.assertTrue(代理池.域系统代理冷却中('https://site-a.example/x'))
        self.assertFalse(代理池.域系统代理冷却中('https://site-b.example/x'))


class Test爬虫系统代理回退(unittest.TestCase):
    def setUp(self):
        代理池.重置系统代理缓存()

    def tearDown(self):
        代理池.重置系统代理缓存()

    def _new_spider(self, base_url='https://blocked.example'):
        with patch('os.path.isfile', return_value=False):
            sp = 爬虫.NovelSpider(base_url)
        sp._反爬检测器 = None
        return sp

    def test_直连成功时不触发探活(self):
        sp = self._new_spider('https://direct.example')
        try:
            ok_resp = _make_resp(url='https://direct.example/1')
            with patch.object(sp.session, 'get', return_value=ok_resp) as mock_get, \
                 patch('代理池.获取可用系统代理') as mock_probe:
                res = sp._发GET带系统代理回退('https://direct.example/1')
                self.assertIs(res, ok_resp)
                self.assertEqual(mock_get.call_count, 1)
                mock_probe.assert_not_called()
                self.assertEqual(sp.session.proxies, {})
        finally:
            sp.close()

    def test_直连超时自动切系统代理并按域记住(self):
        sp = self._new_spider('https://blocked.example')
        sys_px = {'http': 'http://127.0.0.1:7897', 'https': 'http://127.0.0.1:7897'}
        ok_resp = _make_resp(url='https://blocked.example/m/list')
        try:
            def _fake_get(url, headers=None, timeout=15, proxies=None):
                if proxies or sp.session.proxies:
                    return ok_resp
                raise requests.exceptions.ConnectTimeout('timed out')

            with patch.object(sp.session, 'get', side_effect=_fake_get) as mock_get, \
                 patch('代理池.获取可用系统代理', return_value=sys_px):
                res1 = sp._发GET带系统代理回退('https://blocked.example/m/list')
                self.assertIs(res1, ok_resp)
                self.assertEqual(mock_get.call_count, 2)
                self.assertEqual(sp.session.proxies, sys_px)
                self.assertEqual(sp._main_session.proxies, sys_px)
                self.assertEqual(代理池.取域系统代理('blocked.example'), sys_px)

                # 同域第二次请求直接带代理一次成功，不再经历直连超时
                res2 = sp._发GET带系统代理回退('https://blocked.example/m/chap2')
                self.assertIs(res2, ok_resp)
                self.assertEqual(mock_get.call_count, 3)

            # 同进程新建的同域 Spider 应直接继承已记住的系统代理
            with patch('代理池.获取可用系统代理', return_value=sys_px):
                sp2 = self._new_spider('https://blocked.example')
            try:
                self.assertEqual(sp2._main_session.proxies, sys_px)
            finally:
                sp2.close()
        finally:
            sp.close()

    def test_死代理不报ProxyError原样抛直连异常(self):
        sp = self._new_spider('https://dead.example')
        try:
            with patch.object(sp.session, 'get', side_effect=requests.exceptions.ConnectTimeout('direct timeout')), \
                 patch('代理池.获取可用系统代理', return_value=None):
                with self.assertRaises(requests.exceptions.ConnectTimeout):
                    sp._发GET带系统代理回退('https://dead.example/1')
                self.assertEqual(sp.session.proxies, {})
        finally:
            sp.close()

    def test_直连与系统代理均失败后进入冷却不重复探活(self):
        sp = self._new_spider('https://really-dead.example')
        sys_px = {'http': 'http://127.0.0.1:7897', 'https': 'http://127.0.0.1:7897'}
        try:
            with patch.object(sp.session, 'get', side_effect=requests.exceptions.ConnectTimeout('timeout')), \
                 patch('代理池.获取可用系统代理', return_value=sys_px) as mock_probe:
                with self.assertRaises(requests.exceptions.ConnectTimeout):
                    sp._发GET带系统代理回退('https://really-dead.example/1')
                self.assertEqual(mock_probe.call_count, 1)
                self.assertTrue(代理池.域系统代理冷却中('really-dead.example'))

                # 冷却期内二次失败不再重复走系统代理探活与翻倍等待
                with self.assertRaises(requests.exceptions.ConnectTimeout):
                    sp._发GET带系统代理回退('https://really-dead.example/1')
                self.assertEqual(mock_probe.call_count, 1)
        finally:
            sp.close()

    def test_显式代理时不触发系统代理回退(self):
        sp = self._new_spider('https://explicit.example')
        try:
            sp._有显式代理 = True
            sp.session.proxies.update({'http': 'http://10.0.0.2:8080', 'https': 'http://10.0.0.2:8080'})
            with patch.object(sp.session, 'get', side_effect=requests.exceptions.ConnectTimeout('proxy timeout')), \
                 patch('代理池.获取可用系统代理') as mock_probe, \
                 patch.object(sp, '_代理失败反馈') as mock_fb:
                with self.assertRaises(requests.exceptions.ConnectTimeout):
                    sp._发GET带系统代理回退('https://explicit.example/1')
                mock_probe.assert_not_called()
                mock_fb.assert_called_once()
        finally:
            sp.close()

    def test_系统代理中途断流自动清缓存(self):
        sp = self._new_spider('https://drop.example')
        sys_px = {'http': 'http://127.0.0.1:7897', 'https': 'http://127.0.0.1:7897'}
        try:
            代理池.记住域系统代理('drop.example', sys_px)
            sp.session.proxies.update(sys_px)
            sp._main_session.proxies.update(sys_px)
            with patch.object(sp.session, 'get', side_effect=requests.exceptions.ProxyError('proxy closed')):
                with self.assertRaises(requests.exceptions.ProxyError):
                    sp._发GET带系统代理回退('https://drop.example/1')
            self.assertIsNone(代理池.取域系统代理('drop.example'))
            self.assertEqual(sp.session.proxies, {})
            self.assertEqual(sp._main_session.proxies, {})
        finally:
            sp.close()

    def test_目录首页为空时跳过同一URL重复抓取(self):
        sp = self._new_spider('https://unreachable.example')
        try:
            with patch.object(sp, 'inspect_page', return_value=BeautifulSoup('', 'lxml')) as mock_inspect:
                chapters = sp.get_chapter_list('https://unreachable.example/book/1/')
                self.assertEqual(chapters, [])
                self.assertTrue(sp._目录页为空)
                # 首页返回空页后，不再对同一 URL 第二次调用 inspect_page
                self.assertEqual(mock_inspect.call_count, 1)
        finally:
            sp.close()

    def test_引擎降级透传当前Session代理(self):
        sp = self._new_spider('https://cf.example')
        sys_px = {'http': 'http://127.0.0.1:7897', 'https': 'http://127.0.0.1:7897'}
        try:
            sp.session.proxies.update(sys_px)
            fake_resp = _make_resp(status=403, text='checking browser', url='https://cf.example/1')
            fake_detect = MagicMock()
            fake_detect.识别.return_value = MagicMock(
                机制='waf_js_challenge', 置信度=0.9, 命中特征=['cf'], 建议策略={}
            )
            sp._反爬检测器 = fake_detect
            sp._引擎管理器 = MagicMock()
            eng_resp = _make_resp(status=200, text='<html><body>ok</body></html>', url='https://cf.example/1')
            eng_resp.成功 = True
            eng_resp.引擎 = 'cloudscraper'
            sp._引擎管理器.请求.return_value = eng_resp

            with patch.object(sp, '_发GET带系统代理回退', return_value=fake_resp), \
                 patch('爬虫.validate_public_url'):
                res = sp._get_with_js_challenge_impl('https://cf.example/1')
                self.assertIs(res, eng_resp)
                _, kwargs = sp._引擎管理器.请求.call_args
                self.assertEqual(kwargs.get('proxies'), sys_px)
        finally:
            sp.close()


class Test单步内联AJAX与同域翻页(unittest.TestCase):
    def test_解析内联AJAX正文URL_函数拼接与调用(self):
        html = """
        <html><body>
          <div id="chapter_content">加载中...</div>
          <script>
            function ajaxGetContent(chapid) {
              $.get("/_getcontent.php?id="+chapid+"&v=abc123XYZ", function(data){
                $('#chapter_content').html("<p>"+data+"</p>");
              });
            }
            ajaxGetContent("91106");
          </script>
        </body></html>
        """
        got = 爬虫._解析内联AJAX正文URL(html, 'https://novel.example/m/read-91106.html')
        self.assertEqual(got, 'https://novel.example/_getcontent.php?id=91106&v=abc123XYZ')

    def test_解析内联AJAX正文URL_拒绝跨域与静态资源(self):
        html = """
        <html><body><script>
          $.get("https://tracker.other.test/getcontent.php?id=1");
          $.get("/static/content.js");
        </script></body></html>
        """
        self.assertEqual(爬虫._解析内联AJAX正文URL(html, 'https://novel.example/m/read-1.html'), '')

    def test_内联AJAX遇readerror自动降档并刷新独立PHPSESSID自愈(self):
        with patch('os.path.isfile', return_value=False):
            sp = 爬虫.NovelSpider('https://novel.example')
        sp._反爬检测器 = None
        sp._speed_ctrl = MagicMock()
        try:
            sp.session.cookies.set('PHPSESSID', 'shared_old_sid')
            sp.session.cookies.set('waf_pass', 'keep_me')
            page_html_1 = '<script>function ajaxGetContent(cid){$.get("/_getcontent.php?id="+cid+"&v=t1");} ajaxGetContent("10");</script>'
            page_html_2 = '<script>function ajaxGetContent(cid){$.get("/_getcontent.php?id="+cid+"&v=t2");} ajaxGetContent("10");</script>'
            pages = [_make_resp(text=page_html_1, url='https://novel.example/m/read-10.html'),
                     _make_resp(text=page_html_2, url='https://novel.example/m/read-10.html')]
            ajax_resps = [
                _make_resp(text='readerror', url='https://novel.example/_getcontent.php?id=10&v=t1'),
                _make_resp(text='<p>第一段完整正文内容，用于验证刷新会话后能正常抓取。</p><p>第二段继续推进剧情发展。</p>',
                           url='https://novel.example/_getcontent.php?id=10&v=t2'),
            ]
            with patch.object(sp, '_get_with_js_challenge', side_effect=pages), \
                 patch.object(sp, '_发GET带系统代理回退', side_effect=ajax_resps), \
                 patch('爬虫.validate_public_url'), \
                 patch('爬虫.time.sleep'):
                content = sp._extract_ajax_inline_get_generic('https://novel.example/m/read-10.html', {})
            self.assertIn('第一段完整正文内容', content)
            self.assertIn('第二段继续推进剧情发展', content)
            sp._speed_ctrl.note_risk.assert_called_with('rate_limit')
            self.assertIsNone(sp.session.cookies.get('PHPSESSID'))
            self.assertEqual(sp.session.cookies.get('waf_pass'), 'keep_me')
            self.assertTrue(getattr(sp.session, '_独立会话id', False))
        finally:
            sp.close()

    def test_目录翻页拒绝外站查看更多双箭头广告链接(self):
        with patch('os.path.isfile', return_value=False):
            sp = 爬虫.NovelSpider('https://novel.example')
        try:
            p1 = """
            <html><body>
              <a href="https://ads.other.test/nav">查看更多>></a>
              <ul>
                <li><a href="read-101.html">第01章 启程</a></li>
                <li><a href="read-102.html">第02章 探索</a></li>
                <li><a href="read-103.html">第03章 归来</a></li>
              </ul>
            </body></html>
            """
            visited = []

            def _fake_inspect(u, polite_delay=True):
                visited.append(u)
                return BeautifulSoup(p1, 'lxml')

            with patch.object(sp, '_parse_catalog_by_site', return_value=None), \
                 patch.object(sp, 'inspect_page', side_effect=_fake_inspect):
                chaps = sp.get_chapter_list('https://novel.example/m/chapter.php?id=12', sort_chapters=True)
            self.assertEqual(len(chaps), 3)
            self.assertFalse(any('ads.other.test' in u for u in visited))
        finally:
            sp.close()

    def test_硬403无质询特征最多重发一次即止损(self):
        with patch('os.path.isfile', return_value=False):
            sp = 爬虫.NovelSpider('https://ban.example')
        sp._反爬检测器 = None
        try:
            r403 = _make_resp(status=403, text='<html><title>403 Forbidden</title><body>403</body></html>', url='https://ban.example/1.html')
            r403.headers = {'Content-Type': 'text/html'}
            with patch.object(sp, '_发GET带系统代理回退', return_value=r403), \
                 patch.object(sp.session, 'get', return_value=r403) as mock_retry, \
                 patch('爬虫.validate_public_url'), \
                 patch('爬虫.time.sleep'):
                res = sp._get_with_js_challenge_impl('https://ban.example/1.html')
            self.assertEqual(res.status_code, 403)
            # 硬 403 仅补发 1 次，不会在 WAF 循环里连刷 4 轮
            self.assertEqual(mock_retry.call_count, 1)
            self.assertEqual(getattr(sp, '_连续硬403', 0), 1)
        finally:
            sp.close()


if __name__ == '__main__':
    unittest.main()
