# -*- coding: utf-8 -*-
"""Phase 3 桌面级 FastAPI 管理路由、事件总线与浏览器扩展 DOM 协议离线测试"""
import asyncio
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

_根 = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_根 / '源码'))

from fastapi.testclient import TestClient  # noqa: E402
from 远控 import 服务 as srv  # noqa: E402
from 远控 import 配置 as cfg_mod  # noqa: E402
from 远控 import 插件接口 as ext_mod  # noqa: E402
from 远控.事件总线 import 事件总线  # noqa: E402


class Test桌面管理API与事件流(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='shijuan_p3_')
        self.base = Path(self.tmp.name)
        self.out_dir = self.base / '抓取结果'
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.state_dir = self.base / 'state'
        (self.state_dir / '数据').mkdir(parents=True, exist_ok=True)

        self._old_cfg = cfg_mod._CONFIG
        cfg_mod._CONFIG = {
            '启用': True, '端口': 8760, '绑定': '127.0.0.1',
            'token': 'test_phase3_token_1234', '外链前缀': '', '推送': {},
        }
        self._old_env_wl = os.environ.get('NC_EXT_WHITELIST')
        self._old_env_ck = os.environ.get('NC_EXT_COOKIES')
        os.environ['NC_EXT_WHITELIST'] = str(self.base / 'wl.json')
        os.environ['NC_EXT_COOKIES'] = str(self.base / 'ck.json')
        ext_mod.清空DOM缓存()

        self.headers = {'Authorization': 'Bearer test_phase3_token_1234'}
        self.client = TestClient(srv.app)

    def tearDown(self):
        cfg_mod._CONFIG = self._old_cfg
        if self._old_env_wl is None:
            os.environ.pop('NC_EXT_WHITELIST', None)
        else:
            os.environ['NC_EXT_WHITELIST'] = self._old_env_wl
        if self._old_env_ck is None:
            os.environ.pop('NC_EXT_COOKIES', None)
        else:
            os.environ['NC_EXT_COOKIES'] = self._old_env_ck
        ext_mod.清空DOM缓存()
        self.tmp.cleanup()

    def test_管理接口未鉴权返回401(self):
        for path in ('/api/v1/admin/overview', '/api/v1/admin/rules',
                     '/api/v1/admin/sites', '/api/v1/admin/settings',
                     '/api/v1/admin/deadbooks', '/api/v1/admin/history'):
            r = self.client.get(path)
            self.assertEqual(r.status_code, 401, f'{path} 未拦截无 token 请求')

    def test_系统总览与双语主题偏好读写(self):
        import 界面偏好 as pref
        with mock.patch('远控.管理路由.get_default_output_dir', return_value=str(self.out_dir)), \
                mock.patch('远控.管理路由.get_state_root', return_value=str(self.state_dir)), \
                mock.patch('远控.服务.get_default_output_dir', return_value=str(self.out_dir)), \
                mock.patch.object(pref, '_路径', return_value=str(self.state_dir / '数据' / '界面偏好.json')):
            pref.清空缓存()
            r0 = self.client.get('/api/v1/admin/overview', headers=self.headers)
            self.assertEqual(r0.status_code, 200)
            body0 = r0.json()
            self.assertIn('版本', body0)
            self.assertEqual(body0['偏好']['语言'], 'zh-CN')

            # 切换英文与浅色主题
            r1 = self.client.put(
                '/api/v1/admin/settings',
                json={'偏好': {'语言': 'en-US', '主题': 'light', '动效': True, '默认线程': 8}},
                headers=self.headers,
            )
            self.assertEqual(r1.status_code, 200)
            self.assertEqual(r1.json()['偏好']['语言'], 'en-US')
            self.assertEqual(r1.json()['偏好']['主题'], 'light')
            self.assertEqual(r1.json()['偏好']['默认线程'], 8)

            # 非法语言被 400 拒绝
            r_bad = self.client.put(
                '/api/v1/admin/settings',
                json={'偏好': {'语言': 'xx-YY'}},
                headers=self.headers,
            )
            self.assertEqual(r_bad.status_code, 400)
            pref.清空缓存()

    def test_净化规则CRUD与Legado导入及实时diff预览(self):
        rules_file = self.state_dir / '数据' / '净化规则.json'
        with mock.patch('净化规则.取规则文件路径', return_value=rules_file):
            # 初始为空
            r0 = self.client.get('/api/v1/admin/rules', headers=self.headers)
            self.assertEqual(r0.status_code, 200)
            self.assertEqual(r0.json()['规则'], [])

            # 导入 Legado 规则并合并落盘
            legado = [{'name': '去虚构站标', 'pattern': r'\[虚构标\]', 'replacement': '', 'isRegex': True, 'isEnabled': True}]
            r_imp = self.client.post(
                '/api/v1/admin/rules/import-legado',
                json={'data': legado, 'merge': True},
                headers=self.headers,
            )
            self.assertEqual(r_imp.status_code, 200)
            self.assertEqual(r_imp.json()['总规则数'], 1)

            # 实时预览 diff
            r_prev = self.client.post(
                '/api/v1/admin/rules/preview',
                json={'text': '第一段[虚构标]正文。'},
                headers=self.headers,
            )
            self.assertEqual(r_prev.status_code, 200)
            pv = r_prev.json()
            self.assertTrue(pv['有变化'])
            self.assertEqual(pv['净化后'], '第一段正文。')
            self.assertIn('-第一段[虚构标]正文。', pv['unified_diff'])

    def test_随书质检报告读取与单本无损重洗(self):
        from 质检报告生成 import 构建质检结构化数据, 写入质检报告
        txt_path = self.out_dir / '雾港行.txt'
        txt_path.write_text('雾港行\n\n## 第1章\n\n灯火微明，船只缓缓靠岸，带有临时水印ZZ。\n', encoding='utf-8')
        book_id = hashlib.md5(os.path.abspath(str(txt_path)).encode('utf-8')).hexdigest()[:12]

        data = 构建质检结构化数据(质检记录=[], 总章节数=1, 书名='雾港行')
        写入质检报告(str(txt_path), data)

        with mock.patch('远控.服务.get_default_output_dir', return_value=str(self.out_dir)):
            r_qc = self.client.get(f'/api/v1/admin/books/{book_id}/qc', headers=self.headers)
            self.assertEqual(r_qc.status_code, 200)
            self.assertTrue(r_qc.json()['exists'])
            self.assertEqual(r_qc.json()['format'], 'v2')
            self.assertEqual(r_qc.json()['report']['元信息']['书名'], '雾港行')

            r_md = self.client.get(f'/api/v1/admin/books/{book_id}/qc/markdown', headers=self.headers)
            self.assertEqual(r_md.status_code, 200)
            self.assertIn('拾卷质检汇总报告', r_md.text)

            r_rw = self.client.post(
                f'/api/v1/admin/books/{book_id}/rewash',
                json={
                    'rules': [{'名称': '清ZZ', '模式': '，带有临时水印ZZ', '替换': '', '是正则': False, '启用': True}],
                    'use_cross_denoise': False,
                },
                headers=self.headers,
            )
            self.assertEqual(r_rw.status_code, 200)
            self.assertNotIn('临时水印ZZ', txt_path.read_text(encoding='utf-8'))

    def test_站点配置增删查接口(self):
        cfg_file = self.base / '站点配置.json'
        with mock.patch('远控.管理路由._用户站点配置路径', return_value=cfg_file), \
                mock.patch('sites_config.reload_runtime_config', return_value=None):
            r1 = self.client.post(
                '/api/v1/admin/sites',
                json={'domain': 'demo.example', 'content_selector': '#chapter-body'},
                headers=self.headers,
            )
            self.assertEqual(r1.status_code, 200)
            r2 = self.client.get('/api/v1/admin/sites', headers=self.headers)
            self.assertEqual(r2.json()['总数'], 1)
            self.assertEqual(r2.json()['站点'][0]['domain'], 'demo.example')

            r3 = self.client.delete('/api/v1/admin/sites/demo.example', headers=self.headers)
            self.assertEqual(r3.status_code, 200)
            self.assertEqual(self.client.get('/api/v1/admin/sites', headers=self.headers).json()['总数'], 0)

    def test_浏览器扩展DOM推送护栏与实时抽取预览(self):
        # 1. 未加白名单 → 403 (TestClient client.host 为 'testclient', 需 mock _要求本机)
        html_en = (
            '<html><body><nav><a href="/">Home</a></nav>'
            '<div id="chapter-body">'
            '<p>The lantern glowed softly over the quiet pier as rain fell into the dark river.</p>'
            '<p>"Do you think they will arrive before midnight?" Mara asked, tightening her scarf.</p>'
            '<p>No one answered, and the distant foghorn echoed across the harbor waters once more.</p>'
            '</div></body></html>'
        )
        with mock.patch.object(ext_mod, '_要求本机', return_value=None), \
                mock.patch('sites_config.validate_public_url', return_value=None):
            r_deny = self.client.post(
                '/api/v1/ext/dom',
                json={'url': 'https://novel.example/ch/1', 'html': html_en, 'kind': 'chapter'},
                headers=self.headers,
            )
            self.assertEqual(r_deny.status_code, 403)

            # 2. 加入白名单后推送成功并实时返回抽取预览
            self.client.post('/api/v1/ext/whitelist', json={'domains': ['novel.example']}, headers=self.headers)
            r_ok = self.client.post(
                '/api/v1/ext/dom',
                json={'url': 'https://novel.example/ch/1', 'html': html_en, 'kind': 'chapter', 'title': 'Ch 1'},
                headers=self.headers,
            )
            self.assertEqual(r_ok.status_code, 200)
            body = r_ok.json()
            self.assertTrue(body['ok'])
            self.assertEqual(body['extract_meta']['语种'], 'en')
            self.assertIn('The lantern glowed softly', body['preview'])

            # 3. 缓存可取回且 recent 列表可见
            cached = ext_mod.取缓存DOM('https://novel.example/ch/1')
            self.assertIsNotNone(cached)
            self.assertEqual(cached['title'], 'Ch 1')
            r_rec = self.client.get('/api/v1/ext/dom/recent', headers=self.headers)
            self.assertEqual(r_rec.status_code, 200)
            self.assertEqual(r_rec.json()['总数'], 1)

    def test_事件总线跨线程发布与背压退订(self):
        bus = 事件总线(队列上限=8)

        async def _跑():
            sid, q = bus.订阅()
            self.assertEqual(bus.订阅数(), 1)
            for i in range(12):
                bus.发布('tick', {'i': i})
            await asyncio.sleep(0.02)
            # 队列满 8 条自动丢弃最旧, 保留最新
            items = []
            while not q.empty():
                items.append(q.get_nowait())
            self.assertEqual(len(items), 8)
            self.assertEqual(items[-1]['data']['i'], 11)
            bus.退订(sid)
            self.assertEqual(bus.订阅数(), 0)

        asyncio.run(_跑())


if __name__ == '__main__':
    unittest.main()
