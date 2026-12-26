'use strict';

// Deliberately unnamed. The reason is a header, never part of a task or account payload.
function reasonField(required, hint = '说明这次改动要解决的问题') {
  return field(
    '变更原因' + (required ? '' : '（选填）'),
    `<input type="text" class="change-reason" autocomplete="off" maxlength="200" ${required ? 'required pattern=".*\\S.*"' : ''} placeholder="${esc(hint)}">`,
    '管理员可查阅，请勿填写密码、令牌或个人信息。',
  );
}
function changeReason() {
  const field = $('#popup .change-reason') || $('#account .change-reason');
  const text = field?.value.trim() || '';
  if (field?.required && !text) throw Error('请填写变更原因');
  return text;
}
function reasonHeader(text) {
  return text ? { 'X-Change-Reason': encodeURIComponent(text) } : {};
}
let auditTicket = 0,
  auditItems = [];
const auditSize = 20;
function clearAudit() {
  auditTicket++;
  auditItems = [];
}
function auditView() {
  if (!isAdmin()) return '';
  return `<section class="box audit-box">
  <form class="filters" id="auditSearch">
  <label class="find">${ico('search', 17)}<input name="q" value="${esc(f.q)}" type="search" maxlength="200" placeholder="搜索操作人、对象或原因" aria-label="搜索变更记录"></label>
  <select name="status" aria-label="筛选变更结果">${options(
    [
      ['', '全部结果'],
      ['success', '成功'],
      ['failed', '失败'],
    ],
    f.status,
  )}</select>
  ${submit('查询')}${btn('audit-reset', '重置', '', 'bare')}
  </form>
  <div id="auditRows" aria-live="polite">${empty('正在读取变更记录…')}</div>
 </section>`;
}
function applyAuditFilter(d) {
  f = { q: d.q.trim(), status: d.status, offset: 0 };
  return loadAudit();
}
async function loadAudit() {
  const root = $('#auditRows');
  if (!root || page !== 'audit' || !isAdmin()) return;
  clearAudit();
  const ticket = auditTicket,
    offset = f.offset || 0;
  root.setAttribute('aria-busy', 'true');
  const args = new URLSearchParams({ limit: auditSize, offset, q: f.q || '', status: f.status || '' });
  try {
    const { result } = await api('audit?' + args);
    if (ticket !== auditTicket || !root.isConnected || !isAdmin()) return;
    auditItems = result.items;
    root.innerHTML = auditRows(result, offset);
  } catch (error) {
    if (ticket === auditTicket && root.isConnected)
      root.innerHTML = empty('读取失败', error.message) + btn('audit-refresh', '重新加载', 'refresh');
  } finally {
    if (ticket === auditTicket) root.removeAttribute('aria-busy');
  }
}
function auditRows(result, offset) {
  if (!result.total)
    return f.q || f.status
      ? empty('没有符合条件的记录', '请更换关键词或重置筛选。')
      : empty('暂无变更记录', '保存工作区的第一项变更后，可在这里核对原因和结果。');
  const html = table(
    ['时间', '操作人', '变更与对象', '原因', '结果', ''],
    result.items.map((r) =>
      row('audit-detail', r.id, [
        date(r.at, 'long'),
        esc(r.actor),
        ident(r.label, r.target),
        `<span class="audit-reason" title="${esc(r.reason)}">${esc(r.reason)}</span>`,
        r.status === 'success' ? chip('成功', 'green') : chip('失败', 'red'),
        detailBtn('audit-detail', r.id),
      ]),
    ),
  );
  return (
    html +
    `<div class="pager"><span>共 ${result.total} 条</span><div>${offset ? shortcut('audit-page', 'prev', '上一页', offset - auditSize) : ''}${1 + offset / auditSize} / ${Math.ceil(result.total / auditSize)}${result.more ? shortcut('audit-page', 'next', '下一页', offset + auditSize) : ''}</div></div>`
  );
}
function auditPermission(key) {
  const [area, verb] = key.split('.');
  const group = accessGroups.find((g) => g[0] === area);
  return group && group[2][verb] ? group[1] + ' · ' + group[2][verb] : key;
}
const auditLabels = {
  username: '账号',
  key: '任务 Key',
  kind: '调用方式',
  legacy: '兼容模式',
  name: '名称',
  role: '角色',
  active: '账号状态',
  permissions: '权限',
  custom: '权限来源',
  status: '任务状态',
  enabled: '是否启用',
  priority: '优先级',
  held: '是否暂停',
  server: '执行节点',
  slots: '并发数',
  vram: '显存',
  attempt: '轮次',
  version: '版本',
  task: '任务',
  decision: '判定',
  passed: '通过数',
  total: '总数',
  id: '编号',
  product: '产品编号',
  parent_id: '主任务 ID',
  priority_card: '优先卡',
  weights: '权重',
  products: '产品',
  revision: '策略版本',
  aging_seconds: '提权间隔（秒）',
  protection_seconds: '保护窗口（秒）',
  source: '输入来源',
  side: '素材',
  verdict: '结论',
};
function auditValue(k, v) {
  if (v == null) return '—';
  if (k === 'permissions' && Array.isArray(v)) return v.map(auditPermission).join('、') || '无';
  if (k === 'side') return v === 'input' ? '输入图' : '产出';
  if (k === 'source') return v === 'demo' ? '示例' : '导入';
  if (k === 'decision')
    return { pass: '合格', fail: '未达标', review: '待复核', unrated: '未评测' }[v] || v;
  if (k === 'role') return roles[v] || v;
  if (k === 'kind') return toolKinds[v] || v;
  if (k === 'legacy') return v ? '兼容旧版' : '显式绑定';
  if (k === 'custom') return v ? '个人调整' : '角色默认';
  if (k === 'active') return v ? '启用' : '停用';
  if (k === 'priority') return prios[v] || v;
  if (k === 'status') return stages[v]?.[0] || v;
  if (typeof v === 'boolean') return v ? '是' : '否';
  if (typeof v === 'object') return JSON.stringify(v);
  return v;
}
function auditDiff(before, after) {
  const changes = [];
  function compare(left, right, prefix = '') {
    for (const key of new Set([...Object.keys(left), ...Object.keys(right)])) {
      const a = left[key],
        b = right[key];
      if (JSON.stringify(a) === JSON.stringify(b)) continue;
      if (
        (typeof a === 'object' && a !== null && !Array.isArray(a)) ||
        (typeof b === 'object' && b !== null && !Array.isArray(b))
      ) {
        compare(a || {}, b || {}, (auditLabels[key] || key) + ' · ');
        continue;
      }
      if (key === 'permissions' && Array.isArray(a) && Array.isArray(b)) {
        const removed = a.filter((x) => !b.includes(x)),
          added = b.filter((x) => !a.includes(x));
        if (removed.length) changes.push(['移除权限', auditValue(key, removed), '—']);
        if (added.length) changes.push(['新增权限', '—', auditValue(key, added)]);
      } else
        changes.push([
          prefix + (prefix === '产品 · ' ? key : auditLabels[key] || key),
          auditValue(key, a),
          auditValue(key, b),
        ]);
    }
  }
  compare(before || {}, after || {});
  return changes.length
    ? `<div class="audit-diff">${table(
        ['变更项', '变更前', '变更后'],
        changes.map((c) => row('', 0, c.map(esc))),
      )}</div>`
    : '';
}
function auditAction(act, id) {
  if (!isAdmin() || page !== 'audit') return;
  if (act === 'audit-reset') {
    f = {};
    paint(false);
    return;
  }
  if (act === 'audit-page') f.offset = Math.max(0, Number(id));
  if (act !== 'audit-detail') return loadAudit();
  const r = auditItems.find((r) => String(r.id) === String(id));
  if (!r) return;
  const source = { system: '系统摘要', user: '操作人填写', review: '复核意见' }[r.reason_source] || '';
  const result = r.result
    .replace(/[a-z]+\.[a-z]+/g, auditPermission)
    .replace(/角色 ([a-z]+)/g, (_, role) => '角色 ' + (roles[role] || role));
  show(
    r.label,
    `<div class="audit-detail">${label('操作人', esc(r.actor))}${label('操作对象', esc(r.target))}${label('时间', date(r.at, 'long').slice(0, 11) + date(r.at, 'time'))}
 <h4>变更原因 <small>${source}</small></h4><p>${esc(r.reason)}</p>
 <h4>执行结果 ${r.status === 'success' ? chip('成功', 'green') : chip('失败', 'red')}</h4><p>${esc(result)}</p>
 ${auditDiff(r.before, r.after)}</div>`,
    btn('close', '关闭'),
    true,
  );
}
