# -*- coding: utf-8 -*-
"""工作台输出目录/打开文件夹与书库排序分组的离线回归测试。"""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

_ROOT = Path(__file__).resolve().parents[1]
_SRC = _ROOT / '源码'
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from fastapi.testclient import TestClient  # noqa: E402


class Test工作台与书库增强(unittest.TestCase):
    def setUp(self):
        self.tmp_root = Path(tempfile.mkdtemp(prefix='shijuan_wb_lib_'))
        self.state_dir = self.tmp_root / 'state'
        self.default_out = self.tmp_root / 'default_books'
        self.custom_out = self.tmp_root / 'custom_shelf'
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.default_out.mkdir(parents=True, exist_ok=True)
        self.custom_out.mkdir(parents=True, exist_ok=True)

        import 界面偏好
        界面偏好.清空缓存()

        from 远控 import 服务, 管理路由, 配置
        self.服务 = 服务
        self.管理路由 = 管理路由
        self.配置 = 配置
        cfg_val = {'启用': True, '端口': 8760, '绑定': '127.0.0.1', 'token': 'testtoken'}
        self._patches = [
            mock.patch.object(配置, '取配置', return_value=cfg_val),
            mock.patch.object(服务, '取配置', return_value=cfg_val),
            mock.patch.object(管理路由, '取配置', return_value=cfg_val),
            mock.patch.object(管理路由, 'get_state_root', return_value=str(self.state_dir)),
            mock.patch.object(管理路由, 'get_default_output_dir', return_value=str(self.default_out)),
            mock.patch.object(服务, 'get_state_root', return_value=str(self.state_dir)),
            mock.patch.object(服务, 'get_default_output_dir', return_value=str(self.default_out)),
            mock.patch('_path_utils.get_state_root', return_value=str(self.state_dir)),
            mock.patch('_path_utils.get_default_output_dir', return_value=str(self.default_out)),
        ]
        for p in self._patches:
            p.start()
        界面偏好.清空缓存()
        self.client = TestClient(服务.app)

    def tearDown(self):
        import shutil
        import 界面偏好
        界面偏好.清空缓存()
        for p in reversed(self._patches):
            p.stop()
        shutil.rmtree(self.tmp_root, ignore_errors=True)

    def test_本机打开目录支持任务与书籍定位并拒绝远端与非法协议(self):
        book_file = self.default_out / '测试定位书.txt'
        book_file.write_text('## 第一章\n测试正文\n', encoding='utf-8')

        fake_task = mock.MagicMock()
        fake_task.output_file = str(book_file)
        fake_task.output_dir = str(self.default_out)
        fake_mgr = mock.MagicMock()
        fake_mgr.get_task.return_value = fake_task

        opened = []
        with mock.patch.object(self.服务, '_任务管理器', return_value=fake_mgr), \
             mock.patch.object(self.管理路由, '_打开本地路径', side_effect=lambda p: (opened.append(p), {'ok': True, 'path': p, 'selected_file': os.path.isfile(p)})[1]):
            r1 = self.client.post(
                '/api/v1/admin/local/open-folder?k=testtoken',
                json={'task_id': 'task_1'},
            )
            self.assertEqual(r1.status_code, 200)
            self.assertEqual(r1.json()['path'], str(book_file))
            self.assertTrue(r1.json()['selected_file'])

            # 任务文件尚未生成时回退到 task.output_dir
            fake_task.output_file = str(self.custom_out / '尚未生成.txt')
            fake_task.output_dir = str(self.custom_out)
            r2 = self.client.post(
                '/api/v1/admin/local/open-folder?k=testtoken',
                json={'task_id': 'task_1'},
            )
            self.assertEqual(r2.status_code, 200)
            self.assertEqual(r2.json()['path'], str(self.custom_out))

            # 按 book_id 定位
            books = self.client.get('/api/v1/books?k=testtoken').json()['书籍']
            bid = books[0]['id']
            r3 = self.client.post(
                '/api/v1/admin/local/open-folder?k=testtoken',
                json={'book_id': bid},
            )
            self.assertEqual(r3.status_code, 200)
            self.assertEqual(r3.json()['path'], str(book_file))

        # 禁止 URL 协议注入
        r_bad = self.client.post(
            '/api/v1/admin/local/open-folder?k=testtoken',
            json={'path': 'https://example.com/evil'},
        )
        self.assertEqual(r_bad.status_code, 400)

        # 非本机来源禁止调用
        with mock.patch.object(self.管理路由, '_是否本机请求', return_value=False):
            r_lan = self.client.post(
                '/api/v1/admin/local/open-folder?k=testtoken',
                json={'path': str(self.default_out)},
            )
            self.assertEqual(r_lan.status_code, 403)

    def test_本机目录选择器正常返回且拦截远端调用(self):
        with mock.patch.object(self.管理路由, '_弹出本地目录选择框', return_value=str(self.custom_out)):
            r = self.client.post(
                '/api/v1/admin/local/pick-folder?k=testtoken',
                json={'initial_dir': str(self.default_out)},
            )
            self.assertEqual(r.status_code, 200)
            data = r.json()
            self.assertTrue(data['ok'])
            self.assertEqual(data['path'], str(self.custom_out))
            self.assertFalse(data['cancelled'])

        with mock.patch.object(self.管理路由, '_是否本机请求', return_value=False):
            r_lan = self.client.post('/api/v1/admin/local/pick-folder?k=testtoken', json={})
            self.assertEqual(r_lan.status_code, 403)

    def test_创建与重试任务透传并保留自定义output_dir(self):
        fake_mgr = mock.MagicMock()
        fake_mgr.create_task.return_value = 'task_88'
        fake_task = mock.MagicMock()
        fake_task.task_id = 'task_88'
        fake_task.url = 'https://example.com/book/1/'
        fake_task.title = '测试书'
        fake_task.status = 'failed'
        fake_task.progress_current = 1
        fake_task.progress_total = 10
        fake_task.error = 'err'
        fake_task.output_file = ''
        fake_task.output_dir = str(self.custom_out)
        fake_task.品类 = '小说'
        fake_task.metrics = None
        fake_mgr.get_task.return_value = fake_task

        with mock.patch.object(self.服务, '_任务管理器', return_value=fake_mgr), \
             mock.patch('爬虫.validate_public_url'):
            r = self.client.post(
                '/api/v1/tasks?k=testtoken',
                json={
                    'url': 'https://example.com/book/1/',
                    'output_dir': str(self.custom_out),
                    'source': '桌面',
                },
            )
            self.assertEqual(r.status_code, 200)
            self.assertEqual(fake_mgr.create_task.call_args.kwargs['output_dir'], str(self.custom_out))

            snap = self.服务._任务快照(fake_task)
            self.assertEqual(snap['输出目录'], str(self.custom_out))

            # 重试时保留原 output_dir
            fake_mgr.create_task.reset_mock()
            fake_mgr.create_task.return_value = 'task_89'
            r2 = self.client.post('/api/v1/tasks/task_88/retry?k=testtoken', json={})
            self.assertEqual(r2.status_code, 200)
            self.assertEqual(fake_mgr.create_task.call_args.kwargs['output_dir'], str(self.custom_out))

    def test_书库扫描兼顾自定义输出目录并默认按修改时间倒序且不泄露路径(self):
        old_book = self.default_out / '测试甲书.txt'
        new_book = self.custom_out / '测试乙书.txt'
        old_book.write_text('## 第一章\n旧内容\n', encoding='utf-8')
        new_book.write_text('## 第一章\n新内容\n', encoding='utf-8')
        os.utime(old_book, (1700000000, 1700000000))
        os.utime(new_book, (1750000000, 1750000000))

        # 把 custom_out 设为偏好默认输出目录
        r_set = self.client.put(
            '/api/v1/admin/settings?k=testtoken',
            json={'偏好': {'默认输出目录': str(self.custom_out)}},
        )
        self.assertEqual(r_set.status_code, 200)

        res = self.client.get('/api/v1/books?k=testtoken')
        self.assertEqual(res.status_code, 200)
        body = res.json()
        books = body['书籍']
        self.assertEqual([b['标题'] for b in books], ['测试乙书', '测试甲书'])
        self.assertEqual(books[0]['目录名'], 'custom_shelf')
        self.assertEqual(books[1]['目录名'], 'default_books')
        for b in books:
            self.assertNotIn('路径', b)
            self.assertIn('修改时间', b)
            self.assertIn('分组', b)
            self.assertIn('来源域', b)

    def test_书库自定义分组完整CRUD与删除不删书文件(self):
        f1 = self.default_out / '测试分组甲.txt'
        f2 = self.default_out / '测试分组乙.txt'
        f1.write_text('## 第一章\n正文甲\n', encoding='utf-8')
        f2.write_text('## 第一章\n正文乙\n', encoding='utf-8')

        books = self.client.get('/api/v1/books?k=testtoken').json()['书籍']
        ids = [b['id'] for b in books]
        self.assertEqual(len(ids), 2)

        # 1. 新建分组
        r_new = self.client.post('/api/v1/admin/library/groups?k=testtoken', json={'name': '精选收藏'})
        self.assertEqual(r_new.status_code, 200)
        self.assertIn('精选收藏', r_new.json()['分组列表'])

        # 2. 单本归组
        r_assign = self.client.put(
            f'/api/v1/admin/library/books/{ids[0]}/group?k=testtoken',
            json={'group': '精选收藏'},
        )
        self.assertEqual(r_assign.status_code, 200)

        # 3. 批量归组并自动新建分组
        r_batch = self.client.post(
            '/api/v1/admin/library/books/batch-group?k=testtoken',
            json={'book_ids': ids, 'group': '追更中'},
        )
        self.assertEqual(r_batch.status_code, 200)
        self.assertEqual(r_batch.json()['count'], 2)

        # 4. 重命名分组应同步迁移书籍绑定
        r_ren = self.client.put(
            '/api/v1/admin/library/groups/rename?k=testtoken',
            json={'old_name': '追更中', 'new_name': '必读清单'},
        )
        self.assertEqual(r_ren.status_code, 200)
        books_after = self.client.get('/api/v1/books?k=testtoken').json()['书籍']
        self.assertTrue(all(b['分组'] == '必读清单' for b in books_after))

        # 5. 删除分组只清标签，绝不删本地书文件
        r_del = self.client.delete('/api/v1/admin/library/groups/必读清单?k=testtoken')
        self.assertEqual(r_del.status_code, 200)
        self.assertTrue(f1.is_file() and f2.is_file())
        books_final = self.client.get('/api/v1/books?k=testtoken').json()['书籍']
        self.assertTrue(all(b['分组'] == '' for b in books_final))

    def test_现代前端构建产物包含工作台目录选择与书库排序分组能力(self):
        assets_dir = _ROOT / '源码' / '远控' / 'web_dist' / 'assets'
        if not assets_dir.is_dir():
            self.skipTest('未构建现代前端产物 源码/远控/web_dist/assets')
        js_files = list(assets_dir.glob('*.js'))
        self.assertTrue(js_files, 'web_dist/assets 缺少编译后的 JS 文件')
        bundle = '\n'.join(p.read_text(encoding='utf-8', errors='ignore') for p in js_files)
        for token in ('/api/v1/admin/local/open-folder', '/api/v1/admin/library/groups', '打开目标文件夹', '管理分组'):
            self.assertIn(token, bundle)


if __name__ == '__main__':
    unittest.main()
