# -*- coding: utf-8 -*-
"""桌面级 FastAPI 管理路由 (Phase 3 · T3.1 + T3.2)

挂在 `/api/v1/admin/*`, 为现代 Web 桌面前端与高级远控提供完整后台能力:
  - 系统总览 (版本 / 运行形态 / 统计 / 偏好)
  - 事件驱动 SSE 推送流 (`/api/v1/admin/events/stream`)
  - 随书质检报告 (v2 JSON / Markdown) 读取 & 单本无损重洗
  - Legado 式可配置净化规则 CRUD / 导入 / 实时 unified_diff 预览
  - 站点配置管理 & 热重载
  - 选择器自愈 + 广告词自学习 统一审核面板
  - 死书清单查看与三态处置
  - 站点历史 / 爬取历史查询
  - 界面偏好 (中英文语言 / 主题 / 动效 / 默认抓取参数) 与远控配置读写

安全边界:
  - 全部端点复用远控常时比较 token 鉴权 (`_要求鉴权`)
  - 写配置/改系统参数/删记录类敏感操作校验参数边界并原子落盘
"""
import asyncio
import copy
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
from typing import Optional

from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.responses import PlainTextResponse, StreamingResponse

from _path_utils import get_app_base_dir, get_default_output_dir, get_state_root, is_frozen, is_portable_mode
from .事件总线 import 总线 as _事件总线
from .配置 import 取配置, 保存配置

try:
    import 日志 as _app_log
    _log = _app_log.get('桌面管理API')
except ImportError as _ie:
    import logging
    _log = logging.getLogger('桌面管理API')
    _log.debug(f'日志模块不可用, 回退标准库 logging: {_ie}')

router = APIRouter(prefix='/api/v1/admin', tags=['desktop-admin'])


def _鉴权(k: Optional[str], authorization: Optional[str]) -> None:
    from .服务 import _要求鉴权
    _要求鉴权(k, authorization)


def _是否本机请求(request: Request) -> bool:
    from .安全中间件 import 是否真实本机请求
    return 是否真实本机请求(request, 允许测试客户端=True)


def _读版本号() -> str:
    try:
        from 更新检查 import 取当前版本
        ver = str(取当前版本() or '').strip()
        if ver and ver != '0.0.0':
            return ver
    except Exception as e:
        _log.debug(f'通过更新检查读取版本失败: {type(e).__name__}: {e}')
    候选 = (
        Path(get_app_base_dir()) / '脚本' / '版本.json',
        Path(__file__).resolve().parents[2] / '脚本' / '版本.json',
    )
    for p in 候选:
        if p.is_file():
            try:
                data = json.loads(p.read_text(encoding='utf-8'))
                ver = str(data.get('版本', '') or '').strip()
                if ver:
                    return ver
            except Exception as e:
                _log.debug(f'读取版本.json失败 ({p}): {type(e).__name__}: {e}')
    return '2.9.0'


def _取界面偏好全部() -> dict:
    默认 = {
        '语言': 'zh-CN',
        '主题': 'dark',
        '动效': True,
        '关闭行为': 'ask',
        '默认输出目录': get_default_output_dir(),
        '默认线程': 4,
        '默认延迟': 0.5,
        '默认导出EPUB': False,
        '默认保留快照': True,
    }
    try:
        from desktop_shell import 读取关闭行为偏好
        默认['关闭行为'] = 读取关闭行为偏好()
    except Exception as e:
        _log.debug(f'读取关闭行为偏好失败(忽略): {type(e).__name__}: {e}')
    try:
        import 界面偏好 as _pref
        for k, v in list(默认.items()):
            val = _pref.取(k, v)
            if val is not None:
                默认[k] = val
    except Exception as e:
        _log.debug(f'读取界面偏好失败, 使用默认值: {type(e).__name__}: {e}')
    return 默认


def _按书id定位(book_id: str) -> dict:
    from .服务 import _扫结果目录
    for item in _扫结果目录():
        if item.get('id') == book_id:
            return item
    raise HTTPException(status_code=404, detail='书籍不存在')


# ---------------------------------------------------------------- 1. 系统总览
@router.get('/overview')
def 系统总览(request: Request, k: Optional[str] = None,
         authorization: Optional[str] = Header(default=None)):
    _鉴权(k, authorization)
    from .服务 import _任务管理器, _扫结果目录, _扫漫画目录, _任务快照, 展示地址, 地址提示, 运行中
    mgr = _任务管理器()
    with mgr._lock:
        tasks = list(mgr.tasks.values())
    任务快照列表 = [_任务快照(t) for t in tasks]
    运行数 = sum(1 for t in 任务快照列表 if t['状态'] in ('running', 'pending'))
    完成数 = sum(1 for t in 任务快照列表 if t['状态'] == 'completed')
    失败数 = sum(1 for t in 任务快照列表 if t['状态'] in ('failed', 'error', 'interrupted', 'dead_pending'))
    已隐藏 = 读已隐藏书目()
    书籍数 = sum(
        1 for it in (_扫结果目录() + _扫漫画目录())
        if not (it.get('id') in 已隐藏 and int(it.get('修改时间') or 0) == int(已隐藏[it['id']]))
    )
    偏好 = _取界面偏好全部()

    形态 = 'portable' if is_portable_mode() else ('frozen' if is_frozen() else 'source')
    res = {
        '版本': _读版本号(),
        '形态': 形态,
        '本机': _是否本机请求(request),
        '统计': {
            '任务总数': len(任务快照列表),
            '运行中': 运行数,
            '已完成': 完成数,
            '异常或中断': 失败数,
            '书库数量': 书籍数,
        },
        '偏好': 偏好,
        '远控': {
            '运行中': 运行中(),
            '展示地址': 展示地址(),
            '地址提示': 地址提示(),
        },
    }
    if _是否本机请求(request):
        res['路径'] = {
            '输出目录': str(偏好.get('默认输出目录') or get_default_output_dir()),
            '默认输出目录': get_default_output_dir(),
            '状态根': get_state_root(),
        }
    return res


