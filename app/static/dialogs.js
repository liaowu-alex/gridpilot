'use strict';
const field = (label, control, hint = '') =>
  `<label class="field"><span>${esc(label)}</span>${control}${hint ? `<small>${esc(hint)}</small>` : ''}</label>`;
const input = (key, value = '', hint = '', type = 'text', attrs = 'required') =>
  `<input name="${key}" type="${type}" value="${esc(value)}" placeholder="${esc(hint)}" ${attrs}>`;
const select = (key, items, value) => `<select name="${key}">${options(items, value)}</select>`;
const textBox = (key, val, rows = 5, hint = '') =>
  `<textarea name="${key}" rows="${rows}" spellcheck="false" placeholder="${esc(hint)}">${esc(val)}</textarea>`;
const checkBox = (key, label, checked) =>
  `<label class="checkline"><input type="checkbox" name="${key}" ${checked ? 'checked' : ''}>${esc(label)}</label>`;
const pair = (x, y) => `<div class="pair">${x}${y}</div>`;
const warning = (msg) => `<div class="callout">${ico('help', 17)}<span>${esc(msg)}</span></div>`;
const submit = (name, tone = 'primary') =>
  `<button type="submit" class="btn ${tone}">${esc(name)}</button>`;
const codeBlock = (title, obj) => `<h4>${title}</h4><pre>${repr(obj)}</pre>`;
const jsonField = (obj) =>
  field(
    '输入参数 · JSON',
    textBox('input', JSON.stringify(obj ?? {}, null, 2), 6),
    '只填写任务参数，请勿写入令牌、密码或个人信息。',
  );
const roleField = (u) => field('角色', select('role', objectPairs(roles), u?.role || 'viewer'));
const emailField = (val = '') => field('邮箱', input('email', val, 'name@example.com', 'email'));
const userField = () =>
  field(
    '用户名',
    input(
      'username',
      '',
      '请输入用户名',
      'text',
      'required minlength="2" maxlength="40" autocomplete="username"',
    ),
  );
const passwordField = (current = false) =>
  field(
    current ? '密码' : '设置密码',
    input(
      'password',
      '',
      current ? '请输入密码' : '至少 10 个字符',
      'password',
      current
        ? 'required autocomplete="current-password"'
        : 'required minlength="10" maxlength="160" autocomplete="new-password"',
    ),
  );
let popupSubmit = null,
  returnFocus = null;
function closeDialog() {
  $('#popup')?.disposeMedia?.();
  $('#overlay').innerHTML = '';
  $('#app').inert = false;
  document.body.classList.remove('modal');
  popupSubmit = null;
  if (returnFocus?.isConnected) returnFocus.focus({ preventScroll: true });
  returnFocus = null;
}
function show(title, body, footer = '', drawer = false, submitFn = null) {
  $('#popup')?.disposeMedia?.();
  if (!$('.dialog')) returnFocus = document.activeElement;
  popupSubmit = submitFn;
  document.body.classList.add('modal');
  $('#app').inert = true;
  $('#overlay').innerHTML =
    `<div class="shade ${drawer ? 'drawer' : ''}"><form id="popup" role="dialog" aria-modal="true" aria-labelledby="dlgtitle" class="dialog">
 <div class="dialoghead"><h2 id="dlgtitle">${esc(title)}</h2>${shortcut('close', 'close', '关闭')}</div>
 <div class="dialogbody">${body}<p class="fieldError" role="alert" hidden></p></div>
 ${footer ? `<div class="foot">${footer}</div>` : ''}</form></div>`;
  const focus = $('#popup input:not([type=checkbox])') || $('#popup select') || $('#popup .square');
  focus?.focus({ preventScroll: true });
}
function edit(title, body, action, parse, save = '保存', drawer = false) {
  show(
    title,
    body + reasonField(action !== 'task.create'),
    btn('close', '取消') + submit(save),
    drawer,
    async (data) => send(action, parse(data)),
  );
}
function confirmAction(title, body, action, data, text = '确定', danger = false) {
  show(
    title,
    `<p class="confirm">${esc(body)}</p>${reasonField(true)}`,
    btn('close', '返回') + submit(text, danger ? 'dangerbg' : 'primary'),
    false,
    () => send(action, data),
  );
}
const jsonInput = (str) => {
  let obj;
  try {
    obj = JSON.parse(str);
  } catch {
    throw Error('请检查 JSON 格式，键名和文字需要双引号');
  }
  if (!obj || Array.isArray(obj) || typeof obj !== 'object') throw Error('输入参数应为 JSON 对象');
  return obj;
};
function timeline(id, nodeName) {
  if (!canPage('events')) return '';
  const events = S.events.filter(
    (e) =>
      e.target === id ||
      (nodeName &&
        ['领取任务', '任务完成', '任务失败'].includes(e.action) &&
        e.detail.startsWith(nodeName + ' · ')),
  );
  return `<h4>活动记录</h4><div class="timeline">${
    events
      .slice(0, 25)
      .map(
        (e) =>
          `<div>${dot(eventColors[e.level])}<b>${esc(e.action)}${e.target !== id ? ' · ' + esc(e.target) : ''}</b><p>${esc(e.detail)}</p><small>${esc(e.actor)} · ${date(e.at)}</small></div>`,
      )
      .join('') || '暂无记录'
  }</div>`;
}
const matchNodes = (key) =>
  S.servers.filter(
    (n) => n.enabled && (!key || !n.capabilities.length || n.capabilities.some((c) => c.name === key)),
  );
