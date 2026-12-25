# -*- coding: utf-8 -*-
"""T1.3 语种感知与破坏性误杀修复 + T1.4 书级跨章高频噪声剥离 离线测试。

全部样本均为脱敏虚构文本 (站点名统一用「虚构书阁」/ fictional-demo.example,
人名统一用 林舟 / Mara), 不触网、不读写状态文件。

运行: python -m unittest discover -s 测试
"""
import sys
import unittest
from pathlib import Path

_根 = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_根 / '源码'))


class Test短对话与数字清洗(unittest.TestCase):

    def test_中英文短对话保留_导航碎片删除(self):
        from 内容清洗 import 清洗
        raw = '“滚！”\n“是他！”\n"No!"\n"Wait."\n好。\n首页\n目录\n返回\n123'
        out, stats = 清洗(raw)
        self.assertIn('“滚！”', out)
        self.assertIn('“是他！”', out)
        self.assertIn('"No!"', out)
        self.assertIn('"Wait."', out)
        self.assertIn('好。', out)
        for 碎片 in ('首页', '目录', '返回', '123'):
            self.assertNotIn(碎片, out, f'纯导航碎片 {碎片} 应删除')
        self.assertEqual(stats['原始行数'], 9)

    def test_年份金额保留_编码残渣清除(self):
        from 内容清洗 import 清洗
        raw = ('故事发生在1984年，到了2024与2026年仍在续写，奖金是10000元整。 '
               '这里残留 x6700;x65b0; 乱码，另有未解码码点 65294 夹在句中。')
        out, _ = 清洗(raw)
        for 正常数字 in ('1984', '2024', '2026', '10000'):
            self.assertIn(正常数字, out, f'正常数字 {正常数字} 不得被删')
        self.assertNotIn('x6700', out)
        self.assertNotIn('x65b0', out)
        self.assertNotIn('65294', out)

    def test_向后兼容两参数调用与统计键完整(self):
        from 内容清洗 import 清洗
        原有键 = {'关键词行', '推广行', '过短行', '符号行', '广告行', '附言行',
                  '标题残片', '水印', '原始行数', '引号修正', '截断行'}
        raw = ('第一段完整的中文叙事内容，句子通顺自然，没有任何问题。\n'
               '一秒记住本站最新域名\n'
               '第二段完整的中文叙事内容，人物与情节都正常推进。')
        t1, s1 = 清洗(raw)
        t2, s2 = 清洗(raw, None)
        self.assertEqual(t1, t2)
        self.assertEqual(s1, s2)
        self.assertTrue(原有键.issubset(s1.keys()), f'缺既有统计键: {原有键 - s1.keys()}')
        for k in 原有键:
            self.assertIs(type(s1[k]), int, f'{k} 必须保持 int 数值类型')
        self.assertIn('语种', s1)


