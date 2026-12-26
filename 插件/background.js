// 拾卷 · 凭据中继 — MV3 service worker (P1, 2026-10-20)
//
// 职责 (与爬虫的分工纪律见 文档/浏览器插件可行性方案.md):
//   ① 从真实浏览器读目标域 Cookie (含 HttpOnly / JS 算出的 —— 这是爬虫拿不到的)
//   ② POST 给本机爬虫 /api/v1/ext/cookies (爬虫写入域 COOKIE 库, 三引擎受益)
//   ③ 每 2 分钟按爬虫侧白名单自动同步一轮 (白名单以爬虫为准)
// 本插件不做解析/不做存储 —— 只是"环境提供者 + 搬运工"。

const 默认端口 = 8760;

function 读存储(键s) {
  // 回调式优先: 夸克等实现的 Promise 版本不完整, 会静默返回 undefined
  return new Promise((resolve) => {
    try {
      chrome.storage.local.get(键s, (v) => {
        try { void chrome.runtime.lastError; } catch (e) { /* 忽略 */ }
        resolve((v && typeof v === 'object') ? v : {});
      });
    } catch (e) {
      resolve({});
    }
  });
}

async function 取配置() {
  const s = await 读存储(['port', 'token']);
  return { port: s.port || 默认端口, token: s.token || '' };
}

async function 调接口(path, method = 'GET', body) {
  const { port, token } = await 取配置();
  if (!token) throw new Error('还没填 token（点右上角设置，从程序"远控"页复制）');
  const resp = await fetch(`http://127.0.0.1:${port}/api/v1/ext${path}`, {
    method,
    headers: {
      'Content-Type': 'application/json',
      'Authorization': `Bearer ${token}`,
    },
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!resp.ok) {
    let detail = '';
    try { detail = (await resp.json()).detail || ''; } catch (e) { detail = await resp.text(); }
    throw new Error(detail || `HTTP ${resp.status}`);
  }
  return resp.json();
}

async function 调任务接口(body) {
  const { port, token } = await 取配置();
  if (!token) throw new Error('还没填 token（在下方设置里填，从程序"远控"页复制）');
  const resp = await fetch(`http://127.0.0.1:${port}/api/v1/tasks`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'Authorization': `Bearer ${token}`,
    },
    body: JSON.stringify(body),
  });
  if (!resp.ok) {
    let detail = '';
    try { detail = (await resp.json()).detail || ''; } catch (e) { detail = await resp.text(); }
    throw new Error(detail || `HTTP ${resp.status}`);
  }
  return resp.json();
}

// 程序没开时: 用自定义协议唤起 (gui_app 启动时注册了 shijuan://)
async function 唤起程序(参数) {
  const q = new URLSearchParams({
    url: 参数.url,
    mode: 参数.mode || 'full',
    start: String(参数.start || ''),
    end: String(参数.end || ''),
  });
  const 协议地址 = `shijuan://crawl?${q.toString()}`;
  // 夸克等浏览器对自定义协议的 tabs.create 支持不一 (会抛/无响应) —— 兜住
  const 建标签 = () => new Promise((resolve, reject) => {
    try {
      chrome.tabs.create({ url: 协议地址, active: true }, (tab) => {
        const 错 = chrome.runtime && chrome.runtime.lastError;
        if (错) return reject(new Error(错.message || String(错)));
        resolve(tab);
      });
    } catch (e) {
      reject(e);
    }
  });
  try {
    await 建标签();
    return 协议地址;
  } catch (e) {
    throw new Error('此浏览器不支持自动唤起（' + String(e.message || e) +
      '），请先手动打开拾卷再点一次「开始抓取」');
  }
}

async function 建抓取任务(参数) {
  const 体 = {
    url: 参数.url,
    mode: 参数.mode === 'range' ? 'range' : 'full',
    resume: true,
    unique_title: true,
    source: '插件',
  };
  if (体.mode === 'range') {
    体.chapter_range = [Number(参数.start), Number(参数.end)];
  }
  try {
    const 结果 = await 调任务接口(体);
    return { ok: true, data: { ...结果, 唤起: false } };
  } catch (e) {
    // 仅纯网络连接失败 (程序未运行) 时走协议唤起; 业务/HTTP 5xx 错误直接报错
    const 文本 = String(e.message || e);
    if (/Failed to fetch|NetworkError|ERR_CONNECTION/i.test(文本)) {
      try {
        await 唤起程序(参数);
        return { ok: true, data: { 唤起: true } };
      } catch (e3) {
        return { ok: false, error: String(e3.message || e3) };
      }
    }
    return { ok: false, error: 文本 };
  }
}

