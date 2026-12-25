# -*- coding: utf-8 -*-
"""Phase 1 切片 D (T1.5 英文质检 + T1.4 跨章去噪成书收尾) 离线回归测试。

全部样本均为合成虚构文本; URL 仅使用保留测试域 example.com, 全程不联网。
运行: python -m unittest discover -s 测试 -v (或单独运行本文件)
"""
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

_根 = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_根 / '源码'))
sys.path.insert(0, str(_根 / '测试'))

import _沙箱  # noqa: E402,F401  状态根与网站清单隔离 (防写用户真实数据)
import 内容质检器 as QA  # noqa: E402
import 爬虫 as C        # noqa: E402
from bs4 import BeautifulSoup  # noqa: E402


def _英文小说正文() -> str:
    """约 280 词的虚构英文小说章节 (14 个互不相同的段落, 正常标点密度)。"""
    return '\n'.join([
        "The lantern light trembled across the quiet harbor as Marin counted the small wooden boats moored below the cliffs.",
        "She had promised her brother that she would wait until dawn, yet the rising wind made the old pier groan beneath her boots.",
        "A gull cried once and vanished into the pale mist, leaving only the rhythm of waves against the weathered stone steps.",
        "From the pocket of her coat she took a folded map, its creases softened by rain and weeks of careful keeping.",
        "Somewhere beyond the headland a bell rang twice, slow and measured, the signal the fishermen used when fog hid the channel.",
        "\"We cannot stay here,\" whispered Tovan, pulling his collar higher against the salt spray. \"The tide is already turning.\"",
        "Marin nodded without speaking, her eyes fixed on the narrow path that climbed toward the abandoned watchtower above the bay.",
        "Every stone along that path held a memory of summer evenings, of warm bread shared on the wall and plans whispered after supper.",
        "Now the village shutters were closed tight, and not a single candle burned behind the windows of the lower street.",
        "She wondered whether the ferryman had crossed before the storm broke, or whether his boat lay sheltered inside the southern cove.",
        "If they reached the tower before midnight, the signal lamp could be lit and seen from three leagues out at sea.",
        "Behind them a door slammed, followed by quick footsteps and the low murmur of voices carried away by the gusts.",
        "Without another word they stepped off the pier and began the climb, their shadows stretching long beside the wet rock.",
        "Above them the clouds parted slightly, revealing a thin silver arc of moonlight over the restless water of the bay.",
    ])


# 各章完全不重复 (且无纯数字差异模板) 的虚构正文段落, 防跨章去噪误剥正文
_独特正文段 = [
    ('清晨的薄雾漫过石桥，学徒在钟楼顶层发现了一张画着潮汐纹路的旧羊皮纸。',
     '守夜人提着铜灯缓步走来，灯罩上的玻璃刻着已经无人使用的古老符文。'),
    ('正午的阳光落在集市中央，卖花姑娘把一束蓝色鸢尾放在空无一人的长椅上。',
     '远处传来了手风琴的旋律，围观的人群里有个戴宽檐帽的旅人悄悄放下了硬币。'),
    ('黄昏时分潮水退去，礁石上露出了锈迹斑斑的铁锚和半扇雕花的橡木门。',
     '海鸟落在门框顶端，歪着头打量那些从未见过的深色海螺与贝壳。'),
    ('子夜的雨敲打着旅店的屋顶，老板娘在吧台后面擦着一只缺了口的瓷杯。',
     '角落里裹着灰色斗篷的陌生人摊开掌心，露出了一枚温热的银色钥匙。'),
    ('黎明前的港口格外安静，只剩灯塔顶部的光束一遍遍扫过平静的海面。',
     '守塔人合上厚厚的日志本，在最后一页夹进了一片干枯的白色羽毛。'),
    ('正午的钟声敲响第三下时，面包房的烟囱冒出了带着麦香的暖烟。',
     '穿红裙子的孩子踮起脚尖，趴在橱窗边数着刚出炉的杏仁圆饼。'),
    ('暮色笼罩了山谷，风穿过成片的松树林，带来远处溪涧清冽的水声。',
     '猎人把弓靠在树屋的木桩旁，弯腰查看雪地上那串浅浅的足迹。'),
    ('夜半的星光透过天窗洒在地板上，学徒轻轻转动望远镜对准了天边的星云。',
     '老学者在桌边研磨着深蓝色颜料，准备绘制新一版航海星图。'),
]


