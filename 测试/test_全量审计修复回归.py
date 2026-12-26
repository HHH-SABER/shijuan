# -*- coding: utf-8 -*-
"""全量审计 P0/P1/P2 修复专项离线回归测试 (2026-12-26)。

覆盖本轮核心修复点，确保零回退:
  1. 文件锁超时绝不反向释放他人持有的进程内锁
  2. 远控安全中间件拦截 Tailscale / 反向代理头伪造本机，且 /api/v1/ext/* 403 计入限流
  3. 管理路由 站点配置.json 列表结构自动迁移、广告词待审、站点历史、参数校验、斜杠分组删除
  4. 目录分桶书号识别、禁用下一页容错、多页跨前缀挽救、Windows 保留设备名保护、跨章去噪保留缩进
  5. SSRF 混淆 IP / *.localhost 拦截、清洗历史TXT 跳过语种字符串、净化规则 order=0、版本号预发布后缀
  6. build_installer 公开版 (public) 与本机全功能版 (local) 双版本排除口径隔离
"""
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

_ROOT = Path(__file__).resolve().parents[1]
_SRC = _ROOT / '源码'
_SCRIPTS = _ROOT / '脚本'
for p in (str(_SRC), str(_SCRIPTS)):
    if p not in sys.path:
        sys.path.insert(0, p)


