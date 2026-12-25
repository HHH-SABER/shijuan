# -*- coding: utf-8 -*-
"""环境自检「私有仓落后检测」离线回归（T0.3）。

锁住「假绿」缺陷：缺少上游追踪引用 / rev-list 报错时，不得把空输出兜底成 "0" 记 OK。
全程 mock subprocess.run，不发起网络请求、不触碰真实私有仓。
"""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

_根 = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_根 / '脚本'))

import 环境自检  # noqa: E402


def _完成(返回码=0, 标准输出=''):
    return subprocess.CompletedProcess(args=[], returncode=返回码, stdout=标准输出, stderr='')


class Test检查私有仓(unittest.TestCase):

    def setUp(self):
        环境自检.结果.clear()
        self._临时 = tempfile.TemporaryDirectory()
        self.addCleanup(self._临时.cleanup)
        self.私有仓路径 = Path(self._临时.name) / '拾卷-私有资产.git'
        self.私有仓路径.mkdir()

    def _跑检查(self, 响应表, 仓存在=True):
        """按 git 子命令尾部参数分发预置响应；未匹配的调用一律报错防漏 mock。"""
        def 假run(命令, **kwargs):
            self.assertTrue(kwargs.get('capture_output'), '子进程调用应捕获输出')
            尾部 = tuple(命令[2:])
            if 尾部 not in 响应表:
                return _完成(128, '')
            return 响应表[尾部]

        目标路径 = self.私有仓路径 if 仓存在 else (self.私有仓路径 / '不存在子目录')
        with mock.patch.object(环境自检, '私有仓', 目标路径), \
                mock.patch.object(环境自检.subprocess, 'run', side_effect=假run):
            环境自检.检查私有仓()
        self.assertEqual(len(环境自检.结果), 1)
        return 环境自检.结果[0]

    def test_私有仓目录不存在(self):
        ok, 文本, 建议 = self._跑检查({}, 仓存在=False)
        self.assertFalse(ok)
        self.assertIn('不存在', 文本)

    def test_无远端(self):
        ok, 文本, 建议 = self._跑检查({
            ('remote',): _完成(0, ''),
            ('remote', 'get-url', 'origin'): _完成(2, ''),
        })
        self.assertFalse(ok)
        self.assertIn('无远端', 文本)

    def test_缺追踪引用两次均失败不得假绿(self):
        ok, 文本, 建议 = self._跑检查({
            ('remote',): _完成(0, 'origin\n'),
            ('rev-list', '--count', 'HEAD..@{u}'): _完成(128, ''),
            ('rev-list', '--count', 'HEAD..origin/main'): _完成(128, ''),
            ('remote', 'get-url', 'origin'): _完成(0, 'https://example.invalid/shijuan-private.git'),
        })
        self.assertFalse(ok)
        self.assertIn('缺少远程追踪引用', 文本)
        self.assertNotIn('落后 0', 文本)
        self.assertIn('多机同步.py', 建议)
        self.assertIn('git fetch', 建议)

    def test_上游失败回退origin_main落后17(self):
        ok, 文本, 建议 = self._跑检查({
            ('remote',): _完成(0, 'origin\n'),
            ('rev-list', '--count', 'HEAD..@{u}'): _完成(128, ''),
            ('rev-list', '--count', 'HEAD..origin/main'): _完成(0, '17\n'),
            ('remote', 'get-url', 'origin'): _完成(0, 'https://example.invalid/shijuan-private.git'),
        })
        self.assertFalse(ok)
        self.assertIn('17', 文本)
        self.assertIn('落后 17 个提交', 文本)

    def test_输出非纯数字也回退(self):
        ok, 文本, _ = self._跑检查({
            ('remote',): _完成(0, 'origin\n'),
            ('rev-list', '--count', 'HEAD..@{u}'): _完成(0, 'fatal: bad revision'),
            ('rev-list', '--count', 'HEAD..origin/main'): _完成(0, '3'),
            ('remote', 'get-url', 'origin'): _完成(0, 'git@example.invalid:shijuan-private.git'),
        })
        self.assertFalse(ok)
        self.assertIn('落后 3 个提交', 文本)

    def test_零落后判定OK(self):
        ok, 文本, 建议 = self._跑检查({
            ('remote',): _完成(0, 'origin\n'),
            ('rev-list', '--count', 'HEAD..@{u}'): _完成(0, '0\n'),
            ('remote', 'get-url', 'origin'): _完成(0, 'https://example.invalid/shijuan-private.git'),
        })
        self.assertTrue(ok)
        self.assertIn('落后 0 个提交', 文本)
        self.assertIn('最近 fetch 缓存', 文本)
        self.assertIn('多机同步.py', 建议)

    def test_旧URL给改名提醒且不影响状态(self):
        ok, 文本, 建议 = self._跑检查({
            ('remote',): _完成(0, 'origin\n'),
            ('rev-list', '--count', 'HEAD..@{u}'): _完成(0, '0\n'),
            ('remote', 'get-url', 'origin'): _完成(0, 'https://example.invalid/book-crawler-private.git\n'),
        })
        self.assertTrue(ok)
        self.assertIn('book-crawler-private', 建议)
        self.assertIn('shijuan-private.git', 建议)

    def test_旧URL查询失败忽略(self):
        ok, _, 建议 = self._跑检查({
            ('remote',): _完成(0, 'origin\n'),
            ('rev-list', '--count', 'HEAD..@{u}'): _完成(0, '0\n'),
            ('remote', 'get-url', 'origin'): _完成(128, ''),
        })
        self.assertTrue(ok)
        self.assertNotIn('旧名', 建议)


if __name__ == '__main__':
    unittest.main(verbosity=2)