# ---------------------------------------------------------------- 2. 事件驱动 SSE
@router.get('/events/stream')
async def 全局事件流(request: Request, k: Optional[str] = None,
              authorization: Optional[str] = Header(default=None)):
    """桌面前端 / 手机端事件驱动 SSE: 首帧发任务快照, 有变更即推, 空闲每 15s 保活。"""
    _鉴权(k, authorization)
    from .服务 import _任务管理器, _任务快照, _恢复中断任务, _停机事件
    _恢复中断任务()
    _是本机 = _是否本机请求(request)

    def _取当前快照():
        mgr = _任务管理器()
        with mgr._lock:
            tasks = list(mgr.tasks.values())
        return [_任务快照(t) for t in tasks]

    async def _流():
        sub_id, q = _事件总线.订阅()
        try:
            初始 = _取当前快照()
            上次签名 = json.dumps(初始, ensure_ascii=False, sort_keys=True)
            yield f"event: tasks_snapshot\ndata: {json.dumps({'任务': 初始}, ensure_ascii=False)}\n\n"
            上次心跳 = time.monotonic()
            for _ in range(12000):
                if _停机事件.is_set():
                    return
                try:
                    item = await asyncio.wait_for(q.get(), timeout=1.0)
                    ev_name = item.get('event', 'notice')
                    ev_data = item.get('data', {})
                    # 关闭确认弹窗只面向本机桌面窗口, 绝不推给局域网/远端浏览器
                    if ev_name == 'window_close_requested' and not _是本机:
                        continue
                    yield f"event: {ev_name}\ndata: {json.dumps(ev_data, ensure_ascii=False)}\n\n"
                    # 若有任务相关事件, 顺手检测并刷新任务快照
                    当前 = _取当前快照()
                    新签名 = json.dumps(当前, ensure_ascii=False, sort_keys=True)
                    if 新签名 != 上次签名:
                        上次签名 = 新签名
                        yield f"event: tasks_update\ndata: {json.dumps({'任务': 当前}, ensure_ascii=False)}\n\n"
                    上次心跳 = time.monotonic()
                except asyncio.TimeoutError:
                    if _停机事件.is_set():
                        return
                    # 轻量状态差异检查 (兼容未走总线直接写 TaskManager 的运行线程)
                    当前 = _取当前快照()
                    新签名 = json.dumps(当前, ensure_ascii=False, sort_keys=True)
                    if 新签名 != 上次签名:
                        上次签名 = 新签名
                        yield f"event: tasks_update\ndata: {json.dumps({'任务': 当前}, ensure_ascii=False)}\n\n"
                        上次心跳 = time.monotonic()
                    elif time.monotonic() - 上次心跳 >= 15.0:
                        yield ': keepalive\n\n'
                        上次心跳 = time.monotonic()
        except asyncio.CancelledError:
            return
        finally:
            _事件总线.退订(sub_id)

    return StreamingResponse(
        _流(),
        media_type='text/event-stream',
        headers={'Cache-Control': 'no-cache', 'X-Accel-Buffering': 'no'},
    )


# ---------------------------------------------------------------- 3. 随书质检报告 & 无损重洗
@router.get('/books/{book_id}/qc')
def 读随书质检报告(book_id: str, k: Optional[str] = None,
            authorization: Optional[str] = Header(default=None)):
    _鉴权(k, authorization)
    book = _按书id定位(book_id)
    from 质检报告生成 import 计算报告路径
    md_p, js_p = 计算报告路径(book['路径'])
    if js_p.is_file():
        try:
            data = json.loads(js_p.read_text(encoding='utf-8'))
            return {
                'exists': True,
                'format': 'v2',
                'md_exists': md_p.is_file(),
                'report': data,
            }
        except Exception as e:
            _log.debug(f'解析质检 JSON 失败 ({js_p}): {type(e).__name__}: {e}')
    # 兼容旧版 .txt.质检报告.txt
    legacy_p = Path(book['路径'] + '.质检报告.txt')
    if legacy_p.is_file():
        return {
            'exists': True,
            'format': 'legacy_txt',
            'md_exists': False,
            'legacy_text': legacy_p.read_text(encoding='utf-8', errors='replace'),
        }
    return {'exists': False, 'format': None, 'md_exists': False}


@router.get('/books/{book_id}/qc/markdown')
def 读随书质检Markdown(book_id: str, k: Optional[str] = None,
                 authorization: Optional[str] = Header(default=None)):
    _鉴权(k, authorization)
    book = _按书id定位(book_id)
    from 质检报告生成 import 计算报告路径
    md_p, _ = 计算报告路径(book['路径'])
    if not md_p.is_file():
        raise HTTPException(status_code=404, detail='该书尚无新版 Markdown 质检报告')
    return PlainTextResponse(md_p.read_text(encoding='utf-8', errors='replace'),
                             media_type='text/markdown; charset=utf-8')


@router.post('/books/{book_id}/rewash')
def 单本无损重洗(book_id: str, body: Optional[dict] = None,
           k: Optional[str] = None,
           authorization: Optional[str] = Header(default=None)):
    _鉴权(k, authorization)
    book = _按书id定位(book_id)
    payload = body if isinstance(body, dict) else {}
    from 净化规则 import 无损重洗成品
    try:
        res = 无损重洗成品(
            book['路径'],
            规则列表=payload.get('rules'),
            启用跨章去噪=bool(payload.get('use_cross_denoise', True)),
            语种=str(payload.get('language', 'auto') or 'auto'),
            同时导出EPUB=bool(payload.get('export_epub', False)),
            备份原文件=bool(payload.get('backup', True)),
        )
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f'无损重洗失败: {e}')
    _事件总线.发布('book_rewashed', {'book_id': book_id, '书名': res.get('书名', '')})
    return {'ok': True, '结果': res}


# ---------------------------------------------------------------- 4. 净化规则编辑器
@router.get('/rules')
def 获取净化规则(k: Optional[str] = None,
           authorization: Optional[str] = Header(default=None)):
    _鉴权(k, authorization)
    from 净化规则 import 加载净化规则
    return {'规则': 加载净化规则()}