class Test英文模式清洗(unittest.TestCase):

    def test_英文含URL正文保留_纯推广URL删除(self):
        from 内容清洗 import 清洗
        raw = ('She found the archived manuscript at https://fictional-demo.example/archive '
               'and read every page carefully before leaving.\n'
               'https://fictional-demo.example\n'
               'Visit https://fictional-demo.example now')
        out, stats = 清洗(raw)
        self.assertIn('She found the archived manuscript at', out)
        self.assertIn('and read every page carefully before leaving.', out)
        self.assertNotIn('fictional-demo.example', out, 'URL 本身应剥离或整行删除')
        self.assertEqual(stats['推广行'], 2)

    def test_英文短行合并加单空格_句末另起段(self):
        from 内容清洗 import 清洗
        raw = ('She walked down the narrow street toward the river\n'
               'and watched the boats drift past.\n'
               'Then she left.\n'
               'Nobody saw her go.')
        out, _ = 清洗(raw)
        self.assertIn('toward the river and watched the boats drift past.', out,
                      '英文未完半句续接时中间必须是单个空格')
        self.assertNotIn('riverand', out)
        self.assertIn('drift past.\n\nThen she left.', out,
                      '以 . 结尾的完整句之后的短行应另起一段')
        self.assertIn('Then she left.\n\nNobody saw her go.', out)

    def test_英文标点保真与实体解码(self):
        from 内容清洗 import 清洗
        raw = ("She said don&rsquo;t worry about the caf&eacute; menu...\n"
               'Wait a moment, are you serious!?\n'
               'Really?! What a na&iuml;ve thought — truly.\n'
               "He paused... and whispered 'stay' softly.")
        out, _ = 清洗(raw)
        self.assertIn("don't", out)
        self.assertIn('café', out)
        self.assertIn('naïve', out)
        self.assertIn('...', out, '英文省略号 ... 应受保护')
        self.assertIn('serious!?', out)
        self.assertIn('Really?!', out)
        self.assertNotIn('！', out)
        self.assertNotIn('？', out)
        self.assertIn("'stay'", out)

    def test_英文copyright叙事保留_页脚删除(self):
        from 内容清洗 import 清洗
        raw = ('The author discussed copyright law with her editor for hours.\n'
               'Copyright © 2026 Demo Press. All rights reserved.\n'
               'She closed the contract folder and smiled with quiet relief.')
        out, _ = 清洗(raw)
        self.assertIn('discussed copyright law', out)
        self.assertIn('smiled with quiet relief.', out)
        self.assertNotIn('Demo Press', out)
        self.assertNotIn('All rights reserved', out)

    def test_显式指定英文语种参数(self):
        from 内容清洗 import 清洗
        out, stats = 清洗('"No!"\nIt costs $25 for the ticket, right?!', 语种='en')
        self.assertIn('"No!"', out)
        self.assertIn('$25', out)
        self.assertIn('right?!', out)
        self.assertEqual(stats['语种'], 'en')


