# -*- coding: utf-8 -*-
"""正文抽取清洗离线对抗基准测试（全合成样本，零真实站点/书名）

被测模块：源码/正文抽取.py
仅覆盖纯函数行为，不发起任何网络请求。
"""
import base64
import sys
import unittest
from pathlib import Path

_SRC = str(Path(__file__).resolve().parent.parent / '源码')
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from bs4 import BeautifulSoup  # noqa: E402

from 爬虫 import NovelSpider  # noqa: E402
from 正文抽取 import (  # noqa: E402
    净化正文DOM,
    定位最优正文容器,
    智能抽取正文,
    检测文本语种,
    统计语种特征,
)


def _合成中文段落(编号: int, 句数: int = 3) -> str:
    """生成可定位、带叙事标点与编号的纯虚构中文段落。"""
    模板 = (
        '编号{编号}的暮色落在青石长街上，风卷起纸灯笼下的碎叶，'
        '他沿着寂静的回廊慢慢往前走，听见远处传来隐约的钟声。'
        '墙角的旧木箱积满灰尘，里面封存着{编号}封无人拆阅的书信，'
        '每一封都写着一段尚未说完的往事。'
    )
    return ''.join(
        f'第{编号}-{k}段。' + 模板.format(编号=f'{编号}{k}')
        for k in range(句数)
    )