@router.put('/rules')
def 更新净化规则(body: dict, k: Optional[str] = None,
           authorization: Optional[str] = Header(default=None)):
    _鉴权(k, authorization)
    if not isinstance(body, dict) or not isinstance(body.get('规则', body.get('rules')), list):
        raise HTTPException(status_code=400, detail='请提供 规则 / rules 数组')
    原始 = body.get('规则') if '规则' in body else body.get('rules')
    from 净化规则 import 保存净化规则, 加载净化规则
    保存净化规则(原始)
    最新 = 加载净化规则()
    _事件总线.发布('rules_updated', {'count': len(最新)})
    return {'ok': True, '规则': 最新}


@router.post('/rules/import-legado')
def 导入Legado规则接口(body: dict, k: Optional[str] = None,
                 authorization: Optional[str] = Header(default=None)):
    _鉴权(k, authorization)
    if not isinstance(body, dict) or 'data' not in body:
        raise HTTPException(status_code=400, detail='缺少 data 字段')
    from 净化规则 import 导入Legado规则, 加载净化规则, 保存净化规则
    try:
        新规则 = 导入Legado规则(body['data'])
    except Exception as e:
        raise HTTPException(status_code=400, detail=f'规则 JSON 解析失败: {e}')
    if body.get('merge', False):
        现有 = 加载净化规则()
        已见id = {r['id'] for r in 现有}
        for r in 新规则:
            if r['id'] not in 已见id:
                现有.append(r)
        保存净化规则(现有)
        return {'ok': True, '导入数': len(新规则), '总规则数': len(现有), '规则': 现有}
    return {'ok': True, '导入数': len(新规则), '规则': 新规则}


@router.post('/rules/preview')
def 预览净化规则(body: dict, k: Optional[str] = None,
           authorization: Optional[str] = Header(default=None)):
    _鉴权(k, authorization)
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail='请求体须为 JSON 对象')
    from 净化规则 import 加载净化规则, 预览净化差异
    文本 = str(body.get('text', '') or '')
    规则 = body.get('rules')
    if 规则 is None:
        规则 = 加载净化规则()
    return 预览净化差异(
        文本, 规则,
        书名=str(body.get('title', '') or ''),
        域名=str(body.get('domain', '') or ''),
        上下文行=int(body.get('context', 2) or 2),
    )


# ---------------------------------------------------------------- 5. 站点配置管理
def _用户站点配置路径() -> Path:
    from _path_utils import resolve_data_file
    return Path(resolve_data_file('站点配置.json', copy_default_from_resource_if_missing=False))


def _读用户站点配置() -> list:
    """读取用户自定义站点配置，统一返回全库约定的 list[dict] 结构。

    兼容迁移: 若旧版本曾误写成 {"sites": {domain: rule}} 字典，自动展开回 list[dict]。
    """
    p = _用户站点配置路径()
    if not p.is_file():
        return []
    try:
        d = json.loads(p.read_text(encoding='utf-8'))
        if isinstance(d, list):
            return [item for item in d if isinstance(item, dict) and item.get('domain')]
        if isinstance(d, dict) and isinstance(d.get('sites'), dict):
            migrated = []
            for dom, rule in sorted(d['sites'].items()):
                if isinstance(rule, dict):
                    item = {'domain': str(dom).strip().lower(), **rule}
                    migrated.append(item)
            return migrated
    except Exception as e:
        _log.debug(f'读取站点配置失败 ({p}): {type(e).__name__}: {e}')
    return []


def _规范化站点条目(domain: str, body: dict, existing: Optional[dict] = None) -> dict:
    """将请求载荷归一化为 sites_config / 选择器自愈 兼容的标准条目。"""
    entry = dict(existing) if isinstance(existing, dict) else {}
    entry['domain'] = domain
    for k2, v in body.items():
        if k2 in ('domain', 'content_selector'):
            continue
        if v is not None:
            entry[k2] = v
    # 兼容前端单数 content_selector 字符串与标准 content_selectors 列表
    raw_sels = body.get('content_selectors')
    single_sel = body.get('content_selector')
    if isinstance(raw_sels, list):
        sels = [str(x).strip() for x in raw_sels if str(x or '').strip()]
        if sels:
            entry['content_selectors'] = sels
        else:
            entry.pop('content_selectors', None)
    elif isinstance(single_sel, str):
        sels = [x.strip() for x in single_sel.split(',') if x.strip()]
        if sels:
            entry['content_selectors'] = sels
        else:
            entry.pop('content_selectors', None)
    if not entry.get('pattern'):
        entry['pattern'] = 'html_selector'
    return entry


def _写用户站点配置(items: list) -> None:
    from 净化规则 import _原子写字节
    p = _用户站点配置路径()
    _原子写字节(p, (json.dumps(items, ensure_ascii=False, indent=2) + '\n').encode('utf-8'))
    try:
        import sites_config
        sites_config.reload_runtime_config()
    except Exception as e:
        _log.debug(f'热重载站点配置失败: {type(e).__name__}: {e}')


@router.get('/sites')
def 获取站点列表(k: Optional[str] = None,
           authorization: Optional[str] = Header(default=None)):
    _鉴权(k, authorization)
    items = _读用户站点配置()
    适配器数 = 0
    try:
        import sites_config
        if hasattr(sites_config, 'load_adapters'):
            sites_config.load_adapters()
        适配器字典 = getattr(sites_config, 'ADAPTERS', None) or {}
        适配器数 = len(适配器字典)
    except Exception as e:
        _log.debug(f'读取适配器统计失败: {type(e).__name__}: {e}')
    列表 = []
    for item in sorted(items, key=lambda x: str(x.get('domain', '')).lower()):
        out = dict(item)
        sels = out.get('content_selectors')
        if isinstance(sels, list) and sels and not out.get('content_selector'):
            out['content_selector'] = ', '.join(str(x) for x in sels if x)
        列表.append(out)
    return {'站点': 列表, '总数': len(列表), '已加载适配器数': 适配器数}


@router.post('/sites')
def 保存站点规则(body: dict, k: Optional[str] = None,
           authorization: Optional[str] = Header(default=None)):
    _鉴权(k, authorization)
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail='请求体须为 JSON 对象')
    domain = str(body.get('domain', '') or '').strip().lower()
    if not domain or '/' in domain or ' ' in domain:
        raise HTTPException(status_code=400, detail='请提供合法的 domain')
    items = _读用户站点配置()
    idx = next((i for i, it in enumerate(items) if str(it.get('domain', '')).strip().lower() == domain), -1)
    updated = _规范化站点条目(domain, body, existing=items[idx] if idx >= 0 else None)
    if idx >= 0:
        items[idx] = updated
    else:
        items.append(updated)
    _写用户站点配置(items)
    _事件总线.发布('sites_updated', {'domain': domain, 'action': 'upsert'})
    return {'ok': True, 'domain': domain, '站点': updated}


