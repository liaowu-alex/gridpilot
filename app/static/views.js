'use strict';
const activeNodes = () => S.servers.filter((n) => byStatus(n) === 'online');
const slots = (n) => S.tasks.filter((t) => t.status === 'running' && t.server === n.id).length;
const avg = (rows, k) => {
  const a = rows.map((r) => r[k]).filter((v) => v != null);
  return a.length ? Math.round(a.reduce((x, y) => x + y, 0) / a.length) : null;
};
const priorityList = prios.slice(1).map((v, i) => [i + 1, v]);
const dot = (tone) => `<i class="dot" style="background:${colors[tone]}"></i>`;
const series = (rows, k) => rows.map((m) => m[k]).filter((v) => v != null);
const legend = (c, n) => `<span>${dot(c)}${n}</span>`;
function line(values, max, min = 0) {
  const step = 1000 / (values.length - 1 || 1),
    y = (v) => +(100 - ((v - min) / (max - min || 1)) * 100).toFixed(2);
  return values
    .map((v, i) => {
      if (!i) return 'M0 ' + y(v);
      let a = Math.round((i - 0.66) * step),
        b = Math.round((i - 0.34) * step);
      const yy = (i) => y(values[Math.min(Math.max(i, 0), values.length - 1)]);
      let dy = (yy(i) - yy(i - 2)) / 6,
        dz = (yy(i + 1) - yy(i - 1)) / 6;
      return `C${a} ${(yy(i - 1) + dy).toFixed(2)} ${b} ${(yy(i) - dz).toFixed(2)} ${Math.round(i * step)} ${y(v)}`;
    })
    .join('');
}
function curve(id, arr, tone, max = 100, min = 0, mini = false) {
  if (arr.length < 2) return '';
  const d = line(arr, max, min),
    c = colors[tone];
  return `<defs><linearGradient id="${id}" x1="0" x2="0" y1="0" y2="1"><stop stop-color="${c}" stop-opacity="${mini ? 0.26 : 0.21}"/><stop offset="1" stop-color="${c}" stop-opacity=".015"/></linearGradient></defs>
 <path d="${d} L1000 100 L0 100Z" fill="url(#${id})"/><path d="${d}" fill="none" stroke="${c}" stroke-width="${mini ? 1.9 : 2.4}" vector-effect="non-scaling-stroke" stroke-linejoin="round" stroke-linecap="round"/>`;
}
function spark(id, arr, tone) {
  const vals = arr.slice(-26),
    l = Math.min(...vals),
    h = Math.max(...vals);
  return `<svg class="spark" aria-hidden="true" viewBox="0 0 1000 100" preserveAspectRatio="none">${curve(id, vals, tone, h + 1, l - 1, true)}</svg>`;
}
function kpis() {
  const nodes = activeNodes(),
    ns = S.servers,
    online = nodes.length,
    offline = ns.filter((n) => byStatus(n) === 'offline').length;
  const tasks = S.tasks.filter(
    (t) => ['failed', 'success'].includes(t.status) && t.finished >= S.now - 86400,
  );
  const ok = tasks.filter((t) => t.status === 'success').length;
  const pctOK = tasks.length ? ((ok * 100) / tasks.length).toFixed(1) : '—';
  const total = S.metrics.filter((m) => m.at > S.now - 12 * 3600);
  const ratios = Array.from({ length: 24 }, (_, i) => {
    const end = S.now - (23 - i) * 3600,
      subset = tasks.filter((t) => t.finished <= end);
    return subset.length
      ? (subset.filter((t) => t.status === 'success').length / subset.length) * 100
      : null;
  }).filter((v) => v != null);
  const tile = (key, title, icon, tone, n, unit, sub, right) =>
    `<a href="#${key}" class="box tile ${tone}"><div class="cardname"><span class="tileico">${ico(icon, 19)}</span>${title}</div><div class="big">${n}<span>${unit}</span></div><div class="sub">${sub}</div>${right}</a>`;
  const health =
    ns.length <= 20
      ? ns
      : [...ns]
          .sort((a, b) => byStatus(a).localeCompare(byStatus(b)))
          .filter((n, i) => i % Math.ceil(ns.length / 20) === 0);
  const ticks = `<div class="ticks" aria-hidden="true">${health.map((n) => `<i class="${byStatus(n)}"></i>`).join('')}</div>`;
  const usage = avg(nodes, 'usage');
  return `<div class="tiles">
 ${tile('servers', '在线服务器', 'server', 'blue', online, '/ ' + ns.length, `${dot('red')}离线 ${offline}　${dot('orange')}维护 ${ns.length - online - offline}`, ticks)}
 ${tile('queue', '运行中任务', 'pulse', 'purple', countOf('running'), '', `排队中 <b>${countOf('queued')}</b> 个`, spark('sr', series(total, 'running'), 'purple'))}
 ${tile('servers', '平均 GPU 利用率', 'chip', 'orange', usage ?? '—', usage == null ? '' : '%', `CPU 均值 <b>${pct(avg(nodes, 'cpu'))}</b>`, spark('sg', series(total, 'gpu'), 'orange'))}
 ${tile('tasks', '任务成功率', 'check', 'green', pctOK, tasks.length ? '%' : '', `近 24h · ${tasks.length} 次`, spark('so', ratios, 'green'))}
 </div>`;
}
let plotted = [];
function trend() {
  const usage = chartMode === 'usage',
    keys = usage ? ['gpu', 'cpu'] : ['running', 'queued'];
  const labels = usage ? ['GPU 利用率', 'CPU 利用率'] : ['运行中', '排队中'];
  const raw = S.metrics.filter((m) => m.at >= S.now - 3600 * Number(chartRange));
  const size = Math.max(1, Math.ceil(raw.length / 74));
  plotted = [];
  for (let i = 0; i < raw.length; i += size) {
    const sub = raw.slice(i, i + size);
    plotted.push({ at: sub.at(-1).at, values: keys.map((k) => avg(sub, k)) });
  }
  const max = usage
    ? 100
    : Math.max(4, Math.ceil(Math.max(0, ...plotted.flatMap((r) => r.values)) / 4) * 4);
  const units = usage ? '%' : '';
  let graph = empty('等待更多采样', '收到节点心跳后，每分钟记录一次');
  if (plotted.length >= 2 && plotted.some((d) => d.values.some((v) => v != null))) {
    const areas = keys
      .map((k, j) => {
        const vals = plotted.map((r) => r.values[j]);
        let out = '',
          i = 0;
        while (i < vals.length) {
          if (vals[i] == null) {
            i++;
            continue;
          }
          let end = i + 1;
          while (end < vals.length && vals[end] != null) end++;
          const span = vals.length - 1;
          out += `<g transform="translate(${(1000 * i) / span} 0) scale(${(end - 1 - i) / span} 1)">${curve('trend' + k + i, vals.slice(i, end), j ? 'green' : 'blue', max)}</g>`;
          i = end;
        }
        return out;
      })
      .join('');
    const xt = Math.min(plotted.length - 1, 6);
    graph = `<div class="plot" tabindex="0" aria-label="趋势图，左右键查看采样值">
   ${[0, 1, 2, 3, 4].map((i) => `<div class="gridline" style="top:${i * 25}%"><span>${max - (i * max) / 4}${units}</span></div>`).join('')}
   <svg viewBox="0 0 1000 100" preserveAspectRatio="none" aria-hidden="true">${areas}</svg>
   <div class="xt">${Array.from({ length: xt + 1 }, (_, i) => `<span>${date(plotted[Math.round((i * (plotted.length - 1)) / xt)].at, chartRange === '48' ? 'full' : 'hm')}</span>`).join('')}</div>
   <div class="cursor" hidden><div class="tip"></div></div>
  </div>`;
  }
  return `<section class="box trend"><div class="boxhead"><div class="switch">${['usage', 'jobs'].map((k, i) => btn('trend', i ? '任务趋势' : '资源趋势', '', chartMode === k ? 'on' : '', k)).join('')}</div>
 <select aria-label="趋势时间范围" id="chartRange">${options(
   [1, 6, 24, 48].map((t) => [t, '近 ' + t + ' 小时']),
   chartRange,
 )}</select></div>
 <div class="legend">${legend('blue', labels[0])}${legend('green', labels[1])}</div>${graph}</section>`;
}
function donut() {
  const total = S.tasks.length;
  const parts = ['success', 'running', 'queued', 'failed', 'cancelled', 'held']
    .map((key) => ({ key, n: S.tasks.filter((t) => taskStage(t) === key).length }))
    .filter((x) => x.n || x.key !== 'held');
  let offset = 0;
  const rings = parts
    .map(({ key, n }) => {
      const v = (n * 100) / total,
        gap = v === 100 ? 0 : Math.min(0.64, v * 0.32);
      let s = n
        ? `<circle cx="60" cy="60" r="50" pathLength="100" fill="none" stroke="${colors[stages[key][1]]}" stroke-width="13" stroke-dasharray="${v - gap} ${100 - v + gap}" stroke-dashoffset="-${offset}" />`
        : '';
      offset += v || 0;
      return s;
    })
    .join('');
  return `<section class="box donut"><div class="boxhead"><h3>任务状态分布</h3><a class="link" href="#tasks">全部任务 ${ico('next', 14)}</a></div>
 <div class="distribution"><div class="ring"><svg viewBox="0 0 120 120"><circle cx="60" cy="60" r="50" stroke="#eef2f7" stroke-width="13" fill="none"/>${rings}</svg><div><strong>${total}</strong><small>任务总数</small></div></div>
 <div class="breakdown">${parts.map(({ key, n }) => `<button data-act="stage" data-id="${key}">${dot(stages[key][1])}${stages[key][0]}<strong>${n}</strong><span>${total ? ((100 * n) / total).toFixed(1) : 0}%</span></button>`).join('')}</div></div></section>`;
}
function overview() {
  if (!canPage('servers') || !canPage('tasks')) return roleOverview();
  return (
    kpis() +
    `<div class="charts">${trend()}${donut()}</div><section class="box overviewTable">
 <div class="boxhead"><div class="switch">${['servers', 'tasks'].map((k, i) => btn('homeTab', i ? '最近任务' : '服务器概览', '', homeTab === k ? 'on' : '', k)).join('')}</div><a class="link" href="#${homeTab}">查看全部 ${ico('arrow', 15)}</a></div>
 ${homeTab === 'servers' ? serverTable(S.servers.slice(0, 5)) : taskTable(S.tasks.slice(0, 5), true)}</section>`
  );
}
const noItems = () =>
  empty(f.q || f.status ? '没有符合条件的记录' : '暂无记录', '试试切换筛选条件或添加数据');