class Test正文抽取清洗基准(unittest.TestCase):
    """中英文对抗 HTML 样本抽取与清洗基准。"""

    def test_外层content包导航推荐时精准选中内层正文容器(self):
        正文段落 = [_合成中文段落(i) for i in range(1, 9)]
        内层html = ''.join(f'<p>{p}</p>' for p in 正文段落)
        推荐链接 = ''.join(
            f'<a href="/book/{i}">荐书暗号{i}号虚构书目</a>'
            for i in range(1, 11)
        )
        html = f"""
        <html><body>
          <div class="content">
            <div class="top-links">
              <a href="/">导航暗号首页</a><a href="/rank">导航暗号排行</a>
              <a href="/category">导航暗号分类</a>
            </div>
            <div class="book-list">{推荐链接}</div>
            <div id="chapter-body">{内层html}</div>
            <div class="message-area">
              <p>评论暗号：第一段话毫无意义，只是读者留言。</p>
              <p>评论暗号：第二条留言继续凑字数。</p>
            </div>
          </div>
        </body></html>
        """
        正文, 元信息 = 智能抽取正文(html)

        self.assertIn('#chapter-body', 元信息['容器描述'])
        for p in 正文段落:
            self.assertIn(p, 正文)
        self.assertNotIn('导航暗号', 正文)
        self.assertNotIn('荐书暗号', 正文)
        self.assertNotIn('评论暗号', 正文)

    def test_DOM隐藏反爬节点全部剔除(self):
        隐藏节点们 = [
            '<div style="display:none">隐藏暗号甲</div>',
            '<span style="font-size:0">隐藏暗号乙</span>',
            '<span style="opacity:0">隐藏暗号丙</span>',
            '<span style="visibility:hidden">隐藏暗号丁</span>',
            '<i style="left:-9999px">隐藏暗号戊</i>',
            '<b hidden>隐藏暗号己</b>',
            '<u aria-hidden="true">隐藏暗号辛</u>',
        ]
        html = f"""
        <html><body>
          <div id="chapter-body">
            {隐藏节点们[0]}
            <p>山间的<span style="display:none">隐藏暗号庚</span>雾气慢慢散开，露出远处的山脊线。</p>
            {隐藏节点们[1]}
            <p>她推开门走进院子，<span style="font-size:0">隐藏暗号乙二</span>青石板上落满了昨夜的细雨。</p>
            {隐藏节点们[2]}
            <p>廊下的风铃轻轻摇晃，没有人说话，只有茶壶里的水在咕嘟作响。</p>
            {隐藏节点们[3]}
            <p>他合上手中的旧书，抬头看向窗外渐渐亮起的天光，心里终于有了决定。</p>
            {隐藏节点们[4]}{隐藏节点们[5]}{隐藏节点们[6]}
          </div>
        </body></html>
        """
        # 容器内段间 7 个 + 段内嵌 2 个，共 9 个互不嵌套的隐藏元素节点
        soup = BeautifulSoup(html, 'lxml')
        净化根, 统计 = 净化正文DOM(soup)
        self.assertEqual(统计['已删隐藏节点数'], 9)
        self.assertIsNone(净化根.select_one('[hidden]'))
        self.assertNotIn('隐藏暗号', 净化根.get_text())

        正文, 元信息 = 智能抽取正文(html, 智能重分段=False)
        self.assertGreater(元信息['已删隐藏节点数'], 0)
        self.assertNotIn('隐藏暗号', 正文)
        for 干净句 in (
            '山间的雾气慢慢散开，露出远处的山脊线。',
            '她推开门走进院子，青石板上落满了昨夜的细雨。',
            '廊下的风铃轻轻摇晃，没有人说话，只有茶壶里的水在咕嘟作响。',
            '他合上手中的旧书，抬头看向窗外渐渐亮起的天光，心里终于有了决定。',
        ):
            self.assertIn(干净句, 正文)

    def test_行内标签嵌套不拆碎段落(self):
        html = """
        <html><body>
          <div id="chapter-body">
            <p>傍晚的风从巷口吹过来，带着一点饭菜的香气。</p>
            <p>他看着<span>窗外</span>的<em>细雨</em>，轻轻<a href="#">叹了口气</a>。</p>
            <p>桌上的茶已经凉了，他却没有伸手去碰那只杯子。</p>
          </div>
        </body></html>
        """
        正文, 元信息 = 智能抽取正文(html, 智能重分段=False)
        段落列表 = 正文.split('\n\n')

        self.assertIn('他看着窗外的细雨，轻轻叹了口气。', 段落列表)
        self.assertNotIn('窗外', 段落列表)
        self.assertNotIn('细雨', 段落列表)
        self.assertNotIn('叹了口气', 段落列表)
        self.assertIn('他看着窗外的细雨，轻轻叹了口气。', 正文.replace('\n', ''))
        self.assertEqual(元信息['容器描述'], 'div#chapter-body')

    def test_纯br标签分段保真(self):
        四段 = [
            _合成中文段落(101, 1),
            _合成中文段落(102, 1),
            _合成中文段落(103, 1),
            _合成中文段落(104, 1),
        ]
        html = (
            '<html><body><div id="chapter-body">'
            + '<br><br>'.join(四段)
            + '</div></body></html>'
        )
        正文, 元信息 = 智能抽取正文(html)
        段落列表 = [p for p in 正文.split('\n\n') if p]

        self.assertEqual(len(段落列表), 4)
        self.assertEqual(正文.count('\n\n'), 3)
        self.assertEqual(段落列表, 四段)
        self.assertEqual(元信息['段落数'], 4)

    def test_压扁无换行超长中文智能重分段且守护引号(self):
        分句块 = []
        for i in range(20):
            分句块.append(
                f'第{i}轮交锋里，“这句话编号{i}绝不能被拦腰截断。你听见了吗？”'
                f'他停顿片刻，望着桌上的旧信与窗外的灯影，心里把刚才的话又默念了一遍。'
                f'对方却只是摇头，“编号{i}的约定早已改变！今夜谁也走不了。”'
            )
        无换行原文 = ''.join(分句块)
        self.assertGreaterEqual(len(无换行原文), 600)
        self.assertNotIn('\n', 无换行原文)
        html = f'<html><body><div id="chapter-body"><p>{无换行原文}</p></div></body></html>'

        正文, 元信息 = 智能抽取正文(html, 智能重分段=True)
        段落列表 = [p for p in 正文.split('\n\n') if p.strip()]

        self.assertGreaterEqual(len(段落列表), 3)
        self.assertEqual(元信息['段落数'], len(段落列表))
        self.assertEqual(''.join(段落列表), 无换行原文)
        for p in 段落列表:
            self.assertEqual(p.count('“'), p.count('”'), f'引号被截断: {p}')
            if '“' in p:
                self.assertLess(p.index('“'), p.index('”'), f'引号顺序异常: {p}')

        正文未重分段, _ = 智能抽取正文(html, 智能重分段=False)
        self.assertEqual(len([p for p in 正文未重分段.split('\n\n') if p]), 1)

    def test_压扁无换行超长英文智能重分段(self):
        句块 = []
        for i in range(12):
            句块.append(
                f'"We must leave before dawn, Mr. Smith," she said quietly in room {i}. '
                f'"There is no time to explain the old map now." '
                f'Mr. Smith nodded and closed the heavy wooden door of the study. '
                f'Outside the corridor, footsteps were approaching faster than before. '
            )
        无换行原文 = ''.join(句块).strip()
        self.assertGreaterEqual(len(无换行原文), 600)
        self.assertNotIn('\n', 无换行原文)
        html = f'<html><body><div id="chapter-body"><p>{无换行原文}</p></div></body></html>'

        正文, _ = 智能抽取正文(html, 智能重分段=True)
        段落列表 = [p for p in 正文.split('\n\n') if p.strip()]

        self.assertGreaterEqual(len(段落列表), 3)
        self.assertIn('Mr. Smith', 正文)
        self.assertEqual(正文.count('Mr.'), 无换行原文.count('Mr.'))
        self.assertEqual(正文.count('Mr. Smith'), 无换行原文.count('Mr. Smith'))
        for p in 段落列表:
            self.assertFalse(p.rstrip().endswith('Mr.'), f'在 Mr. 处误切: {p}')

    def test_纯英文小说HTML完整保真与语种识别(self):
        html = """
        <html><body>
          <nav class="navbar"><a href="/">HomeNavLink</a><a href="/rank">TopRankLink</a></nav>
          <aside class="sidebar">
            <div>侧边栏专属暗号</div>
            <a href="/novel/side1">SideBarExclusiveLink</a>
            <a href="/novel/side2">AnotherSideLink</a>
          </aside>
          <div id="chapter-body">
            <p>Mr. Hale said he don&rsquo;t want any tea, though the caf&eacute; by the river smelled wonderful that morning.</p>
            <p>It was a na&iuml;ve plan, and he knew it even as the words left his mouth in a quiet voice.</p>
            <p>She waited for an answer that never came... and the clock on the wall kept ticking &mdash; slowly, painfully.</p>
            <p>"No!"</p>
            <p>"Wait."</p>
            <p>Back in <em>the winter of</em> <i>1984</i>, every streetlamp seemed to burn twice as bright as before.</p>
          </div>
        </body></html>
        """
        正文, 元信息 = 智能抽取正文(html)

        self.assertEqual(元信息['语种'], 'en')
        self.assertTrue('don’t' in 正文 or "don't" in 正文)
        self.assertIn('café', 正文)
        self.assertIn('naïve', 正文)
        self.assertIn('...', 正文)
        self.assertIn('—', 正文)
        self.assertIn('"No!"', 正文)
        self.assertIn('"Wait."', 正文)
        self.assertIn('1984', 正文)
        self.assertIn('"No!"', 正文.split('\n\n'))
        self.assertIn('"Wait."', 正文.split('\n\n'))
        self.assertNotIn('SideBarExclusiveLink', 正文)
        self.assertNotIn('AnotherSideLink', 正文)
        self.assertNotIn('侧边栏专属暗号', 正文)
        self.assertNotIn('HomeNavLink', 正文)
        self.assertNotIn('TopRankLink', 正文)

    def test_语种特征检测_纯中纯英与中英混排(self):
        纯中 = '清晨的阳光洒满小院，她推开窗看见远处的青山与薄雾。'
        纯英 = 'The morning light spilled across the quiet garden and old stone walls.'
        混排 = '春风拂过田野，鸟儿飞过山林。The wind blows across the valley and birds fly over the mountains.'
        空串 = ''

        self.assertEqual(检测文本语种(纯中), 'zh')
        self.assertEqual(检测文本语种(纯英), 'en')
        self.assertEqual(检测文本语种(混排), 'mixed')
        self.assertEqual(检测文本语种(空串), 'zh')
        self.assertEqual(检测文本语种('   \n\t '), 'zh')

        中文特征 = 统计语种特征(纯中)
        self.assertGreater(中文特征['中文数'], 0)
        self.assertEqual(中文特征['拉丁数'], 0)
        self.assertGreater(中文特征['中文占比'], 0.9)

        英文特征 = 统计语种特征(纯英)
        self.assertEqual(英文特征['中文数'], 0)
        self.assertGreater(英文特征['拉丁数'], 0)
        self.assertGreater(英文特征['英文词数'], 5)

        混排特征 = 统计语种特征(混排)
        self.assertGreater(混排特征['中文数'], 0)
        self.assertGreater(混排特征['拉丁数'], 0)
        self.assertGreaterEqual(混排特征['中文占比'], 0.08)
        self.assertGreaterEqual(混排特征['拉丁占比'], 0.35)

        空特征 = 统计语种特征(空串)
        self.assertEqual(空特征['有效字符数'], 0)
        self.assertEqual(空特征['中文数'], 0)
        self.assertEqual(空特征['拉丁数'], 0)
        self.assertEqual(空特征['中文占比'], 0.0)
        self.assertEqual(空特征['拉丁占比'], 0.0)

    def test_大块正文防误杀护栏(self):
        句子组 = []
        for i in range(30):
            句子组.append(
                f'<p>主体暗号{i}：长长的山谷里回荡着古老的歌谣，'
                f'旅人们围坐在篝火旁讲述第{i}段完全虚构的冒险经历，直到夜深才各自散去。</p>'
            )
        大正文html = ''.join(句子组)
        html = f"""
        <html><body>
          <div class="ad-wrapper-main">{大正文html}</div>
          <div class="ad-banner">短广告暗号</div>
        </body></html>
        """
        soup = BeautifulSoup(html, 'lxml')
        净化根, 统计 = 净化正文DOM(soup)
        保留节点 = 净化根.select_one('.ad-wrapper-main')

        self.assertIsNotNone(保留节点, '大块正文护栏未生效，容器被当作广告误删')
        self.assertGreater(len(保留节点.get_text()), 900)
        self.assertNotIn('短广告暗号', 净化根.get_text())
        self.assertGreaterEqual(统计['已删噪声节点数'], 1)

        正文, _ = 智能抽取正文(html)
        self.assertIn('主体暗号0', 正文)
        self.assertIn('主体暗号15', 正文)
        self.assertIn('主体暗号29', 正文)
        self.assertNotIn('短广告暗号', 正文)
        去空白字数 = len(''.join(正文.split()))
        self.assertGreater(去空白字数, 900)

    def test_纯导航与404垃圾页返回空串(self):
        纯导航html = """
        <html><body>
          <nav><a href="/">导航暗号一</a><a href="/a">导航暗号二</a><a href="/b">导航暗号三</a></nav>
          <div class="menu">
            <ul><li><a href="/c1">菜单暗号四</a></li><li><a href="/c2">菜单暗号五</a></li></ul>
          </div>
          <header><div class="nav-bar"><a href="/top">顶栏暗号六</a></div></header>
          <footer><a href="/about">页脚暗号七</a></footer>
        </body></html>
        """
        soup_nav = BeautifulSoup(纯导航html, 'lxml')
        节点, 评分 = 定位最优正文容器(soup_nav)
        self.assertIsNone(节点)
        self.assertEqual(评分, {})
        正文, _ = 智能抽取正文(纯导航html)
        self.assertEqual(正文, '')

        页404html = """
        <html><body>
          <div class="err-box">
            <h1>404</h1>
            <p>Page Not Found</p>
          </div>
        </body></html>
        """
        soup_404 = BeautifulSoup(页404html, 'lxml')
        节点404, 评分404 = 定位最优正文容器(soup_404)
        self.assertIsNone(节点404)
        self.assertEqual(评分404, {})
        正文404, _ = 智能抽取正文(页404html)
        self.assertEqual(正文404, '')

    def test_传入Soup对象不污染原树(self):
        html = """
        <html><body>
          <script>var tracker = "script-marker";</script>
          <div id="chapter-body">
            <p>傍晚的风穿过松林<span style="display:none">原树隐藏暗号</span>带来阵阵松香，远处传来溪流声。</p>
            <p>他沿着山间小路慢慢往上走，脚步比来时轻快了许多。</p>
          </div>
          <div class="ad-banner">原树广告暗号</div>
        </body></html>
        """
        soup = BeautifulSoup(html, 'lxml')
        调用前序列化 = str(soup)

        正文, _ = 智能抽取正文(soup)
        净化根, 统计 = 净化正文DOM(soup)

        self.assertEqual(str(soup), 调用前序列化, '传入的 soup 原树被修改')
        self.assertIsNotNone(soup.find('script'))
        self.assertIsNotNone(soup.select_one('span[style="display:none"]'))
        self.assertIsNotNone(soup.select_one('.ad-banner'))
        self.assertIn('傍晚的风穿过松林带来阵阵松香', 正文)
        self.assertNotIn('原树隐藏暗号', 正文)

        self.assertIsNot(净化根, soup)
        self.assertIsNone(净化根.find('script'))
        self.assertNotIn('原树隐藏暗号', 净化根.get_text())
        self.assertGreater(统计['已删隐藏节点数'], 0)