@router.delete('/sites/{domain}')
def 删除站点规则(domain: str, k: Optional[str] = None,
           authorization: Optional[str] = Header(default=None)):
    _鉴权(k, authorization)
    dom = (domain or '').strip().lower()
    items = _读用户站点配置()
    新列表 = [it for it in items if str(it.get('domain', '')).strip().lower() != dom]
    if len(新列表) == len(items):
        raise HTTPException(status_code=404, detail='站点规则不存在')
    _写用户站点配置(新列表)
    _事件总线.发布('sites_updated', {'domain': dom, 'action': 'delete'})
    return {'ok': True, 'domain': dom}


# ---------------------------------------------------------------- 6. 自愈与广告词审核
@router.get('/heal/suggestions')
def 获取自愈与广告词待审(k: Optional[str] = None,
                authorization: Optional[str] = Header(default=None)):
    _鉴权(k, authorization)
    选择器待审 = []
    广告词待审 = []
    try:
        import 选择器自愈 as _heal
        选择器待审 = list(_heal.列出待审() or [])
    except Exception as e:
        _log.debug(f'读取选择器自愈待审失败: {type(e).__name__}: {e}')
    try:
        import 广告词自学习 as _ad
        raw = _ad.列出待审广告词()
        if isinstance(raw, dict):
            for dom, info in raw.items():
                if hasattr(_ad, '待审词条'):
                    for row in (_ad.待审词条(dom) or []):
                        if isinstance(row, dict):
                            广告词待审.append({
                                'domain': dom,
                                '文本': str(row.get('词', row.get('文本', '')) or ''),
                                '次数': int(row.get('次数', 1) or 1),
                                '样本': row.get('样本', []),
                            })
                elif isinstance(info, dict) and isinstance(info.get('词语'), dict):
                    for word, meta in info['词语'].items():
                        广告词待审.append({
                            'domain': dom,
                            '文本': str(word),
                            '次数': int((meta or {}).get('次数', 1) or 1),
                        })
        elif isinstance(raw, list):
            广告词待审 = list(raw)
    except Exception as e:
        _log.debug(f'读取广告词待审失败: {type(e).__name__}: {e}')
    return {'选择器建议': 选择器待审, '广告词候选': 广告词待审}


@router.post('/heal/action')
def 处理自愈或广告词审核(body: dict, k: Optional[str] = None,
                 authorization: Optional[str] = Header(default=None)):
    _鉴权(k, authorization)
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail='请求体须为 JSON 对象')
    kind = str(body.get('kind', '') or '')
    action = str(body.get('action', '') or '')
    domain = str(body.get('domain', '') or '').strip()
    if kind not in ('selector', 'adword') or action not in ('accept', 'ignore') or not domain:
        raise HTTPException(status_code=400, detail='参数非法: 需提供 kind(selector|adword), action(accept|ignore), domain')
    if kind == 'selector':
        import 选择器自愈 as _heal
        ok, msg = (_heal.采纳建议(domain) if action == 'accept' else _heal.拒绝建议(domain))
    else:
        word = str(body.get('text', body.get('word', '')) or '')
        if not word:
            raise HTTPException(status_code=400, detail='adword 审核缺少 text 参数')
        import 广告词自学习 as _ad
        ok, msg = (_ad.采纳广告词(domain, word) if action == 'accept' else _ad.拒绝广告词(domain, word))
    if not ok:
        raise HTTPException(status_code=400, detail=str(msg or '操作失败'))
    _事件总线.发布('heal_updated', {'kind': kind, 'domain': domain, 'action': action})
    return {'ok': True, '消息': msg}


# ---------------------------------------------------------------- 7. 死书清单与历史
@router.get('/deadbooks')
def 获取死书清单(status: str = '', kind: str = '', k: Optional[str] = None,
           authorization: Optional[str] = Header(default=None)):
    _鉴权(k, authorization)
    try:
        import 死书处理 as _dead
        items = _dead.列出(状态=status, 类型=kind)
    except Exception as e:
        _log.debug(f'读取死书清单失败: {type(e).__name__}: {e}')
        items = []
    return {'清单': items, '总数': len(items)}


@router.post('/deadbooks/action')
def 处置死书条目(body: dict, k: Optional[str] = None,
           authorization: Optional[str] = Header(default=None)):
    _鉴权(k, authorization)
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail='请求体须为 JSON 对象')
    action = str(body.get('action', '') or '')
    raw_key = str(body.get('key', '') or '').strip()
    raw_url = str(body.get('url', '') or '').strip()
    if not (raw_key or raw_url) or action not in ('ignore', 'restore', 'remove', 'delete'):
        raise HTTPException(status_code=400, detail='需提供 key/url 与合法 action(ignore|restore|remove|delete)')
    import 死书处理 as _dead
    # 兼容哈希键与原始网址双向解析: ignore/remove 需哈希键，restore/delete 需网址
    hash_key = raw_key
    target_url = raw_url
    try:
        for rec in (_dead.列出() or []):
            if raw_key and rec.get('键') == raw_key:
                target_url = target_url or str(rec.get('网址', '') or '')
                break
            if (raw_url or raw_key) and rec.get('网址') == (raw_url or raw_key):
                hash_key = str(rec.get('键', '') or '') or hash_key
                target_url = str(rec.get('网址', '') or '')
                break
    except Exception as e:
        _log.debug(f'反查死书条目键失败(回退原入参): {type(e).__name__}: {e}')

    if action == 'ignore':
        ok = _dead.设状态(hash_key or target_url, '已忽略')
        res = {'ok': bool(ok)}
    elif action == 'restore':
        res = {'ok': True, '详情': _dead.标记已恢复(target_url or hash_key)}
    elif action == 'remove':
        res = {'ok': bool(_dead.移除记录(hash_key or target_url))}
    else:
        from .服务 import _任务管理器
        mgr = _任务管理器()
        task_id = str(body.get('task_id', '') or '').strip()
        delete_file = bool(body.get('delete_file', False))
        if not task_id and target_url:
            with mgr._lock:
                for tid, t in mgr.tasks.items():
                    if t.url == target_url:
                        task_id = tid
                        break
        详情 = _dead.删除书记录(
            target_url or hash_key,
            task_manager=mgr,
            任务id=task_id,
            delete_file=delete_file,
        )
        if hash_key:
            _dead.设状态(hash_key, '已删除')
        if delete_file:
            _事件总线.发布('books_updated', {'action': 'deadbook_delete'})
        res = {'ok': True, '删文件': delete_file, '详情': 详情}
    _事件总线.发布('deadbooks_updated', {'action': action})
    return res