const targets = (key) => [
  ['', '自动分配'],
  ...matchNodes(key).map((n) => [n.id, n.name + (n.online ? '' : ' · 离线')]),
];
const priorityField = (p) => field('任务优先级', select('priority', priorityList, p));
function newTask(tid, copy = null, kind = 'task', parentId = '') {
  const child = kind === 'child';
  const parent = child ? get('groups', parentId) : null;
  const source = copy || (parent && get('tasks', parent.child_ids[0])) || {};
  let enabled = S.templates.filter((t) => t.enabled),
    tpl = enabled.find((t) => t.id === tid);
  if (!tpl && !copy && !tid) tpl = enabled[0];
  const key = copy?.key || tpl?.key || '';
  const fields =
    (parent ? label('主任务 ID', idButton(parentId)) : '') +
    field(
      child ? '子任务名称' : '任务名称',
      input('name', copy ? copy.name + ' · 副本' : '', '例如 夏季新品主视觉'),
      '提交后，系统会为每项任务分配独立的任务 ID。',
    ) +
    (child
      ? ''
      : `<label class="checkline"><input id="splitTask" type="checkbox" aria-controls="splitFields" aria-expanded="false">拆分为子任务</label><div id="splitFields" hidden>${childEditor()}</div>`) +
    productField(source) +
    passField() +
    pair(
      field(
        '任务模板',
        select('template', [['', '自定义任务'], ...enabled.map((t) => [t.id, t.name])], tpl?.id || ''),
      ),
      field('任务 Key', input('key', key, '例如 text.count', 'text', tpl ? 'required readonly' : 'required maxlength="128"'), '用于匹配执行端与评测标准，选择模板后自动填入。'),
    ) +
    pair(
      canPage('servers')
        ? field('执行节点', select('server', targets(key), ''))
        : '<input type="hidden" name="server">' + label('执行节点', '自动分配'),
      priorityField(copy?.priority || 2),
    ) +
    `<p id="available" class="hint"></p>` +
    '<div id="newStandard"></div>' +
    jsonField(copy?.input || tpl?.input) +
    checkBox('held', '暂缓派发，手动恢复后再领取', false) +
    (demo ? warning('测试模式下，任务由本地虚拟节点处理，不占用服务器资源。') : '');
  edit(
    child ? '添加子任务' : copy ? '复制为新任务' : '新建任务',
    fields,
    'task.create',
    (d) => ({
      ...d,
      ...ticketValue(d),
      ...('children' in d ? { children: splitChildren(d.children) } : {}),
      ...(child ? { parent_id: parentId } : {}),
      template: d.template || null,
      server: d.server || null,
      priority: +d.priority,
      input: jsonInput(d.input),
      held: !!d.held,
    }),
    '提交任务',
    true,
  );
  available();
}
function available() {
  const form = $('#popup').elements;
  const key = form.key.value,
    nodes = matchNodes(key).filter(
      (n) => n.online && (!form.server.value || form.server.value === n.id),
    );
  const free = nodes.reduce((n, s) => n + s.slots - slots(s), 0);
  if ($('#newStandard') && canPage('quality')) {
    const spec = currentSpec(key);
    $('#newStandard').innerHTML = spec?.enabled
      ? '<div class="q-inline">' +
        ico('quality', 16) +
        ' 领取时按工具标准评测 · 当前 v' +
        spec.version +
        ' · ' +
        spec.rules.length +
        ' 项检查' +
        (spec.manual ? ' + 人工复核' : '') +
        '</div>'
      : '<p class="hint">该工具暂未启用标准，成功产出将标为未评测。</p>';
  }
  $('#available').textContent = !canPage('servers')
    ? '任务将由系统自动分配。'
    : nodes.length
      ? `${nodes.length} 台在线节点匹配，当前可用并发 ${free}`
      : '没有匹配的在线节点，提交后将等待派发。';
}
// Only refresh read-only drawers. Keep the scroll position and keyboard focus.
function details(kind, id, title, body, footer, update) {
  if (!update) {
    show(title, body, footer, true);
    $('#popup').dataset.record = kind;
    $('#popup').dataset.id = id;
    return;
  }
  const scroll = $('.dialogbody').scrollTop;
  const current = document.activeElement;
  const active = current.dataset.act;
  const activeId = current.dataset.id;
  $('.dialogbody').innerHTML = body + '<p class="fieldError" role="alert" hidden></p>';
  $('.dialogbody').scrollTop = scroll;
  if ($('.foot') && $('.foot').innerHTML !== footer) $('.foot').innerHTML = footer;
  if (active && !current.isConnected)
    (
      $$('#popup button').find((el) => el.dataset.act === active && el.dataset.id === activeId) ||
      $('#popup .square')
    ).focus({ preventScroll: true });
}
function queueHint(t) {
  if (t.status !== 'queued') return '';
  if (t.held) return '任务已暂停，恢复后才能派发。';
  if (demo && !t._virtual) return '这是一条预置任务。调整调度并保存后，虚拟节点才会领取它。';
  if (!canPage('servers')) return '等待系统安排执行。';
  const nodes = matchNodes(t.key).filter((n) => !t.server || n.id === t.server);
  if (!nodes.length) return '没有启用并支持该类型的节点。请检查节点能力或修改调度。';
  const online = nodes.filter((n) => n.online);
  if (!online.length) return '匹配节点全部离线。请检查执行端心跳，或改派其他节点。';
  const free = online.reduce((sum, n) => sum + n.slots - slots(n), 0);
  return free
    ? '有 ' + free + ' 个可用并发位，等待匹配节点领取。'
    : '匹配的节点均已满载，等待执行中的任务释放并发位。';
}
const taskIdentity = (t) =>
  `<div class="kvset task-identity">${label('任务 ID', idButton(t.id))}${label('任务 Key', keyButton(t.key))}</div>`;