def _解析章节列表(html: str, sort_chapters=False):
    """在完全打桩的 NovelSpider 上离线跑 get_chapter_list 通用链路。"""
    spider = C.NovelSpider('https://example.com')
    try:
        soup = BeautifulSoup(html, 'html.parser')
        spider.inspect_page = lambda url, polite_delay=True: BeautifulSoup(html, 'html.parser')
        with mock.patch.object(spider, '_parse_catalog_by_site', return_value=None), \
                mock.patch.object(spider, '_折叠自救', side_effect=lambda s, u, chs, sc: chs):
            return spider.get_chapter_list('https://example.com/book/12345/',
                                           sort_chapters=sort_chapters)
    finally:
        spider.close()


def _目录HTML(标题列表):
    链接 = ''.join(
        f'<li><a href="/book/12345/sec_{i + 1}.html">{t}</a></li>'
        for i, t in enumerate(标题列表))
    return f'<html><body><div class="chapterlist"><ul>{链接}</ul></div></body></html>'


class Test英文质检(unittest.TestCase):

    def test_01_纯英文正常章节高分通过且语种为en(self):
        报告 = QA.内容质检器().质检(_英文小说正文(), 'Chapter 1')
        self.assertEqual(报告.语种, 'en')
        self.assertTrue(报告.有效, f'正常英文章节应通过: {报告.原因}')
        self.assertGreaterEqual(报告.得分, 80)
        for 键 in ('净字符数', '行数', '中文占比', '乱码率', '重复率',
                   '标点密度', '空白行比', '英文词数', '英文占比'):
            self.assertIn(键, 报告.统计)
        self.assertGreaterEqual(报告.统计['英文词数'], 250)
        self.assertGreaterEqual(报告.统计['英文占比'], 0.75)

    def test_02_Rust判中文占比失败时英文仍走Python通道(self):
        假Rust报告 = {'得分': 12.0, '有效': False,
                      '原因': ['中文占比0%<30%'], '统计': {'中文占比': 0.0}}
        with mock.patch.object(QA, '_RUST_质检可用', True), \
                mock.patch.object(QA, '_rs_质检_full', return_value=假Rust报告,
                                  create=True) as m_rs:
            报告 = QA.内容质检器().质检(_英文小说正文(), 'Chapter 2')
        self.assertEqual(m_rs.call_count, 0, '英文路径绝不能调用旧 _rs_质检_full')
        self.assertTrue(报告.有效, f'英文路径被旧 Rust 结果污染: {报告.原因}')
        self.assertEqual(报告.语种, 'en')
        self.assertEqual(报告.原因, [])

    def test_03_英文404与Cloudflare盾短页判无效(self):
        qa = QA.内容质检器()
        for 文本 in ('Error 404 Not Found',
                     'Just a moment... Please enable JavaScript and cookies to continue.'):
            with self.subTest(文本=文本):
                self.assertFalse(qa.质检(文本).有效)
                self.assertFalse(qa.质检(文本, 语种='en').有效)
        self.assertFalse(qa._是否按英文质检('Error 404 Not Found', 'auto'))
        self.assertFalse(qa._是否按英文质检('hello world', 'auto'))
        self.assertFalse(qa._是否按英文质检('Just a moment... Enable JavaScript', 'auto'))
        # 显式 zh 必须走中文口径, 显式 en 则走英文口径
        self.assertFalse(qa._是否按英文质检(_英文小说正文(), 'zh'))
        self.assertTrue(qa._是否按英文质检('hi.', 'en'))

    def test_04_扩展拉丁字母与长短破折号不误计乱码(self):
        正文 = ("At the café she met a naïve poet polishing his résumé — "
                "he used an en dash – carefully between clauses. ") + _英文小说正文()
        报告 = QA.内容质检器().质检(正文, 'Chapter 4')
        self.assertEqual(报告.语种, 'en')
        self.assertEqual(报告.统计['乱码率'], 0.0, f'重音字母或破折号被误判乱码: {报告.统计}')
        self.assertTrue(报告.有效, 报告.原因)

    def test_05_中文正常章与乱码章口径不变(self):
        qa = QA.内容质检器()
        正常中文 = '他推开窗，远处的山脊在晨雾里若隐若现，风里带着泥土与青草的气息。' * 20
        乱码中文 = '乱码样本' + ('\ufffd\ue000\ufff0' * 100)
        with mock.patch.object(QA, '_RUST_质检可用', False):
            r1_auto = qa.质检(正常中文, '第一章')
            r1_zh = qa.质检(正常中文, '第一章', 语种='zh')
            r2_auto = qa.质检(乱码中文, '第二章')
            r2_zh = qa.质检(乱码中文, '第二章', 语种='zh')
        for r in (r1_auto, r1_zh, r2_auto, r2_zh):
            self.assertEqual(r.语种, 'zh')
        self.assertEqual((r1_auto.得分, r1_auto.原因, r1_auto.统计),
                         (r1_zh.得分, r1_zh.原因, r1_zh.统计))
        self.assertEqual((r2_auto.得分, r2_auto.原因, r2_auto.统计),
                         (r2_zh.得分, r2_zh.原因, r2_zh.统计))
        self.assertTrue(r1_zh.有效)
        self.assertFalse(r2_zh.有效)
        self.assertTrue(any('乱码率' in x for x in r2_zh.原因))

    def test_06_代码与盾页密集文本英文通道保护(self):
        js样本 = '<script>var x = 1; function(){ window.location.href = "/login"; }</script>\n'
        报告 = QA.内容质检器().质检(js样本, 语种='en')
        self.assertFalse(报告.有效)
        self.assertTrue(C.NovelSpider._是硬伤(报告))
        # _fetch_with_qc 联动: 正常英文通过保留, 英文占比硬伤返回空
        self.assertTrue(C.NovelSpider._是硬伤(
            QA.质检报告(原因=['英文占比38%<45%'])))
        self.assertFalse(C.NovelSpider._是硬伤(
            QA.质检报告(原因=['长度不足(40词/220字符)'])))

    def test_07_fetch_with_qc结合清洗统计语种保留英文正文(self):
        spider = C.NovelSpider('https://example.com')
        try:
            正文 = _英文小说正文()
            token = C._最近清洗统计.set({'语种': 'en', '原始行数': 14})
            try:
                with mock.patch.object(spider, 'get_chapter_content', return_value=正文):
                    got = spider._fetch_with_qc(
                        {'title': 'Chapter 1', 'url': 'https://example.com/c1'}, max_retries=0)
            finally:
                C._最近清洗统计.reset(token)
            self.assertEqual(got, 正文)
        finally:
            spider.close()