@router.get('/history')
def 获取历史记录(q: str = '', limit: int = 100, k: Optional[str] = None,
           authorization: Optional[str] = Header(default=None)):
    _鉴权(k, authorization)
    limit = max(1, min(500, int(limit or 100)))
    kw = (q or '').strip().lower()
    站点记录 = []
    try:
        from 站点历史 import 取站点历史
        sh = 取站点历史()
        lock = getattr(sh, '_io_lock', None)
        if lock is not None:
            with lock:
                raw = dict(getattr(sh, '_数据', None) or getattr(sh, '_data', None) or {})
        else:
            raw = dict(getattr(sh, '_数据', None) or getattr(sh, '_data', None) or {})
        for dom, info in raw.items():
            if not isinstance(info, dict):
                continue
            if kw and kw not in dom.lower() and kw not in json.dumps(info, ensure_ascii=False).lower():
                continue
            站点记录.append({'域名': dom, **info})
        站点记录.sort(key=lambda x: str(x.get('最近抓取', x.get('最近时间', ''))), reverse=True)
    except Exception as e:
        _log.debug(f'读取站点历史失败: {type(e).__name__}: {e}')
    return {'站点历史': 站点记录[:limit], '总数': len(站点记录)}


# ---------------------------------------------------------------- 8. 设置与双语偏好
@router.get('/settings')
def 获取设置(request: Request, k: Optional[str] = None,
         authorization: Optional[str] = Header(default=None)):
    _鉴权(k, authorization)
    cfg = copy.deepcopy(取配置())
    if not _是否本机请求(request):
        cfg['token'] = '***'
    return {
        '偏好': _取界面偏好全部(),
        '远控配置': cfg,
    }


@router.put('/settings')
def 更新设置(body: dict, request: Request, k: Optional[str] = None,
         authorization: Optional[str] = Header(default=None)):
    _鉴权(k, authorization)
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail='请求体须为 JSON 对象')
    允许偏好键 = {'语言', '主题', '动效', '关闭行为', '默认输出目录', '默认线程', '默认延迟', '默认导出EPUB', '默认保留快照'}
    偏好入参 = body.get('偏好') or body.get('preferences')
    if isinstance(偏好入参, dict):
        import 界面偏好 as _pref
        for key, val in 偏好入参.items():
            if key not in 允许偏好键:
                continue
            if key == '语言' and val not in ('zh-CN', 'en-US'):
                raise HTTPException(status_code=400, detail='语言仅支持 zh-CN / en-US')
            if key == '主题' and val not in ('light', 'dark', 'system'):
                raise HTTPException(status_code=400, detail='主题仅支持 light / dark / system')
            if key == '关闭行为' and val not in ('ask', 'tray', 'exit'):
                raise HTTPException(status_code=400, detail='关闭行为仅支持 ask / tray / exit')
            if key == '默认线程':
                try:
                    if isinstance(val, bool):
                        raise ValueError('bool')
                    val = max(1, min(32, int(val)))
                except (TypeError, ValueError):
                    raise HTTPException(status_code=400, detail='默认线程须为 1~32 的整数')
            if key == '默认延迟':
                try:
                    if isinstance(val, bool):
                        raise ValueError('bool')
                    fval = float(val)
                    if not math.isfinite(fval):
                        raise ValueError('non-finite')
                    val = max(0.0, min(60.0, fval))
                except (TypeError, ValueError):
                    raise HTTPException(status_code=400, detail='默认延迟须为 0~60 的有限数字')
            if key == '默认输出目录':
                if not _是否本机请求(request):
                    raise HTTPException(status_code=403, detail='默认输出目录仅限本机修改')
                val = str(val or '').strip()
                if '://' in val or val.startswith(('\\\\', '//')):
                    raise HTTPException(status_code=400, detail='默认输出目录必须为本地文件夹路径')
                if val and os.path.isfile(val):
                    raise HTTPException(status_code=400, detail='默认输出目录不能指向已有文件')
                if not val:
                    val = get_default_output_dir()
            _pref.设置(key, val)

    远控入参 = body.get('远控配置') or body.get('remote')
    if isinstance(远控入参, dict):
        if not _是否本机请求(request):
            raise HTTPException(status_code=403, detail='远控服务配置仅限本机修改')
        cfg = copy.deepcopy(取配置())
        if '启用' in 远控入参:
            if not isinstance(远控入参['启用'], bool):
                raise HTTPException(status_code=400, detail='远控启用须为布尔值')
            cfg['启用'] = 远控入参['启用']
        if '端口' in 远控入参:
            try:
                if isinstance(远控入参['端口'], bool):
                    raise ValueError('bool')
                port_i = int(远控入参['端口'])
                if not (1 <= port_i <= 65535):
                    raise ValueError('range')
            except (TypeError, ValueError):
                raise HTTPException(status_code=400, detail='远控端口须为 1~65535 的整数')
            cfg['端口'] = port_i
        if '绑定' in 远控入参:
            if not isinstance(远控入参['绑定'], str) or not 远控入参['绑定'].strip():
                raise HTTPException(status_code=400, detail='远控绑定地址无效')
            cfg['绑定'] = 远控入参['绑定'].strip()
        if '外链前缀' in 远控入参:
            if not isinstance(远控入参['外链前缀'], str):
                raise HTTPException(status_code=400, detail='外链前缀须为字符串')
            cfg['外链前缀'] = 远控入参['外链前缀'].strip()
        if '推送' in 远控入参:
            if not isinstance(远控入参['推送'], dict):
                raise HTTPException(status_code=400, detail='推送配置须为对象')
            cfg['推送'] = 远控入参['推送']
        if not 保存配置(cfg):
            raise HTTPException(status_code=500, detail='保存远控配置失败')

    最新偏好 = _取界面偏好全部()
    _事件总线.发布('settings_updated', 最新偏好)
    return {'ok': True, '偏好': 最新偏好}