class Test跨章高频噪声剥离(unittest.TestCase):

    _中文正文句 = (
        '清晨的薄雾还笼罩着山谷，远处的钟声隐隐约约传来',
        '午后的骤雨突然敲打窗棂，屋檐下水珠连成细线',
        '黄昏时分晚霞烧红了半边天，归巢的飞鸟掠过屋顶',
        '深夜里寒风穿过长长的街巷，吹得招牌吱呀作响',
        '初春的溪流解冻后潺潺流淌，岸边的柳枝抽出嫩芽',
        '盛夏的蝉鸣在茂密树林里此起彼伏，空气闷热潮湿',
        '秋风吹落满地的金黄树叶，铺满了门前那条小路',
        '冬雪覆盖了寂静的村庄，屋顶积起厚厚一层白雪',
        '雨后初晴的天空挂着淡淡彩虹，泥土气息格外清新',
        '黄昏集市上人来人往十分热闹，小贩的叫卖声不断',
    )

    _英文正文句 = [
        'Morning mist drifted slowly across the quiet harbor before sunrise.',
        'Heavy rain hammered against the tin roof throughout the afternoon.',
        'Golden sunlight spilled over the wooden bridge at dusk.',
        'Cold wind rattled the shutters of the empty seaside cottage.',
        'A narrow trail wound between the pine trees and the creek.',
        'Warm lantern light glowed in the window of the old bakery.',
        'Autumn leaves gathered along the cobblestones after the storm.',
        'Snow muffled every footstep on the road to the northern village.',
    ]

    def test_噪声指纹数字归一化(self):
        from 内容清洗 import _规范化噪声指纹
        a = _规范化噪声指纹('【虚构书阁】第1章 请收藏')
        b = _规范化噪声指纹('【虚构书阁】第999章 请收藏')
        c = _规范化噪声指纹('【虚构书阁】第1回 请收藏')
        self.assertTrue(a)
        self.assertEqual(a, b, '仅数字不同的模板段必须得到同一指纹')
        self.assertNotEqual(a, c)
        self.assertEqual(_规范化噪声指纹(''), '')

    def test_中文10章动态首尾广告剥离_短对白零误删(self):
        from 内容清洗 import 检测跨章高频噪声, 跨章去噪
        章列表 = []
        for i in range(10):
            章列表.append(
                f"虚构书阁同步第{i + 1}章，请收藏最新地址\n\n"
                f"{self._中文正文句[i]}，林舟沿着河岸慢慢走回住处。\n\n"
                "“嗯。”\n\n"
                "【虚构书阁】本站小说最新更新尽在虚构书阁")

        检测 = 检测跨章高频噪声(章列表)
        self.assertEqual(检测['有效章数'], 10)
        self.assertEqual(len(检测['模板表']), 2)

        # 支持 dict 形态 (content / 正文 字段)
        检测d = 检测跨章高频噪声([{'content': c} for c in 章列表])
        检测正 = 检测跨章高频噪声([{'正文': c} for c in 章列表])
        self.assertEqual(len(检测d['模板表']), 2)
        self.assertEqual(len(检测正['模板表']), 2)

        出, 账单 = 跨章去噪(章列表)
        self.assertEqual(len(出), 10)
        self.assertEqual(账单['有效章数'], 10)
        self.assertEqual(账单['命中模板数'], 2)
        self.assertEqual(账单['累计剥离段数'], 20, '每章首段+尾段各剥 1 段, 共 20 段')
        self.assertEqual(len(账单['模板明细']), 2)
        self.assertEqual({d['位置'] for d in 账单['模板明细']}, {'首段', '尾段'})
        for d in 账单['模板明细']:
            self.assertEqual(d['命中章数'], 10)
            self.assertEqual(d['命中率'], 1.0)
            self.assertTrue(d['样例'])

        for i, cleaned in enumerate(出):
            self.assertIn(self._中文正文句[i], cleaned)
            self.assertIn('“嗯。”', cleaned, '高频正常短对白绝不得被跨章去噪误删')
            self.assertNotIn('虚构书阁', cleaned, '首尾站名广告应全部剥离')
            self.assertNotIn('请收藏', cleaned)

    def test_英文8章尾注自动剥离_保留正文与对话(self):
        from 内容清洗 import 跨章去噪
        尾注 = 'Read latest updates at fictional-demo.example only.'
        章列表 = [
            f"{self._英文正文句[i]}\n\n"
            f'"We should leave before dark," Mara said.\n\n'
            f"{尾注}"
            for i in range(8)
        ]
        出, 账单 = 跨章去噪(章列表)
        self.assertEqual(账单['有效章数'], 8)
        self.assertEqual(账单['命中模板数'], 1)
        self.assertEqual(账单['累计剥离段数'], 8)
        self.assertEqual(账单['模板明细'][0]['位置'], '尾段')
        self.assertEqual(账单['模板明细'][0]['命中章数'], 8)
        for i, cleaned in enumerate(出):
            self.assertIn(self._英文正文句[i], cleaned)
            self.assertIn('We should leave before dark', cleaned,
                          '高频英文对白受对话护栏保护, 不得误删')
            self.assertNotIn('Read latest updates', cleaned)
            self.assertNotIn('fictional-demo.example', cleaned)

    def test_不足最小章数安全跳过零改动(self):
        from 内容清洗 import 检测跨章高频噪声, 跨章去噪
        尾 = '【虚构书阁】本站小说最新更新尽在虚构书阁'
        章4 = [f"{self._中文正文句[i]}\n\n{尾}" for i in range(4)]
        检测 = 检测跨章高频噪声(章4)
        self.assertEqual(检测, {'模板表': {}, '有效章数': 4})
        # 空白章不计入有效章数
        检测混 = 检测跨章高频噪声(章4 + ['', '   '])
        self.assertEqual(检测混['有效章数'], 4)
        self.assertEqual(检测混['模板表'], {})

        出, 账单 = 跨章去噪(章4)
        self.assertEqual(出, 章4, '章数不足时必须零改动原样返回')
        self.assertEqual(账单['有效章数'], 4)
        self.assertEqual(账单['命中模板数'], 0)
        self.assertEqual(账单['累计剥离段数'], 0)
        self.assertEqual(账单['模板明细'], [])


if __name__ == '__main__':
    unittest.main(verbosity=2)
