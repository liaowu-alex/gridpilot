'use strict';
// The lab keeps its own state: a production heartbeat must never replace an open report.
const labChanges = {
  regressed: ['原有退步', 'red'],
  fixed: ['本次修复', 'blue'],
  failed: ['持续失败', 'red'],
  insufficient: ['证据不足', 'orange'],
  passed: ['持续通过', 'green'],
};
const labStatuses = { pass: ['通过', 'green'], fail: ['未通过', 'red'], missing: ['缺证据', 'orange'] };
const labKinds = { agent: 'Agent', skill: 'Skill', tool: '工具', table: '查表', handoff: '交接' };
const labSides = { baseline: '基线', candidate: '候选' };
const labValue = (v) => (v === undefined ? '未记录' : typeof v === 'string' ? v : JSON.stringify(v));
let labData = null,
  labLoading = false,
  labFailure = '',
  labToken = 0,
  labBusy = false;
function labClear() {
  labToken++;
  labData = null;
  labFailure = '';
  labLoading = false;
}
function labHead() {
  return (
    btn('lab-history', '运行历史', 'history') +
    (can('lab.import') ? btn('lab-import', '导入轨迹', 'file') : '') +
    (can('lab.run') ? btn('lab-demo', '运行示例', 'play', 'primary') : '')
  );
}
async function labLoad(id) {
  if (labLoading) return;
  const ticket = ++labToken;
  labLoading = true;
  labFailure = '';
  try {
    if (!id) {
      const recent = (await api('lab')).result;
      id = recent.items[0]?.id || 'example';
    }
    const result = (await api('lab/' + encodeURIComponent(id))).result;
    if (ticket !== labToken) return;
    labData = result;
    f = {};
  } catch (e) {
    if (ticket === labToken) labFailure = e.message;
  } finally {
    if (ticket === labToken) {
      labLoading = false;
      if (page === 'lab') paint(false);
    }
  }
}
async function labSubmit(file, narrow = false) {
  if (labBusy) return;
  labBusy = true;
  const ticket = ++labToken;
  labLoading = false;
  const runButton = $('[data-act="lab-demo"]');
  if (runButton) runButton.disabled = true;
  try {
    let response;
    if (file) {
      if (!file.size || file.size > 4 * 1024 * 1024) throw Error('请选择 4 MiB 以内的 JSON 文件');
      // Preserve the actual bytes, including duplicate keys or unsupported numeric literals.
      const raw = await fetch('/api/lab/run', {
        method: 'POST',
        credentials: 'same-origin',
        headers: {
          'Content-Type': 'application/json',
          'X-CSRF-Token': csrf,
          ...reasonHeader(changeReason()),
        },
        body: file,
      });
      response = await raw.json();
      if (!raw.ok || !response.ok) throw Error(response.error || '导入失败');
    } else
      response = await api('lab/run', narrow ? { demo: true, variant: 'fee_only' } : { demo: true });
    if (ticket !== labToken || page !== 'lab') return;
    labData = response.result;
    labFailure = '';
    f = {};
    if (file) closeDialog();
    paint(false);
    notify('已保存本次回归报告');
  } finally {
    if (runButton) runButton.disabled = false;
    labBusy = false;
    if (!labData && page === 'lab' && ticket === labToken) paint(false);
  }
}
function labDownload(id, kind) {
  // Re-read the exact server record so large integers and float types survive a round trip.
  const a = document.createElement('a');
  a.href = '/api/lab/' + encodeURIComponent(id) + '?download=' + kind;
  a.download = 'gridpilot-' + kind + '-' + id + '.json';
  a.click();
}
async function labHistory(offset = 0) {
  const ticket = labToken;
  const { result } = await api('lab?offset=' + offset);
  if (ticket !== labToken || !can('lab.read') || page !== 'lab') return;
  const rows = result.items
    .map(
      (it) =>
        `<button type="button" class="lab-run" data-act="lab-open" data-id="${esc(it.id)}"><strong>${esc(it.name)} · ${esc(it.version)}</strong><span>${esc(it.verdict)}</span><small>${date(it.at, 'long')} · ${esc(it.actor)} · ${it.source === 'demo' ? '本地示例' : '导入轨迹'} · ${esc(it.id.slice(0, 7))}</small></button>`,
    )
    .join('');
  show(
    '运行历史',
    btn('lab-open', '查看未入库示例', 'play', 'light', 'example') +
      (rows || empty('暂无运行记录', '执行示例或导入对照包后，报告会保存在这里。')),
    (offset ? btn('lab-history', '上一页', 'prev', '', offset - 50) : '') +
      (result.more ? btn('lab-history', '下一页', 'next', '', offset + 50) : '') +
      btn('close', '关闭'),
    true,
  );
}
function labImport() {
  show(
    '导入两版执行轨迹',
    `<div class="lab-instructions">
 <b>1　准备同一套评测集</b><p>固定测试输入、预期路径、交接内容和结果。修改标准后，更新数据集版本。</p>
 <b>2　分别运行旧版和新版</b><p>在你的 Agent 运行器中记录实际调用与输出。对比提示词时，保持模型、工具版本和参数一致。</p>
 <b>3　导入脱敏后的 JSON</b><p>包含 dataset、baseline 和 candidate。这里只评分和归档，具有回归查看权限的成员可查看导入内容。</p>
 ${btn('lab-template', '下载完整示例包', 'download', 'link')}
 ${field('选择 JSON 对照包', '<input type="file" required name="bundle" accept=".json,application/json">', '紧凑数据上限 2 MiB，最多 100 个用例。请勿上传密钥或私人信息。')}${reasonField(false)}</div>`,
    btn('close', '取消') + submit('导入并评测'),
    false,
    (d) => labSubmit(d.bundle),
  );
}
async function labAction(action, id) {
  switch (action) {
    case 'import':
      return labImport();
    case 'narrow':
      return labSubmit(null, true);
    case 'demo':
      return labSubmit();
    case 'history':
      return labHistory(Number(id));
    case 'template':
      return labDownload('example', 'bundle');
    case 'open':
      closeDialog();
      labClear();
      paintLoading();
      return labLoad(id);
    case 'retry':
      labClear();
      return labLoad();
    case 'export':
      return labDownload(labData.id, 'report');
    case 'bundle':
      return labDownload(labData.id, 'bundle');
    case 'spec':
      return labSpec();
    case 'filter':
      f.filter = id;
      f.case = null;
      f.mode = null;
      break;
    case 'case':
      f.case = id;
      f.mode = null;
      break;
    case 'mode':
      f.mode = id;
      break;
    case 'side':
      f.side = id;
      break;
    case 'problems':
      f.problems = !f.problems;
      break;
  }
  const listTop = $('.lab-items')?.scrollTop;
  const listLeft = $('.lab-items')?.scrollLeft;
  const old = $('.lab-output')?.getBoundingClientRect().top;
  paint(false);
  if (listLeft && action !== 'filter') $('.lab-items').scrollLeft = listLeft;
  if (listTop && action !== 'filter') $('.lab-items').scrollTop = listTop;
  if (action === 'case' && matchMedia('(max-width: 950px)').matches)
    $('.lab-output')?.scrollIntoView({ block: 'start' });
  else if (old < 0 && ['filter', 'case', 'mode'].includes(action))
    $('.lab-board')?.scrollIntoView({ block: 'start' });
}
function paintLoading() {
  $('#view').innerHTML = empty('读取回归记录…');
}
function labSpec() {
  const { report: r, prompts, dataset_hash } = labData;
  const texts = Object.keys(labSides).map((k) => prompts?.[k]?.trim().split('\n') || []);
  const panels = Object.entries(labSides)
    .map(([side, label], idx) => {
      const v = r[side];
      if (!v) return `<section><h3>${label}</h3>没有本侧观测</section>`;
      const lines = texts[idx]
        .map(
          (line, i) =>
            `<span class="${texts[1 - idx][i] !== line ? 'lab-highlight' : ''}">${esc(line)}</span>`,
        )
        .join('');
      return `<section><h3>${label} · ${esc(v.prompt_version)}</h3>${lines ? `<div class="lab-lines">${lines}</div>` : '<p>本次导入只包含提示词标识和摘要。</p>'}
    <dl>${[
      ['模型', v.model],
      ['提示词摘要', v.prompt_hash],
      ['运行配置', v.config],
    ]
      .map(([key, val]) => `<dt>${key}</dt><dd>${esc(val)}</dd>`)
      .join('')}</dl></section>`;
    })
    .join('');
  show(
    '提示词与运行条件',
    `<div class="lab-pair lab-meta">${panels}</div>
 <div class="lab-proof">评测集 · ${esc(r.dataset.id)} / ${esc(r.dataset.version)}<br>SHA-256　${esc(dataset_hash)}</div>
 <p class="hint">${prompts ? '高亮表示两份提示词中内容不同的行。本地示例按预设指令执行，没有请求大模型。' : '摘要与实际记录由上游提供。运行条件相同也不能单凭一次差异推断因果。'}</p>`,
    btn('lab-bundle', '导出对照包', 'download') + btn('close', '关闭'),
  );
  $('#popup').classList.add('lab-modal');
}
function labCounts(r, key) {
  return r.summary.protect[key] + r.summary.target[key];
}
function labHeader(data) {
  const r = data.report,
    n = r.cases.length,
    blocked = r.summary.blocked;
  const focus =
    r.cases.find((x) => x.change === 'regressed' && x.critical) ||
    r.cases.find((x) => x.change === 'regressed');
  const score = (k) => r.cases.filter((c) => c[k].status === 'pass').length;
  const count = (k) => labCounts(r, k);
  const mild = count('failed') || count('insufficient') || count('regressed') || r.warnings.length;
  const tone = blocked ? 'red' : mild ? 'orange' : 'green';
  const source =
    data.source === 'preview'
      ? '本地示例 · 未保存'
      : (data.source === 'demo' ? '本地示例' : '导入观测') +
        ' · ' +
        date(data.at, 'long') +
        ' · ' +
        data.actor;
  const rerun = data.source !== 'import' && r.candidate?.prompt_version === 'v2' && can('lab.run');
  const detail = focus ? `关键用例「${esc(focus.title)}」从通过变为失败。` : '';
  const note = focus
    ? `${focus.critical ? detail : '用例「' + esc(focus.title) + '」出现退步。'}${count('fixed') ? '另有 ' + count('fixed') + ' 项修复。' : ''}`
    : esc(r.reasons[0] || '按当前测试集和两侧记录判定。');
  return `<section class="box lab-summary">
 <div class="lab-line"><div class="lab-ids">${chip(source, data.source === 'import' ? 'gray' : 'blue')} <b>${esc(r.dataset.id)}</b> <span>${esc(r.dataset.version)}</span></div>
 <div class="lab-links">${btn('lab-spec', '提示词与配置', 'sliders', 'link') + btn('lab-export', '导出报告', 'download', 'link')}</div></div>
 <div class="lab-verdict"><div class="lab-state ${tone}">${ico(tone === 'green' ? 'check' : 'warning', 22)}<div><strong>${esc(r.recommendation)}</strong><p>${note}</p></div></div>
 <div class="lab-scores">${Object.entries(labSides)
   .map(
     ([k, label]) =>
       `<div><small>${label} · ${esc(r[k]?.prompt_version ?? '无记录')}</small><b>${score(k)}<i> / ${n} 通过</i></b></div>`,
   )
   .join(ico('arrow', 20))}</div></div>
 ${r.warnings.length ? warning(r.warnings.join('　')) : ''}
 <div class="lab-caption">${data.source !== 'import' ? '按本地规则测试，未调用模型。' : '按已导入的执行记录评分。'} 本次目标 ${r.cases.filter((c) => c.group === 'target').length} 项，历史保护 ${r.cases.filter((c) => c.group === 'protect').length} 项。${rerun ? btn('lab-narrow', '只补费用，再测一次', 'refresh', 'link') : ''}${r.reasons.length ? `<details class="lab-details"><summary>查看判定依据</summary>${r.reasons.map((s) => `<p>${esc(s)}</p>`).join('')}</details>` : ''}</div></section>`;
}