function table(head, rows) {
  return rows.length
    ? `<div class="overflow"><table><thead><tr>${head.map((k) => '<th>' + k + '</th>').join('')}</tr></thead><tbody>${rows.join('')}</tbody></table></div>`
    : noItems();
}
function ident(title, sub, icon = '') {
  return `<div class="ident">${icon ? `<span class="nodeicon">${ico(icon, 18)}</span>` : ''}<div><b title="${esc(title)}">${esc(title)}</b><small>${esc(sub)}</small></div></div>`;
}
const row = (act, id, values, cls = '') =>
  `<tr ${cls ? `class="${cls}" ` : ''}${act ? `data-act="${act}" data-id="${esc(id)}"` : ''}>${values.map((v) => `<td>${v}</td>`).join('')}</tr>`;
const detailBtn = (a, id) => btn(a, '详情', '', 'link', id);
const loadBar = (v, tone) =>
  v == null ? '—' : `<div class="bar">${gauge(v, tone)}<b>${pct(v)}</b></div>`;
function serverTable(data) {
  return table(
    ['服务器名称', '区域', '状态', 'GPU 型号', 'GPU 利用率', '运行任务', '最近心跳', '操作'],
    data.map((n) =>
      row('server', n.id, [
        ident(n.name, n.host, 'server'),
        esc(n.region),
        nodeStage(n),
        esc(n.gpu) + ` <small>${n.vram || '—'}G</small>`,
        loadBar(
          n.online ? n.usage : null,
          n.usage >= prefs.limit ? 'red' : n.usage >= 80 ? 'orange' : 'blue',
        ),
        `${canPage('tasks') ? slots(n) : '—'} <small>/ ${n.slots}</small>`,
        `<span class="muted">${ago(n.heartbeat)}</span>`,
        detailBtn('server', n.id) +
          (page === 'servers' && can('servers.write')
            ? shortcut('editserver', 'edit', '编辑服务器', n.id)
            : ''),
      ]),
    ),
  );
}
function selectableTaskIds(data) {
  const open = data.filter((r) => !r.children || f.expanded?.has(r.id));
  return new Set(matchedExecutions(open).map((t) => t.id));
}
function taskTable(data, home = false) {
  const pick = !home && can('tasks.write'),
    queue = page === 'queue',
    scores = queueMap(),
    tree = page === 'tasks' && !home,
    rows = tree ? visibleTasks(data) : data,
    selectable = pick && selectableTaskIds(data);
  const quality = tree && canPage('quality');
  const when = queue ? '等待 / 执行' : '提交时间';
  const columns = [
    ...(pick
      ? [
          `<input aria-label="选择当前页可见且符合筛选的执行任务" type="checkbox" id="pickall" ${!selectable.size ? 'disabled' : [...selectable].every((id) => selected.has(id)) ? 'checked' : ''}>`,
        ]
      : []),
    ...(queue ? ['参考顺位'] : []),
    '任务名称',
    '任务 ID',
    '任务 Key',
    '所属产品',
    '状态',
    '进度',
    ...(home ? [] : ['任务优先级']),
    ...(quality ? ['产出评测'] : []),
    ...(canPage('servers') ? ['执行节点'] : []),
    when,
    '操作',
  ];
  return table(
    columns,
    rows.map((t) => {
      if (tree && t.children) return parentRow(t, pick, quality);
      const child = tree && !!t.parent_id;
      const meta = scores.get(t.id);
      return row(
        'task',
        t.id,
        [
          ...(pick
            ? [
                !selectable.has(t.id)
                  ? ''
                  : `<input type="checkbox" aria-label="选择 ${esc(t.id)}" class="pick" value="${esc(t.id)}" ${selected.has(t.id) ? 'checked' : ''}>`,
              ]
            : []),
          ...(queue
            ? [
                meta?.rank
                  ? `<b class="rank">#${meta.rank}</b>`
                  : meta?.blocked && !t.held
                    ? '待匹配'
                    : '—',
              ]
            : []),
          child ? `<span class="tree-child-name">${taskName(t)}</span>` : taskName(t),
          idButton(t.id),
          keyButton(t.key),
          productLabel(t),
          statusTag(t),
          loadBar(t.progress, stages[taskStage(t)][1]),
          ...(home ? [] : [priorityLabel(t, meta)]),
          ...(quality ? [taskVerdict(t)] : []),
          ...(canPage('servers')
            ? [esc(t.server ? get('servers', t.server)?.name || '已移除' : '自动分配')]
            : []),
          queue
            ? t.status === 'running'
              ? duration(t)
              : t.held
                ? '已暂停'
                : timeSpan(meta?.wait_seconds ?? Math.max(0, S.now - (t.queued_at || t.created)))
            : date(t.created),
          detailBtn('task', t.id) +
            (pick && t.status === 'queued' ? btn('dispatch', '调整', '', 'link', t.id) : ''),
        ],
        child ? 'tree-child' : '',
      );
    }),
  );
}