async function 推送域名(domain, url = '') {
  const seen = new Map();
  const 合并 = (list) => {
    for (const c of (list || [])) {
      if (!c || !c.name) continue;
      const key = `${c.name}\t${c.domain || ''}\t${c.path || '/'}`;
      if (!seen.has(key)) seen.set(key, c);
    }
  };
  try {
    // 若有页面 URL (含 https://www.xxx/...), getAll({ url }) 可一并拿到父域 .xxx 的 Cookie
    if (url && /^https?:\/\//i.test(url)) {
      合并(await chrome.cookies.getAll({ url }));
    }
    合并(await chrome.cookies.getAll({ domain }));
    if (seen.size === 0 && domain && !url) {
      try { 合并(await chrome.cookies.getAll({ url: `https://${domain}/` })); } catch (e) { /* 忽略 */ }
    }
  } catch (e) {
    throw new Error('未授予该站点 Cookie 权限，请点「推送当前站 Cookie」授权');
  }
  const cookies = Array.from(seen.values());
  if (cookies.length === 0) {
    throw new Error('该站点没有可推送的 Cookie，或尚未授予访问权限');
  }
  return 调接口('/cookies', 'POST', {
    domain,
    cookies: cookies.map((c) => ({
      name: c.name,
      value: c.value,
      expirationDate: c.expirationDate,
    })),
  });
}

async function 采集标签DOM(tabId) {
  if (!chrome.scripting || !chrome.scripting.executeScript) {
    throw new Error('当前浏览器不支持 chrome.scripting 页面读取接口');
  }
  return new Promise((resolve, reject) => {
    try {
      chrome.scripting.executeScript(
        {
          target: { tabId },
          func: () => ({
            html: document.documentElement ? document.documentElement.outerHTML : '',
            title: document.title || '',
            url: location.href || '',
          }),
        },
        (results) => {
          const 错 = chrome.runtime && chrome.runtime.lastError;
          if (错) return reject(new Error(错.message || String(错)));
          const first = Array.isArray(results) && results[0] ? results[0].result : null;
          if (!first || !first.html) {
            return reject(new Error('未能读取到页面 HTML 内容（请确认已授权该站点）'));
          }
          resolve(first);
        }
      );
    } catch (e) {
      reject(e);
    }
  });
}

async function 推送DOM(参数) {
  const captured = await 采集标签DOM(参数.tabId);
  const html = String(captured.html || '');
  if (!html.trim()) throw new Error('页面 DOM 为空');
  if (new Blob([html]).size > 8 * 1024 * 1024) {
    throw new Error('当前页面 HTML 超过 8MB 上限，无法推送');
  }
  return 调接口('/dom', 'POST', {
    url: captured.url || 参数.url,
    title: captured.title || 参数.title || '',
    kind: 参数.kind === 'catalog' ? 'catalog' : 'chapter',
    html,
  });
}

// ---- 周期同步: 白名单以爬虫侧为准, 逐域推送 (失败静默, 不打扰用户) ----
// 同步周期 (2026-10-23: 5→2 分钟, 让"已连接"状态更实时; 同时兜住没有
// chrome.alarms 的浏览器 —— 顶层抛错会让整个 service worker 失效)
try {
  if (chrome.alarms && chrome.alarms.create) {
    const 确保定时 = () => {
      if (chrome.alarms.get) {
        chrome.alarms.get('凭据同步', (existing) => {
          try { void chrome.runtime.lastError; } catch (e) { /* 忽略 */ }
          if (!existing) {
            chrome.alarms.create('凭据同步', { periodInMinutes: 2 });
          }
        });
      } else {
        chrome.alarms.create('凭据同步', { periodInMinutes: 2 });
      }
    };
    确保定时();
  }
} catch (e) { /* 该浏览器不支持周期任务: 只保留手动推送 */ }

try {
  if (!chrome.alarms || !chrome.alarms.onAlarm) throw new Error('no alarms');
  chrome.alarms.onAlarm.addListener(async (alarm) => {
  if (alarm.name !== '凭据同步') return;
  try {
    const wl = await 调接口('/whitelist');
    for (const d of wl.domains || []) {
      try { await 推送域名(d); } catch (e) { /* 单域失败不影响其他域 */ }
    }
  } catch (e) { /* 爬虫没开 / token 未配置: 静默 */ }
  });
} catch (e) { /* 不支持周期任务: 忽略 */ }

// ---- popup 消息入口 ----
chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  (async () => {
    try {
      if (msg.type === 'ping') {
        sendResponse({ ok: true, data: await 调接口('/ping') });
      } else if (msg.type === 'push') {
        sendResponse({ ok: true, data: await 推送域名(msg.domain, msg.url || '') });
      } else if (msg.type === 'pushDom') {
        sendResponse({ ok: true, data: await 推送DOM(msg) });
      } else if (msg.type === 'crawl') {
        sendResponse(await 建抓取任务(msg));
      } else if (msg.type === 'whitelist') {
        sendResponse({ ok: true, data: await 调接口('/whitelist') });
      } else if (msg.type === 'addWhitelist') {
        const cur = await 调接口('/whitelist');
        const 新 = Array.from(new Set([...(cur.domains || []), msg.domain]));
        sendResponse({ ok: true, data: await 调接口('/whitelist', 'POST', { domains: 新 }) });
      } else {
        sendResponse({ ok: false, error: '未知消息: ' + msg.type });
      }
    } catch (e) {
      sendResponse({ ok: false, error: String(e.message || e) });
    }
  })();
  return true;
});
