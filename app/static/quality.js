'use strict';
// Execution status and quality verdict are independent, even on retries.
const verdicts = {
  pass: ['合格', 'green'],
  fail: ['未达标', 'red'],
  review: ['待复核', 'orange'],
  unrated: ['未评测', 'gray'],
  error: ['执行失败', 'red'],
  cancelled: ['已取消', 'gray'],
};
const qLabels = { input: '输入', output: '输出', run: '运行' };
const qOps = {
  nonempty: '非空',
  exists: '存在',
  eq: '等于',
  same_input: '与输入一致',
  type: '类型为',
  count_gte: '长度至少',
  gte: '不小于',
  lte: '不大于',
  contains: '包含',
  suffix: '后缀为',
};
const qTypes = {
  string: '字符串',
  number: '数字',
  boolean: '布尔值',
  array: '数组',
  object: '对象',
  integer: '整数',
};
const qTag = (r) => chip(...verdicts[r.decision]);
const qSpecs = () => S.standards || [];
const qAll = () => S.evaluations || [];
const currentSpec = (key, v = null) =>
  qSpecs().findLast((s) => s.key === key && (v == null || s.version === Number(v)));
const qToolName = (key) =>
  toolByKey(key)?.name || currentSpec(key)?.name || S.templates.find((t) => t.key === key)?.name || key;
const qKeys = () => [
  ...new Set([...toolList(), ...S.templates, ...qSpecs(), ...S.tasks, ...qAll()].map((t) => t.key)),
];
const qTime = (v) =>
  v == null ? '—' : v < 60 ? v + ' 秒' : Math.floor(v / 60) + ' 分 ' + (v % 60) + ' 秒';
