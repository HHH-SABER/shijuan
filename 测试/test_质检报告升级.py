# -*- coding: utf-8 -*-
"""Phase 2 随书质检报告全面重构离线测试 (源码/质检报告生成.py)"""
import json
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest

_根 = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_根 / '源码'))

import 质检报告生成 as QR  # noqa: E402
from 内容质检器 import 质检报告  # noqa: E402


class Test质检报告升级(unittest.TestCase):

    def test_计算报告路径去掉双txt后缀(self):
        with tempfile.TemporaryDirectory(prefix='shijuan_qr_') as d:
            md1, js1 = QR.计算报告路径(os.path.join(d, '长夜听雨.txt'))
            self.assertEqual(md1.name, '长夜听雨.质检报告.md')
            self.assertEqual(js1.name, '长夜听雨.质检报告.json')

            md2, js2 = QR.计算报告路径(os.path.join(d, 'Lantern.TXT'))
            self.assertEqual(md2.name, 'Lantern.质检报告.md')
            self.assertEqual(js2.name, 'Lantern.质检报告.json')

            md3, js3 = QR.计算报告路径(os.path.join(d, '无后缀名'))
            self.assertEqual(md3.name, '无后缀名.质检报告.md')
            self.assertEqual(js3.name, '无后缀名.质检报告.json')

    def test_计算综合评级边界ABCD(self):
        self.assertEqual(QR.计算综合评级(92.0, 0.98, 0.0, 0.01), 'A')
        self.assertEqual(QR.计算综合评级(80.0, 0.90, 0.03, 0.05), 'B')
        self.assertEqual(QR.计算综合评级(65.0, 0.70, 0.15, 0.20), 'C')
        self.assertEqual(QR.计算综合评级(45.0, 0.40, 0.35, 0.50), 'D')

    def test_硬失败与软警告彻底分离且超过20条全量保留(self):
        记录 = []
        # 5 章正常
        for i in range(1, 6):
            r = 质检报告(章节=f'第{i}章', 得分=95.0, 有效=True, 统计={'净字符数': 2000})
            r.章序号 = i
            r.章节URL = f'https://fictional.example/ch/{i}'
            记录.append(r)
        # 30 章硬失败 (第 28 条带 LLM 建议, 验证不再截断于 20 条!)
        for j in range(1, 31):
            idx = 5 + j
            r = 质检报告(
                章节=f'第{idx}章 失落', 得分=12.0, 有效=False,
                统计={'净字符数': 0}, 原因=['乱码率60%>30%'],
                LLM建议='LLM 复核: 判为「乱码」' if j == 28 else '',
            )
            r.章序号 = idx
            r.章节URL = f'https://fictional.example/ch/{idx}'
            r.已置空 = True
            记录.append(r)
        # 2 章软警告 (保留正文)
        r_soft1 = 质检报告(
            章节='第36章 过渡', 得分=55.0, 有效=False,
            统计={'净字符数': 320}, 原因=['长度不足(320字)'],
        )
        r_soft1.章序号 = 36
        r_soft1.章节URL = 'https://fictional.example/ch/36'
        r_soft1.已置空 = False
        r_soft2 = 质检报告(
            章节='第37章 正常但多删行', 得分=88.0, 有效=True,
            统计={'净字符数': 1800}, 疑似过度清洗='疑似过度清洗: 删除 12/30 行 (40% > 30%)',
        )
        r_soft2.章序号 = 37
        r_soft2.章节URL = 'https://fictional.example/ch/37'
        记录.extend([r_soft1, r_soft2])

        数据 = QR.构建质检结构化数据(
            质检记录=记录, 总章节数=37, 失败章节号=list(range(6, 36)),
            书名='雾港笔记', 来源URL='https://fictional.example/book/1',
        )
        self.assertEqual(数据['概览']['通过数'], 6)  # 5 + r_soft2 (只告警不扣分)
        self.assertEqual(数据['概览']['硬失败数'], 30)
        self.assertEqual(数据['概览']['软警告数'], 2)
        self.assertEqual(len(数据['硬失败章节']), 30)
        self.assertEqual(数据['硬失败章节'][27]['LLM建议'], 'LLM 复核: 判为「乱码」')
        self.assertEqual(数据['硬失败章节'][27]['URL'], 'https://fictional.example/ch/33')

        md = QR.渲染质检Markdown(数据)
        self.assertIn('第33章 失落', md)
        self.assertIn('LLM 复核: 判为「乱码」', md)
        self.assertIn('https://fictional.example/ch/33', md)
        self.assertIn('第36章 过渡', md)
        self.assertIn('疑似过度清洗', md)

    def test_清洗统计重复章截断行与跨章去噪账单全落盘(self):
        r1 = 质检报告(
            章节='第1章', 得分=90.0, 有效=True,
            统计={'净字符数': 1500},
            清洗统计={'关键词行': 2, '推广行': 1, '水印': 3, '截断行': 2, '原始行数': 30},
        )
        r1.章序号 = 1
        数据 = QR.构建质检结构化数据(
            质检记录=[r1], 总章节数=8, 书名='孤灯记',
            重复章清单=[(4, '第4章 雷同', 3, '第3章 原文', 1800)],
            跨章去噪账单={
                '有效章数': 8, '命中模板数': 1, '累计剥离段数': 8,
                '模板明细': [{'样例': '虚构书阁同步更新，请收藏最新地址', '命中章数': 8, '命中率': 1.0, '位置': '尾段'}],
            },
            一致性问题=['「第 N 章」断号 1 处: 缺 [6]'],
            反爬统计={'rate_limit': 2}, 引擎统计={'curl_cffi': 8}, 最大退避秒=12.0,
        )
        self.assertEqual(数据['概览']['重复章数'], 1)
        self.assertEqual(数据['概览']['截断章数'], 1)
        self.assertEqual(数据['清洗账单']['单章汇总']['水印'], 3)
        self.assertEqual(数据['清洗账单']['跨章去噪']['累计剥离段数'], 8)
        self.assertTrue(any('重复章' in s for s in 数据['修复建议']))
        self.assertTrue(any('截断行' in s for s in 数据['修复建议']))
        self.assertTrue(any('一致性' in s for s in 数据['修复建议']))

        md = QR.渲染质检Markdown(数据)
        self.assertIn('虚构书阁同步更新，请收藏最新地址', md)
        self.assertIn('第4章 雷同', md)
        self.assertIn('疑似截断', md)
        self.assertIn('「第 N 章」断号 1 处', md)
        self.assertIn('curl_cffi×8', md)

    def test_超过50条硬失败折叠但数据零丢失(self):
        记录 = []
        for i in range(1, 56):
            r = 质检报告(章节=f'第{i}章 失败', 得分=0.0, 有效=False,
                     统计={'净字符数': 0}, 原因=['正文为空'])
            r.章序号 = i
            r.已置空 = True
            记录.append(r)
        数据 = QR.构建质检结构化数据(质检记录=记录, 总章节数=55, 书名='长错书')
        md = QR.渲染质检Markdown(数据)
        self.assertIn('<details>', md)
        self.assertIn('展开其余 5 条硬失败章节', md)
        self.assertIn('第55章 失败', md)
        self.assertEqual(len(数据['硬失败章节']), 55)

    def test_英文书目自动渲染英文Markdown模板(self):
        r = 质检报告(章节='Chapter 1: Harbor', 得分=94.0, 有效=True,
                 统计={'净字符数': 2600}, 语种='en')
        r.章序号 = 1
        r.章节URL = 'https://fictional.example/en/1'
        数据 = QR.构建质检结构化数据(
            质检记录=[r], 总章节数=1, 书名='The Glass Harbor',
            来源URL='https://fictional.example/en',
        )
        self.assertEqual(数据['元信息']['语种'], 'en')
        md = QR.渲染质检Markdown(数据, 报告语言='auto')
        self.assertIn('# Quality Audit Report · The Glass Harbor', md)
        self.assertIn('🟢 A (Excellent)', md)
        self.assertIn('## Next-Step Recommendations' if False else 'Next-Step Recommendations', md)

    def test_原子写双产物可解析且无tmp残留(self):
        with tempfile.TemporaryDirectory(prefix='shijuan_qr_io_') as d:
            out_txt = os.path.join(d, '青石街.txt')
            Path(out_txt).write_text('## 第1章\n\n正文。\n', encoding='utf-8')
            数据 = QR.构建质检结构化数据(质检记录=[], 总章节数=1, 书名='青石街')
            md_p, js_p = QR.写入质检报告(out_txt, 数据)
            self.assertTrue(md_p.is_file())
            self.assertTrue(js_p.is_file())
            载入 = json.loads(js_p.read_text(encoding='utf-8'))
            self.assertEqual(载入['版本'], 2)
            self.assertEqual(载入['元信息']['书名'], '青石街')
            # 无残留 tmp 文件
            残留 = [x for x in os.listdir(d) if '.tmp.' in x]
            self.assertEqual(残留, [])
            # 幂等覆写
            md_p2, js_p2 = QR.写入质检报告(out_txt, 数据)
            self.assertEqual(md_p2, md_p)
            self.assertEqual(js_p2, js_p)

    def test_兼容旧版简陋质检报告对象不抛异常(self):
        旧对象 = types.SimpleNamespace(
            章节='第1章', 得分=82.0, 有效=True, 统计={'净字符数': 900}, 原因=[]
        )
        数据 = QR.构建质检结构化数据(质检记录=[旧对象], 总章节数=1, 书名='旧对象测试')
        self.assertEqual(数据['概览']['通过数'], 1)
        self.assertEqual(数据['概览']['平均得分'], 82.0)

    def test_无记录空书与失败章号兜底(self):
        数据 = QR.构建质检结构化数据(质检记录=[], 总章节数=3, 失败章节号=[2, 3], 书名='空书')
        self.assertEqual(数据['概览']['硬失败数'], 2)
        self.assertEqual([x['序号'] for x in 数据['硬失败章节']], [2, 3])
        self.assertEqual(数据['概览']['综合评级'], 'D')


if __name__ == '__main__':
    unittest.main()
