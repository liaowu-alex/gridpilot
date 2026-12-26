'use strict';
// The registry describes the contract. Only the worker can resolve it to an executable.
const toolKinds = { worker: '自定义 Worker', comfyui: 'ComfyUI 工作流' };
const toolList = () => S.tools || [];
const toolByKey = (key) => toolList().find((t) => t.key === key);
const usableTemplate = (t) => t.enabled && (toolByKey(t.key)?.enabled ?? !S.tools_managed);
const templateStatus = (t) =>
  !t.enabled ? chip('停用') : usableTemplate(t) ? chip('启用', 'green') : chip('工具不可用', 'orange');
const toolNodes = (key) => S.servers.filter((n) => n.capabilities.some((c) => c.name === key));
const isReported = (n, key) => (Array.isArray(n.reported_keys) ? n.reported_keys.includes(key) : null);
function acceptsTool(n, key) {
  if (!n.enabled || !key) return n.enabled;
  const explicit = n.capabilities.some((c) => c.name === key);
  const tool = toolByKey(key);
  const wildcard = !n.capabilities.length && (!tool || tool.legacy);
  return (explicit || wildcard) && isReported(n, key) !== false;
}
function reportedStatus(n, key) {
  const known = isReported(n, key);
  return !n.online || !n.enabled
    ? nodeStage(n)
    : known == null
      ? chip('未上报工具')
      : known
        ? chip('已上报', 'green')
        : chip('未匹配', 'orange');
}