class Test英文目录排序与过滤(unittest.TestCase):

    def test_08_chapter_sort_key英文顺序(self):
        原列表 = ['Epilogue', 'Chapter 10: Storm', 'Prologue', 'Chapter 2: Dawn',
                  'Chapter 1: Awakening', 'Chapter 10.5: Intermission', 'Afterword']
        结果 = _解析章节列表(_目录HTML(原列表), sort_chapters=True)
        标题s = [c['title'] for c in 结果]
        self.assertEqual(标题s, [
            'Prologue', 'Chapter 1: Awakening', 'Chapter 2: Dawn',
            'Chapter 10: Storm', 'Chapter 10.5: Intermission',
            'Epilogue', 'Afterword'])

    def test_09_chapter_sort_key分卷英文排序(self):
        原列表 = ['Book 2 Chapter 1', 'Book 1 Chapter 10',
                  'Book 1 Chapter 2', 'Vol. 1 Ch. 1']
        结果 = _解析章节列表(_目录HTML(原列表), sort_chapters=True)
        self.assertEqual([c['title'] for c in 结果], [
            'Vol. 1 Ch. 1', 'Book 1 Chapter 2', 'Book 1 Chapter 10', 'Book 2 Chapter 1'])
        # 其它英文同义词与小数/混合大小写
        self.assertIsNotNone(C._英文标题排序键('volume 2 Ep. 3.5'))
        self.assertIsNotNone(C._英文标题排序键('SECTION 4'))
        self.assertIsNone(C._英文标题排序键('第3章'))

    def test_10_英文导航过滤不误杀正常英文标题(self):
        导航词 = ['previous', 'next', 'prev', 'previous chapter', 'next chapter',
                  'start reading', 'first chapter', 'latest chapter', 'login', 'sign in',
                  'sign up', 'register', 'bookmark', 'home', 'table of contents']
        for w in 导航词:
            self.assertTrue(C._是英文导航标题(w.upper()), w)
        for t in ('Chapter 12: Coming Home', 'Chapter 3: The Next Morning',
                  'Next Generation', 'Homecoming'):
            self.assertFalse(C._是英文导航标题(t), t)

        混合 = ['Next Chapter', 'Previous', 'Sign In', 'Home',
                'Chapter 12: Coming Home', 'Chapter 3: The Next Morning']
        结果 = _解析章节列表(_目录HTML(混合), sort_chapters=False)
        self.assertEqual([c['title'] for c in 结果],
                         ['Chapter 12: Coming Home', 'Chapter 3: The Next Morning'])

    def test_11_英文目录跳转词大小写不敏感(self):
        for 词 in ('Table of Contents', 'CONTENTS', 'All Chapters',
                   'Chapter List', 'Chapters', 'Index'):
            with self.subTest(词=词):
                spider = C.NovelSpider('https://example.com')
                visited = []
                try:
                    首页 = (f'<html><body><a href="/book/12345/toc.html">{词}</a></body></html>')
                    目录页 = '<html><body><a href="/book/12345/sec_1.html">Chapter 1</a></body></html>'

                    def 假inspect(url, polite_delay=True):
                        visited.append(url)
                        h = 目录页 if url.endswith('/toc.html') else 首页
                        return BeautifulSoup(h, 'html.parser')

                    spider.inspect_page = 假inspect
                    with mock.patch.object(spider, '_parse_catalog_by_site', return_value=None), \
                            mock.patch.object(spider, '_折叠自救', side_effect=lambda s, u, chs, sc: chs):
                        spider.get_chapter_list('https://example.com/book/12345/')
                    self.assertTrue(any(u.endswith('/toc.html') for u in visited),
                                    f'{词} 未触发目录跳转, 访问序列={visited}')
                finally:
                    spider.close()


