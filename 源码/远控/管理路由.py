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
import os
from pathlib import Path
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
    host = str(getattr(getattr(request, 'client', None), 'host', '') or '')
    return host in ('127.0.0.1', '::1', 'testclient', 'localhost')


def _读版本号() -> str:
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
    return '2.8.0'


def _取界面偏好全部() -> dict:
    默认 = {
        '语言': 'zh-CN',
        '主题': 'dark',
        '动效': True,
        '默认输出目录': get_default_output_dir(),
        '默认线程': 4,
        '默认延迟': 0.5,
        '默认导出EPUB': False,
        '默认保留快照': True,
    }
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
    from .服务 import _任务管理器, _扫结果目录, _任务快照, 展示地址, 地址提示, 运行中
    mgr = _任务管理器()
    with mgr._lock:
        tasks = list(mgr.tasks.values())
    任务快照列表 = [_任务快照(t) for t in tasks]
    运行数 = sum(1 for t in 任务快照列表 if t['状态'] in ('running', 'pending'))
    完成数 = sum(1 for t in 任务快照列表 if t['状态'] == 'completed')
    失败数 = sum(1 for t in 任务快照列表 if t['状态'] in ('failed', 'error', 'interrupted'))
    书籍数 = len(_扫结果目录())
    偏好 = _取界面偏好全部()

    形态 = 'portable' if is_portable_mode() else ('frozen' if is_frozen() else 'source')
    res = {
        '版本': _读版本号(),
        '形态': 形态,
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
            '输出目录': get_default_output_dir(),
            '状态根': get_state_root(),
        }
    return res


# ---------------------------------------------------------------- 2. 事件驱动 SSE
@router.get('/events/stream')
async def 全局事件流(k: Optional[str] = None,
              authorization: Optional[str] = Header(default=None)):
    """桌面前端 / 手机端事件驱动 SSE: 首帧发任务快照, 有变更即推, 空闲每 15s 保活。"""
    _鉴权(k, authorization)
    from .服务 import _任务管理器, _任务快照, _恢复中断任务
    _恢复中断任务()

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
                try:
                    item = await asyncio.wait_for(q.get(), timeout=1.0)
                    ev_name = item.get('event', 'notice')
                    ev_data = item.get('data', {})
                    yield f"event: {ev_name}\ndata: {json.dumps(ev_data, ensure_ascii=False)}\n\n"
                    # 若有任务相关事件, 顺手检测并刷新任务快照
                    当前 = _取当前快照()
                    新签名 = json.dumps(当前, ensure_ascii=False, sort_keys=True)
                    if 新签名 != 上次签名:
                        上次签名 = 新签名
                        yield f"event: tasks_update\ndata: {json.dumps({'任务': 当前}, ensure_ascii=False)}\n\n"
                    上次心跳 = time.monotonic()
                except asyncio.TimeoutError:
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


def _读用户站点配置() -> dict:
    p = _用户站点配置路径()
    if not p.is_file():
        return {'sites': {}}
    try:
        d = json.loads(p.read_text(encoding='utf-8'))
        if isinstance(d, dict):
            if 'sites' not in d or not isinstance(d['sites'], dict):
                d['sites'] = {}
            return d
    except Exception as e:
        _log.debug(f'读取站点配置失败 ({p}): {type(e).__name__}: {e}')
    return {'sites': {}}


def _写用户站点配置(cfg: dict) -> None:
    from 净化规则 import _原子写字节
    p = _用户站点配置路径()
    _原子写字节(p, (json.dumps(cfg, ensure_ascii=False, indent=2) + '\n').encode('utf-8'))
    try:
        import sites_config
        sites_config.reload_runtime_config()
    except Exception as e:
        _log.debug(f'热重载站点配置失败: {type(e).__name__}: {e}')


@router.get('/sites')
def 获取站点列表(k: Optional[str] = None,
           authorization: Optional[str] = Header(default=None)):
    _鉴权(k, authorization)
    cfg = _读用户站点配置()
    sites = cfg.get('sites') or {}
    适配器数 = 0
    try:
        import sites_config
        适配器字典 = getattr(sites_config, '_ADAPTERS', None) or {}
        适配器数 = len(适配器字典)
    except Exception as e:
        _log.debug(f'读取适配器统计失败: {type(e).__name__}: {e}')
    列表 = []
    for dom, rule in sorted(sites.items()):
        if isinstance(rule, dict):
            列表.append({'domain': dom, **rule})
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
    rule = {k2: v for k2, v in body.items() if k2 != 'domain'}
    cfg = _读用户站点配置()
    cfg['sites'][domain] = rule
    _写用户站点配置(cfg)
    _事件总线.发布('sites_updated', {'domain': domain, 'action': 'upsert'})
    return {'ok': True, 'domain': domain}


@router.delete('/sites/{domain}')
def 删除站点规则(domain: str, k: Optional[str] = None,
           authorization: Optional[str] = Header(default=None)):
    _鉴权(k, authorization)
    dom = (domain or '').strip().lower()
    cfg = _读用户站点配置()
    if dom not in cfg['sites']:
        raise HTTPException(status_code=404, detail='站点规则不存在')
    del cfg['sites'][dom]
    _写用户站点配置(cfg)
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
            for dom, items in raw.items():
                for it in (items or []):
                    广告词待审.append({'domain': dom, **(it if isinstance(it, dict) else {'文本': str(it)})})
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
    key = str(body.get('key', body.get('url', '')) or '').strip()
    if not key or action not in ('ignore', 'restore', 'remove', 'delete'):
        raise HTTPException(status_code=400, detail='需提供 key/url 与合法 action(ignore|restore|remove|delete)')
    import 死书处理 as _dead
    if action == 'ignore':
        ok = _dead.设状态(key, '已忽略')
        res = {'ok': bool(ok)}
    elif action == 'restore':
        res = {'ok': True, '详情': _dead.标记已恢复(key)}
    elif action == 'remove':
        res = {'ok': bool(_dead.移除记录(key))}
    else:
        详情 = _dead.删除书记录(key, 任务id=str(body.get('task_id', '') or ''))
        res = {'ok': True, '详情': 详情}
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
        raw = getattr(sh, '_data', None) or {}
        if isinstance(raw, dict):
            for dom, info in raw.items():
                if not isinstance(info, dict):
                    continue
                if kw and kw not in dom.lower() and kw not in json.dumps(info, ensure_ascii=False).lower():
                    continue
                站点记录.append({'域名': dom, **info})
            站点记录.sort(key=lambda x: str(x.get('最近抓取', '')), reverse=True)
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
    允许偏好键 = {'语言', '主题', '动效', '默认输出目录', '默认线程', '默认延迟', '默认导出EPUB', '默认保留快照'}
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
            if key == '默认线程':
                val = max(1, min(32, int(val)))
            if key == '默认延迟':
                val = max(0.0, min(60.0, float(val)))
            _pref.设置(key, val)

    远控入参 = body.get('远控配置') or body.get('remote')
    if isinstance(远控入参, dict):
        if not _是否本机请求(request):
            raise HTTPException(status_code=403, detail='远控服务配置仅限本机修改')
        cfg = copy.deepcopy(取配置())
        for key in ('启用', '端口', '绑定', '外链前缀', '推送'):
            if key in 远控入参:
                cfg[key] = 远控入参[key]
        if not 保存配置(cfg):
            raise HTTPException(status_code=500, detail='保存远控配置失败')

    最新偏好 = _取界面偏好全部()
    _事件总线.发布('settings_updated', 最新偏好)
    return {'ok': True, '偏好': 最新偏好}
