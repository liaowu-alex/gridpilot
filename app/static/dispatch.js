'use strict';

function chooseEnvironment() {
  const workspaces = S.environments || [];
  const rows = workspaces
    .map((item) => {
      const current = item.id === activeEnv;
      const dest = new URL('/', location.origin);
      dest.port = item.port;
      dest.hash = page;
      return `<a class="environment-option env-${item.id}" ${current ? 'aria-current="true"' : `href="${esc(dest.href)}"`}>
    <i></i><div><b>${esc(envTitle(item.id))}</b><small>${esc(dest.host)}</small></div>${current ? '当前环境' : ico('arrow')}</a>`;
    })
    .join('');
  show(
    '切换环境',
    `<p class="hint">每个环境单独登录，账号、任务、节点和调度策略各自保存。</p><div class="environment-list">${rows}</div>${demo ? warning('测试模式下的三个环境都使用虚拟节点，不连接真实服务器。') : warning('生产环境连接实际业务。切换时不会复制当前数据。')}`,
    btn('close', '关闭'),
  );
}
const strategicTiers = ['P1', 'P2', 'P3'];
const productOf = (t) =>
  S.scheduler?.products.find((p) => p.id === (t.product || 'default')) || {
    name: '通用任务',
    tier: 'P2',
    id: 'default',
  };
const productOptions = () =>
  (S.scheduler?.products || [productOf({})]).map((p) => [p.id, p.name + ' · ' + p.tier]);
const productLabel = (t) => {
  const p = productOf(t);
  return `<span class="product-name"><b data-tier="${esc(p.tier)}">${esc(p.tier)}</b><span title="${esc(p.name)}">${esc(p.name)}</span></span>`;
};
const productField = (t = {}) =>
  field('所属产品', select('product', productOptions(), t.product || 'default'));
const passField = (t = {}) =>
  isAdmin() ? checkBox('priority_card', '优先卡 · 仅在所属产品内优先', t.priority_card) : '';
const ticketValue = (d) => (isAdmin() ? { priority_card: !!d.priority_card } : {});
function copyField(value, type) {
  if (value == null || value === '') return '—';
  const text = esc(value);
  const tip = `复制任务 ${type} ${text}`;
  const action = type === 'ID' ? 'flow-copy' : 'flow-copy-key';
  return `<button type="button" class="${type.toLowerCase()}-copy" title="${tip}" aria-label="${tip}" data-act="${action}" data-id="${text}"><span>${text}</span>${ico('copy', 13)}</button>`;
}
const idButton = (id) => copyField(id, 'ID');
const keyButton = (key) => copyField(key, 'Key');
const taskName = (t) => `<span title="${esc(t.name)}" class="flow-name">${esc(t.name)}</span>`;
const queueMap = () => new Map((S.queue_preview || []).map((item) => [item.id, item]));
const timeSpan = (s) =>
  s >= 3600
    ? Math.floor(s / 3600) + ' 小时' + (s % 3600 >= 60 ? ' ' + Math.floor((s % 3600) / 60) + ' 分' : '')
    : s >= 60
      ? Math.floor(s / 60) + ' 分' + (s % 60 ? ' ' + (s % 60) + ' 秒' : '钟')
      : s + ' 秒';