function toolView() {
  const all = toolList(),
    active = all.filter((t) => t.enabled);
  const counts = [
    ['cube', '已启用工具', active.length, '共 ' + all.length + ' 个'],
    ...(canPage('servers')
      ? [['server', '已绑定服务器', active.filter((t) => toolNodes(t.key).length).length, '个工具']]
      : []),
    ...(canPage('templates')
      ? [
          [
            'layers',
            '已配置常用参数',
            active.filter((t) => S.templates.some((p) => p.key === t.key && p.enabled)).length,
            '个工具',
          ],
        ]
      : []),
    ...(canPage('quality')
      ? [['quality', '已启用评测', active.filter((t) => currentSpec(t.key)?.enabled).length, '个工具']]
      : []),
  ];
  return `<p class="note">${ico('help', 16)}在这里登记服务器能执行的工具，配置任务 Key、输入输出和节点绑定。常用参数可在「任务工具」中保存。</p><div class="tool-metrics">${counts
    .map(
      ([icon, name, n, sub]) =>
        `<div class="box"><span class="tool-icon">${ico(icon, 20)}</span><div><span>${name}</span><div><strong>${n}</strong><small>${sub}</small></div></div></div>`,
    )
    .join(
      '',
    )}</div><section class="box tool-list">${filterbar()}<div id="results">${pageResults()}</div></section>`;
}
function toolTable(items) {
  const servers = canPage('servers'),
    templates = canPage('templates'),
    quality = canPage('quality');
  if (!toolList().length)
    return empty(
      '尚未注册工具',
      can('tools.write') ? '注册一个工具，再绑定支持它的服务器。' : '请联系有工具管理权限的成员注册工具。',
    );
  return table(
    [
      '工具名称',
      '任务 Key',
      '调用方式',
      ...(servers ? ['绑定服务器'] : []),
      ...(templates ? ['任务工具'] : []),
      ...(quality ? ['评测标准'] : []),
      '状态',
      '操作',
    ],
    items.map((t) => {
      const spec = quality && currentSpec(t.key);
      const nodes = servers && toolNodes(t.key);
      const online = servers && nodes.filter((n) => n.online && acceptsTool(n, t.key)).length;
      const count = templates && S.templates.filter((p) => p.key === t.key).length;
      return row('tool-view', t.id, [
        `<span class="tool-title" title="${esc(t.name)}">${esc(t.name)}</span>`,
        keyButton(t.key),
        esc(toolKinds[t.kind]),
        ...(servers
          ? [
              !nodes.length
                ? '<span class="muted">未绑定</span>'
                : `<span title="在线、已启用且未报告冲突的节点数 / 绑定总数">${online} / ${nodes.length} <small>匹配</small></span>`,
            ]
          : []),
        ...(templates ? [count ? btn('tool-templates', count + ' 个', '', 'link', t.id) : '—'] : []),
        ...(quality
          ? [
              spec
                ? btn('qa-spec', 'v' + spec.version + (spec.enabled ? '' : ' · 停用'), '', 'link', t.key)
                : can('quality.publish')
                  ? btn('qa-new', '建立标准', '', 'link', t.key)
                  : '未设置',
            ]
          : []),
        t.enabled ? chip('启用', 'green') : chip('停用'),
        detailBtn('tool-view', t.id) + (can('tools.write') ? btn('tool-edit', '编辑', '', 'link', t.id) : ''),
      ]);
    }),
  );
}
function editTool(t) {
  const updating = !!t;
  const body =
    field('工具名称', input('name', t?.name, '例如 文本统计', 'text', 'required maxlength="128"')) +
    pair(
      field(
        '任务 Key',
        input(
          'key',
          t?.key,
          '例如 text.count',
          'text',
          updating ? 'readonly' : 'required maxlength="128" pattern="[A-Za-z0-9._\\-]+"',
        ),
      ),
      field('调用方式', select('kind', Object.entries(toolKinds), t?.kind || 'worker')),
    ) +
    `<p class="hint tool-help">${updating ? 'Key 注册后固定。' : 'Key 区分大小写，注册后固定。'}在执行端将同名 Key 映射到本地函数或工作流，再绑定服务器。</p>` +
    field('工具说明', textBox('description', t?.description || '', 2, '用途及参数限制')) +
    field(
      '默认输入 · JSON',
      textBox('input', JSON.stringify(t?.input || {}, null, 2), 4, '{"text": "你好"}'),
      '新建任务工具时自动填入这些参数。请勿写入密码、密钥或个人信息。',
    ) +
    field(
      '输出样例 · JSON',
      textBox('output', JSON.stringify(t?.output || {}, null, 2), 4, '{"characters": 2}'),
      '供建立评测标准时参考。发布标准后，按标准中的规则验收。',
    ) +
    checkBox('enabled', '启用后允许提交任务和保存常用参数', t?.enabled ?? true) +
    '<p class="hint">停用后，已排队和执行中的任务会继续处理。</p>' +
    (t?.legacy ? warning('保存后，此工具仅派发到明确绑定该 Key 的服务器。请先检查绑定。') : '') +
    (!S.tools_managed ? warning('首次保存后，本环境新建任务工具和提交任务须使用已登记且启用的工具。') : '');
  edit(
    updating ? '编辑工具' : '注册工具',
    body,
    updating ? 'tool.update' : 'tool.create',
    (d) => ({
      ...d,
      ...(updating ? { id: t.id } : {}),
      enabled: !!d.enabled,
      input: toolJson(d.input, '默认输入'),
      output: toolJson(d.output, '输出样例'),
    }),
    updating ? '保存修改' : '注册工具',
    true,
  );
}
function toolJson(text, name) {
  try {
    const value = JSON.parse(text);
    if (value && typeof value === 'object' && !Array.isArray(value)) return value;
  } catch {
    /* Show the specific field to correct. */
  }
  throw Error(name + '需要填写 JSON 对象');
}
function toolDetails(t) {
  const spec = canPage('quality') && currentSpec(t.key);
  const nodes = canPage('servers') && toolNodes(t.key);
  const templates = canPage('templates') && S.templates.filter((p) => p.key === t.key);
  const body = `<div class="summary">${ident(t.name, toolKinds[t.kind], 'cube')}${t.enabled ? chip('启用', 'green') : chip('停用')}</div>
    ${label('任务 Key', keyButton(t.key))}
    <p>${esc(t.description)}</p>
    ${
      nodes
        ? `<div class="tool-subhead"><b>绑定服务器 · ${nodes.length}</b>${can('servers.write') ? btn('tool-bind', '绑定服务器', 'plus', 'link', t.id) : ''}</div>
      ${nodes.map((n) => `<button class="result" type="button" data-act="server" data-id="${esc(n.id)}">${ident(n.name, '权重 ' + n.capabilities.find((c) => c.name === t.key).priority + (nodeRoles(n,t.key).length ? ' · ' + assetRoleLabel(nodeRoles(n,t.key)) : ''), 'server')}${reportedStatus(n, t.key)}</button>`).join('') || '<small>暂无明确绑定的服务器</small>'}
      <p class="hint">${t.legacy ? '此 Key 沿用原有派发规则，未限制类型的节点也能领取。' : '只有明确绑定此 Key 的节点才能领取。'} 未上报工具的执行端按节点配置匹配。</p>`
        : ''
    }
    ${
      templates
        ? `<div class="tool-subhead"><b>任务工具 · ${templates.length}</b>${can('templates.write') && t.enabled ? btn('tool-template', '新建任务工具', 'plus', 'link', t.id) : ''}</div>
      ${templates.map((p) => `<button class="result" type="button" data-act="template" data-id="${esc(p.id)}">${ident(p.name, p.key, 'layers')}${templateStatus(p)}</button>`).join('') || '<small>暂无关联任务工具</small>'}`
        : ''
    }
    ${canPage('quality') ? label('评测标准', spec ? btn('qa-spec', spec.name + ' · v' + spec.version + (spec.enabled ? '' : '（停用）'), '', 'link', t.key) : can('quality.publish') ? btn('qa-new', '新建评测标准', 'plus', 'link', t.key) : '未设置') : ''}
    ${codeBlock('默认输入', t.input)}${codeBlock('输出样例', t.output)}
    ${timeline(t.id)}`;
  const actions =
    (can('tools.write') ? btn('tool-edit', '编辑工具', 'edit', '', t.id) : '') +
    (t.enabled && can('tasks.write') ? btn('tool-task', '新建任务', 'plus', 'primary', t.id) : '');
  show('工具详情', body, actions, true);
}
function toolAction(action, id) {
  if (!can('tools.read')) return;
  if (action === 'tool-new' && can('tools.write')) return editTool();
  const t = toolList().find((item) => item.id === id);
  if (!t) throw Error('工具已变更，请刷新后重试');
  switch (action) {
    case 'tool-view':
      return toolDetails(t);
    case 'tool-edit':
      if (can('tools.write')) editTool(t);
      break;
    case 'tool-bind':
      if (can('servers.write')) bindTool(t);
      break;
    case 'tool-template':
      if (can('templates.write') && t.enabled) editTemplate(null, false, t);
      break;
    case 'tool-templates':
      if (canPage('templates')) route('templates', { tool: t.key });
      break;
    case 'tool-task':
      if (can('tasks.write') && t.enabled) newTask('', null, 'task', '', t);
      break;
  }
}