const qShort = (v) => String(v ?? '').slice(0, 100);
const qLink = (r, title) => btn('qa-record', title, '', 'link', r.id);
function qLatest(t) {
  return qAll().find((r) => r.task === t.id && r.attempt === t.attempt);
}
function taskVerdict(t) {
  const r = qLatest(t);
  return r
    ? `<button class="q-chip" type="button" data-act="qa-record" data-id="${esc(r.id)}">${qTag(r)}</button>`
    : t.status === 'running' && t.quality_version
      ? pill('待回报')
      : '—';
}
function taskQuality(t) {
  const rows = qAll().filter((r) => r.task === t.id);
  const current = t.status === 'running' ? currentSpec(t.key, t.quality_version) : currentSpec(t.key);
  const hint =
    t.status === 'running'
      ? t.quality_version
        ? '本次锁定 v' + t.quality_version
        : '本次未绑定标准'
      : t.status === 'queued'
        ? current?.enabled
          ? '领取时锁定标准 · 当前 v' + current.version
          : '尚未启用标准'
        : '';
  return `<div class="q-subhead"><h4>产出评测</h4>${btn('qa-spec', '查看标准', 'quality', 'link', t.key)}</div>
 ${hint ? pill(hint) : ''}${rows.map((r) => `<button type="button" class="result q-row" data-act="qa-record" data-id="${esc(r.id)}"><div>${qTag(r)} 第 ${r.attempt} 次 ${r.version ? '· v' + r.version : ''}<small>${esc(r.reason)}</small></div>${ico('next', 16)}</button>`).join('') || (!hint ? '<small>本次没有可评测的产出</small>' : '')}`;
}
function qualityHead() {
  const sample = demo ? qLinkedRecord('?task=T-10446&attempt=1') : null;
  return (
    (sample && mediaSample(sample) ? btn('qa-record', '图生视频示例', 'film', '', sample.id) : '') +
    (canPage('lab') ? btn('goto', '回归测试', 'pulse', '', 'lab') : '') +
    btn('qa-guide', '评测说明', 'help') +
    (can('quality.publish') ? btn('qa-new', '新建标准', 'plus', 'primary') : '')
  );
}
function qLinkedRecord(search) {
  const params = new URLSearchParams(search);
  const task = params.get('task'),
    attempt = params.get('attempt');
  if (!task) return null;
  return qAll().find((r) => r.task === task && (!attempt || String(r.attempt) === attempt)) || null;
}
function qScope() {
  return qAll().filter((r) => !f.range || r.finished >= S.now - Number(f.range) * 86400);
}
function qStats(list) {
  const n = { pass: 0, fail: 0, error: 0, review: 0, unrated: 0, cancelled: 0 };
  list.forEach((r) => n[r.decision]++);
  const done = n.pass + n.fail;
  const durations = list
    .filter((r) => r.execution === 'success' && r.seconds != null)
    .map((r) => r.seconds)
    .sort((a, b) => a - b);
  return {
    ...n,
    done,
    calls: list.length,
    outputs: done + n.review + n.unrated,
    rate: done ? +((100 * n.pass) / done).toFixed(1) : null,
    p95: durations[Math.ceil(0.95 * durations.length) - 1],
  };
}
function qSummary() {
  const x = qStats(qScope());
  function panel(tone, ic, k, name, num, hint) {
    return `<button class="box q-card ${tone}" data-act="qa-filter" data-id="${k}"><div class="cardname"><span class="tileico">${ico(ic)}</span>${name}</div><div class="big">${num}</div><div class="sub">${hint}</div></button>`;
  }
  return `<div class="tiles q-tiles">${panel('blue', 'layers', '', '已结束调用', x.calls, '成功产出 ' + x.outputs + ' · 执行失败 ' + x.error + (x.cancelled ? ' · 取消 ' + x.cancelled : ''))}
 ${panel('green', 'check', 'rated', '产出合格率', x.rate == null ? '—' : x.rate + '<span>%</span>', x.pass + ' 合格 / ' + x.done + ' 已判定')}
 ${panel('red', 'warning', 'fail', '未达标', x.fail, '查看偏差与失败项 →')}
 ${panel('orange', 'clock', 'review', '待人工复核', x.review, '自动检查通过，待确认 →')}</div>`;
}
function qRecordList() {
  return qScope().filter(
    (r) =>
      (!f.tool || r.key === f.tool) &&
      (!f.verdict ||
        (f.verdict === 'rated' ? ['pass', 'fail'].includes(r.decision) : r.decision === f.verdict)) &&
      (!f.rev || String(r.version) === f.rev) &&
      match(
        f.q,
        r.task,
        r.name,
        r.key,
        qToolName(r.key),
        r.reason,
        get('servers', r.server)?.name,
        r.review?.actor,
      ),
  );
}
function qualityView() {
  const view = f.tab || 'tools',
    records = view === 'records',
    specs = view === 'standards';
  const tabs = [
    ['tools', '工具表现'],
    ['records', '评测记录'],
    ['standards', '评测标准'],
  ];
  const unknown = qStats(qScope()).unrated;
  return `<div class="q-top"><span>${demo ? '测试数据 · ' : ''}按工具类型统计，每轮执行单独记录</span><select id="qRange" aria-label="评测时间范围">${options(
    [
      ['', '全部时间'],
      ['1', '近 24 小时'],
      ['7', '近 7 天'],
      ['30', '近 30 天'],
    ],
    f.range || '',
  )}</select></div>
 ${qSummary()}
 <section class="box qualityTable"><div class="boxhead"><div class="switch">${tabs.map(([id, name]) => btn('qa-tab', name, '', view === id ? 'on' : '', id)).join('')}</div>
 ${records ? btn('qa-csv', '导出 CSV', 'download', 'bare') : unknown ? btn('qa-filter', unknown + ' 次产出未评测', 'help', 'link', 'unrated') : ''}</div>
 <div class="filters"><label class="find">${ico('search', 16)}<input type="search" id="qualityFind" placeholder="${records ? '搜索任务名、ID、Key 或异常' : '搜索工具名称或任务 Key'}" aria-label="评测搜索" value="${esc(f.q)}"></label>
 ${
   records
     ? `<select id="qTool" aria-label="选择工具">${options([['', '全部工具'], ...qKeys().map((k) => [k, qToolName(k)])], f.tool)}</select>
 ${
   f.tool
     ? `<select id="qRev" aria-label="标准版本">${options(
         [
           ['', '全部版本'],
           ...qSpecs()
             .filter((s) => s.key === f.tool)
             .reverse()
             .map((s) => [s.version, 'v' + s.version]),
         ],
         f.rev,
       )}</select>`
     : ''
 }
 <select id="qVerdict" aria-label="产出结论">${options([['', '全部结论'], ['rated', '已判定'], ...objectPairs(verdicts)], f.verdict)}</select>`
     : ''
 }
 ${specs ? `<span class="q-help">编辑后发布新版本，已领取的任务沿用原版本</span>` : !records ? `<span class="q-help">合格率 = 合格 ÷ 已判定产出</span>` : ''}
 ${f.q || f.tool || f.verdict ? btn('qa-tab', '重置', '', 'bare', view) : ''}</div>
 <div id="qResults">${qualityResults()}</div></section>`;
}
function qualityRows() {
  if ($('#qResults')) $('#qResults').innerHTML = qualityResults();
}
function qCount(x, decision, key) {
  return x[decision]
    ? btn('qa-count-' + decision, String(x[decision]), '', 'link q-' + decision, key)
    : '<span class="muted">0</span>';
}
function qualityResults() {
  const records = f.tab === 'records',
    specs = f.tab === 'standards',
    scope = qScope();
  const data = records ? qRecordList() : qKeys().filter((k) => match(f.q, k, qToolName(k)));
  const last = Math.max(1, Math.ceil(data.length / 12));
  f.p = Math.min(Math.max(1, f.p || 1), last);
  const band = data.slice(12 * (f.p - 1), f.p * 12);
  if (!band.length)
    return empty(
      '没有匹配的' + (records ? '评测记录' : '工具'),
      data.length || f.q || f.verdict || f.tool
        ? '调整时间或筛选条件后重试。'
        : '创建工具标准，任务执行结束后会自动记录。',
    );
  let body;
  if (records) {
    body = table(
      ['任务名称', '任务 ID', '任务 Key', '工具', '标准', '自动检查', '产出结论', '耗时', '结束时间', '操作'],
      band.map((r) =>
        row('qa-record', r.id, [
          ident(r.name, '第 ' + r.attempt + ' 次'),
          idButton(r.task),
          keyButton(r.key),
          `<span class="clip" title="${esc(qToolName(r.key))}">${esc(qToolName(r.key))}</span>`,
          r.version ? 'v' + r.version : '—',
          r.total ? r.passed + ' / ' + r.total : '—',
          qTag(r),
          qTime(r.seconds),
          date(r.finished),
          qLink(r, r.decision === 'review' && can('quality.review') ? '去复核' : '详情'),
        ]),
      ),
    );
  } else {
    const headings = specs
      ? ['工具', '任务 Key', '当前版本', '自动检查', '人工复核', '生效状态', '更新时间', '操作']
      : [
          '工具',
          '任务 Key',
          '调用次数',
          '合格率',
          '未达标',
          '待复核',
          '未评测',
          '执行失败',
          'P95 耗时',
          '操作',
        ];
    body = table(
      headings,
      band.map((k) => {
        const s = currentSpec(k);
        const identCell = ident(
          qToolName(k),
          '',
          /vid|interpolate/.test(k) ? 'film' : /image|txt2img|style|inpaint/.test(k) ? 'photo' : 'cube',
        );
        if (specs)
          return row('qa-spec', k, [
            identCell,
            keyButton(k),
            s ? 'v' + s.version : '—',
            s ? s.rules.length + ' 项' : '—',
            s ? (s.manual ? '需要' : '无需') : '—',
            s ? (s.enabled ? chip('已启用', 'green') : chip('已停用', 'gray')) : chip('未设置'),
            date(s?.created),
            btn('qa-spec', '查看', '', 'link', k) +
              (can('quality.publish')
                ? btn(s ? 'qa-edit' : 'qa-new', s ? '编辑' : '建立', '', 'link', k)
                : ''),
          ]);
        const x = qStats(scope.filter((r) => r.key === k));
        const ratio =
          x.rate == null
            ? '—'
            : `<div class="bar">${gauge(x.rate, x.rate >= 90 ? 'green' : 'blue')}<b>${x.rate}%</b></div>`;
        return row('qa-tool', k, [
          identCell,
          keyButton(k),
          x.calls,
          ratio,
          ...['fail', 'review', 'unrated', 'error'].map((d) => qCount(x, d, k)),
          qTime(x.p95),
          btn('qa-tool', '记录', '', 'link', k) + btn('qa-spec', s ? '标准' : '未设置', '', 'link', k),
        ]);
      }),
    );
  }
  return (
    body +
    `<div class="pager"><span>共 ${data.length} ${records ? '条记录' : '个工具'}</span><div>${f.p > 1 ? shortcut('qa-page', 'prev', '上一页', f.p - 1) : ''}${f.p} / ${last}${f.p < last ? shortcut('qa-page', 'next', '下一页', f.p + 1) : ''}</div></div>`
  );
}
function qExpectation(c, inputs) {
  if (c.op === 'same_input') {
    let value = inputs;
    for (const key of c.value.split('.')) {
      if (!value || typeof value !== 'object' || !Object.hasOwn(value, key)) {
        value = undefined;
        break;
      }
      value = value[key];
    }
    return (
      '等于输入 ' + c.value + (value !== undefined ? '（' + qShort(JSON.stringify(value)) + '）' : '')
    );
  }
  const arg = ['exists', 'nonempty'].includes(c.op)
    ? ''
    : c.op === 'type'
      ? qTypes[c.value]
      : qShort(JSON.stringify(c.value));
  return qOps[c.op] + ' ' + arg + (c.source === 'run' ? ' 秒' : '');
}
function qChecks(list, inputs = null) {
  const actual = inputs != null;
  return list.length
    ? `<div class="q-checks">${list
        .map(
          (c) => `<div class="q-check ${actual ? (c.passed ? 'green' : 'red') : ''}">
 <span class="q-icon">${ico(actual ? (c.passed ? 'check' : 'warning') : 'sliders', 16)}</span>
 <div><b>${qLabels[c.source]} · ${esc(c.source === 'run' ? '执行耗时' : c.path)}</b><div>${esc(qExpectation(c, inputs))}</div>
 ${actual ? `<span>实际　${esc(c.actual)}${c.source === 'run' && c.actual !== '—' ? ' 秒' : ''}</span>` : ''}
 ${c.reason ? `<strong>${esc(c.reason)}</strong>` : ''}</div></div>`,
        )
        .join('')}</div>`
    : '<small>未设置自动检查项</small>';
}
function qSpecBody(s) {
  return `<div class="summary">${ident(s.name, s.key + ' · v' + s.version, 'quality')}${s.enabled ? chip('启用', 'green') : chip('停用')}</div>
 <div class="q-version">${esc(s.actor)} · ${date(s.created, 'long')}</div>
 <h4>输入样例与预期输出</h4>
 <p class="hint">样例用于说明合格产出。每次调用只检查下方列出的条件。</p>
 <div class="q-examples"><div>输入参数<pre>${repr(s.example_input)}</pre></div><div>预期输出 · ${s.example_seconds} 秒<pre>${repr(s.example_output)}</pre></div></div>
 <h4>自动检查 · ${s.rules.length} 项</h4>${qChecks(s.rules)}
 <h4>人工复核</h4>${s.manual ? warning(s.manual) : '<small>全部自动检查通过后即可判为合格。</small>'}`;
}
function displaySpec(key, version) {
  const s = currentSpec(key, version),
    latest = currentSpec(key);
  if (!s) {
    return show(
      '评测标准',
      ident(qToolName(key), key, 'quality') +
        '<p>这个工具还没有评测标准。已完成调用会保留输入和输出，发布标准后可以逐条补评。</p>',
      can('quality.publish')
        ? btn('qa-new', '为该工具建立标准', 'plus', 'primary', key)
        : btn('close', '关闭'),
    );
  }
  const versions = qSpecs()
    .filter((v) => v.key === key)
    .reverse();
  const chooser =
    versions.length > 1
      ? `<label class="q-versions">版本历史<select id="qHistory" data-key="${esc(key)}">${options(
          versions.map((v) => [v.version, 'v' + v.version + (v === latest ? ' · 当前' : '')]),
          s.version,
        )}</select></label>`
      : '';
  const buttons =
    btn('qa-tool', '调用记录', 'list', 'bare', key) +
    (can('tasks.write') && s === latest && s.enabled
      ? btn('qa-sample', '用样例建任务', 'play', '', key)
      : '') +
    (can('quality.publish') && latest === s ? btn('qa-edit', '编辑标准', 'edit', 'primary', key) : '');
  show('评测标准', chooser + qSpecBody(s), buttons, true);
  $('#popup').classList.add('q-wide');
}
function qMediaIdentity(r) {
  return `<div class="q-media-identity"><span>任务 ID ${idButton(r.task)}</span><span>任务 Key ${keyButton(r.key)}</span><span>第 ${r.attempt} 次</span></div>`;
}
function qDetailBody(r, s, compact = false) {
  const signal = r.checks.length ? r.passed + ' / ' + r.total + ' 项通过' : '无自动判定';
  return `<div class="summary">${ident(r.name, '第 ' + r.attempt + ' 次', 'task')}${qTag(r)}</div>
 <div class="kvset">${
   (compact ? '' : label('任务 ID', idButton(r.task)) + label('任务 Key', keyButton(r.key))) +
   label('工具', esc(qToolName(r.key))) +
   label(
     '使用标准',
     s
       ? `<button type="button" class="link" data-act="qa-used" data-id="${esc(r.id)}">${esc(s.name)} v${s.version}</button>`
       : '未启用',
   ) +
   label('执行结果', stages[r.execution][0]) +
   label('耗时', qTime(r.seconds)) +
   (canPage('servers')
     ? label('执行节点', esc(get('servers', r.server)?.name || r.server || '—'))
     : '') +
   label('结束时间', date(r.finished, 'long'))
 }</div>
 ${assetLinks(r)}
 ${r.backfill ? warning('补评记录 · ' + r.backfill.actor + ' · ' + date(r.backfill.at, 'long')) : ''}
 ${r.simulated ? '<p class="hint">文件名和测量值均为预置测试数据。</p>' : ''}
 ${r.execution === 'success' && s ? `<h4>自动检查 · ${signal}</h4>${qChecks(r.checks, r.input)}` : warning(r.reason)}
 <h4>本次输入与实际输出</h4>
 <div class="q-examples"><div>输入<pre>${repr(r.input)}</pre></div><div>输出<pre>${repr(r.output)}</pre></div></div>
 ${s ? `<details class="q-ref"><summary>对照 v${s.version} 的预期输出样例</summary><pre>${repr(s.example_output)}</pre></details>` : ''}
 ${!compact && s?.manual ? '<h4>人工复核标准</h4>' + warning(s.manual) : ''}
 ${!compact && r.review ? `<div class="q-verdict">${qTag(r)} ${esc(r.review.actor)} · ${date(r.review.at, 'long')}<p>${esc(r.review.note)}</p></div>` : ''}`;
}
let qFetch = 0;
async function displayRecord(id, draft = {}) {
  const request = ++qFetch;
  const { result: r } = await api('evaluations/' + encodeURIComponent(id));
  const { result: media, comparison } =
    r.execution === 'success' ? await api(mediaPath(id)) : { result: {} };
  const board = (r.key === 'img2vid' && r.execution === 'success') || media.input || media.template_video || media.output;
  if (request !== qFetch) return;
  if (comparison) {
    const { result: peer } = await api('evaluations/' + encodeURIComponent(comparison.id));
    if (request !== qFetch) return;
    return showVideoComparison(r, peer, media, comparison.output, draft);
  }
  const spec = r.version ? currentSpec(r.key, r.version) : null,
    latest = currentSpec(r.key);
  const canReview = can('quality.review') && r.decision === 'review';
  const reviewFields = canReview
    ? `<div class="q-review-form" id="reviewBlock"><p class="hint">核对后提交，结论和意见将按本轮保留。</p>
 ${field(
   '判定',
   select(
     'judgement',
     [
       ['', '请选择结论'],
       ...(r.key === 'img2vid' && (!media.input || !media.output) ? [] : [['pass', '合格']]),
       ['fail', '未达标'],
     ],
     '',
   ),
 )}
 ${field('复核意见', textBox('note', '', 3, '写下核对依据，如主体、数量和画面细节'))}</div>`
    : '';
  const actions =
    (canPage('tasks') ? btn('task', '原任务', 'task', 'bare', r.task) : '') +
    (r.decision === 'unrated' && latest?.enabled && can('quality.review')
      ? btn('qa-backfill', '按 v' + latest.version + ' 补评', 'refresh', 'primary', id)
      : '') +
    (r.decision === 'unrated' && !latest && can('quality.publish')
      ? btn('qa-new', '建立标准', 'plus', 'primary', r.key)
      : '') +
    (canReview ? (board ? '' : btn('qa-jump', '定位复核区', 'down', '', id)) + submit('提交复核') : '');
  show(
    board ? '产出复核' : '评测详情',
    board
      ? mediaBoard(r, spec, media, reviewFields)
      : (page === 'assets' && r.execution === 'success' ? warning('本轮没有关联产出文件，可查看下方的执行记录和输出数据。') : '') +
          qDetailBody(r, spec) +
          (r.execution === 'success' && can('quality.review') && !r.review
            ? '<details class="ev-fold"><summary>关联输入图片或输出文件</summary><div class="ev-pair">' +
              mediaSide(r, 'input', media.input) +
              mediaSide(r, 'output', media.output) +
              '</div></details>'
            : '') +
          reviewFields,
    actions,
    !board,
    canReview
      ? async (d) => {
          if (!d.judgement || !d.note.trim()) throw Error('请选择复核结论，并填写复核意见');
          if (d.judgement === 'pass') mediaCheck(r, media);
          await send('quality.review', { id, passed: d.judgement === 'pass', note: d.note.trim() });
        }
      : null,
  );
  const popup = $('#popup');
  popup.classList.add('q-wide');
  if (board) popup.classList.add('ev-review');
  if (r.execution === 'success') mediaBind(r, media);
  if (canReview && draft.note !== undefined) {
    popup.elements.note.value = draft.note;
    popup.elements.judgement.value = draft.judgement || '';
  }
}