const match = (q, ...vals) =>
  vals
    .join(' ')
    .toLowerCase()
    .includes((q || '').trim().toLowerCase());
const restrict = (key, value) => !f[key] || f[key] === String(value);
const nodeChoices = (nodes = S.servers) => nodes.map((n) => [n.id, n.name]);
const eventLevels = { info: '记录', success: '成功', warning: '警告', error: '异常' };
const eventColors = { success: 'green', error: 'red', warning: 'orange', info: 'blue' };
function filtered() {
  switch (page) {
    case 'servers':
      return S.servers.filter(
        (n) =>
          match(f.q, n.name, n.host, n.gpu, n.region, ...n.capabilities.map((c) => c.name)) &&
          restrict('status', byStatus(n)) &&
          restrict('region', n.region),
      );
    case 'tasks':
      return taskRoots();
    case 'queue': {
      const rows = S.tasks.filter(
        (t) => ['queued', 'running'].includes(t.status) && matchesExecution(t),
      );
      const scores = queueMap();
      const position = (t) =>
        scores.get(t.id)?.rank ?? (t.held ? 1e9 + 2 : t.status === 'running' ? 1e9 + 1 : 1e9);
      rows.sort((a, b) => position(a) - position(b) || a.created - b.created);
      return rows;
    }
    case 'tools':
      return toolList().filter((t) => match(f.q, t.key, t.name, t.description) &&
        restrict('kind', t.kind) && restrict('status', t.enabled));
    case 'templates':
      return S.templates.filter(
        (t) => match(f.q, t.name, t.key, t.description) && restrict('tool', t.key) && restrict('status', t.enabled),
      );
    case 'alerts':
      return alerts().filter(
        (a) => match(f.q, a.title, a.detail, a.kind) && restrict('status', a.ack ? 'read' : 'new'),
      );
    case 'events':
      return S.events.filter(
        (e) => match(f.q, e.actor, e.action, e.target, e.detail) && restrict('level', e.level),
      );
    case 'users':
      return S.users.filter((u) => match(f.q, u.username, u.email) && restrict('role', u.role));
  }
  return [];
}
function filterbar() {
  const pick = (key, title, opts) =>
    `<select aria-label="${title}" data-filter="${key}">${options([['', title], ...opts], f[key])}</select>`;
  let extra = '',
    placeholder = '搜索名称或编号';
  switch (page) {
    case 'servers':
      placeholder = '搜索名称、地址或型号';
      extra =
        pick('status', '全部状态', [
          ['online', '在线'],
          ['maintenance', '维护中'],
          ['offline', '离线'],
        ]) +
        pick(
          'region',
          '全部区域',
          [...new Set(S.servers.map((n) => n.region))].map((r) => [r, r]),
        );
      break;
    case 'tasks':
    case 'queue':
      placeholder = '搜索名称、ID、Key 或提交人';
      extra =
        pick(
          'status',
          '全部状态',
          objectPairs(stages).filter(
            ([k]) => page === 'tasks' || ['queued', 'running', 'held'].includes(k),
          ),
        ) +
        pick('product', '全部产品', productOptions()) +
        pick('priority', '初始优先级', priorityList) +
        (canPage('servers')
          ? pick('server', '全部节点', [['auto', '自动分配'], ...nodeChoices()])
          : '');
      break;
    case 'tools':
      placeholder = '搜索工具名称、Key 或描述';
      extra = pick('kind', '全部调用方式', Object.entries(toolKinds)) +
        pick('status', '全部状态', [['true', '已启用'], ['false', '已停用']]);
      break;
    case 'templates':
      placeholder = '搜索任务工具或 Key';
      extra = pick('tool', '全部工具', toolList().map((t) => [t.key, t.name])) + pick('status', '全部状态', [
        ['true', '可使用'],
        ['false', '已停用'],
      ]);
      break;
    case 'events':
      placeholder = '搜索操作人、对象或内容';
      extra = pick('level', '全部级别', objectPairs(eventLevels));
      break;
    case 'users':
      placeholder = '搜索用户名或邮箱';
      extra = pick('role', '全部角色', objectPairs(roles));
      break;
    case 'alerts':
      placeholder = '搜索告警内容';
      extra = pick('status', '全部状态', [
        ['new', '待确认'],
        ['read', '已确认'],
      ]);
      break;
  }
  return `<div class="filters"><label class="find">${ico('search', 16)}<input type="search" id="find" aria-label="${placeholder}" placeholder="${placeholder}" value="${esc(f.q)}"></label>${extra}${btn('clear', '重置', '', 'bare')}</div>`;
}
function contentOf(data) {
  switch (page) {
    case 'servers':
      return serverTable(data);
    case 'tools':
      return toolTable(data);
    case 'tasks':
    case 'queue':
      return taskTable(data);
    case 'users':
      return table(
        ['成员', '角色', '权限来源', '状态', '上次登录', '操作'],
        data.map((u) =>
          row('', u.id, [
            `<div class="person member-name">${ident(u.username, u.email)}</div>`,
            roles[u.role],
            u.custom ? pill('个人调整') : '<span class="muted">角色默认</span>',
            u.active ? chip('启用', 'green') : chip('停用'),
            u.last_login ? date(u.last_login) : '尚未登录',
            memberActions(u),
          ]),
        ),
      );
    case 'events':
      return table(
        ['时间', '操作人', '操作', '对象', '详情'],
        data.map((e) =>
          row('event', e.id, [
            date(e.at, 'long'),
            esc(e.actor),
            chip(e.action, eventColors[e.level]),
            `<span class="clip">${esc(e.target)}</span>`,
            `<span class="clip">${esc(e.detail)}</span>`,
          ]),
        ),
      );
    case 'alerts':
      return table(
        ['告警类型', '事件', '最近时间', '状态', '操作'],
        data.map((a) =>
          row(a.resource, a.src, [
            chip(a.kind, a.tone),
            ident(a.title, a.detail),
            date(a.at),
            a.ack ? '已确认 · ' + esc(a.ack.actor) : '<b>待确认</b>',
            detailBtn(a.resource, a.src) +
              (!a.ack && can('alerts.ack') ? btn('ack', '确认', '', 'link', a.id) : ''),
          ]),
        ),
      );
    case 'templates':
      return !data.length
        ? noItems()
        : `<div class="tpls">${data.map((t) => `<article class="box"><div class="boxhead">${ident(t.name, '任务 Key · ' + t.key, toolByKey(t.key)?.kind === 'worker' ? 'cube' : /vid|video/i.test(t.key) ? 'film' : 'photo')}${templateStatus(t)}</div><p>${esc(t.description || '未填写描述')}</p><div class="btnrow">${detailBtn('template', t.id)}${canPage('quality') ? btn('qa-spec', '标准', '', 'link', t.key) : ''}${can('templates.write') ? btn('edittemplate', '编辑', 'edit', 'bare', t.id) : ''}${usableTemplate(t) && can('tasks.write') ? btn('newtask', '发起任务', 'plus', 'light', t.id) : ''}</div></article>`).join('')}</div>`;
  }
}
function updateResultPage() {
  const rows = filtered(),
    size = page === 'templates' ? 9 : 12,
    n = Math.max(1, Math.ceil(rows.length / size));
  f.p = Math.min(n, Math.max(f.p || 1, 1));
  const data = rows.slice((f.p - 1) * size, f.p * size);
  if (selected.size) {
    if (!['tasks', 'queue'].includes(page) || !can('tasks.write')) selected.clear();
    else {
      const allowed = selectableTaskIds(data);
      for (const id of selected) if (!allowed.has(id)) selected.delete(id);
    }
  }
  return { data, total: rows.length, n };
}
function pageResults() {
  const { data, total, n } = updateResultPage();
  const batch = selected.size
    ? `<div class="batch">已选 ${selected.size} 项 ${btn('batch', '调整优先级', 'sliders', 'bare', 'change')}${btn('batch', '暂停', 'pause', 'bare', 'hold')}${btn('batch', '恢复', 'play', 'bare', 'resume')}${btn('batch', '重试', 'refresh', 'bare', 'retry')}${btn('batch', '取消任务', 'off', 'danger bare', 'cancel')}${btn('deselect', '清空选择', '', 'link')}</div>`
    : '';
  const pager = `<div class="pager"><span>共 ${total} 条</span><div>${f.p > 1 ? shortcut('toPage', 'prev', '上一页', f.p - 1) : ''}${f.p} / ${n}${f.p < n ? shortcut('toPage', 'next', '下一页', f.p + 1) : ''}</div></div>`;
  return batch + contentOf(data) + pager;
}
function listing() {
  if (page === 'tasks' || page === 'queue') return taskWorkspace();
  if (page === 'assets') return assetLibrary();
  if (page === 'tools') return toolView();
  if (page === 'audit') return auditView();
  if (page === 'lab') return labView();
  if (page === 'users') return membersView();
  if (page === 'quality') return qualityView();
  if (page === 'settings' || page === 'account') return settingsView();
  const notes = {
    templates: '选择常用的执行参数发起任务。视频模板和人像请在资产库中管理。',
    alerts: '仅显示已授权模块的告警。确认后仍可查看，故障需单独处理。',
    events: '保留最近 2,000 条操作和执行记录。点开一条记录查看完整内容。',
  };
  return (
    (notes[page] ? `<p class="note">${ico('help', 16)}${notes[page]}</p>` : '') +
    `<section class="${page === 'templates' ? 'tplwrap' : 'box'}">${filterbar()}<div id="results">${pageResults()}</div></section>`
  );
}