function labView() {
  if (labFailure)
    return `<section class="box">${empty('报告加载失败', labFailure)}<div class="lab-links">${btn('lab-retry', '重新加载', 'refresh')}</div></section>`;
  if (!labData) {
    if (!labLoading && !labBusy) labLoad();
    return empty('读取回归记录…');
  }
  const r = labData.report;
  const order = ['regressed', 'insufficient', 'failed', 'fixed', 'passed'];
  const filtered = r.cases
    .filter((c) => !f.filter || c.change === f.filter)
    .sort(
      (a, b) =>
        order.indexOf(a.change) - order.indexOf(b.change) || Number(b.critical) - Number(a.critical),
    );
  const current = filtered.find((c) => c.id === f.case) || filtered[0];
  const filters = ['', ...order]
    .map((k) => {
      const n = k ? labCounts(r, k) : r.cases.length;
      return `<button type="button" data-act="lab-filter" data-id="${k}" aria-pressed="${(f.filter || '') === k}" ${n ? '' : 'disabled'}>${k ? labChanges[k][0] : '全部用例'} <b>${n}</b></button>`;
    })
    .join('');
  const list = filtered
    .map(
      (
        c,
      ) => `<button type="button" class="lab-item" aria-pressed="${c === current}" data-act="lab-case" data-id="${esc(c.id)}">
 <span>${esc(c.id)} · ${c.group === 'target' ? '本次目标' : '历史保护'}${c.critical ? ' · 关键' : ''}</span>${chip(...labChanges[c.change])}<strong>${esc(c.title)}</strong></button>`,
    )
    .join('');
  return `<div class="lab">${labHeader(labData)}
  <section class="box lab-board">
   <div class="lab-filters">${filters}</div>
   <div class="lab-layout"><div class="lab-items">${list}</div>
     <section class="lab-output">${current ? labCase(current) : empty('暂无该类用例')}</section>
   </div>
  </section>
 </div>`;
}
function labCase(c) {
  const mode = f.mode || 'output';
  const views = { output: '产出对比', trace: '调用路径', checks: '逐项检查' };
  const tabs = Object.entries(views)
    .map(
      ([key, label]) =>
        `<button type="button" data-act="lab-mode" data-id="${key}" aria-pressed="${key === mode}">${label}</button>`,
    )
    .join('');
  return `<div class="lab-line"><h3>${esc(c.title)}</h3>${chip(...labChanges[c.change])}</div>
 <div class="lab-tabs">${tabs}</div>
 ${mode === 'trace' ? labTrace(c) : mode === 'checks' ? labChecks(c) : labOutputs(c)}`;
}
function labJson(data) {
  return `<pre class="lab-json">${repr(data)}</pre>`;
}
function labOutputs(c) {
  const protect = c.preserve || [],
    forbid = c.forbid || [];
  const rule =
    protect.length || forbid.length
      ? `<div class="lab-rules">${protect.length ? '<b>保持不变</b> ' + esc(protect.join('、')) : ''} ${forbid.length ? '<b>禁止调用</b> ' + esc(forbid.join('、')) : ''}</div>`
      : '';
  const outcomes = Object.keys(labSides)
    .map((side) => {
      const s = c[side];
      const bad = s.checks.filter((check) => check.status !== 'pass');
      const issue =
        bad.find((i) => i.path.startsWith('preserve')) ||
        bad.find((i) => i.path.startsWith('final')) ||
        bad[0];
      const omitted = s.checks.some(
        (k) => k.status === 'missing' && ['case', 'final'].includes(k.path),
      );
      return `<section class="lab-result ${s.status}"><div class="lab-line"><b>${labSides[side]} · ${esc(labData.report[side]?.prompt_version || '缺失')}</b>${chip(...labStatuses[s.status])}</div>
     ${omitted ? '<p>没有最终产出记录</p>' : labJson(s.final)}
     ${issue ? `<div class="lab-problem">${esc(issue.label)} · ${esc(issue.path)}<br>预期 ${esc(labValue(issue.expected))}，${issue.status === 'missing' ? '未记录' : '实际 ' + esc(labValue(issue.actual))}</div>` : ''}</section>`;
    })
    .join('');
  const distinct = ['baseline', 'candidate'].filter((side) => c[side].checks[0]?.status !== 'pass');
  return `<div class="lab-input"><b>测试输入</b>${labJson(c.input)}${rule}</div>
 ${distinct.map((side) => `<details class="lab-details"><summary>${labSides[side]}输入缺失或不一致</summary>${labJson(c[side].input)}</details>`).join('')}
 <div class="lab-pair">${outcomes}</div><details class="lab-details"><summary>查看预期产出</summary>${labJson(c.final)}</details>`;
}
function labTree(steps, checks = []) {
  if (!steps) return empty('缺少调用轨迹', '请由运行器记录各步调用。');
  if (!steps.length) return empty('没有调用');
  const levels = new Map();
  return steps
    .map((step, index) => {
      const depth = step.parent === null ? 0 : (levels.get(step.parent) || 0) + 1;
      levels.set(step.id, depth);
      const issues = checks.filter(
        (k) =>
          k.status !== 'pass' &&
          (k.path === 'steps[' + index + ']' || k.path.startsWith('steps[' + index + '].')),
      );
      const table =
        step.kind === 'table'
          ? `<small>${esc(step.table ?? '表名未记录')} · 行 ${esc(step.row ?? '未记录')}</small>`
          : '';
      const content = ['input', 'output']
        .filter((k) => Object.hasOwn(step, k))
        .map((k) => `<b>${k === 'input' ? '输入' : '产出'}</b>${labJson(step[k])}`)
        .join('');
      return `<details class="lab-node ${issues.length ? 'has-issue' : ''}" style="--depth:${Math.min(8, depth)}">
   <summary><span>${index + 1}</span><div><em>${labKinds[step.kind]}</em> ${esc(step.name)} ${table}</div>${ico('down', 14)}</summary>
   <small>${step.parent === null ? '起点' : '上级 ' + esc(step.parent)} · 节点 ${esc(step.id)}</small>
   ${issues.map((v) => `<div class="lab-problem">${esc(v.label)} · ${esc(v.path)}</div>`).join('')}
   ${content || '<small>未指定输入输出</small>'}</details>`;
    })
    .join('');
}
function labSideSwitch(side) {
  return `<div class="lab-tabs lab-switch">${Object.keys(labSides)
    .map(
      (k) =>
        `<button type="button" data-act="lab-side" data-id="${k}" aria-pressed="${side === k}">${labSides[k]}</button>`,
    )
    .join('')}</div>`;
}
function labTrace(c) {
  const side = f.side || 'candidate',
    s = c[side];
  const issues = s.checks.filter((v) => v.status !== 'pass' && /^(steps|forbid)/.test(v.path));
  return `<div class="lab-line"><small>沿缩进查看上下级，展开节点核对输入和产出。</small>${labSideSwitch(side)}</div>
 ${issues.length ? warning(issues.map((v) => v.label + ' · ' + v.path + '，预期 ' + labValue(v.expected) + '，实际 ' + labValue(v.actual)).join('　')) : ''}
 <div class="lab-pair lab-trees"><section><b>预期调用 · ${c.steps.length} 步</b>${labTree(c.steps)}</section><section><b>${labSides[side]}实际调用 · ${s.steps?.length ?? '—'} 步</b>${labTree(s.steps, s.checks)}</section></div>`;
}
function labChecks(c) {
  const side = f.side || 'candidate',
    checks = c[side].checks;
  const bad = checks.filter((v) => v.status !== 'pass');
  const list = f.problems ? bad : checks;
  return `<div class="lab-line">${btn('lab-problems', f.problems ? '全部 ' + checks.length + ' 项' : '只看异常 · ' + bad.length, '', 'light')}${labSideSwitch(side)}</div>
 <div class="lab-checks">${
   list
     .map(
       (
         v,
       ) => `<details class="lab-check" ${v.status === 'pass' ? '' : 'open'}><summary>${chip(...labStatuses[v.status])}<b>${esc(v.label)}</b><code>${esc(v.path)}</code>${ico('down', 15)}</summary>
 <div class="lab-pair"><div>预期${labJson(v.expected)}</div><div>实际${v.status === 'missing' ? '<p>未记录</p>' : labJson(v.actual)}</div></div></details>`,
     )
     .join('') || empty('本侧无异常')
 }</div>`;
}