# ---------------------------------------------------------------- 9. 书库自定义分组持久化
_书库分组锁 = threading.Lock()


def _书库分组路径() -> Path:
    return Path(get_state_root()) / '数据' / '书库分组.json'


def _读原始书库配置() -> dict:
    p = _书库分组路径()
    if not p.is_file():
        return {}
    try:
        raw = json.loads(p.read_text(encoding='utf-8'))
        return raw if isinstance(raw, dict) else {}
    except Exception as e:
        _log.debug(f'读取书库分组失败 ({p}): {type(e).__name__}: {e}')
        return {}


def 读已隐藏书目() -> dict:
    """读取用户"仅从书库移除（保留本地文件）"的隐藏映射 ({book_id: mtime})。"""
    raw = _读原始书库配置()
    hidden = {}
    for bid, mt in (raw.get('已隐藏') or {}).items():
        b = str(bid or '').strip()
        if not b:
            continue
        try:
            hidden[b] = int(mt)
        except (TypeError, ValueError):
            hidden[b] = 0
    return hidden


def 读全部书库分组() -> dict:
    """读取书库自定义分组数据 ({分组列表: [...], 书籍分组: {book_id: group}})。"""
    raw = _读原始书库配置()
    if not raw:
        return {'分组列表': [], '书籍分组': {}}
    groups = []
    seen = set()
    for g in (raw.get('分组列表') or []):
        name = str(g or '').strip()
        if name and name not in seen:
            seen.add(name)
            groups.append(name)
    book_map = {}
    for bid, g in (raw.get('书籍分组') or {}).items():
        b = str(bid or '').strip()
        gn = str(g or '').strip()
        if b and gn:
            book_map[b] = gn
            if gn not in seen:
                seen.add(gn)
                groups.append(gn)
    return {'分组列表': groups, '书籍分组': book_map}


def _写书库分组(data: dict, 已隐藏: Optional[dict] = None) -> dict:
    """原子落盘书库自定义分组配置 (tmp + os.replace + 跨进程写锁)，自动保留已隐藏书目表。"""
    groups = []
    seen = set()
    for g in (data.get('分组列表') or []):
        name = str(g or '').strip()
        if name and name not in seen:
            seen.add(name)
            groups.append(name)
    book_map = {}
    for bid, g in (data.get('书籍分组') or {}).items():
        b = str(bid or '').strip()
        gn = str(g or '').strip()
        if b and gn and gn in seen:
            book_map[b] = gn
    hidden_map = dict(读已隐藏书目()) if 已隐藏 is None else dict(已隐藏)
    cleaned = {'分组列表': groups, '书籍分组': book_map}
    to_save = dict(cleaned)
    if hidden_map:
        to_save['已隐藏'] = hidden_map
    p = _书库分组路径().resolve()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(f'{p.name}.tmp.{os.getpid()}.{threading.get_ident()}')
    payload = json.dumps(to_save, ensure_ascii=False, indent=2) + '\n'
    try:
        from 文件锁 import 写锁
        with 写锁(str(p)):
            tmp.write_text(payload, encoding='utf-8')
            os.replace(tmp, p)
    except ImportError:
        tmp.write_text(payload, encoding='utf-8')
        os.replace(tmp, p)
    return cleaned


@router.delete('/books/{book_id}')
def 删除书库书籍(book_id: str, delete_file: bool = False,
           k: Optional[str] = None,
           authorization: Optional[str] = Header(default=None)):
    """删除书库中的单本书（默认仅从书库/书架/分组移除、保留磁盘文件；delete_file=true 时移入系统回收站）。"""
    _鉴权(k, authorization)
    from .服务 import _扫结果目录, _扫漫画目录, _任务管理器, _额外扫描根目录, _章节缓存, _章节缓存锁
    target = None
    kind = '小说'
    for item in _扫结果目录():
        if item.get('id') == book_id:
            target = item
            kind = '小说'
            break
    if target is None:
        for item in _扫漫画目录():
            if item.get('id') == book_id:
                target = item
                kind = '漫画'
                break
    if target is None:
        raise HTTPException(status_code=404, detail='书籍不存在')

    target_path = os.path.abspath(str(target.get('路径') or ''))
    if delete_file and target_path:
        mgr = _任务管理器()
        norm_target = os.path.normcase(target_path)
        with mgr._lock:
            for t in mgr.tasks.values():
                if t.status in ('running', 'pending') or (t.thread is not None and t.thread.is_alive()):
                    out_fp = (t.output_file or '').strip()
                    if out_fp and os.path.normcase(os.path.abspath(out_fp)) == norm_target:
                        raise HTTPException(status_code=409, detail='该书正在抓取中，请先停止任务后再删除本地文件')

    detail = {'已删除': [], '失败': [], '跳过': [], '总数': 0, '回收站': True}
    if delete_file and target_path:
        from 本地文件清理 import 清理本地产物
        allowed_roots = _额外扫描根目录(get_default_output_dir())
        detail = 清理本地产物(target_path, allowed_roots=allowed_roots, 品类=kind)
        if detail.get('失败') and os.path.exists(target_path):
            err = detail['失败'][0].get('错误', '未知错误')
            raise HTTPException(status_code=500, detail=f'移入回收站失败: {err}')
        with _章节缓存锁:
            _章节缓存.pop(target_path, None)
            for p in (detail.get('已删除') or []):
                _章节缓存.pop(p, None)

    # 同步清理书架记录与分组/隐藏状态
    try:
        import 书架 as _shelf
        if target_path:
            _shelf.按路径移除(target_path)
        if target.get('目录URL'):
            _shelf.移除(str(target['目录URL']), 品类=kind)
    except Exception as e:
        _log.debug(f'删除书库书籍时清理书架记录失败: {type(e).__name__}: {e}')

    with _书库分组锁:
        group_data = 读全部书库分组()
        hidden_map = 读已隐藏书目()
        group_data['书籍分组'].pop(book_id, None)
        if delete_file:
            hidden_map.pop(book_id, None)
        else:
            hidden_map[book_id] = int(target.get('修改时间') or 0)
        _写书库分组(group_data, 已隐藏=hidden_map)

    _事件总线.发布('books_updated', {
        'action': 'delete',
        'book_id': book_id,
        'delete_file': bool(delete_file),
    })
    return {
        'ok': True,
        '删文件': bool(delete_file),
        '已删文件数': int(detail.get('总数', 0)),
        '已删文件': [os.path.basename(p) for p in (detail.get('已删除') or [])],
        '删文件失败': [
            {'文件名': f.get('文件名', ''), '错误': f.get('错误', '')}
            for f in (detail.get('失败') or [])
        ],
    }