function taskDetails(t, update = false) {
  const active = ['queued', 'running'].includes(t.status);
  const footer = can('tasks.write')
    ? btn('duplicate', '复制', 'copy', 'bare', t.id) +
      (active ? btn('cancel', '取消任务', '', 'danger', t.id) : '') +
      (t.status === 'queued'
        ? btn('hold', t.held ? '恢复' : '暂停', t.held ? 'play' : 'pause', '', t.id) +
          btn('dispatch', '调整调度', '', 'primary', t.id)
        : ['failed', 'cancelled'].includes(t.status)
          ? btn('retry', '重试', 'refresh', 'primary', t.id)
          : '')
    : '';
  const host = get('servers', t.server);
  const server = host
    ? btn('server', host.name, '', 'link', host.id)
    : t.server
      ? '节点已移除'
      : '自动分配';
  const body = `<div class="flow-summary">${taskName(t)}${statusTag(t)}</div>
 ${taskIdentity(t)}${t.parent_id ? label('主任务 ID', btn('flow-group', t.parent_id, 'layers', 'link', t.parent_id)) : ''}
 ${label('所属产品', productLabel(t))}${label('任务优先级', priorityLabel(t, queueMap().get(t.id)))}
 ${dispatchInfo(t)}${loadBar(t.progress, stages[taskStage(t)][1])}${t.message ? warning(t.message) : ''}${queueHint(t) ? warning(queueHint(t)) : ''}
 <div class="kvset">${(canPage('servers') ? label('执行节点', server) : '') + label('提交人', esc(t.owner)) + label('提交时间', date(t.created, 'long')) + label('开始时间', date(t.started, 'long')) + label('执行耗时', duration(t)) + label('执行轮次', '第 ' + t.attempt + ' 次')}</div>
 ${canPage('quality') ? taskQuality(t) : ''}${canPage('templates') ? codeBlock('输入参数', t.input) : ''}${Object.keys(t.output || {}).length ? codeBlock('输出结果', t.output) : ''}${t.legacy ? codeBlock('迁移记录', t.legacy) : ''}${timeline(t.id)}`;
  details('tasks', t.id, '任务详情', body, footer, update);
}
function dispatch(t) {
  edit(
    '调整调度',
    taskIdentity(t) +
    (canPage('servers') ? field('执行节点', select('server', targets(t.key), t.server || '')) : '') +
      productField(t) +
      passField(t) +
      priorityField(t.priority) +
      checkBox('held', '暂停派发', t.held),
    'task.update',
    (d) => ({
      ...d,
      id: t.id,
      ...ticketValue(d),
      ...(canPage('servers') ? { server: d.server || null } : {}),
      priority: +d.priority,
      held: !!d.held,
    }),
  );
}
function editNode(n) {
  const caps = (n?.capabilities || []).map((c) => c.name + ':' + c.priority).join('\n');
  const body =
    pair(
      field('服务器名称', input('name', n?.name, 'GPU-SH-01')),
      field('区域', input('region', n?.region, '上海')),
    ) +
    field(
      '节点地址',
      input('host', n?.host, '127.0.0.1:8188'),
      '主机名或 IP 加端口。实际由执行端主动上报。',
    ) +
    field('GPU 型号', input('gpu', n?.gpu, 'RTX 4090 或 CPU only'), '仅用 CPU 时填 CPU only，显存填 0。') +
    pair(
      field(
        '显存（GB）',
        input('vram', n?.vram ?? 24, '', 'number', 'required min="0" max="65536" step="any"'),
      ),
      field('最大并发', input('slots', n?.slots ?? 1, '', 'number', 'required min="1" max="1024"')),
    ) +
    field(
      '任务 Key 与权重',
      textBox('capabilities', caps, 4, 'text.count:10\npdf.extract:5'),
      '每行一个任务 Key，冒号后填权重。在同一产品和通道内，未受保护且有效优先级相同时，先领取高权重类型。留空可接所有类型。',
    ) +
    checkBox('enabled', '允许接收新任务', n?.enabled ?? true) +
    (demo
      ? warning('测试节点的心跳由本机生成，不会连接填写的地址。')
      : warning('保存后进入服务器详情，签发独立令牌，并确认执行端支持所选任务类型。'));
  edit(
    n ? '编辑服务器' : '添加服务器',
    body,
    n ? 'server.update' : 'server.create',
    (data) => {
      let capabilities = data.capabilities
        .split('\n')
        .map((s) => s.trim())
        .filter(Boolean)
        .map((v) => {
          const parts = v.match(/^(.+?):\s*(\d+(?:\.\d+)?)$/);
          if (!parts && v.includes(':')) throw Error('请按「任务 Key:数字权重」填写');
          return { name: parts ? parts[1].trim() : v, priority: parts ? Number(parts[2]) : 1 };
        });
      return {
        ...data,
        ...(n ? { id: n.id } : {}),
        vram: +data.vram,
        slots: +data.slots,
        enabled: !!data.enabled,
        capabilities,
      };
    },
    n ? '保存修改' : '添加服务器',
    true,
  );
}
function serverDetails(n, update = false) {
  const jobs = S.tasks.filter((t) => t.server === n.id && ['running', 'queued'].includes(t.status));
  const footer = can('servers.write')
    ? btn('deleteServer', '移除', 'bin', 'bare danger', n.id) +
      btn('maintenance', n.enabled ? '进入维护' : '结束维护', 'off', '', n.id) +
      btn('editserver', '编辑', 'edit', 'primary', n.id)
    : '';
  const body = `<div class="summary">${ident(n.name, n.host, 'server')}${nodeStage(n)}</div>
 <div class="kvset">${label('区域', esc(n.region)) + label('最近心跳', ago(n.heartbeat)) + label('GPU 型号', esc(n.gpu)) + label('显存', n.vram + ' GB') + (canPage('tasks') ? label('并发占用', slots(n) + ' / ' + n.slots) : label('并发上限', n.slots)) + label('节点编号', esc(n.id))}</div>
 <h4>实时负载</h4>${[
   ['GPU', 'usage'],
   ['CPU', 'cpu'],
   ['内存', 'memory'],
 ]
   .map(([k, v]) => `<div class="loadrow">${k}${loadBar(n.online ? n[v] : null)}</div>`)
   .join('')}
 <h4>任务 Key 与权重</h4>${n.capabilities.map((c) => pill(c.name + ' · ' + c.priority)).join('') || pill('全部类型')}
 ${canPage('tasks') ? `<h4>关联任务（${jobs.length}）</h4>${jobs.map((t) => `<button class="result" data-act="task" data-id="${esc(t.id)}" type="button">${ident(t.name, t.id + ' · ' + t.key)}${statusTag(t)}</button>`).join('') || '<small>没有待处理的任务</small>'}` : '<p class="hint">未授权查看关联任务</p>'}
 ${!demo && isAdmin() ? `<h4>节点令牌</h4>${S.workers[n.id] ? '<p>最近签发于 ' + date(S.workers[n.id], 'long') + '</p>' + btn('revoke', '撤销', '', 'danger', n.id) : ''} ${btn('issue', S.workers[n.id] ? '重新签发' : '签发令牌', 'copy', '', n.id)}` : ''}
 ${timeline(n.id, n.name)}`;
  details('servers', n.id, '服务器详情', body, footer, update);
}
function editTemplate(t, copy = false) {
  const updating = t && !copy;
  edit(
    updating ? '编辑模板' : copy ? '复制模板' : '新建模板',
    field('模板名称', input('name', copy ? t.name + ' · 副本' : t?.name, '高清文生图')) +
      field('任务 Key', input('key', t?.key, '例如 text.count', 'text', 'required maxlength="128"'), '与执行端支持的任务 Key 一致。') +
      field('描述', textBox('description', t?.description, 2)) +
      jsonField(t?.input) +
      checkBox('enabled', '启用模板', t?.enabled ?? true),
    updating ? 'template.update' : 'template.create',
    (d) => ({
      ...d,
      ...(updating ? { id: t.id } : {}),
      input: jsonInput(d.input),
      enabled: !!d.enabled,
    }),
    '保存模板',
    true,
  );
}
function templateDetails(t) {
  const actions =
    (can('templates.write')
      ? btn('deleteTpl', '删除', 'bin', 'danger bare', t.id) +
        btn('cloneTpl', '复制', 'copy', '', t.id) +
        btn('edittemplate', '编辑', 'edit', '', t.id)
      : '') +
    (t.enabled && can('tasks.write') ? btn('newtask', '使用模板', 'plus', 'primary', t.id) : '');
  show(
    '模板详情',
    `<div class="summary">${ident(t.name, '任务模板', 'layers')}${t.enabled ? chip('启用', 'green') : chip('停用')}</div>${label('任务 Key', keyButton(t.key))}<p>${esc(t.description)}</p>${codeBlock('默认参数', t.input)}${timeline(t.id)}`,
    actions,
    true,
  );
}
function settingsView() {
  if (page === 'account') {
    const mine = S.me;
    return `<div class="settings">${group('个人资料', 'users')}<div class="pad"><div class="person">${esc(mine.username)} ${pill(roles[mine.role])}</div>
  <form id="account">${emailField(mine.email)}${field('当前密码', input('current', '', '请输入当前密码', 'password', 'required autocomplete="current-password"'))}${field('新密码', input('password', '', '留空保留原密码', 'password', 'minlength="10" autocomplete="new-password"'))}${reasonField(false)}${submit('保存资料')} ${btn('logout', '退出登录', 'logout')}</form></div></section></div>`;
  }
  return `<div class="settings">${group('监控偏好', 'sliders')}<form class="pad" id="prefs">
 ${field(
   '自动刷新',
   select(
     'interval',
     [
       [5, '每 5 秒'],
       [15, '每 15 秒'],
       [30, '每 30 秒'],
       [60, '每分钟'],
       [0, '手动刷新'],
     ],
     prefs.interval,
   ),
   '仅影响本浏览器，编辑表单时暂停。',
 )}
 ${canPage('servers') && canPage('alerts') ? field('GPU 高负载阈值（%）', input('limit', prefs.limit, '', 'number', 'required min="1" max="100"'), '仅影响本浏览器上的告警显示。') : '<p class="hint">个人刷新间隔不会改变其他成员的设置。</p>'}<div class="settings-actions">${submit('保存偏好')}</div></form></section>
 ${group('工作区信息', 'cube')}<div class="pad">${label('当前环境', envTitle(activeEnv)) + label('版本', 'GridPilot 2.5.3') + label('数据存储', '本地 SQLite') + label('当前角色', roles[S.me.role])}
 <p>${demo ? '测试模式下的账号、任务与记录独立保存，不影响正式工作区。' : '成员的可用功能由岗位和个人授权共同决定。'}</p>
 <div class="settings-actions">${btn('my-permissions', '我的权限', 'quality')} ${btn('logout', '退出登录', 'logout')} ${demo && isAdmin() ? btn('resetDemo', '恢复示例数据', 'refresh', 'danger') : ''}</div></div></section></div>`;
}
function searchResults(query) {
  const choice = (action, id, title, sub, icon) =>
    `<button type="button" class="result" data-act="${action}" data-id="${esc(id)}">${ident(title, sub, icon)}${ico('next', 16)}</button>`;
  const found = Object.entries(tabs)
    .filter(([k, [, n]]) => canPage(k) && match(query, n))
    .map(([k, [ic, n]]) => choice('goto', k, n, '页面', ic));
  if (query) {
    if (can('tasks.read'))
      found.push(
        ...(S.groups || [])
          .filter((g) => match(query, g.id, g.name))
          .slice(0, 7)
          .map((g) => choice('flow-group', g.id, g.name, g.id, 'layers')),
      );
    for (const [key, icon, act] of [
      ['servers', 'server', 'server'],
      ['tasks', 'task', 'task'],
      ['templates', 'layers', 'template'],
    ]) {
      if (!canPage(key)) continue;
      found.push(
        ...S[key]
          .filter((x) => match(query, x.name, x.id, x.host, x.key, x.gpu))
          .slice(0, 7)
          .map((x) => choice(act, x.id, x.name, x.key ? x.id + ' · ' + x.key : x.host || x.id, icon)),
      );
    }
  }
  $('#matches').innerHTML = found.join('') || empty('没有找到匹配项');
}
function quickSearch() {
  show(
    '搜索工作区',
    input('query', '', '搜索名称、任务 ID 或 Key', 'search', 'autocomplete="off"') +
      '<div id="matches"></div>',
  );
  searchResults('');
}
function guide() {
  show(
    '使用指南',
    `${warning(demo ? '测试模式使用预置数据。虚拟节点仅领取新建、重试或调整后的排队任务，每次刷新页面时更新进度。' : '此处为正式工作区，保存的更改将写入本地数据库。')}
 <h4>切换环境</h4><p>点顶部环境名称进入开发、测试或生产环境。每个环境单独登录，当前任务和设置不会一起转移。</p>
 ${visibleGuide()}
 <h4>常用快捷键</h4><p>⌘ K 或 Ctrl K 搜索工作区，Esc 关闭当前窗口。</p>`,
    btn('close', '知道了', '', 'primary'),
    true,
  );
}