const durationSetting = (s) => (s % 60 === 0 ? s / 60 + ' 分钟' : s + ' 秒');
function priorityLabel(t, meta) {
  const level = meta?.effective_priority ?? t.priority;
  const badge =
    meta?.protected && !meta.blocked
      ? '等待保护'
      : t.priority_card
        ? '优先卡'
        : level > t.priority
          ? '等待提权'
          : '';
  return `<span class="flow-level">${level > t.priority ? `<small>${esc(prios[t.priority])} → </small>` : ''}${esc(prios[level])}${badge ? `<small class="flow-tag ${badge === '优先卡' ? 'is-pass' : ''}">${badge}</small>` : ''}</span>`;
}
function dispatchInfo(t) {
  const item = queueMap().get(t.id);
  if (!item) return '';
  const next =
    demo && t._demo_wait != null && !t._virtual
      ? '<p>示例等待时间固定。调整此任务后开始实时计时。</p>'
      : item.next_boost_at && item.next_boost_at > S.now && !item.blocked
        ? `<p>再等 ${timeSpan(item.next_boost_at - S.now)}${item.wait_seconds + (item.next_boost_at - S.now) >= S.scheduler.protection_seconds ? '进入本产品的等待保护' : '提升一级'}。</p>`
        : '';
  return `<div class="queue-reason"><strong>${item.rank ? '参考顺位 #' + item.rank : '暂未排入派发顺序'}</strong>
 <p>${esc(item.reason)}${!t.held ? ' · 已等 ' + timeSpan(item.wait_seconds) : ''}</p>${next}<small>以匹配节点实际领取为准，顺位会随队列变化。</small></div>`;
}
// Top-level rows keep the server's newest-first order. Children use submission order.
function taskRoots() {
  const tasks = new Map(S.tasks.map((t) => [t.id, t]));
  const groups = new Map((S.groups || []).map((g) => [g.id, g]));
  const rows = [],
    seen = new Set();
  for (const task of S.tasks) {
    const group = groups.get(task.parent_id);
    if (!group) {
      if (matchesExecution(task)) rows.push(task);
      continue;
    }
    if (seen.has(group.id)) continue;
    seen.add(group.id);
    const children = group.child_ids.map((id) => tasks.get(id)).filter(Boolean);
    const parentMatch = match(f.q, group.name, group.id, group.owner);
    const matchedChildren = children.filter((t) => matchesExecution(t, parentMatch));
    if (matchedChildren.length) rows.push({ ...group, children, matchedChildren });
  }
  return rows;
}
function matchesExecution(t, parentMatch = false) {
  return (
    (parentMatch || match(f.q, t.id, t.name, t.key, t.owner, t.parent_id, productOf(t).name)) &&
    restrict('status', taskStage(t)) &&
    restrict('product', t.product || 'default') &&
    restrict('priority', t.priority) &&
    restrict('server', t.server || 'auto')
  );
}
function matchedExecutions(roots) {
  return roots.flatMap((r) => r.matchedChildren ?? [r]);
}
function visibleTasks(roots) {
  return roots.flatMap((r) => (r.children && f.expanded?.has(r.id) ? [r, ...r.children] : [r]));
}
function parentRow(g, pick, quality) {
  const open = !!f.expanded?.has(g.id);
  const items = g.children;
  // Summarize the whole group even when the current filter matches only one child.
  const keys = [...new Set(items.map((item) => item.key))];
  const groupKey = keys.length === 1
    ? keyButton(keys[0])
    : `<button type="button" class="group-keys" title="${esc(keys.join(' · '))}" aria-expanded="${open}" aria-label="${open ? '收起' : '展开'}子任务，${keys.length} 种 Key" data-act="flow-toggle" data-id="${esc(g.id)}">${keys.length} 种 Key</button>`;
  const product = items[0];
  const shared = items.every((t) => productOf(t).id === productOf(product).id);
  const info = [g.counts.success + ' / ' + g.total + ' 已完成'];
  if (g.counts.held) info.push(g.counts.held + ' 已暂停');
  if (g.counts.failed) info.push(g.counts.failed + ' 失败');
  if (g.counts.cancelled) info.push(g.counts.cancelled + ' 取消');
  const toggle = `<button class="tree-toggle" type="button" aria-expanded="${open}" aria-label="${open ? '收起' : '展开'}${esc(g.name)}的 ${g.total} 个子任务" data-act="flow-toggle" data-id="${esc(g.id)}">${ico('next', 16)}${taskName(g)}<small>${g.total}</small></button>`;
  return row(
    'flow-toggle',
    g.id,
    [
      ...(pick ? [''] : []),
      toggle,
      idButton(g.id),
      groupKey,
      shared ? productLabel(product) : '多个产品',
      statusTag(g),
      `<div class="tree-progress">${loadBar(g.progress, stages[g.status][1])}<small>${info.join(' · ')}</small></div>`,
      '—',
      ...(quality ? ['—'] : []),
      ...(canPage('servers') ? ['—'] : []),
      date(g.created),
      pick
        ? btn('flow-child', '添加子任务', 'plus', 'link', g.id)
        : btn('flow-toggle', open ? '收起' : '展开', '', 'link', g.id),
    ],
    open ? 'tree-parent is-open' : 'tree-parent',
  );
}
const treeButton = (id) => $$('.tree-toggle').find((el) => el.dataset.id === id);
function toggleBranch(id) {
  const group = get('groups', id);
  if (!group) return;
  const keyboard = document.activeElement?.matches('.tree-toggle:focus-visible');
  const expanded = (f.expanded ??= new Set());
  if (expanded.has(id)) {
    expanded.delete(id);
    group.child_ids.forEach((key) => selected.delete(key));
  } else expanded.add(id);
  refreshResults();
  if (keyboard) treeButton(id)?.focus({ preventScroll: true });
}
function revealGroup(id) {
  if (!get('groups', id)) return;
  if (page === 'tasks' && treeButton(id)) {
    closeDialog();
    (f.expanded ??= new Set()).add(id);
    refreshResults();
  } else {
    route('tasks', { q: id, expanded: new Set([id]) });
  }
  const trigger = treeButton(id);
  trigger?.focus({ preventScroll: true });
  trigger?.scrollIntoView({ block: 'nearest', inline: 'nearest' });
}
function splitChildren(text) {
  const lines = text
    .split(/\r?\n/)
    .map((s) => s.trim())
    .filter(Boolean);
  if (!lines.length || lines.length > 100) throw Error('请填写 1 至 100 个子任务');
  return lines.map((line, i) => {
    const end = line.indexOf('|');
    if (end === -1) return { name: line };
    const name = line.slice(0, end).trim();
    if (!name) throw Error('第 ' + (i + 1) + ' 行缺少子任务名称');
    try {
      return { name, input: jsonInput(line.slice(end + 1)) };
    } catch {
      throw Error('第 ' + (i + 1) + ' 行的独立输入应为 JSON 对象');
    }
  });
}
function childEditor() {
  return field(
    '子任务清单',
    `<textarea name="children" disabled rows="4" maxlength="120000" required placeholder='封面图 | {"prompt":"海边的灯塔"}&#10;插图 | {"prompt":"星空下的小船"}'></textarea>`,
    '每行一个名称。可在 | 后填写该项的完整 JSON 输入，省略则使用下方公共参数。每组一次最多 100 项，展开后参数合计不超过 512 KiB。',
  );
}
function taskWorkspace() {
  return `${page === 'queue' ? queueSummary() : ''}<section class="box task-sheet${page === 'tasks' ? ' tree-sheet' : ''}" >${filterbar()}<div id="results">${pageResults()}</div></section>`;
}
function shareBar(weights) {
  const total = strategicTiers.reduce((a, k) => a + weights[k], 0);
  return `<div class="share-track" aria-hidden="true">${strategicTiers.map((k) => `<i data-tier="${k}" style="flex:${weights[k]}"></i>`).join('')}</div><div class="share-labels">${strategicTiers.map((k) => `<span><i data-tier="${k}"></i>${k} <b>${+((weights[k] * 100) / total).toFixed(1)}%</b></span>`).join('')}</div>`;
}
function queueSummary() {
  const cfg = S.scheduler;
  if (!cfg) return '';
  return `<section class="box queue-summary"><div><h3>启动机会分配 ${btn('flow-rules', '规则说明', 'help', 'link')}</h3>${shareBar(cfg.weights)}<small>三个等级都有可派发任务时的目标比例，按启动次数计算。</small></div>
 <div><h3>产品内排队</h3><div class="window-info"><span>提权间隔 <b>${durationSetting(cfg.aging_seconds)}</b></span><span>等待保护 <b>${durationSetting(cfg.protection_seconds)}</b></span></div>
 <small>优先卡只在本产品内生效。进入保护后按入队先后执行。</small></div></section>
 <p class="queue-note">${ico('list', 16)}参考顺序会随节点和任务变化。${demo ? '预置任务参与预览，调整调度后才由虚拟节点执行。' : '节点只领取自身可执行的任务。'}</p>`;
}
function ruleDetails() {
  const cfg = S.scheduler;
  const sample = cfg.products.filter((p) => p.tier === 'P3')[0];
  return `<div class="rule-text">
 <h4>1　先看节点能执行什么</h4><p>只在已启用、有空位的匹配节点上派发。已暂停的任务不参与。参考顺位按在线节点的整体能力估算，不代表承诺的开工时间。</p>
 <h4>2　分配各等级的启动机会</h4>${shareBar(cfg.weights)}<p>三个等级始终有任务竞争同一组节点时，每 ${Object.values(cfg.weights).reduce((a, b) => a + b, 0)} 次启动，P1、P2、P3 的目标分别为 ${strategicTiers.map((k) => cfg.weights[k]).join('、')} 次。空出的机会由其他等级共享。同级产品轮流派发。</p>
 <h4>3　在一个产品内选任务</h4><p>先选等待已达 ${durationSetting(cfg.protection_seconds)} 的任务，按入队时间从早到晚。接下来是持卡任务，最后是普通任务。每等 ${durationSetting(cfg.aging_seconds)} 提升一级，最高为紧急。同一通道内先比较有效优先级，再看节点的类型偏好和入队先后。</p>
 <h4>举个例子</h4><p>${esc(sample?.name || '某个 P3 产品')} 的持卡用户可以先于该产品刚提交的普通任务启动。P1 与 P2 的份额不变。若已有普通任务进入等待保护，它将先于这张新卡执行。</p>
 <h4>产品等级</h4>${cfg.products.map((p) => label(p.name, p.tier)).join('')}
 <p class="hint">运行中的任务不会被抢占。等待保护不保证在固定分钟内开工，长任务和缺少匹配节点仍会影响等待。</p></div>`;
}
function productEditor(p, existing = false) {
  const fixed =
    existing && (p.id === 'default' || S.tasks.some((t) => (t.product || 'default') === p.id));
  return `<div class="product-edit">
 <input aria-label="产品名称" required maxlength="48" placeholder="产品名称" value="${esc(p.name)}" data-prop="name">
 <input aria-label="产品编号" required maxlength="32" placeholder="product-id" pattern="[a-z0-9][a-z0-9\\-]{0,31}" title="小写字母、数字、短横线，首位不可为短横线" value="${esc(p.id)}" data-prop="id" ${existing ? 'readonly' : ''}>
 <select aria-label="产品等级" data-prop="tier">${options(
   strategicTiers.map((k) => [k, k]),
   p.tier,
 )}</select>
 ${fixed ? '<span aria-label="已使用，保留编号"></span>' : shortcut('flow-remove', 'bin', '移除未使用的产品')}</div>`;
}
function refreshShares() {
  for (const el of $$('#dispatchEditor [data-readable]')) {
    const field = $('#dispatchEditor [name=' + el.dataset.readable + ']');
    el.textContent = field.checkValidity() ? durationSetting(+field.value) : '请填写有效秒数';
  }
  const weights = Object.fromEntries(strategicTiers.map((k) => [k, +$('#weight' + k).value]));
  $('#shareProjection').innerHTML =
    strategicTiers.every((k) => Number.isInteger(weights[k]) && weights[k] >= 1 && weights[k] <= 100) &&
    weights.P1 > weights.P2 &&
    weights.P2 > weights.P3
      ? shareBar(weights)
      : '<p class="hint">权重需满足 P1 &gt; P2 &gt; P3，每项为 1 至 100 的整数。</p>';
}
function editPolicy() {
  const cfg = S.scheduler,
    version = S.schedule_revision || 0;
  if (!isAdmin()) return show('调度规则', ruleDetails(), btn('close', '关闭'), true);
  const seconds = (name, label, max) =>
    field(
      label,
      input(name, cfg[name], '', 'number', 'min="1" step="1" required max="' + max + '"') +
        `<small data-readable="${name}">${durationSetting(cfg[name])}</small>`,
    );
  const body = `<div id="dispatchEditor">
 <h3>战略等级权重</h3><div class="weight-edit">${strategicTiers.map((k) => field(k, input(k, cfg.weights[k], '', 'number', `required id="weight${k}" min="1" max="100" step="1"`))).join('')}</div>
 <div id="shareProjection" aria-live="polite">${shareBar(cfg.weights)}</div>
 <p class="hint">以启动次数分配。没有可派发任务的等级会让出份额。</p>
 <h3>产品内等待窗口</h3>
 ${pair(seconds('aging_seconds', '每升一级所需秒数', 86400), seconds('protection_seconds', '进入保护所需秒数', 604800))}
 <p class="hint">保护时间应大于或等于提权间隔。进入保护的任务排在本产品的新卡前。</p>
 <div class="product-toolbar"><h3>产品和战略等级</h3>${btn('flow-add', '添加产品', 'plus', 'link')}</div>
 <div class="product-edit product-caption"><span>产品名称</span><span>产品编号</span><span>等级</span></div>
 <div id="productEdits">${cfg.products.map((p) => productEditor(p, true)).join('')}</div>
 <p class="hint">产品编号保存后不可编辑。正在排队的任务从下次领取起使用新策略。</p>
 ${reasonField(true, '例如，提高短视频业务在高峰期的启动份额')}</div>`;
  show('调整调度策略', body, btn('close', '取消') + submit('保存策略'), true, async (d) => {
    const products = $$('#productEdits .product-edit').map((el) =>
      Object.fromEntries(
        [...el.querySelectorAll('[data-prop]')].map((input) => [
          input.dataset.prop,
          input.value.trim(),
        ]),
      ),
    );
    const config = {
      products,
      weights: Object.fromEntries(strategicTiers.map((k) => [k, +d[k]])),
      aging_seconds: +d.aging_seconds,
      protection_seconds: +d.protection_seconds,
    };
    await send('scheduler.update', { config, revision: version });
  });
}
async function dispatchAction(act, id) {
  // These buttons only copy text already visible to the current user.
  if (act === 'flow-copy' || act === 'flow-copy-key') {
    if (!['tasks.read', 'quality.read', 'templates.read', 'tools.read'].some(can)) return;
    const label = act === 'flow-copy' ? '任务 ID' : '任务 Key';
    try {
      await navigator.clipboard.writeText(id);
    } catch {
      throw Error('无法写入剪贴板，请在详情中手动复制' + label);
    }
    return notify(label + ' 已复制');
  }
  if (!can('tasks.read')) return;
  switch (act) {
    case 'flow-toggle':
      return toggleBranch(id);
    case 'flow-child':
      if (can('tasks.write')) newTask('', null, 'child', id);
      return;
    case 'flow-group':
      return revealGroup(id);
    case 'flow-rules':
      return show('调度规则', ruleDetails(), btn('close', '关闭'), true);
    case 'flow-policy':
      return editPolicy();
    case 'flow-add': {
      if (!isAdmin() || !$('#productEdits')) return;
      if ($$('#productEdits .product-edit').length >= 64) throw Error('最多可配置 64 个产品');
      $('#productEdits').insertAdjacentHTML(
        'beforeend',
        productEditor({ id: '', name: '', tier: 'P3' }),
      );
      $('#productEdits').lastElementChild.querySelector('input').focus();
      return;
    }
  }
}
