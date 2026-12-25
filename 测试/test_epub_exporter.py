# -*- coding: utf-8 -*-
"""epub_exporter.py 离线回归测试 (补齐 M13 测试盲区: EPUB 导出零单测)。

覆盖 txt 章节解析 (parse_txt_chapters)、EPUB 导出往返 (txt_to_epub)、
以及边界失败路径 (缺文件 / 空章节 / ebooklib 缺失)。

## 章节格式契约 (与爬虫 txt 输出一致)

爬虫产出的 txt 每章以 "## " 开头, 其后为正文 (每非空行一段)。
EPUB 导出依赖此约定: parse_txt_chapters 按 "## " 切章。

## 实测验证过的关键点 (设计探针确认, 改动 epub_exporter 前必读)

- **导出的 EPUB 读回时, document 项数 = 章节数 + 1**: 因 `book.spine=['nav']+items`,
  nav 导航项也是一个 document item。断言章节数时**必须排除 nav**, 否则假阳性。
- **中文标题/正文经 html.escape 转义**写入 xhtml, 读回时 ebooklib 已还原, 故断言
  原中文而非转义串。
- ebooklib 在本环境可用 (is_available()=True), 故走完整导出+读回往返;
  另用 mock 把 `_ebooklib_ok` 置 False 验证"未安装时优雅返回 None"分支。

所有写文件在 tempfile 临时目录进行, tearDown 清理, 不触碰项目目录, 不联网, 不改源码。
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

try:
    from ebooklib import ITEM_DOCUMENT     # ebooklib 顶层常量 (非 epub 子模块)
except Exception:                          # ebooklib 未装时占位; 导出往返测试由 skipUnless 跳过
    ITEM_DOCUMENT = 9

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_PROJECT_ROOT / '源码'))

import epub_exporter as ex  # noqa: E402


class TestParseTxtChapters(unittest.TestCase):
    """parse_txt_chapters: txt -> [(标题, 正文), ...]"""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='epub_test_')

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _写txt(self, content, name='book.txt'):
        p = Path(self.tmp) / name
        p.write_text(content, encoding='utf-8')
        return str(p)

    def test_多章解析(self):
        p = self._写txt('## 第一章 开端\n第一段。\n第二段。\n\n## 第二章 转折\n第二段正文。\n')
        chapters = ex.parse_txt_chapters(p)
        self.assertEqual(2, len(chapters))
        self.assertEqual('第一章 开端', chapters[0][0])
        self.assertIn('第一段。', chapters[0][1])
        self.assertEqual('第二章 转折', chapters[1][0])

    def test_无章节标记返回空(self):
        p = self._写txt('这是一段没有 ## 标记的纯文本。\n再一行。\n')
        self.assertEqual([], ex.parse_txt_chapters(p))

    def test_文件不存在返回空(self):
        self.assertEqual([], ex.parse_txt_chapters(os.path.join(self.tmp, '不存在.txt')))

    def test_正文空行被保留在章节内(self):
        p = self._写txt('## 第一章\n正文一\n\n正文二\n')
        chapters = ex.parse_txt_chapters(p)
        self.assertEqual(1, len(chapters))
        self.assertIn('正文一', chapters[0][1])
        self.assertIn('正文二', chapters[0][1])


class TestParagraphs(unittest.TestCase):
    """_paragraphs: 正文 -> 段落列表 (每非空行一段)"""

    def test_过滤空行并strip(self):
        self.assertEqual(['段落一', '段落二'],
                         ex._paragraphs('  段落一  \n\n\n  段落二  \n'))

    def test_全空返回空列表(self):
        self.assertEqual([], ex._paragraphs('\n\n   \n'))


@unittest.skipUnless(ex.is_available(), 'ebooklib 未安装则跳过导出往返测试')
class TestTxtToEpub导出往返(unittest.TestCase):
    """txt_to_epub: 完整导出 + ebooklib 读回验证 (探针确认往返可行)"""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='epub_out_')

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _造多章txt(self):
        p = Path(self.tmp) / '测试书.txt'
        p.write_text('## 第一章 开端\n这是第一段。\n这是第二段。\n\n'
                     '## 第二章 转折\n第二章正文内容。\n\n'
                     '## 第三章 结局\n第三章正文内容。\n', encoding='utf-8')
        return str(p)

    def test_导出返回存在的路径(self):
        txt = self._造多章txt()
        ep = ex.txt_to_epub(txt, title='测试书', author='测试者')
        self.assertIsNotNone(ep)
        self.assertTrue(os.path.isfile(ep))
        self.assertTrue(ep.endswith('.epub'))

    def test_默认输出路径为同名epub(self):
        txt = self._造多章txt()
        ep = ex.txt_to_epub(txt)
        self.assertEqual(os.path.splitext(txt)[0] + '.epub', ep)

    def test_读回章节数排除nav(self):
        """关键: document 项数 = 章节数 + 1 (nav), 断言时排除 nav"""
        from ebooklib import epub as e
        txt = self._造多章txt()
        ep = ex.txt_to_epub(txt, title='测试书')
        book = e.read_epub(ep)
        doc_items = [i for i in book.get_items() if i.get_type() == ITEM_DOCUMENT]
        # 3 章正文 + 1 nav = 4 个 document item
        self.assertEqual(4, len(doc_items), '3章+nav 应有4个文档项')

    def test_读回标题与语言(self):
        from ebooklib import epub as e
        txt = self._造多章txt()
        ep = ex.txt_to_epub(txt, title='我的测试小说', author='张三')
        book = e.read_epub(ep)
        meta_title = book.get_metadata('DC', 'title')
        self.assertTrue(meta_title)
        self.assertEqual('我的测试小说', meta_title[0][0])

    def test_中文正文完整写入(self):
        """章节中文正文应能在 xhtml 内容中找到 (html.escape 不破坏中文)"""
        from ebooklib import epub as e
        txt = self._造多章txt()
        ep = ex.txt_to_epub(txt, title='测试书')
        book = e.read_epub(ep)
        all_content = b''.join(
            i.get_content() for i in book.get_items()
            if i.get_type() == ITEM_DOCUMENT
        ).decode('utf-8', errors='replace')
        self.assertIn('这是第一段', all_content)
        self.assertIn('第三章正文内容', all_content)

    def test_title缺省取文件名(self):
        from ebooklib import epub as e
        txt = self._造多章txt()   # 文件名 = 测试书.txt
        ep = ex.txt_to_epub(txt)  # 不传 title
        book = e.read_epub(ep)
        self.assertEqual('测试书', book.get_metadata('DC', 'title')[0][0])

    def test_特殊字符标题被转义(self):
        """标题含 <>& 时 html.escape 转义, 导出仍成功且读回原文"""
        from ebooklib import epub as e
        p = Path(self.tmp) / 'b.txt'
        p.write_text('## 第一章 <危险> & "引号"\n正文内容测试。\n', encoding='utf-8')
        ep = ex.txt_to_epub(p, title='书名<>&测试')
        self.assertIsNotNone(ep)
        book = e.read_epub(ep)
        self.assertEqual('书名<>&测试', book.get_metadata('DC', 'title')[0][0])


class TestTxtToEpub失败路径(unittest.TestCase):
    """txt_to_epub 的优雅失败 (绝不抛异常影响主流程)"""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='epub_fail_')

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_源文件不存在返回None(self):
        self.assertIsNone(ex.txt_to_epub(os.path.join(self.tmp, '不存在.txt')))

    def test_无章节txt返回None(self):
        p = Path(self.tmp) / '空书.txt'
        p.write_text('没有任何 ## 章节标记的内容。\n', encoding='utf-8')
        self.assertIsNone(ex.txt_to_epub(p))

    def test_ebooklib缺失时返回None(self):
        """mock _ebooklib_ok=False 验证"未安装则跳过"分支 (合规: 不影响主流程)"""
        p = Path(self.tmp) / '书.txt'
        p.write_text('## 第一章\n正文。\n', encoding='utf-8')
        with mock.patch.object(ex, '_ebooklib_ok', False):
            self.assertIsNone(ex.txt_to_epub(p))

    def test_is_available返回bool(self):
        self.assertIsInstance(ex.is_available(), bool)


class Test导出单篇(unittest.TestCase):
    """导出单篇: GUI 单本手动导出入口 (2026-09-29)。

    契约与 txt_to_epub 相反 —— 手动触发必须给用户明确失败原因:
    失败抛异常 (ValueError/FileNotFoundError/RuntimeError), 成功返回 epub 路径。
    """

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='epub_single_')

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _写txt(self, content, name='book.txt'):
        p = Path(self.tmp) / name
        p.write_text(content, encoding='utf-8')
        return str(p)

    @unittest.skipUnless(ex.is_available(), 'ebooklib 未安装')
    def test_成功导出返回epub路径(self):
        p = self._写txt('## 第一章 开端\n第一段正文内容。\n第二段正文内容。\n\n'
                        '## 第二章 转折\n第二章正文。\n')
        out = ex.导出单篇(p, title='测试书名')
        self.assertTrue(os.path.isfile(out), 'EPUB 未生成')
        self.assertTrue(out.endswith('.epub'))
        # 与全局导出同链路: 同名同目录
        self.assertEqual(os.path.splitext(p)[0] + '.epub', out)

    def test_空路径抛ValueError(self):
        with self.assertRaises(ValueError):
            ex.导出单篇('')

    def test_文件不存在抛FileNotFoundError(self):
        with self.assertRaises(FileNotFoundError):
            ex.导出单篇(os.path.join(self.tmp, '不存在.txt'))

    def test_ebooklib缺失抛RuntimeError(self):
        p = self._写txt('## 第一章\n正文。\n')
        with mock.patch.object(ex, '_ebooklib_ok', False):
            with self.assertRaises(RuntimeError):
                ex.导出单篇(p)

    def test_无章节抛RuntimeError(self):
        """txt 无 '## ' 标记 → 解析 0 章 → 明确报错 (手动触发不静默)"""
        p = self._写txt('没有任何章节标记的内容。\n')
        with self.assertRaises(RuntimeError):
            ex.导出单篇(p)


class Test检测书籍语种(unittest.TestCase):
    """_检测书籍语种: 显式参数规范化 / auto 检测 / ImportError 占比回退"""

    def test_显式语种规范化(self):
        self.assertEqual(ex._检测书籍语种('Title', [], 'en'), 'en')
        self.assertEqual(ex._检测书籍语种('Title', [], 'en-US'), 'en')
        self.assertEqual(ex._检测书籍语种('书名', [], 'zh-CN'), 'zh-CN')
        self.assertEqual(ex._检测书籍语种('Title', [], 'fr'), 'fr')

    def test_auto中英文判定(self):
        zh_chaps = [('第一章 风起', '夜色笼罩着古老的山城，灯火在雨中明灭不定，行人匆匆穿过长街。')]
        en_chaps = [('Chapter 1: Harbor', 'The lantern swayed gently in the cold night wind above the quiet harbor.')]
        self.assertEqual(ex._检测书籍语种('山城旧事', zh_chaps, 'auto'), 'zh-CN')
        self.assertEqual(ex._检测书籍语种('The Quiet Harbor', en_chaps, 'auto'), 'en')

    def test_ImportError回退按字符占比(self):
        with mock.patch.dict(sys.modules, {'正文抽取': None}):
            self.assertEqual(
                ex._检测书籍语种('Lantern Harbor',
                                 [('Chapter 1', 'A long English sentence with many words inside.')],
                                 'auto'),
                'en')
            self.assertEqual(
                ex._检测书籍语种('测试书名', [('第一章', '中文正文内容测试，灯火与街道。')], 'auto'),
                'zh-CN')


class Test英文分卷识别(unittest.TestCase):
    """英文 Volume/Book/Part/Act/Arc/Side Stories 分卷识别, 不误判 Chapter"""

    def test_英文独立卷标与中文卷标兼容(self):
        for title in ('Volume 1: Awakening', 'Vol. 2', 'Book II - The Crossing',
                      'Part III', 'Act IV: Dusk', 'Arc V', 'Side Stories'):
            self.assertTrue(ex._是独立卷标(title), f'应识别为独立卷标: {title}')
        for title in ('Chapter 1', 'Chapter 12: Midnight Harbor', 'Chapter I'):
            self.assertFalse(ex._是独立卷标(title), f'不得误判为卷标: {title}')

    def test_检测分卷识别两个Volume且不吞Chapter(self):
        chapters = [
            ('Volume 1: The Lantern', ''),
            ('Chapter 1: Midnight Harbor', 'The boat drifted slowly into the harbor under a pale moon.'),
            ('Chapter 2: Dawn', 'Morning light spilled across the rooftops of the sleeping town.'),
            ('Volume 2: The Mist', ''),
            ('Chapter 3: Fog', 'A thick silver fog rolled down from the hills before sunrise.'),
        ]
        groups = ex.检测分卷(chapters)
        vol_titles = [v for v, _ in groups if v is not None]
        self.assertEqual(2, len(vol_titles))
        self.assertEqual(['Volume 1: The Lantern', 'Volume 2: The Mist'], vol_titles)
        for v in vol_titles:
            self.assertFalse(v.startswith('Chapter'))
        self.assertEqual(3, sum(len(items) for _, items in groups))
        self.assertEqual('Chapter 1: Midnight Harbor', groups[0][1][0][0])


@unittest.skipUnless(ex.is_available(), 'ebooklib 未安装则跳过英文 EPUB 导出测试')
class Test英文EPUB导出(unittest.TestCase):
    """纯英文 TXT 自动适配: 元数据 / XHTML lang / 分卷 / 封面 / CSS / 扉页"""

    TITLE = 'The Lantern of Midnight Harbor'
    BODY_1 = ('The lantern swung above the midnight harbor while gulls cried in the distance.\n'
              'Every ship had returned except one, and nobody dared to speak its name aloud.\n'
              'She tightened her coat against the salt wind and walked toward the pier.')
    BODY_2 = ('A pale mist gathered at the edge of the water before the bells rang twice.\n'
              'Footsteps echoed along the empty boardwalk, soft but unmistakably close.\n'
              'Somewhere beyond the reef a horn answered from the depths of the fog.')

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='epub_en_')

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _写英文txt(self):
        p = Path(self.tmp) / 'lantern_harbor.txt'
        p.write_text(
            f'## Volume 1: The Lantern\n\n'
            f'## Chapter 1: Midnight Harbor\n{self.BODY_1}\n\n'
            f'## Volume 2: The Mist\n\n'
            f'## Chapter 2: Fog\n{self.BODY_2}\n',
            encoding='utf-8',
        )
        return str(p)

    def test_英文导出元数据与XHTML语言属性(self):
        import zipfile
        from ebooklib import epub as e
        ep = ex.txt_to_epub(self._写英文txt(), title=self.TITLE, author='A. Writer',
                            include_jacket=True)
        self.assertIsNotNone(ep)
        book = e.read_epub(ep)
        self.assertEqual('en', book.get_metadata('DC', 'language')[0][0])

        with zipfile.ZipFile(ep) as zf:
            opf_name = next(n for n in zf.namelist() if n.endswith('.opf'))
            opf_text = zf.read(opf_name).decode('utf-8')
            self.assertIn('dc:language>en</dc:language>', opf_text.replace(' ', ''))

        chapter_docs = [i for i in book.get_items()
                        if i.get_type() == ITEM_DOCUMENT and 'chap_' in i.get_name()]
        self.assertEqual(2, len(chapter_docs))
        for item in chapter_docs:
            raw = item.get_content().decode('utf-8')
            self.assertIn('lang="en"', raw)
            self.assertIn('xml:lang="en"', raw)

        # 扉页文案使用自然英文, lang 同步为 en
        jacket = next(i for i in book.get_items()
                      if i.get_type() == ITEM_DOCUMENT and 'jacket' in i.get_name())
        jacket_raw = jacket.get_content().decode('utf-8')
        self.assertIn('lang="en"', jacket_raw)
        self.assertIn('Shijuan · E-Book Edition', jacket_raw)
        self.assertIn('By A. Writer', jacket_raw)
        self.assertNotIn('著：', jacket_raw)
        self.assertNotIn('仅供个人离线阅读备份', jacket_raw)

    def test_英文导出TOC为两个分卷(self):
        from ebooklib import epub as e
        ep = ex.txt_to_epub(self._写英文txt(), title=self.TITLE)
        book = e.read_epub(ep)
        self.assertEqual(2, len(book.toc))
        self.assertEqual('Volume 1: The Lantern', book.toc[0][0].title)
        self.assertEqual('Volume 2: The Mist', book.toc[1][0].title)
        self.assertEqual(1, len(book.toc[0][1]))
        self.assertEqual(1, len(book.toc[1][1]))
        self.assertEqual('Chapter 1: Midnight Harbor', book.toc[0][1][0].title)
        self.assertEqual('Chapter 2: Fog', book.toc[1][1][0].title)

    def test_英文封面按单词边界折行与By作者(self):
        try:
            from PIL import ImageDraw
        except Exception as exc:
            self.skipTest(f'PIL 不可用: {exc}')

        drawn = []
        orig_text = ImageDraw.ImageDraw.text

        def _capture(self_draw, xy, text, *args, **kwargs):
            drawn.append(text)
            return orig_text(self_draw, xy, text, *args, **kwargs)

        with mock.patch.object(ImageDraw.ImageDraw, 'text', _capture):
            png = ex.生成默认封面(self.TITLE, author='A. Writer', language='en')
        self.assertTrue(png and png.startswith(b'\x89PNG'))

        title_lines = [t for t in drawn
                       if t not in ('By A. Writer', 'Shijuan · E-Book Edition')]
        self.assertTrue(1 <= len(title_lines) <= 4)
        for ln in title_lines:
            self.assertLessEqual(len(ln), 22, f'英文封面行超宽: {ln}')
        words = set(w for ln in title_lines for w in ln.split())
        self.assertIn('Lantern', words)
        self.assertIn('Midnight', words)
        # 不残留按中文字符数硬切的碎词
        for frag in ('Lante', 'rn', 'Midni', 'ght'):
            self.assertNotIn(frag, words)
        self.assertIn('By A. Writer', drawn)
        self.assertIn('Shijuan · E-Book Edition', drawn)
        self.assertFalse(any(t.startswith('著：') for t in drawn))

    def test_超长单词才字符断行(self):
        lines = ex._英文标题折行('The Pneumonoultramicroscopicsilicovolcanoconiosis Story')
        self.assertTrue(1 <= len(lines) <= 4)
        # 普通单词不被硬切
        words = set(w for ln in lines for w in ln.split())
        self.assertIn('The', words)
        self.assertIn('Story', words)

    def test_英文CSS分流与中文零回归(self):
        from ebooklib import epub as e

        # 英文书 CSS
        ep_en = ex.txt_to_epub(self._写英文txt(), title=self.TITLE)
        book_en = e.read_epub(ep_en)
        css_en = next(i.get_content().decode('utf-8') for i in book_en.get_items()
                      if (i.get_name() or '').endswith('.css'))
        self.assertNotIn('text-indent: 2em', css_en)
        self.assertIn('Georgia, "Times New Roman", "Palatino Linotype", serif', css_en)
        self.assertIn('text-indent: 0; margin-bottom: 0.8em;', css_en)
        self.assertIn('hyphens: auto; text-align: left;', css_en)

        # 中文书默认 auto 保持 zh-CN 与原有 CSS/文案完全不变
        p_zh = Path(self.tmp) / '中文书.txt'
        p_zh.write_text('## 第一章 灯火\n夜色深沉，港口的灯火在风雨中摇曳不定，行人沿着长街匆匆归去。\n',
                        encoding='utf-8')
        ep_zh = ex.txt_to_epub(str(p_zh), title='灯火长街', author='佚名',
                               include_jacket=True)
        book_zh = e.read_epub(ep_zh)
        self.assertEqual('zh-CN', book_zh.get_metadata('DC', 'language')[0][0])
        css_zh = next(i.get_content().decode('utf-8') for i in book_zh.get_items()
                      if (i.get_name() or '').endswith('.css'))
        self.assertIn('text-indent: 2em', css_zh)
        self.assertNotIn('Palatino Linotype', css_zh)
        import zipfile
        with zipfile.ZipFile(ep_zh, 'r') as zf:
            chap_zh_name = next(n for n in zf.namelist() if n.endswith('chap_1.xhtml'))
            jacket_zh_name = next(n for n in zf.namelist() if n.endswith('jacket.xhtml'))
            chap_zh_raw = zf.read(chap_zh_name).decode('utf-8')
            jacket_zh_raw = zf.read(jacket_zh_name).decode('utf-8')
        self.assertIn('lang="zh-CN"', chap_zh_raw)
        self.assertIn('仅供个人离线阅读备份', jacket_zh_raw)
        self.assertIn('lang="zh-CN"', jacket_zh_raw)

        # 中文封面仍保留原有「著：」与中文底栏
        from PIL import ImageDraw
        drawn_zh = []
        orig_text = ImageDraw.ImageDraw.text

        def _capture_zh(self_draw, xy, text, *args, **kwargs):
            drawn_zh.append(text)
            return orig_text(self_draw, xy, text, *args, **kwargs)

        with mock.patch.object(ImageDraw.ImageDraw, 'text', _capture_zh):
            ex.生成默认封面('灯火长街', author='佚名')
        self.assertIn('著：佚名', drawn_zh)
        self.assertIn('拾卷 · 离线典藏', drawn_zh)
        self.assertNotIn('By 佚名', drawn_zh)


if __name__ == '__main__':
    unittest.main(verbosity=2)