// Keys are selected from the registry. Older workspaces can still submit custom tasks.
function toolPicker(key, template = false, fromTask = false) {
  const all = toolList().filter((t) => t.enabled || t.key === key);
  const manual = fromTask && !S.tools_managed;
  const unlisted = key && !all.some((t) => t.key === key);
  const opts = [
    ['', manual ? '手动填写 Key' : '请选择工具'],
    ...all.map((t) => [t.key, t.name + ' · ' + t.key + (t.enabled ? '' : '（已停用）')]),
  ];
  if (unlisted && !manual) opts.push([key, key + '（未登记）']);
  const readonly = template || !manual || (key && !unlisted);
  const choose = `<select id="toolChoice" ${template ? 'disabled' : ''} ${manual ? '' : 'required'}>${options(opts, key)}</select>`;
  const info = !all.length && !manual ? warning('没有可用工具，请先在工具管理中注册并启用工具。') : '';
  return (
    info +
    pair(
      field('执行端工具', choose),
      field(
        '任务 Key',
        input(
          'key',
          key,
          readonly ? '由工具自动填入' : '例如 text.count',
          'text',
          readonly ? 'readonly required' : 'required maxlength="128"',
        ),
      ),
    ) +
    `<div id="toolContext" class="tool-context">${toolContext(key)}</div>`
  );
}
function toolContext(key) {
  const tool = toolByKey(key);
  if (!tool) return '<small>选择工具后自动填入任务 Key 和默认输入参数。</small>';
  const spec = canPage('quality') && currentSpec(key);
  const parts = [toolKinds[tool.kind]];
  if (canPage('servers')) parts.push('已绑定 ' + toolNodes(key).length + ' 台服务器');
  if (canPage('quality')) parts.push(spec?.enabled ? '评测标准 v' + spec.version : '暂无启用的评测标准');
  return (
    `<div class="tool-info">${ico('cube', 16)}<span>${esc(parts.join(' · '))}</span></div>` +
    (tool.description ? `<small>${esc(tool.description)}</small>` : '') +
    (tool.enabled ? '' : warning('此工具已停用，请选择其他工具。'))
  );
}
// Keep edits for each selection if a designer switches away and returns.
function setToolFields(form, key, template) {
  const fields = form.elements;
  const tool = toolByKey(key);
  const picker = form.querySelector('#toolChoice');
  const drafts = (form.toolDrafts ??= new Map());
  drafts.set(form.toolSelection, fields.input.value);
  form.toolSelection = JSON.stringify([template?.id || '', key]);
  picker.disabled = !!template;
  picker.value = key;
  fields.key.value = key;
  fields.key.readOnly = !!template || !!tool || !fields.template || !!S.tools_managed;
  fields.input.value =
    drafts.get(form.toolSelection) ?? JSON.stringify(template?.input || tool?.input || {}, null, 2);
  fields.key.placeholder = fields.key.readOnly ? '由工具自动填入' : '例如 text.count';
  $('#toolContext').innerHTML = toolContext(key);
  if (fields.template) updateTarget(key);
}
function initToolFields(tpl, key) {
  $('#popup').toolSelection = JSON.stringify([tpl?.id || '', key]);
}
function changeTool(el) {
  setToolFields(el.form, el.value, null);
}
function applyTemplate(fields, tpl) {
  setToolFields(fields.key.form, tpl?.key || '', tpl);
}
function bindTool(t) {
  const nodes = S.servers.filter((n) => !n.capabilities.some((cap) => cap.name === t.key));
  if (!nodes.length) {
    if (!S.servers.length) return editNode(null, t);
    return notify('所有服务器均已绑定该工具');
  }
  const body =
    label('工具', esc(t.name)) +
    label('任务 Key', keyButton(t.key)) +
    field(
      '选择服务器',
      select(
        'node',
        nodes.map((n) => [n.id, n.name + (isReported(n, t.key) === false ? ' · 执行端未上报此 Key' : '')]),
        nodes[0].id,
      ),
    ) +
    field('调度权重', input('weight', 1, '', 'number', 'required min="0" max="1000000" step="any"')) +
    warning('请先在执行端配置同名工具。首次给不限类型的节点绑定工具后，该节点仅接收已绑定的类型。') +
    reasonField(true);
  show('绑定服务器', body, btn('close', '取消') + submit('确认绑定'), false, async (d) => {
    const node = nodes.find((n) => n.id === d.node);
    if (!node || JSON.stringify(node.capabilities) !== JSON.stringify(get('servers', d.node)?.capabilities))
      throw Error('服务器配置已改变，请刷新后再试');
    await send('server.update', {
      id: node.id,
      capabilities: [...node.capabilities, { name: t.key, priority: +d.weight }],
    });
  });
}
function bindingFields(node, preset) {
  const weights = new Map((node?.capabilities || []).map((c) => [c.name, c.priority]));
  if (preset) weights.set(preset.key, 1);
  const keys = new Set([
    ...weights.keys(),
    ...toolList()
      .filter((t) => t.enabled)
      .map((t) => t.key),
  ]);
  const rows = [...keys]
    .map((key) => {
      const t = toolByKey(key);
      const selected = weights.has(key);
      return `<div class="bind-row"><label><input type="checkbox" class="bind-key" value="${esc(key)}" ${selected ? 'checked' : ''}>
      <span>${esc(t?.name || key)}${t?.enabled === false ? '（已停用）' : ''}<small>${esc(key)}</small></span></label>
      <input type="number" aria-label="${esc(key)} 权重" min="0" max="1000000" step="any" value="${weights.get(key) ?? 1}" ${selected ? 'required' : 'disabled'}></div>`;
    })
    .join('');
  return `<div class="tool-bindings"><div class="tool-subhead"><b>绑定工具</b><small>调度权重</small></div>
    <div class="bind-choices">${rows || '<small>暂无可选工具，请先注册工具。</small>'}</div>
    <small>勾选执行端已支持的工具。未勾选时只允许兼容旧版的任务。条件相同时优先领取权重较高的任务。</small></div>`;
}
function changeBinding(box) {
  const number = box.closest('.bind-row').querySelector('input[type=number]');
  number.disabled = !box.checked;
  number.required = box.checked;
}
function readBindings() {
  return $$('#popup .bind-key:checked').map((box) => ({
    name: box.value,
    priority: Number(box.closest('.bind-row').querySelector('input[type=number]').value),
  }));
}
function nodeTools(n) {
  const labels = n.capabilities.map((c) => pill(c.name + ' · ' + c.priority)).join('');
  return `<h4>绑定工具与权重</h4>${labels || pill('兼容旧版任务')}
    <h4>执行端上报的 Key</h4>${
      !Array.isArray(n.reported_keys)
        ? '<small>尚未上报，按节点配置匹配</small>'
        : n.reported_keys.map(k => pill(k + (nodeRoles(n,k).length ? ' · ' + assetRoleLabel(nodeRoles(n,k)) : ''))).join('') || '<small>当前没有可执行的工具</small>'
    }`;
}
