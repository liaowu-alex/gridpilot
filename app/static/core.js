'use strict';
const $ = (s) => document.querySelector(s),
  $$ = (s) => [...document.querySelectorAll(s)];
const esc = (x) =>
  String(x ?? '').replace(
    /[&<>"']/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c],
  );
const tabs = {
  overview: ['grid', '运行总览'],
  servers: ['server', '服务器管理'],
  tasks: ['task', '任务中心'],
  queue: ['queue', '调度队列'],
  tools: ['cube', '工具管理'],
  templates: ['layers', '任务工具 · Tools'],
  assets: ['film', '资产库'],
  quality: ['quality', '评测中心'],
  lab: ['pulse', '回归测试'],
  alerts: ['bell', '告警中心'],
  events: ['history', '操作日志'],
  audit: ['audit', '变更记录'],
  users: ['users', '成员管理'],
  settings: ['settings', '工作区设置'],
  account: ['users', '个人资料'],
};
const stages = {
  running: ['运行中', 'blue'],
  queued: ['排队中', 'orange'],
  success: ['已完成', 'green'],
  failed: ['失败', 'red'],
  cancelled: ['已取消', 'gray'],
  held: ['已暂停', 'purple'],
};
const roles = {
  admin: '管理员',
  operator: '调度员',
  designer: '模板设计师',
  tester: '测试员',
  ops: '运维员',
  viewer: '观察员',
};
const prios = ['', '低', '普通', '高', '紧急'];
const colors = {
  green: '#15b88b',
  blue: '#3973fa',
  orange: '#f5a537',
  red: '#f36669',
  gray: '#b4bfd0',
  purple: '#8b69f4',
};
const demo = document.body.dataset.mode === 'demo';
const activeEnv = document.body.dataset.environment || (demo ? 'test' : 'prod');
const envNames = { dev: '开发环境', test: '测试环境', prod: '生产环境' };
const envTitle = (name, simulated = demo) => (simulated ? '本地 · ' : '') + envNames[name];
const prefsKey = 'gp-' + demo;
const prefs = {
  interval: 5,
  limit: 90,
  region: '',
  ...JSON.parse(localStorage.getItem(prefsKey) || '{}'),
};
if (!Number.isInteger(prefs.limit) || prefs.limit < 1 || prefs.limit > 100) prefs.limit = 90;
let S = null,
  page = location.hash.slice(1) || document.body.dataset.page,
  csrf = $('meta[name=csrf-token]').content;
let f = {},
  selected = new Set(),
  chartRange = '24',
  chartMode = 'usage',
  homeTab = 'servers',
  lastUpdate = 0,
  revision = 0,
  toastTimer;
const isAdmin = () => S?.me?.role === 'admin';
const can = (permission) => Boolean(S?.me?.permissions?.includes(permission));
function date(t, fmt = 'full') {
  if (!t) return '—';
  const d = new Date(t * 1000),
    p = (v) => String(v).padStart(2, '0'),
    hm = p(d.getHours()) + ':' + p(d.getMinutes());
  if (fmt === 'hm') return hm;
  if (fmt === 'time') return hm + ':' + p(d.getSeconds());
  return (
    (fmt === 'long' ? d.getFullYear() + '-' : '') +
    p(d.getMonth() + 1) +
    '-' +
    p(d.getDate()) +
    (fmt === 'day' ? '' : ' ' + hm)
  );
}
function ago(t) {
  if (!t) return '从未';
  const d = Math.max(0, S.now - t);
  if (d < 60) return d + ' 秒前';
  if (d < 3600) return Math.floor(d / 60) + ' 分钟前';
  if (d < 86400) return Math.floor(d / 3600) + ' 小时前';
  return date(t);
}
function duration(t) {
  if (!t.started) return '—';
  const d = Math.max(0, (t.finished || S.now) - t.started);
  return d < 60
    ? d + ' 秒'
    : (d >= 3600 ? Math.floor(d / 3600) + ' 时 ' : '') +
        (Math.floor(d / 60) % 60) +
        ' 分 ' +
        (d % 60) +
        ' 秒';
}
const group = (label, icon, buttons) =>
  `<section class="box"><div class="boxhead"><h3>${icon ? ico(icon) : ''}${label}</h3>${buttons || ''}</div>`;
function btn(action, label, icon = '', cls = '', id = '', tip = '') {
  return `<button type="button" class="btn ${cls}" data-act="${action}" data-id="${esc(id)}" ${tip ? `title="${esc(tip)}" aria-label="${esc(tip)}"` : ''}>${icon ? ico(icon, 17) : ''}${esc(label)}</button>`;
}
const shortcut = (act, icoName, title, id = '') => btn(act, '', icoName, 'bare square', id, title);
const chip = (label, tone = 'gray') => `<span class="chip ${tone}"><i></i>${esc(label)}</span>`;
const get = (key, id) => S[key].find((item) => String(item.id) === String(id));
const byStatus = (n) => (!n.enabled ? 'maintenance' : !n.online ? 'offline' : 'online');
const nodeStage = (n) =>
  ({
    maintenance: chip('维护中', 'orange'),
    offline: chip('离线', 'red'),
    online: chip('在线', 'green'),
  })[byStatus(n)];
const taskStage = (t) => (t.status === 'queued' && t.held ? 'held' : t.status);
const statusTag = (t) => chip(...stages[taskStage(t)]);
const label = (k, value) => `<div class="kv"><span>${esc(k)}</span><b>${value}</b></div>`;
const gauge = (v, tone = 'blue') =>
  `<span class="meter"><i style="width:${Math.min(100, Math.max(0, Number(v) || 0))}%;background:${colors[tone]}"></i></span>`;
const pct = (v) => (v == null ? '—' : Math.round(v) + '%');
const pill = (value) => `<span class="pill">${esc(value)}</span>`;
const empty = (msg, sub = '') =>
  `<div class="empty">${ico('layers', 30)}<b>${esc(msg)}</b><span>${esc(sub)}</span></div>`;
function options(list, chosen) {
  return list
    .map(
      ([id, v]) =>
        `<option value="${esc(id)}" ${String(chosen) === String(id) ? 'selected' : ''}>${esc(v)}</option>`,
    )
    .join('');
}
const objectPairs = (obj) => Object.entries(obj).map(([k, v]) => [k, Array.isArray(v) ? v[0] : v]);
const repr = (obj) => esc(JSON.stringify(obj, null, 2));
function notify(msg, err = false) {
  let root = $('#toast');
  root.className = 'show ' + (err ? 'bad' : '');
  root.innerHTML = ico(err ? 'warning' : 'check') + esc(msg);
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (root.className = ''), 3200);
}
async function api(path, data, reason = '') {
  const res = await fetch('/api/' + path, {
    method: data ? 'POST' : 'GET',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf, ...reasonHeader(reason) },
    body: data ? JSON.stringify(data) : undefined,
    signal: AbortSignal.timeout(14000),
  });
  let obj = await res.json().catch(() => ({ error: '服务未响应，请检查运行状态' }));
  if (obj.csrf) csrf = obj.csrf;
  if (res.status === 401 && S?.me) location.reload();
  if (!res.ok || !obj.ok) throw Error(obj.error || '请求未成功');
  return obj;
}
function alerts() {
  if (!can('alerts.read')) return [];
  const arr = [];
  const item = (id, kind, tone, resource, src, title, detail, at) =>
    arr.push({ id, kind, tone, resource, src, title, detail, at, ack: S.acks[id] });
  if (canPage('servers'))
    S.servers
      .filter((n) => n.enabled)
      .forEach((n) => {
        if (!n.online)
          item(
            'offline:' + n.id + ':' + n.heartbeat,
            '节点离线',
            'red',
            'server',
            n.id,
            n.name + ' 失去连接',
            n.heartbeat ? '最后心跳 ' + date(n.heartbeat) : '尚未收到节点心跳',
            n.heartbeat || n.created,
          );
        else if (n.usage != null && n.usage >= prefs.limit)
          item(
            'load:' + n.id + ':' + prefs.limit,
            '高负载',
            'orange',
            'server',
            n.id,
            n.name + ' GPU 负载偏高',
            pct(n.usage) + ' · 告警阈值 ' + prefs.limit + '%',
            n.heartbeat,
          );
      });
  if (canPage('tasks'))
    S.tasks
      .filter((t) => t.status === 'failed' && S.now - t.updated <= 86400)
      .forEach((t) =>
        item(
          'fail:' + t.id + ':' + t.attempt,
          '任务失败',
          'red',
          'task',
          t.id,
          t.name,
          t.message || '未收到失败说明',
          t.updated,
        ),
      );
  if (canPage('quality'))
    (S.evaluations || [])
      .filter(
        (r) => r.decision === 'fail' && S.now - (r.review?.at || r.backfill?.at || r.finished) <= 86400,
      )
      .forEach((r) => {
        item(
          'quality:' + r.id,
          '产出未达标',
          'orange',
          'qa-record',
          r.id,
          r.name + ' · ' + r.task,
          r.reason,
          r.review?.at || r.backfill?.at || r.finished,
        );
      });
  return arr.sort((a, b) => b.at - a.at);
}
function countOf(status) {
  return S.tasks.filter((t) => taskStage(t) === status).length;
}
function nav() {
  const badges = {
    quality: (S.evaluations || []).filter((r) => r.decision === 'review').length,
    queue: countOf('queued'),
    alerts: alerts().filter((x) => !x.ack).length,
  };
  const section = (head, items) =>
    !items.some(canPage)
      ? ''
      : `<small class="navtitle">${head}</small>${items
          .filter(canPage)
          .map(
            (k) =>
              `<a href="#${k}" title="${tabs[k][1]}" class="navitem ${page === k ? 'active' : ''}">${ico(tabs[k][0], 19)}<span>${tabs[k][1]}</span>${badges[k] ? `<b class="${k}">${badges[k]}</b>` : ''}</a>`,
          )
          .join('')}`;
  return `<a class="brand" href="#overview"><img src="/static/mark.svg" width="34" alt=""><b>GridPilot</b></a>
 <nav>${section('工作空间', ['overview', 'tasks', 'queue', 'templates', 'assets', 'quality', 'lab'])}${section('资源与运维', ['servers', 'tools', 'alerts', 'events'])}${section('系统管理', isAdmin() ? ['users', 'audit', 'settings'] : ['settings'])}</nav>
 <div class="railfoot"><button data-act="guide" title="使用指南" class="navitem">${ico('help')}<span>使用指南</span>${ico('up', 15)}</button>
 <a class="env" href="#settings"><i></i><span>${demo ? '测试模式' : '本地工作区'}</span><b>v2.5.3</b></a></div>`;
}
function bar() {
  const unread = alerts().some((x) => !x.ack);
  return `<div class="crumb">${shortcut('menu', 'panel', '切换导航')}<em></em><button type="button" data-act="env-picker" class="env-button env-${activeEnv}" aria-label="切换环境，当前${envTitle(activeEnv)}"><i></i>${envTitle(activeEnv)}${ico('down', 14)}</button></div>
 <div class="tools"><button class="searchBtn" data-act="search" aria-label="全局搜索">${ico('search', 17)}<span>搜索工作区…</span><kbd>⌘ K</kbd></button>
 ${canPage('alerts') ? `<a class="bell" href="#alerts" aria-label="查看告警">${ico('bell', 20)}${unread ? '<i></i>' : ''}</a>` : ''}<em></em>
 <button data-act="profile" class="person" aria-label="账号设置，${esc(S.me.username)}，${roles[S.me.role]}"><span>${esc(S.me.username)}</span><small class="account-role">${roles[S.me.role]}</small>${ico('down', 14)}</button></div>`;
}
function paint(full = true) {
  if (!S?.me) return;
  if (!canPage(page)) {
    page = 'overview';
    f = {};
    selected.clear();
    history.replaceState(null, '', '#overview');
    notify('当前账号无权访问该页面', true);
  }
  document.title = tabs[page][1] + ' · ' + envTitle(activeEnv) + ' · GridPilot';
  if (!$('#body'))
    $('#app').innerHTML =
      '<aside></aside><div id="mask" data-act="menu"></div><div class="workspace"><header></header><main id="body"></main></div>';
  const focusedGroup = document.activeElement?.closest('.tree-toggle')?.dataset.id;
  const scroll = $('.overflow')?.scrollLeft || 0;
  if (full) {
    $('aside').innerHTML = nav();
    $('header').innerHTML = bar();
    $('#body').innerHTML =
      `<div class="titlebar"><div><h1>${tabs[page][1]}</h1>${page === 'overview' ? `<span class="update"><i></i>更新于 ${date(S.now, 'time')}</span>` : ''}</div><div class="actions">${headActions()}</div></div><div id="view"></div>`;
  }
  $('#view').innerHTML = page === 'overview' ? overview() : listing();
  if (page === 'assets') prepareAssetMedia();
  if (page === 'audit') loadAudit();
  if (scroll && $('.overflow')) $('.overflow').scrollLeft = scroll;
  if (focusedGroup) treeButton(focusedGroup)?.focus({ preventScroll: true });
}
function headActions() {
  const exp = btn('export', '导出 CSV', 'download');
  const task = can('tasks.write') ? btn('newtask', '新建任务', 'plus', 'primary') : '';
  return (
    {
      quality: qualityHead(),
      lab: page === 'lab' ? labHead() : '',
      overview: btn('refresh', '刷新', 'refresh') + task,
      servers: exp + (can('servers.write') ? btn('editserver', '添加服务器', 'plus', 'primary') : ''),
      tasks: exp + task,
      queue: btn('flow-policy', isAdmin() ? '调整策略' : '调度规则', 'sliders') + exp + task,
      assets: can('assets.write') ? btn('asset-new', '添加资产', 'plus', 'primary') : '',
      tools: can('tools.write') ? btn('tool-new', '注册工具', 'plus', 'primary') : '',
      templates: can('templates.write') ? btn('edittemplate', '新建任务工具', 'plus', 'primary') : '',
      audit: btn('audit-refresh', '刷新', 'refresh'),
      users:
        btn('policy-matrix', '角色权限', 'quality') + btn('edituser', '添加成员', 'plus', 'primary'),
      events: exp,
      alerts: btn('refresh', '刷新', 'refresh'),
    }[page] || ''
  );
}