function qComparison(op, value) {
  if (['exists', 'nonempty'].includes(op)) return '<span class="q-noarg">无需填值</span>';
  if (op === 'type') return select('checkValue', objectPairs(qTypes), value || 'string');
  if (['lte', 'gte', 'count_gte'].includes(op))
    return input(
      'checkValue',
      value ?? '',
      op === 'count_gte' ? '项数' : '数值',
      'number',
      op === 'count_gte' ? 'min="0" required' : 'step="any" required',
    );
  let txt = value ?? '';
  if (['eq', 'contains'].includes(op) && value !== undefined) txt = JSON.stringify(value);
  return input(
    'checkValue',
    txt,
    op === 'same_input' ? '输入字段名' : op === 'suffix' ? '.png' : '文本或 JSON',
  );
}
function qRuleLine(c = { source: 'output', path: '', op: 'nonempty' }) {
  return `<div class="q-rule">
 ${select('checkSource', objectPairs(qLabels), c.source)}
 ${input('checkPath', c.path, '字段路径', 'text', c.source === 'run' ? 'required readonly' : 'required')}
 ${select('checkOp', objectPairs(qOps), c.op)}
 <div class="q-value">${qComparison(c.op, c.value)}</div>
 ${shortcut('qa-remove', 'bin', '移除检查项')}</div>`;
}
function qReadRules() {
  return $$('#qRules .q-rule').map((el, i) => {
    const read = (k) => el.querySelector('[name=' + k + ']')?.value?.trim();
    const source = read('checkSource'),
      path = read('checkPath'),
      op = read('checkOp');
    let value = read('checkValue');
    if (!path || value === '') throw Error('请填完整第 ' + (i + 1) + ' 条检查项');
    if (value === undefined) value = null;
    else if (['eq', 'contains'].includes(op)) {
      try {
        value = JSON.parse(value);
      } catch {
        /* unquoted text */
      }
    } else if (['lte', 'gte', 'count_gte'].includes(op)) value = Number(value);
    return { source, path, op, value };
  });
}
function qPayload() {
  const d = Object.fromEntries(new FormData($('#popup')));
  const read = (x, title) => {
    let obj;
    try {
      obj = JSON.parse(x);
    } catch {
      throw Error('请检查' + title + '的 JSON 格式');
    }
    if (!obj || Array.isArray(obj) || typeof obj !== 'object') throw Error(title + '应为 JSON 对象');
    return obj;
  };
  return {
    key: d.standardKey.trim(),
    name: d.title.trim(),
    base: +d.base,
    manual: d.manual.trim(),
    enabled: !!d.enabled,
    rules: qReadRules(),
    example_input: read(d.sampleIn, '输入样例'),
    example_output: read(d.sampleOut, '预期输出'),
    example_seconds: Number(d.sampleTime),
  };
}
function defaultToolRules(output) {
  if (Array.isArray(output.files)) return [{ source: 'output', path: 'files', op: 'count_gte', value: 1 }];
  return Object.keys(output).filter((k) => /^[a-zA-Z_][\w-]*$/.test(k)).slice(0, 12).map((path) => {
    const value = output[path];
    const type = Array.isArray(value) ? 'array' : typeof value;
    return { source: 'output', path, op: value === null ? 'exists' : 'type', value: value === null ? null : type };
  });
}
function editStandard(key = '', old = null) {
  const t = toolByKey(key) || S.templates.find((t) => t.key === key),
    existing = currentSpec(key);
  if (existing && !old) return displaySpec(key);
  const inputData = old?.example_input || t?.input || {};
  const sampleOut = old?.example_output || t?.output || { files: ['result.png'] };
  const defaultRules = old?.rules || defaultToolRules(sampleOut);
  const dataList = `<datalist id="keysAvailable">${qKeys()
    .filter((k) => !currentSpec(k))
    .map((k) => `<option value="${esc(k)}">${esc(qToolName(k))}</option>`)
    .join('')}</datalist>`;
  const example = (name, val, rows = 6) => textBox(name, JSON.stringify(val, null, 2), rows);
  const b = `<div class="q-editor">${input('base', old?.version || 0, '', 'hidden', '')}
 ${pair(field('任务 Key', input('standardKey', key, '例如 txt2img', 'text', key ? 'required readonly' : 'required list="keysAvailable" maxlength="128"') + dataList, '与任务工具中的 Key 完全一致。'), field('标准名称', input('title', old?.name || t?.name, '例如 高清文生图')))}
 <div class="q-step"><b>1</b>输入样例与预期输出</div>
 <p class="hint">填一组应当合格的数据。试评只检查这组样例，不调用执行节点。</p>
 ${pair(field('输入参数 · JSON', example('sampleIn', inputData)), field('预期输出 · JSON', example('sampleOut', sampleOut)))}
 <div class="q-time">${field('样例耗时（秒）', input('sampleTime', old?.example_seconds ?? 30, '', 'number', 'required min="0" max="31536000"'))}${checkBox('enabled', '发布后启用', old?.enabled ?? true)}</div>
 <div class="q-step"><b>2</b>自动检查 ${btn('qa-add', '添加检查项', 'plus', 'link')}</div>
 <p class="hint">所有检查都要通过。用点号访问嵌套字段，例如 files.0 代表首个文件。等值比较支持 JSON。</p>
 <div class="q-rule q-labels"><span>来源</span><span>字段路径</span><span>检查方式</span><span>比较值 / 输入字段</span></div>
 <div id="qRules">${defaultRules.map(qRuleLine).join('')}</div>
 <div class="q-step"><b>3</b>人工复核 <small>可选</small></div>
 ${field('复核依据与退回条件', textBox('manual', old?.manual || '', 3, '例如 对照输入核对主体数量和构图。出现多余人物、变形或乱码时退回。'), '填写后，自动检查通过的产出进入待复核。留空则由规则直接判定。')}
 <div id="qTrial"></div>${reasonField(true, '例如，新增画面一致性检查')}</div>`;
  show(
    old ? '编辑标准 · 发布 v' + (old.version + 1) : '新建评测标准',
    b,
    btn('close', '取消') + btn('qa-preview', '试评样例', 'play', 'light') + submit('发布标准'),
    true,
    async () => {
      const spec = qPayload();
      if (spec.base === 0 && currentSpec(spec.key))
        throw Error('该工具已有标准，请在评测标准中编辑现有版本。');
      await send('quality.publish', spec);
      route('quality', { tab: 'standards' });
      displaySpec(spec.key);
    },
  );
  $('#popup').classList.add('q-editor-panel');
  $('#popup [name=title]')?.setAttribute('maxlength', '128');
  $('#popup .foot button[type=submit]').title = '只影响新领取的任务';
}
let qPreviewSeq = 0;
async function qPreview() {
  const form = $('#popup');
  if (!form.reportValidity()) return;
  const seq = ++qPreviewSeq;
  const data = qPayload();
  const { result } = await api('action/quality.preview', data);
  if (form !== $('#popup') || seq !== qPreviewSeq) return;
  $('.fieldError').hidden = true;
  $('#qTrial').innerHTML =
    `<div class="q-subhead"><h4>样例试评 · ${result.passed} / ${result.total} 项通过</h4>${qTag(result)}</div>
 ${qChecks(result.checks, result.input)}${data.manual ? warning(data.manual) : ''}`;
  $('#qTrial').scrollIntoView({ block: 'start' });
}
function qUpdate() {
  qPreviewSeq++;
  if ($('#qTrial')) $('#qTrial').innerHTML = '';
}
function qualityChange(el) {
  if (el.id === 'qRange') {
    f.range = el.value;
    f.p = 1;
    paint(false);
    return;
  }
  if (['qTool', 'qRev', 'qVerdict'].includes(el.id)) {
    f[{ qTool: 'tool', qRev: 'rev', qVerdict: 'verdict' }[el.id]] = el.value;
    if (el.id === 'qTool') f.rev = '';
    f.p = 1;
    paint(false);
    return;
  }
  if (el.id === 'qHistory') return displaySpec(el.dataset.key, el.value);
  if (!el.closest('.q-editor')) return;
  qUpdate();
  const line = el.closest('.q-rule');
  if (el.name === 'checkOp') line.querySelector('.q-value').innerHTML = qComparison(el.value);
  if (el.name === 'checkSource') {
    const path = line.querySelector('[name=checkPath]');
    path.readOnly = el.value === 'run';
    if (path.readOnly) {
      path.value = 'duration';
      line.querySelector('[name=checkOp]').value = 'lte';
      line.querySelector('.q-value').innerHTML = qComparison('lte', 120);
    } else if (path.value === 'duration') path.value = '';
  }
  if (el.name === 'standardKey' && !el.readOnly) {
    const t = toolByKey(el.value.trim()) || S.templates.find((t) => t.key === el.value.trim());
    if (t) {
      const form = el.form.elements;
      if (!form.namedItem('title').value) form.namedItem('title').value = t.name;
      if (form.sampleIn.value === form.sampleIn.defaultValue) {
        form.sampleIn.defaultValue = form.sampleIn.value = JSON.stringify(t.input, null, 2);
      }
      if (t.output && form.sampleOut.value === form.sampleOut.defaultValue && !$('#qRules').dataset.edited) {
        form.sampleOut.defaultValue = form.sampleOut.value = JSON.stringify(t.output, null, 2);
        $('#qRules').innerHTML = defaultToolRules(t.output).map(qRuleLine).join('');
      }
    }
  }
}
function qExplain() {
  show(
    '如何建立评测标准',
    `<h4>先定义合格的输入和产出</h4>
 <p>一个工具类型对应一套生效标准。用一组实际可用的输入和预期输出做样例，再列出需要逐次核对的条件。</p>
 <h4>把客观要求写成规则</h4>
 <p>例如输入指定宽度 1024。将输出字段 artifacts.0.width 设为「与输入一致」，比较值填 width。输出 960 会显示偏差。执行端需要先开启 PNG 元数据采集。</p>
 <p>文件数量用 files 的「长度至少」检查。耗时从节点领取开始计算，单位为秒，不含排队。缺少规则要求的字段会显示未达标。</p>
 <h4>把主观要求留给复核人</h4><p>例如画风、人体结构和动作连贯性。写下接受和退回条件。全部自动检查通过后，复核人可以在记录里对照原图、播放成片。未自动回传时，可手动关联这一轮的文件。</p>
 <h4>读懂统计</h4><p>合格率只计算已有最终结论的产出。执行失败、取消、待复核和未评测均单独记录。P95 是成功执行耗时的第 95 百分位。时间筛选按结束时间计算。</p>
 <p>领取时锁定标准版本，编辑会发布新版本。旧记录保留原判定，没有标准的成功产出可以按现行版本补评一次。</p>
 ${demo ? warning('预置记录中的文件、耗时与部分复核意见为测试数据。正式工作区请按实际工具建立标准。') : ''}`,
    btn('close', '知道了', '', 'primary'),
    true,
  );
}
function qExport() {
  const list = qRecordList();
  const values = [
    [
      '任务 ID',
      '任务名称',
      '任务 Key',
      '轮次',
      '版本',
      '执行',
      '评测',
      '已通过',
      '检查项',
      '秒',
      ...(canPage('servers') ? ['节点'] : []),
      '结论依据',
      '复核人',
      '结束时间',
      '测试数据',
    ],
    ...list.map((r) => [
      r.task,
      r.name,
      r.key,
      r.attempt,
      r.version,
      stages[r.execution][0],
      verdicts[r.decision][0],
      r.passed,
      r.total,
      r.seconds,
      ...(canPage('servers') ? [get('servers', r.server)?.name || r.server] : []),
      r.reason,
      r.review?.actor,
      date(r.finished, 'long'),
      r.simulated ? '是' : '否',
    ]),
  ];
  saveCSV(values, 'quality');
}
function qualityAction(act, id) {
  const records = (verdict = '', tool = '') =>
    route('quality', { tab: 'records', verdict, tool, range: page === 'quality' ? f.range : '' });
  if (act.startsWith('count-')) return records(act.slice(6), id);
  const r = qAll().find((row) => row.id === id);
  switch (act) {
    case 'guide':
      return qExplain();
    case 'filter':
      return records(id);
    case 'tab':
      return route('quality', { tab: id, range: f.range });
    case 'page':
      f.p = Number(id);
      qualityRows();
      $('.qualityTable')?.scrollIntoView({ block: 'nearest' });
      return;
    case 'tool':
      return records('', id);
    case 'record':
      return displayRecord(id);
    case 'jump':
      $('#reviewBlock').scrollIntoView({ block: 'start' });
      $('#popup [name=judgement]').focus({ preventScroll: true });
      return;
    case 'used':
      return displaySpec(r.key, r.version);
    case 'spec':
      return displaySpec(id);
    case 'sample': {
      const spec = currentSpec(id);
      const tpl = S.templates.find((t) => usableTemplate(t) && t.key === id);
      newTask(tpl?.id || '', { name: spec.name, key: id, input: spec.example_input });
      $('#dlgtitle').textContent = '用样例新建任务';
      $('#popup [name=name]').value = spec.name + ' · 评测样例';
      return;
    }
    case 'new':
      return editStandard(id);
    case 'edit':
      return editStandard(id, currentSpec(id));
    case 'preview':
      return qPreview();
    case 'add':
      if ($$('#qRules .q-rule').length >= 24) throw Error('最多设置 24 条规则');
      $('#qRules').dataset.edited = 'true';
      $('#qRules').insertAdjacentHTML('beforeend', qRuleLine());
      qUpdate();
      $('#qRules .q-rule:last-child input').focus();
      return;
    case 'backfill': {
      const spec = currentSpec(r.key);
      confirmAction(
        '补评已有产出',
        `将按「${spec.name}」v${spec.version} 检查已保存的输入和输出。此操作不重跑任务，结论会保留。`,
        'quality.backfill',
        { id, version: spec.version },
        '确认补评',
      );
      return;
    }
    case 'csv':
      return qExport();
  }
}