@router.get('/library/groups')
def 获取书库分组(k: Optional[str] = None,
           authorization: Optional[str] = Header(default=None)):
    _鉴权(k, authorization)
    return 读全部书库分组()


@router.post('/library/groups')
def 新建书库分组(body: dict, k: Optional[str] = None,
           authorization: Optional[str] = Header(default=None)):
    _鉴权(k, authorization)
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail='请求体须为 JSON 对象')
    name = str(body.get('name', body.get('名称', '')) or '').strip()
    if not name or len(name) > 40:
        raise HTTPException(status_code=400, detail='分组名称需为 1~40 个字符')
    with _书库分组锁:
        data = 读全部书库分组()
        if name not in data['分组列表']:
            data['分组列表'].append(name)
        saved = _写书库分组(data)
    _事件总线.发布('library_groups_updated', {'action': 'create', 'name': name})
    return {'ok': True, **saved}


@router.put('/library/groups/rename')
def 重命名书库分组(body: dict, k: Optional[str] = None,
            authorization: Optional[str] = Header(default=None)):
    _鉴权(k, authorization)
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail='请求体须为 JSON 对象')
    old_name = str(body.get('old_name', '') or '').strip()
    new_name = str(body.get('new_name', '') or '').strip()
    if not old_name or not new_name or len(new_name) > 40:
        raise HTTPException(status_code=400, detail='请提供有效的原分组名与新分组名 (1~40 字符)')
    with _书库分组锁:
        data = 读全部书库分组()
        if old_name not in data['分组列表']:
            raise HTTPException(status_code=404, detail='原分组不存在')
        data['分组列表'] = [new_name if g == old_name else g for g in data['分组列表']]
        for bid, g in list(data['书籍分组'].items()):
            if g == old_name:
                data['书籍分组'][bid] = new_name
        saved = _写书库分组(data)
    _事件总线.发布('library_groups_updated', {'action': 'rename', 'old': old_name, 'new': new_name})
    return {'ok': True, **saved}


@router.delete('/library/groups/{group_name:path}')
def 删除书库分组(group_name: str, k: Optional[str] = None,
           authorization: Optional[str] = Header(default=None)):
    """删除分组标签 (不会删除任何本地书文件，原组内书籍自动归为未分组)。"""
    _鉴权(k, authorization)
    name = (group_name or '').strip()
    if not name:
        raise HTTPException(status_code=400, detail='分组名不能为空')
    with _书库分组锁:
        data = 读全部书库分组()
        if name not in data['分组列表']:
            raise HTTPException(status_code=404, detail='分组不存在')
        data['分组列表'] = [g for g in data['分组列表'] if g != name]
        data['书籍分组'] = {bid: g for bid, g in data['书籍分组'].items() if g != name}
        saved = _写书库分组(data)
    _事件总线.发布('library_groups_updated', {'action': 'delete', 'name': name})
    return {'ok': True, **saved}


@router.put('/library/books/{book_id}/group')
def 设置书籍分组(book_id: str, body: dict, k: Optional[str] = None,
           authorization: Optional[str] = Header(default=None)):
    _鉴权(k, authorization)
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail='请求体须为 JSON 对象')
    bid = (book_id or '').strip()
    if not bid:
        raise HTTPException(status_code=400, detail='缺少 book_id')
    group = str(body.get('group', body.get('分组', '')) or '').strip()
    if len(group) > 40:
        raise HTTPException(status_code=400, detail='分组名不得超过 40 个字符')
    with _书库分组锁:
        data = 读全部书库分组()
        if group:
            if group not in data['分组列表']:
                data['分组列表'].append(group)
            data['书籍分组'][bid] = group
        else:
            data['书籍分组'].pop(bid, None)
        saved = _写书库分组(data)
    _事件总线.发布('library_groups_updated', {'action': 'assign', 'book_id': bid, 'group': group})
    return {'ok': True, 'book_id': bid, 'group': group, **saved}


@router.post('/library/books/batch-group')
def 批量设置书籍分组(body: dict, k: Optional[str] = None,
             authorization: Optional[str] = Header(default=None)):
    _鉴权(k, authorization)
    if not isinstance(body, dict) or not isinstance(body.get('book_ids'), list):
        raise HTTPException(status_code=400, detail='请提供 book_ids 列表')
    group = str(body.get('group', body.get('分组', '')) or '').strip()
    if len(group) > 40:
        raise HTTPException(status_code=400, detail='分组名不得超过 40 个字符')
    ids = [str(x).strip() for x in body['book_ids'] if str(x or '').strip()]
    with _书库分组锁:
        data = 读全部书库分组()
        if group and group not in data['分组列表']:
            data['分组列表'].append(group)
        for bid in ids:
            if group:
                data['书籍分组'][bid] = group
            else:
                data['书籍分组'].pop(bid, None)
        saved = _写书库分组(data)
    _事件总线.发布('library_groups_updated', {'action': 'batch_assign', 'count': len(ids), 'group': group})
    return {'ok': True, 'count': len(ids), 'group': group, **saved}


