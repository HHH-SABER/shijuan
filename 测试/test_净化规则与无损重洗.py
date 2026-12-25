# -*- coding: utf-8 -*-
"""Phase 1 T1.6 可配置净化规则与原始快照无损重洗离线测试 (源码/净化规则.py)"""
import os
from pathlib import Path
import sys
import tempfile
import unittest

_根 = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_根 / '源码'))

import 净化规则 as PR  # noqa: E402


class Test净化规则与无损重洗(unittest.TestCase):

    def test_导入Legado规则格式与原子持久化往返(self):
        legado_json = [
            {
                'name': '去虚构水印',
                'group': '测试组',
                'pattern': r'【虚构广告\d+】',
                'replacement': '',
                'isRegex': True,
                'isEnabled': True,
                'scope': 'demo.example,雾港',
                'scopeTitle': True,
                'order': 10,
            },
            {
                'name': '禁用规则',
                'pattern': '不应被删',
                'replacement': '',
                'isRegex': False,
                'isEnabled': False,
                'order': 20,
            },
        ]
        规则 = PR.导入Legado规则(legado_json)
        self.assertEqual(len(规则), 2)
        self.assertEqual(规则[0]['名称'], '去虚构水印')
        self.assertTrue(规则[0]['应用到标题'])

        with tempfile.TemporaryDirectory(prefix='shijuan_pr_') as d:
            p = Path(d) / 'rules.json'
            PR.保存净化规则(规则, 路径=p)
            self.assertTrue(p.is_file())
            self.assertEqual([x for x in os.listdir(d) if '.tmp.' in x], [])
            读回 = PR.加载净化规则(路径=p)
            self.assertEqual(len(读回), 2)
            self.assertEqual(读回[0]['模式'], r'【虚构广告\d+】')

    def test_作用域过滤与坏正则安全跳过(self):
        规则 = [
            {'id': 'r1', '名称': '域限定', '模式': 'DROP_ME', '替换': '', '是正则': False, '启用': True, '作用域': 'alpha.example'},
            {'id': 'r2', '名称': '坏正则', '模式': '[未闭合(', '替换': '', '是正则': True, '启用': True, '作用域': ''},
            {'id': 'r3', '名称': '全局替换', '模式': r'杂字\d+', '替换': '', '是正则': True, '启用': True, '作用域': ''},
        ]
        # 命中域 alpha.example
        后1, 命中1 = PR.应用净化规则('正文DROP_ME与杂字88结束。', 规则, 域名='alpha.example')
        self.assertEqual(后1, '正文与结束。')
        self.assertEqual([m['id'] for m in 命中1], ['r1', 'r3'])

        # 不命中域 beta.example → r1 不生效, r2 坏正则不崩, r3 正常生效
        后2, 命中2 = PR.应用净化规则('正文DROP_ME与杂字99结束。', 规则, 域名='beta.example')
        self.assertEqual(后2, '正文DROP_ME与结束。')
        self.assertEqual([m['id'] for m in 命中2], ['r3'])

    def test_实时差异预览unified_diff(self):
        规则 = [{'名称': '清标记', '模式': '★广告★', '替换': '', '是正则': False, '启用': True}]
        预览 = PR.预览净化差异('第一段正常。\n\n第二段★广告★正文。\n\n第三段。', 规则)
        self.assertTrue(预览['有变化'])
        self.assertGreater(预览['变更行数'], 0)
        self.assertIn('-第二段★广告★正文。', 预览['unified_diff'])
        self.assertIn('+第二段正文。', 预览['unified_diff'])
        self.assertEqual(预览['命中规则'][0]['次数'], 1)

    def test_原始快照无损重洗支持多次换规则反复重洗(self):
        with tempfile.TemporaryDirectory(prefix='shijuan_rewash_') as d:
            out_txt = Path(d) / '孤灯录.txt'
            out_txt.write_text('旧内容', encoding='utf-8')
            正文列表 = [
                '夜色微凉，他提着风灯走过青石拱桥，听见钟楼传来低沉回响。自定义杂音X。',
                '雨丝斜掠过码头旧木板，远航的货轮正缓缓熄灭舷侧红灯。自定义杂音X。',
                '书铺掌柜放下紫砂茶壶，从抽屉最深处取出一册泛黄手抄本。自定义杂音X。',
                '山谷清晨雾气未散，石阶旁野菊沾满露珠，山雀掠过松枝。自定义杂音X。',
                '炉火渐旺，铁匠抬手拭去额角汗珠，将烧红的铁胚浸入冷水。自定义杂音X。',
                '长街尽头的杂货铺挂起新灯笼，孩童追着纸风车一路跑过巷口。自定义杂音X。',
                '霜雪覆盖了北城箭楼，巡夜人裹紧披风，望向远方微亮的天际。自定义杂音X。',
            ]
            章节 = []
            for i, 正文 in enumerate(正文列表, 1):
                章节.append({
                    '序号': i,
                    '标题': f'第{i}章【站标】夜行',
                    'URL': f'https://alpha.example/ch/{i}',
                    '原文': f'虚构书阁第{i}章同步更新，请收藏最新地址。\n\n{正文}',
                })
            snap = PR.保存原始快照(str(out_txt), '孤灯录', 章节, 来源URL='https://alpha.example/book/1')
            self.assertTrue(snap.is_file())
            self.assertEqual(snap.name, '孤灯录.raw_snapshot.json.gz')

            # 第一次重洗: 清标题【站标】+ 正文自定义杂音 + 自动跨章剥离动态首段广告
            规则1 = [
                {'名称': '清标题标', '模式': '【站标】', '替换': '', '是正则': False, '启用': True, '应用到标题': True},
                {'名称': '清杂音', '模式': '自定义杂音X。', '替换': '', '是正则': False, '启用': True},
            ]
            res1 = PR.无损重洗成品(str(out_txt), 规则列表=规则1, 启用跨章去噪=True)
            self.assertEqual(res1['来源'], 'snapshot')
            self.assertEqual(res1['章节数'], 7)
            self.assertGreaterEqual(res1['规则命中总次数'], 14)
            self.assertEqual(res1['跨章去噪账单']['累计剥离段数'], 7)
            self.assertTrue(Path(res1['备份路径']).is_file())

            成品1 = out_txt.read_text(encoding='utf-8')
            self.assertIn('## 第1章夜行', 成品1)
            self.assertNotIn('【站标】', 成品1)
            self.assertNotIn('自定义杂音X', 成品1)
            self.assertNotIn('虚构书阁', 成品1)
            self.assertIn('霜雪覆盖了北城箭楼，巡夜人裹紧披风', 成品1)

            # 第二次换规则无损重洗 (原始快照未被破坏, 换规则保留自定义杂音、仅清站标)
            res2 = PR.无损重洗成品(str(out_txt), 规则列表=[规则1[0]], 启用跨章去噪=False)
            self.assertEqual(res2['来源'], 'snapshot')
            成品2 = out_txt.read_text(encoding='utf-8')
            self.assertIn('自定义杂音X', 成品2)

    def test_无快照时回退成品TXT照样可重洗(self):
        with tempfile.TemporaryDirectory(prefix='shijuan_rewash_txt_') as d:
            out_txt = Path(d) / '旧书.txt'
            out_txt.write_text(
                '旧书\n\n## 第1章\n\n这是很久以前抓的正文，里面有个旧水印TOKEN。\n',
                encoding='utf-8',
            )
            规则 = [{'名称': '清旧水印', '模式': '旧水印TOKEN', '替换': '', '是正则': False, '启用': True}]
            res = PR.无损重洗成品(str(out_txt), 规则列表=规则, 启用跨章去噪=False)
            self.assertEqual(res['来源'], 'txt')
            新文 = out_txt.read_text(encoding='utf-8')
            self.assertNotIn('旧水印TOKEN', 新文)
            self.assertIn('这是很久以前抓的正文', 新文)


if __name__ == '__main__':
    unittest.main()