class Test爬虫正文抽取接线(unittest.TestCase):
    """NovelSpider._extract_content_from_html 端到端离线回归（全合成样本）。"""

    class _假响应:
        def __init__(self, html文本, url):
            self._html = html文本
            self.content = html文本.encode('utf-8')
            self.url = url
            self.status_code = 200
            self.headers = {'Content-Type': 'text/html; charset=utf-8'}
            self.encoding = 'utf-8'
            self.apparent_encoding = 'utf-8'

        @property
        def text(self):
            return self._html

    def setUp(self):
        # 跳过 __init__ 的 Session/磁盘配置加载, 保持纯离线; 被测方法本身不读实例状态
        self.蜘蛛 = NovelSpider.__new__(NovelSpider)
        self.url = 'https://example.com/chapter/1001'

    def _提取(self, html文本):
        soup = BeautifulSoup(html文本, 'lxml')
        响应 = self._假响应(html文本, self.url)
        return soup, self.蜘蛛._extract_content_from_html(
            soup, 响应, self.url, self.url, text=html文本)

    def test_通用中文外层容器套噪声精准抽内层多段(self):
        正文段落 = [_合成中文段落(i) for i in range(1, 8)]
        内层html = (
            ''.join(f'<p>{p}</p>' for p in 正文段落[:3])
            + '<p>山间的雾气<span style="display:none">隐藏水印暗号</span>慢慢散开，'
              '露出远处青灰色的山脊线。</p>'
            + '<p>暮色降临<span>青石街</span>的<em>巷口</em>，风铃轻轻响了一声，'
              '他停下脚步回头看了一眼身后的长街，确认没有人跟踪自己。</p>'
            + ''.join(f'<p>{p}</p>' for p in 正文段落[3:])
        )
        推荐链接 = ''.join(
            f'<a href="/book/{i}">荐书暗号{i}号虚构书目</a>' for i in range(1, 9))
        html = f"""
        <html><body>
          <div class="content">
            <div class="top-links">
              <a href="/">导航暗号甲</a><a href="/rank">导航暗号乙</a>
            </div>
            <div class="book-list">{推荐链接}</div>
            <div id="chapter-body">{内层html}</div>
            <div class="message-area">
              <p>评论暗号：第一条虚构留言，与正文无关。</p>
            </div>
          </div>
        </body></html>
        """
        _, 结果 = self._提取(html)

        for p in 正文段落:
            self.assertIn(p, 结果)
        self.assertIn('山间的雾气慢慢散开，露出远处青灰色的山脊线。', 结果)
        self.assertIn(
            '暮色降临青石街的巷口，风铃轻轻响了一声，他停下脚步回头看了一眼身后的长街，确认没有人跟踪自己。',
            结果)
        self.assertNotIn('导航暗号', 结果)
        self.assertNotIn('荐书暗号', 结果)
        self.assertNotIn('评论暗号', 结果)
        self.assertNotIn('隐藏水印暗号', 结果)
        self.assertGreaterEqual(len(结果.split('\n\n')), 9)

    def test_通用英文实体省略号重音字母与短对白完整保真(self):
        html = """
        <html><body>
          <nav class="navbar"><a href="/">HomeNavMarker</a><a href="/top">RankNavMarker</a></nav>
          <aside class="sidebar">
            <div>SidebarNoiseToken</div>
            <a href="/side/1">SidebarLinkTokenA</a><a href="/side/2">SidebarLinkTokenB</a>
          </aside>
          <div id="chapter-body">
            <p>Mr. Hale said he don&rsquo;t want any tea, though the caf&eacute; by the river smelled wonderful that morning.</p>
            <p>It was a na&iuml;ve plan, and he knew it even as the words left his mouth in a quiet voice.</p>
            <p>She waited for an answer that never came... and the clock on the wall kept ticking &mdash; slowly, painfully.</p>
            <p>"No!"</p>
            <p>"Wait."</p>
            <p>Back in <em>the winter of</em> <i>1984</i>, every streetlamp seemed to burn twice as bright as before.</p>
          </div>
        </body></html>
        """
        _, 结果 = self._提取(html)
        非空行 = [line for line in 结果.split('\n') if line.strip()]

        self.assertIn('don’t', 结果)
        self.assertIn('café', 结果)
        self.assertIn('naïve', 结果)
        self.assertIn('...', 结果)
        self.assertIn('—', 结果)
        self.assertIn('"No!"', 非空行)
        self.assertIn('"Wait."', 非空行)
        self.assertIn('1984', 结果)
        self.assertNotIn('SidebarNoiseToken', 结果)
        self.assertNotIn('SidebarLinkTokenA', 结果)
        self.assertNotIn('SidebarLinkTokenB', 结果)
        self.assertNotIn('HomeNavMarker', 结果)
        self.assertNotIn('RankNavMarker', 结果)

    def test_含script噪声页面不把JS代码当正文抽出(self):
        js片段 = (
            'function(boot){var root=document.querySelector("#app");'
            'window.__scriptNoiseToken="scriptNoiseTokenMarker";'
            'return function(ev){window.addEventListener("load",function(){console.log(ev);});};}'
        ) * 3
        b64_js = base64.b64encode(js片段.encode('utf-8')).decode('ascii')
        # 直接挂在 body 下的纯文本长段(无候选容器标签包裹), 强制走到方法3正则兜底
        中文长段 = (
            '暮色落在青石板铺就的旧巷子里，屋檐下挂着一串被风吹得轻晃的铜铃，'
            '远处河面泛起细碎的波光，两岸的灯火一盏接一盏亮起，映照出归人缓慢而安稳的脚步，'
            '巷口茶摊的老匠人收起长勺，把热气腾腾的茶壶稳稳放在木桌中央，抬头望向渐深的夜空。'
        ) * 6
        self.assertGreater(len(中文长段), 520)
        html = (
            '<html><body>\n\n'
            f'<script>\n{js片段}\nvar boot = atob("{b64_js}");\n</script>\n\n'
            '<style>\n.noise-box { color: red; margin: 0px; padding: 0px; }\n</style>\n\n'
            '<noscript>\nScriptDisabledNoiseToken\n</noscript>\n\n'
            f'{中文长段}\n\n'
            '</body></html>'
        )
        _, 结果 = self._提取(html)

        self.assertIn(中文长段, 结果)
        self.assertNotIn('function(', 结果)
        self.assertNotIn('window.', 结果)
        self.assertNotIn('document.', 结果)
        self.assertNotIn('console.log', 结果)
        self.assertNotIn('scriptNoiseTokenMarker', 结果)
        self.assertNotIn('ScriptDisabledNoiseToken', 结果)
        self.assertNotIn('noise-box', 结果)

    def test_提取全过程不破坏传入的原soup对象(self):
        短句 = '他沿着河岸慢慢往前走，晚风吹过芦苇荡，水面泛起细碎的波纹。'
        html = f"""
        <html><body>
          <div class="content">
            <script>var originalScriptKeep = 1;</script>
            <nav class="inner-nav"><a href="/">InnerNavKeepToken</a></nav>
            <span style="display:none">隐藏短</span>
            <p>{短句}</p>
          </div>
          <div class="ad-banner">AdBannerKeepToken</div>
        </body></html>
        """
        soup = BeautifulSoup(html, 'lxml')
        调用前序列化 = str(soup)
        响应 = self._假响应(html, self.url)

        结果 = self.蜘蛛._extract_content_from_html(
            soup, 响应, self.url, self.url, text=html)

        self.assertEqual(str(soup), 调用前序列化, '传入的 soup 原树被修改')
        self.assertIsNotNone(soup.find('script'))
        self.assertIsNotNone(soup.select_one('.content nav.inner-nav'))
        self.assertIsNotNone(soup.select_one('.content span[style="display:none"]'))
        self.assertIsNotNone(soup.select_one('.ad-banner'))
        self.assertIn(短句, 结果)
        self.assertNotIn('InnerNavKeepToken', 结果)
        self.assertNotIn('originalScriptKeep', 结果)
        self.assertNotIn('隐藏短', 结果)

    def test_Base64候选拦截JS代码并放行纯英文小说(self):
        js源码 = (
            'function( boot ){var el=document.querySelector("#box");window.title="x";'
            'return function(){console.log(el);};}'
        ) * 3
        b64_js = base64.b64encode(js源码.encode('utf-8')).decode('ascii')
        干净中文 = _合成中文段落(77, 句数=3)
        html_js = f'<html><body><script>var x = atob("{b64_js}");</script><div id="chapter-body"><p>{干净中文}</p></div></body></html>'
        _, 结果_js = self._提取(html_js)
        self.assertIn('编号771的暮色落在青石长街上', 结果_js)
        self.assertIn('编号772的暮色落在青石长街上', 结果_js)
        self.assertNotIn('querySelector', 结果_js)
        self.assertNotIn('console.log', 结果_js)
        self.assertNotIn('function', 结果_js)

        英文原文 = (
            'The lantern light trembled along the quiet harbor as the ferry pulled away from the pier. '
            'Mara wrapped her coat tighter and watched the distant hills fade into a pale silver mist. '
            'Somewhere behind her a bell rang twice, soft and low, echoing across the dark water. '
        ) * 2
        self.assertGreaterEqual(len(英文原文.split()), 60)
        b64_en = base64.b64encode(英文原文.encode('utf-8')).decode('ascii')
        html_en = f'<html><body><script>var x = atob("{b64_en}");</script></body></html>'
        _, 结果_en = self._提取(html_en)
        self.assertIn('The lantern light trembled along the quiet harbor', 结果_en)
        self.assertIn('Mara wrapped her coat tighter', 结果_en)
        self.assertNotIn('function(', 结果_en)


if __name__ == '__main__':
    unittest.main()