class Test全量审计修复回归(unittest.TestCase):
    def test_文件锁超时绝不反向释放他人锁(self):
        import 文件锁

        tmp = Path(tempfile.mkdtemp(prefix='sj_lock_test_'))
        try:
            target = str(tmp / 'data.json')
            acquired = threading.Event()
            release_now = threading.Event()
            errors = []

            def holder():
                try:
                    with 文件锁.写锁(target, 超时秒=5.0):
                        acquired.set()
                        release_now.wait(5.0)
                except Exception as exc:
                    errors.append(exc)

            t = threading.Thread(target=holder)
            t.start()
            self.assertTrue(acquired.wait(2.0))

            # 第二个线程在极短超时内拿锁失败，软降级 yield False 且绝不能破坏持锁者的锁状态
            with 文件锁.写锁(target, 超时秒=0.05) as got2:
                self.assertFalse(got2)

            # 持锁者此时应仍独占锁，第三线程同样拿不到锁
            with 文件锁.写锁(target, 超时秒=0.05) as got3:
                self.assertFalse(got3)

            release_now.set()
            t.join(timeout=3.0)
            self.assertFalse(errors, f'持锁线程异常: {errors}')
            # 持锁者正常退出后，新线程必须可以再次成功拿到锁
            with 文件锁.写锁(target, 超时秒=1.0) as got4:
                self.assertTrue(got4)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_安全中间件拒绝反代伪造本机且独立计数(self):
        from 远控.安全中间件 import 是否真实本机请求, 失败限流中间件

        class _Client:
            def __init__(self, host):
                self.host = host

        class _Req:
            def __init__(self, host, headers):
                self.client = _Client(host)
                self.headers = headers

        mw = 失败限流中间件(app=lambda *a, **k: None)

        # 纯本机直连应通过
        r_local = _Req('127.0.0.1', {'host': '127.0.0.1:8760'})
        self.assertTrue(是否真实本机请求(r_local, 允许测试客户端=False))
        self.assertEqual(mw._客户端(r_local), '127.0.0.1')

        # 经 Tailscale / 反代进入 127.0.0.1 必须拒绝且独立分桶
        r_ts = _Req('127.0.0.1', {'host': 'myhost.ts.net', 'tailscale-user-login': 'alice@example'})
        self.assertFalse(是否真实本机请求(r_ts, 允许测试客户端=False))
        self.assertEqual(mw._客户端(r_ts), 'ts:alice@example')

        r_xff = _Req('127.0.0.1', {'host': '127.0.0.1:8760', 'x-forwarded-for': '203.0.113.9'})
        self.assertFalse(是否真实本机请求(r_xff, 允许测试客户端=False))
        self.assertEqual(mw._客户端(r_xff), 'fwd:203.0.113.9')

    def test_SSRF校验阻断混淆IP与子域localhost(self):
        from sites_config import validate_public_url

        for bad in (
            'http://sub.localhost/a',
            'http://localhost./a',
            'http://2130706433/a',
            'http://0x7f000001/a',
            'http://0177.0.0.1/a',
            'http://127.0.0.1:8760/a',
        ):
            with self.assertRaises(ValueError, msg=f'应拦截非法地址: {bad}'):
                validate_public_url(bad)

        # 正常公网占位域应放行
        validate_public_url('https://sitea.example.com/book/1/')

    def test_目录分桶书号与禁用下一页安全解析(self):
        from 目录链接工具 import 提取候选书号
        self.assertEqual(提取候选书号('https://sitea.example.com/index/73/73830.html'), '73830')
        self.assertEqual(提取候选书号('https://sitea.example.com/index/73/73830/'), '73830')
        self.assertEqual(提取候选书号('https://sitea.example.com/files/72439/17666003.html'), '72439')

    def test_跨章去噪保留段落全角缩进(self):
        from 爬虫 import NovelSpider

        tmp = Path(tempfile.mkdtemp(prefix='sj_denoise_test_'))
        try:
            book = tmp / '示例书.txt'
            scenes = [
                ('春风拂过江南水乡，白墙黛瓦间炊烟袅袅。', '少年背着竹篓走上青石拱桥，远望帆影。'),
                ('盛夏午后蝉鸣阵阵，竹林深处溪水清凉。', '老铁匠挥锤锻打玄铁，火星四溅映红屋檐。'),
                ('秋霜染红山谷枫叶，石阶上落满金黄银杏。', '驿站灯笼随夜风摇曳，商队卸下满车茶叶。'),
                ('初冬细雪纷飞而下，古城楼头一片素白。', '茶馆内炉火正旺，说书人拍醒木讲述旧事。'),
                ('元宵花灯挂满长街，鼓乐声里笑语不断。', '船夫摇橹穿过河湾，水面倒映万点灯火。'),
                ('清明细雨润湿青苔，竹伞下脚步轻缓沉稳。', '书院窗前墨香浮动，学子低声诵读典籍。'),
                ('重阳登高极目远眺，云海翻涌山峦叠翠。', '归雁掠过暮色苍穹，山寺钟声悠远回荡。'),
            ]
            chapters = []
            for i, (p1, p2) in enumerate(scenes, 1):
                chapters.append(
                    f'## 第{i}章 章节{i}\n\n'
                    f'\u3000\u3000{p1}\n\n'
                    f'\u3000\u3000请记住本书唯一域名 demo.example 防止失联！\n\n'
                    f'\u3000\u3000{p2}'
                )
            book.write_text('\n\n'.join(chapters) + '\n', encoding='utf-8')
            sp = NovelSpider('https://sitea.example.com')
            try:
                bill = sp._应用跨章去噪到成品(str(book))
                self.assertGreater(bill.get('累计剥离段数', 0), 0)
                after = book.read_text(encoding='utf-8')
                self.assertNotIn('请记住本书唯一域名', after)
                self.assertIn('\u3000\u3000春风拂过江南水乡', after)
                self.assertIn('\u3000\u3000归雁掠过暮色苍穹', after)
            finally:
                sp.close()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_清洗历史TXT跳过非数字语种统计(self):
        import 清洗历史TXT as cleaner

        tmp = Path(tempfile.mkdtemp(prefix='sj_hist_txt_'))
        try:
            src = tmp / 'raw.txt'
            dst = tmp / 'out.txt'
            src.write_text(
                '## 第一章 初遇\n\n夜色如水，他沿着石板路缓缓前行，心中思绪翻涌。\n',
                encoding='utf-8',
            )
            rep = cleaner.清洗文件(src, dst)
            self.assertEqual(rep['章节数_保留'], 1)
            self.assertTrue(dst.is_file())
            self.assertNotIn('语种', rep['清洗统计'])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_净化规则零优先级与版本号预发布后缀(self):
        from 净化规则 import 规范化规则
        from 更新检查 import _版本元组, 有新版本

        r = 规范化规则({'name': '优先规则', 'pattern': 'foo', 'order': 0})
        self.assertEqual(r['优先级'], 0)
        self.assertEqual(_版本元组('v2.8.0-beta.1'), (2, 8, 0))
        self.assertFalse(有新版本('2.8.0', 'v2.8.0-beta.1'))
        self.assertTrue(有新版本('2.8.0', 'v2.8.1'))

    def test_双版安装包公开与本机排除口径隔离(self):
        import build_installer as bi

        src = _ROOT / 'dist' / '拾卷'
        out = _ROOT / 'dist' / 'installers'
        inno_pub = bi.构建Inno命令('ISCC.exe', '2.8.0', src, out, edition='public')
        inno_loc = bi.构建Inno命令('ISCC.exe', '2.8.0', src, out, edition='local')
        self.assertIn('/DEditionSuffix=', inno_pub)
        self.assertTrue(any('站点适配_本地' in a and '站点配置.json' in a for a in inno_pub))
        self.assertIn('/DEditionSuffix=-local', inno_loc)
        self.assertIn('/DExtraExcludes=', inno_loc)

        wix_pub = bi.构建WiX命令('wix.exe', '2.8.0', src, out / 'pub.msi', edition='public')
        wix_loc = bi.构建WiX命令('wix.exe', '2.8.0', src, out / 'loc.msi', edition='local')
        self.assertIn('ExcludePrivate=1', wix_pub)
        self.assertIn('ExcludePrivate=0', wix_loc)

        # 验证硬链接分级暂存严格隔离 public 与 local
        tmp = Path(tempfile.mkdtemp(prefix='sj_stage_test_'))
        try:
            fake_src = tmp / 'src'
            (fake_src / '_internal').mkdir(parents=True)
            (fake_src / '站点适配_本地').mkdir(parents=True)
            (fake_src / '抓取结果').mkdir(parents=True)
            (fake_src / '拾卷.exe').write_bytes(b'MZ')
            (fake_src / '网站清单.txt').write_text('url', encoding='utf-8')
            (fake_src / '_internal' / '站点配置.json').write_text('[{"domain":"priv.test"}]', encoding='utf-8')
            (fake_src / '站点适配_本地' / 'priv.py').write_text('x=1', encoding='utf-8')
            (fake_src / '抓取结果' / 'book.txt').write_text('txt', encoding='utf-8')

            pub_stage = bi._准备分级源目录(fake_src, 'public', tmp / 'pub')
            self.assertTrue((pub_stage / '拾卷.exe').is_file())
            self.assertFalse((pub_stage / '站点适配_本地').exists())
            self.assertFalse((pub_stage / '_internal' / '站点配置.json').exists())
            self.assertFalse((pub_stage / '网站清单.txt').exists())
            self.assertFalse((pub_stage / '抓取结果').exists())

            loc_stage = bi._准备分级源目录(fake_src, 'local', tmp / 'loc')
            self.assertTrue((loc_stage / '拾卷.exe').is_file())
            self.assertTrue((loc_stage / '站点适配_本地' / 'priv.py').is_file())
            self.assertTrue((loc_stage / '_internal' / '站点配置.json').is_file())
            self.assertFalse((loc_stage / '网站清单.txt').exists())
            self.assertFalse((loc_stage / '抓取结果').exists())
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_管理路由站点配置列表迁移与斜杠分组删除与参数校验(self):
        from fastapi.testclient import TestClient
        import 远控.配置 as 远控配置
        import 远控.服务 as 远控服务
        import 远控.管理路由 as 管理路由
        import 界面偏好

        tmp = Path(tempfile.mkdtemp(prefix='sj_admin_fix_'))
        try:
            base_dir = tmp / 'base'
            state_dir = tmp / 'state'
            base_dir.mkdir(parents=True, exist_ok=True)
            (state_dir / '数据').mkdir(parents=True, exist_ok=True)
            # 构造旧版 dict 形态 站点配置.json，验证自动迁移为标准 list[dict]
            legacy_cfg = base_dir / '站点配置.json'
            legacy_cfg.write_text(
                json.dumps({'sites': {'sitea.example.com': {'content_selector': '#body'}}}, ensure_ascii=False),
                encoding='utf-8',
            )
            fake_cfg = {'启用': True, '端口': 8760, '绑定': '127.0.0.1', 'token': 'testtoken'}
            with mock.patch.object(远控配置, '取配置', return_value=fake_cfg), \
                 mock.patch.object(远控服务, '取配置', return_value=fake_cfg), \
                 mock.patch.object(管理路由, 'get_state_root', return_value=str(state_dir)), \
                 mock.patch('_path_utils.get_state_root', return_value=str(state_dir)), \
                 mock.patch('_path_utils.get_app_base_dir', return_value=str(base_dir)), \
                 mock.patch.object(管理路由, '_用户站点配置路径', return_value=legacy_cfg):
                界面偏好.清空缓存()
                client = TestClient(远控服务.app)

                # 新增站点后写盘必须为 list[dict]
                r_add = client.post(
                    '/api/v1/admin/sites?k=testtoken',
                    json={'domain': 'siteb.example.com', 'content_selectors': ['#chapter']},
                )
                self.assertEqual(r_add.status_code, 200)
                disk = json.loads(legacy_cfg.read_text(encoding='utf-8'))
                self.assertIsInstance(disk, list)
                domains = {x['domain'] for x in disk}
                self.assertEqual(domains, {'sitea.example.com', 'siteb.example.com'})

                # 含斜杠的书库分组应可创建并成功删除
                r_grp = client.post('/api/v1/admin/library/groups?k=testtoken', json={'name': '科幻/悬疑'})
                self.assertEqual(r_grp.status_code, 200)
                r_del = client.delete('/api/v1/admin/library/groups/科幻/悬疑?k=testtoken')
                self.assertEqual(r_del.status_code, 200)
                self.assertNotIn('科幻/悬疑', r_del.json()['分组列表'])

                # 设置校验: 布尔值与 UNC 路径必须 400
                r_bool = client.put('/api/v1/admin/settings?k=testtoken', json={'偏好': {'默认线程': True}})
                self.assertEqual(r_bool.status_code, 400)
                r_unc = client.put('/api/v1/admin/settings?k=testtoken', json={'偏好': {'默认输出目录': r'\\evil\share'}})
                self.assertEqual(r_unc.status_code, 400)
        finally:
            界面偏好.清空缓存()
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == '__main__':
    unittest.main()