class Test跨章去噪成书收尾(unittest.TestCase):

    def _写书(self, 目录: Path, 章数: int, 带广告: bool) -> Path:
        p = 目录 / '雾港旅人手记.txt'
        部分 = ['雾港旅人手记\n作者：虚构测试\n']
        for i in range(章数):
            首, 尾 = _独特正文段[i]
            块 = [f'## Chapter {i + 1}']
            if 带广告:
                块.append('【星澜书阁】本站承诺永不弹窗，收藏书架不迷路')
            块.extend([首, '“嗯。”', 尾])
            if 带广告:
                块.append('星澜书阁提醒您：记得把本站分享给书友，每日签到领好礼')
            部分.append('\n\n'.join(块))
        p.write_text('\n\n'.join(部分) + '\n', encoding='utf-8')
        return p

    def test_12_八章首尾噪声剥离16段且正文完好(self):
        with tempfile.TemporaryDirectory(prefix='nc_qc_en_') as d:
            p = self._写书(Path(d), 8, 带广告=True)
            替身 = types.SimpleNamespace(_跨章去噪账单={})
            账单 = C.NovelSpider._应用跨章去噪到成品(替身, str(p))
            self.assertEqual(账单.get('累计剥离段数'), 16, 账单)
            self.assertEqual(替身._跨章去噪账单.get('累计剥离段数'), 16)
            新文 = p.read_text(encoding='utf-8')
            self.assertNotIn('星澜书阁', 新文)
            self.assertIn('雾港旅人手记', 新文)
            for i in range(8):
                self.assertIn(f'## Chapter {i + 1}', 新文)
            self.assertEqual(新文.count('“嗯。”'), 8)
            for 首, 尾 in _独特正文段:
                self.assertIn(首, 新文)
                self.assertIn(尾, 新文)
            self.assertFalse((Path(d) / (p.name + '.tmp')).exists())

    def test_13_短书或无噪声书零写入且文件不变(self):
        with tempfile.TemporaryDirectory(prefix='nc_qc_en2_') as d:
            目录 = Path(d)
            for 名, 章数, 带广告 in (('短书', 3, True), ('无噪书', 8, False)):
                with self.subTest(场景=名):
                    p = self._写书(目录, 章数, 带广告=带广告)
                    原字节 = p.read_bytes()
                    原mtime = p.stat().st_mtime_ns
                    替身 = types.SimpleNamespace(_跨章去噪账单={})
                    账单 = C.NovelSpider._应用跨章去噪到成品(替身, str(p))
                    self.assertEqual(账单.get('累计剥离段数'), 0)
                    self.assertEqual(替身._跨章去噪账单, 账单)
                    self.assertEqual(p.read_bytes(), 原字节)
                    self.assertEqual(p.stat().st_mtime_ns, 原mtime)
            不存在 = 目录 / '不存在.txt'
            self.assertEqual(
                C.NovelSpider._应用跨章去噪到成品(types.SimpleNamespace(), str(不存在)), {})
            self.assertFalse(list(目录.glob('*.tmp')))


if __name__ == '__main__':
    unittest.main(verbosity=2)