# ---------------------------------------------------------------- 10. 仅本机原生文件操作
def _弹出本地目录选择框(initial_dir: str = '') -> str:
    """用标准库 tkinter 弹出原生目录选择器 (仅在无 pywebview 桥接时作为本机回退)。"""
    start_dir = initial_dir if (initial_dir and os.path.isdir(initial_dir)) else get_default_output_dir()
    import tkinter as tk
    from tkinter import filedialog
    root = tk.Tk()
    try:
        root.withdraw()
        try:
            root.attributes('-topmost', True)
        except Exception as e:
            _log.debug(f'设置目录框置顶失败(忽略): {type(e).__name__}: {e}')
        chosen = filedialog.askdirectory(initialdir=start_dir, title='选择输出目录')
        return str(chosen or '').strip()
    finally:
        root.destroy()


def _打开本地路径(target_path: str) -> dict:
    """安全地在系统文件管理器中打开本地目录或选中已有文件 (绝不执行程序或外部协议/UNC)。"""
    raw = str(target_path or '').strip()
    if not raw:
        raw = str(_取界面偏好全部().get('默认输出目录') or get_default_output_dir())
    if '://' in raw or raw.startswith(('\\\\', '//')):
        raise HTTPException(status_code=400, detail='仅允许打开本地文件系统路径（禁止协议与 UNC 共享路径）')
    resolved = Path(raw).expanduser().resolve()
    if not resolved.exists():
        # 若文件尚未落盘但上级目录存在，则打开上级目录
        if resolved.parent.exists():
            resolved = resolved.parent
        else:
            fallback = Path(get_default_output_dir()).resolve()
            fallback.mkdir(parents=True, exist_ok=True)
            resolved = fallback
    is_file = resolved.is_file()
    target_dir = resolved.parent if is_file else resolved
    try:
        if sys.platform == 'win32':
            if is_file and ',' not in str(resolved):
                subprocess.Popen(['explorer.exe', '/select,', str(resolved)])
            else:
                os.startfile(str(target_dir))  # type: ignore[attr-defined]
        elif sys.platform == 'darwin':
            args = ['open', '-R', str(resolved)] if is_file else ['open', str(target_dir)]
            subprocess.Popen(args)
        else:
            subprocess.Popen(['xdg-open', str(target_dir)])
    except Exception as e:
        _log.debug(f'打开本地文件管理器失败 ({resolved}): {type(e).__name__}: {e}')
        raise HTTPException(status_code=500, detail=f'打开文件夹失败: {e}')
    return {'ok': True, 'path': str(resolved), 'selected_file': is_file}


@router.post('/local/pick-folder')
def 本机选择目录(request: Request, body: Optional[dict] = None,
           k: Optional[str] = None,
           authorization: Optional[str] = Header(default=None)):
    _鉴权(k, authorization)
    if not _是否本机请求(request):
        raise HTTPException(status_code=403, detail='仅本机桌面端支持调用目录选择器')
    payload = body if isinstance(body, dict) else {}
    initial_dir = str(payload.get('initial_dir', '') or '').strip()
    if '://' in initial_dir:
        raise HTTPException(status_code=400, detail='initial_dir 必须为本地路径')
    try:
        chosen = _弹出本地目录选择框(initial_dir)
        return {'ok': True, 'path': chosen, 'cancelled': not bool(chosen)}
    except Exception as e:
        _log.debug(f'调用本机目录选择器失败: {type(e).__name__}: {e}')
        return {'ok': False, 'path': '', 'cancelled': False, 'error': str(e)}


@router.post('/local/open-folder')
def 本机打开目录(request: Request, body: Optional[dict] = None,
           k: Optional[str] = None,
           authorization: Optional[str] = Header(default=None)):
    """在本机资源管理器中打开任务目标文件夹、书籍所在位置或指定本地目录。"""
    _鉴权(k, authorization)
    if not _是否本机请求(request):
        raise HTTPException(status_code=403, detail='仅本机桌面端支持打开本地文件夹')
    payload = body if isinstance(body, dict) else {}
    book_id = str(payload.get('book_id', '') or '').strip()
    task_id = str(payload.get('task_id', '') or '').strip()
    raw_path = str(payload.get('path', '') or '').strip()

    if book_id:
        from .服务 import _按id查书, _按id查漫画
        item = _按id查书(book_id) or _按id查漫画(book_id)
        if item is None:
            raise HTTPException(status_code=404, detail='书籍不存在')
        return _打开本地路径(item['路径'])

    if task_id:
        from .服务 import _任务管理器
        task = _任务管理器().get_task(task_id)
        if task is None:
            raise HTTPException(status_code=404, detail='任务不存在')
        target = ''
        if getattr(task, 'output_file', ''):
            fp = Path(task.output_file)
            if fp.exists():
                target = str(fp)
            elif fp.parent.exists():
                target = str(fp.parent)
        if not target and getattr(task, 'output_dir', ''):
            target = str(task.output_dir)
        return _打开本地路径(target)

    return _打开本地路径(raw_path)


@router.post('/local/window-close-resolve')
def 本机处理关闭确认(request: Request, body: dict,
             k: Optional[str] = None,
             authorization: Optional[str] = Header(default=None)):
    """接收前端关闭确认弹窗结果 ('tray' | 'exit' | 'cancel') 并委派给桌面壳。"""
    _鉴权(k, authorization)
    if not _是否本机请求(request):
        raise HTTPException(status_code=403, detail='仅本机桌面端允许控制窗口关闭行为')
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail='请求体须为 JSON 对象')
    action = str(body.get('action', '') or '').strip().lower()
    remember = bool(body.get('remember', False))
    if action not in ('tray', 'exit', 'cancel'):
        raise HTTPException(status_code=400, detail='action 仅支持 tray / exit / cancel')
    try:
        from desktop_shell import 取活动桌面桥, 保存关闭行为偏好
        bridge = 取活动桌面桥()
    except Exception as e:
        _log.debug(f'获取桌面壳桥接失败: {type(e).__name__}: {e}')
        bridge = None
        保存关闭行为偏好 = None
    if bridge is not None:
        return bridge.resolve_close(action, remember=remember)
    if remember and action in ('tray', 'exit') and callable(保存关闭行为偏好):
        保存关闭行为偏好(action)
    return {'ok': False, 'error': '当前运行在普通浏览器模式，不支持系统托盘隐藏'}
