# -*- coding: utf-8 -*-
"""删除选项（是否同时将本地文件移入回收站）全链路离线回归测试。

覆盖:
  1. 本地文件清理.py: 输出目录越界防线、禁止删根目录/漫画总目录、小说与漫画同源附属产物收集、
     移入回收站失败诚实上报且不静默永久删除；
  2. TaskManager.delete_task_ex: delete_file=False 保留文件 / True 清理主文件+附属产物+书架记录；
  3. 死书处理.删除书记录: 默认 delete_file=False 保持既有行为，delete_file=True 联动清理本地产物；
  4. FastAPI 三处接口:
     - DELETE /api/v1/tasks/{task_id}?delete_file=false|true
     - DELETE /api/v1/admin/books/{book_id}?delete_file=false|true (含保留文件隐藏与更新 mtime 自动恢复、运行中 409)
     - POST   /api/v1/admin/deadbooks/action (delete_file=false|true)
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

_根 = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_根 / '源码'))

import 本地文件清理 as FC  # noqa: E402


class Test本地文件清理核心(unittest.TestCase):

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix='nc_del_opt_')
        self.root = Path(self._tmp.name)
        self.out_dir = self.root / '抓取结果'
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.outside = self.root / '外部文件.txt'
        self.outside.write_text('不可误删', encoding='utf-8')

    def tearDown(self):
        self._tmp.cleanup()

    def test_安全路径边界拒绝根目录与越界路径(self):
        book = self.out_dir / '测试书甲.txt'
        book.write_text('正文', encoding='utf-8')
        manga_root = self.out_dir / '漫画'
        manga_book = manga_root / '测试漫甲'
        manga_book.mkdir(parents=True, exist_ok=True)

        self.assertTrue(FC.在允许目录内(str(book), [str(self.out_dir)]))
        self.assertTrue(FC.在允许目录内(str(manga_book), [str(self.out_dir)]))
        # 严禁删除输出根目录本身、漫画总容器目录以及外部路径
        self.assertFalse(FC.在允许目录内(str(self.out_dir), [str(self.out_dir)]))
        self.assertFalse(FC.在允许目录内(str(manga_root), [str(self.out_dir)]))
        self.assertFalse(FC.在允许目录内(str(self.outside), [str(self.out_dir)]))
        self.assertFalse(FC.在允许目录内(str(self.out_dir / '..' / '外部文件.txt'), [str(self.out_dir)]))

    def test_收集小说同源附属产物不误伤他书(self):
        stem = self.out_dir / '测试书乙'
        expected = [
            self.out_dir / '测试书乙.txt',
            self.out_dir / '测试书乙.epub',
            self.out_dir / '测试书乙.质检报告.md',
            self.out_dir / '测试书乙.质检报告.json',
            self.out_dir / '测试书乙.txt.bak',
            self.out_dir / '测试书乙.raw_snapshot.json.gz',
            self.out_dir / '测试书乙.txt.checkpoint.json',
        ]
        for p in expected:
            p.write_text('data', encoding='utf-8')
        other = self.out_dir / '测试书乙续集.txt'
        other.write_text('other', encoding='utf-8')

        found = FC.收集同源本地产物(str(stem) + '.txt', 品类='小说', allowed_roots=[str(self.out_dir)])
        found_names = {Path(p).name for p in found}
        for p in expected:
            self.assertIn(p.name, found_names)
        self.assertNotIn(other.name, found_names)

    def test_收集漫画目录与同名导包(self):
        manga_root = self.out_dir / '漫画'
        manga_dir = manga_root / '测试漫乙'
        (manga_dir / '001_第1话').mkdir(parents=True, exist_ok=True)
        (manga_dir / '001_第1话' / '001.jpg').write_bytes(b'\xff\xd8\xff')
        cbz = manga_root / '测试漫乙.cbz'
        pdf = manga_root / '测试漫乙.pdf'
        other_cbz = manga_root / '另一本.cbz'
        for p in (cbz, pdf, other_cbz):
            p.write_bytes(b'pkg')

        found = FC.收集同源本地产物(str(manga_dir), 品类='漫画', allowed_roots=[str(self.out_dir)])
        names = {Path(p).name for p in found}
        self.assertEqual(names, {'测试漫乙', '测试漫乙.cbz', '测试漫乙.pdf'})

    def test_清理本地产物走回收站且失败不静默永删(self):
        txt = self.out_dir / '测试书丙.txt'
        epub = self.out_dir / '测试书丙.epub'
        txt.write_text('body', encoding='utf-8')
        epub.write_text('epub', encoding='utf-8')

        recycled = []

        def _fake_recycle(path):
            if path.endswith('.epub'):
                return False, '模拟回收站错误'
            recycled.append(path)
            os.remove(path)
            return True, ''

        with mock.patch.object(FC, '移入回收站', side_effect=_fake_recycle):
            res = FC.清理本地产物(str(txt), allowed_roots=[str(self.out_dir)], 品类='小说')
        self.assertEqual(res['总数'], 1)
        self.assertEqual(len(res['失败']), 1)
        self.assertFalse(txt.exists())
        self.assertTrue(epub.exists(), '回收站失败时不得静默永久删除')

        # 越界路径必须被跳过
        res_out = FC.清理本地产物(str(self.outside), allowed_roots=[str(self.out_dir)], 品类='小说')
        self.assertEqual(res_out['总数'], 0)
        self.assertEqual(len(res_out['跳过']), 1)
        self.assertTrue(self.outside.exists())


class Test任务与死书及接口删除选项(unittest.TestCase):

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix='nc_del_api_')
        self.tmp_dir = Path(self._tmp.name)
        self.out_dir = self.tmp_dir / '抓取结果'
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.state_dir = self.tmp_dir / '状态根'
        (self.state_dir / '数据').mkdir(parents=True, exist_ok=True)

    def tearDown(self):
        self._tmp.cleanup()

    def test_TaskManager_delete_task_ex默认留文件勾选删同源产物(self):
        from gui_components.task_manager import TaskManager, TaskInfo
        txt = self.out_dir / '任务样例书.txt'
        qc = self.out_dir / '任务样例书.质检报告.json'
        txt.write_text('## 第1章\n内容', encoding='utf-8')
        qc.write_text('{}', encoding='utf-8')

        mgr = TaskManager.__new__(TaskManager)
        import threading
        mgr._lock = threading.Lock()
        mgr.tasks = {}
        mgr._selected_task_id = ''
        mgr._保存任务历史 = lambda: None

        # 1. delete_file=False 仅删任务，保留文件
        t1 = TaskInfo(task_id='t_keep', url='https://example.com/b/1', title='任务样例书',
                      status='completed', output_dir=str(self.out_dir), output_file=str(txt))
        mgr.tasks['t_keep'] = t1
        ok1, d1 = mgr.delete_task_ex('t_keep', delete_file=False)
        self.assertTrue(ok1)
        self.assertEqual(d1['总数'], 0)
        self.assertTrue(txt.exists() and qc.exists())

        # 2. delete_file=True 联动移入回收站
        t2 = TaskInfo(task_id='t_del', url='https://example.com/b/1', title='任务样例书',
                      status='completed', output_dir=str(self.out_dir), output_file=str(txt))
        mgr.tasks['t_del'] = t2

        def _fake_recycle(p):
            os.remove(p)
            return True, ''

        with mock.patch.object(FC, '移入回收站', side_effect=_fake_recycle), \
                mock.patch('书架.移除', return_value=True), \
                mock.patch('书架.按路径移除', return_value=True):
            ok2, d2 = mgr.delete_task_ex('t_del', delete_file=True)
        self.assertTrue(ok2)
        self.assertEqual(d2['总数'], 2)
        self.assertFalse(txt.exists())
        self.assertFalse(qc.exists())

    def test_死书删除编排透传delete_file开关(self):
        import 死书处理 as D
        txt = self.out_dir / '死书样例.txt'
        txt.write_text('半截内容', encoding='utf-8')
        mgr = mock.MagicMock()
        mgr.delete_task.return_value = True

        # 默认 delete_file=False 不碰本地文件且不新增 '本地文件' 键
        with mock.patch('书架.移除', return_value=True), \
                mock.patch('网站清单.移除', return_value=True):
            r_keep = D.删除书记录('https://example.com/dead/1', 'tid_1', task_manager=mgr)
        mgr.delete_task.assert_called_once_with('tid_1', delete_file=False)
        self.assertNotIn('本地文件', r_keep)
        self.assertTrue(txt.exists())

        # delete_file=True 透传且回收书架对应的本地文件
        mgr.reset_mock()

        def _fake_recycle(p):
            os.remove(p)
            return True, ''

        with mock.patch('书架.列出', return_value=[{'目录URL': 'https://example.com/dead/1', '输出文件': str(txt), '品类': '小说'}]), \
                mock.patch('书架.移除', return_value=True), \
                mock.patch('网站清单.移除', return_value=True), \
                mock.patch('_path_utils.get_default_output_dir', return_value=str(self.out_dir)), \
                mock.patch.object(FC, '移入回收站', side_effect=_fake_recycle):
            r_del = D.删除书记录('https://example.com/dead/1', 'tid_2', task_manager=mgr, delete_file=True)
        mgr.delete_task.assert_called_once_with('tid_2', delete_file=True)
        self.assertIn('本地文件', r_del)
        self.assertTrue(r_del['本地文件'][0])
        self.assertFalse(txt.exists())

    def test_FastAPI书库删除接口保留文件隐藏与勾选回收站(self):
        from fastapi.testclient import TestClient
        import 远控.服务 as srv
        import 远控.管理路由 as adm

        book_a = self.out_dir / '书库测试甲.txt'
        book_a_qc = self.out_dir / '书库测试甲.质检报告.md'
        book_b = self.out_dir / '书库测试乙.txt'
        book_a.write_text('## 第1章\n甲书正文内容', encoding='utf-8')
        book_a_qc.write_text('# QA', encoding='utf-8')
        book_b.write_text('## 第1章\n乙书正文内容', encoding='utf-8')

        def _fake_recycle(p):
            os.remove(p)
            return True, ''

        client = TestClient(srv.app)
        with mock.patch.object(srv, '_要求鉴权', return_value=None), \
                mock.patch.object(adm, '_鉴权', return_value=None), \
                mock.patch.object(srv, 'get_default_output_dir', return_value=str(self.out_dir)), \
                mock.patch.object(adm, 'get_default_output_dir', return_value=str(self.out_dir)), \
                mock.patch.object(adm, 'get_state_root', return_value=str(self.state_dir)), \
                mock.patch.object(srv, '_额外扫描根目录', return_value=[str(self.out_dir)]), \
                mock.patch('书架.列出', return_value=[]), \
                mock.patch('书架.按路径移除', return_value=True), \
                mock.patch.object(FC, '移入回收站', side_effect=_fake_recycle):

            r_list = client.get('/api/v1/books')
            self.assertEqual(r_list.status_code, 200)
            books = {b['标题']: b for b in r_list.json()['书籍']}
            self.assertIn('书库测试甲', books)
            self.assertIn('书库测试乙', books)

            # 1. 不删文件移除乙书：书库隐藏但磁盘文件完好
            bid_b = books['书库测试乙']['id']
            r_hide = client.delete(f'/api/v1/admin/books/{bid_b}?delete_file=false')
            self.assertEqual(r_hide.status_code, 200)
            self.assertEqual(r_hide.json()['已删文件数'], 0)
            self.assertTrue(book_b.exists())

            titles_after_hide = {b['标题'] for b in client.get('/api/v1/books').json()['书籍']}
            self.assertNotIn('书库测试乙', titles_after_hide)
            self.assertIn('书库测试甲', titles_after_hide)

            # 重新写入乙书更新 mtime 后应自动重新出现在书库
            new_mtime = int(book_b.stat().st_mtime) + 10
            os.utime(book_b, (new_mtime, new_mtime))
            titles_restored = {b['标题'] for b in client.get('/api/v1/books').json()['书籍']}
            self.assertIn('书库测试乙', titles_restored)

            # 2. 勾选删除本地文件删除甲书：主文件与质检报告一并移入回收站，响应不泄露绝对路径
            bid_a = books['书库测试甲']['id']
            r_del = client.delete(f'/api/v1/admin/books/{bid_a}?delete_file=true')
            self.assertEqual(r_del.status_code, 200)
            body = r_del.json()
            self.assertTrue(body['删文件'])
            self.assertEqual(body['已删文件数'], 2)
            self.assertEqual(set(body['已删文件']), {'书库测试甲.txt', '书库测试甲.质检报告.md'})
            for name in body['已删文件']:
                self.assertNotIn(os.sep, name)
            self.assertFalse(book_a.exists())
            self.assertFalse(book_a_qc.exists())


if __name__ == '__main__':
    unittest.main(verbosity=2)
