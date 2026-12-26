'use strict';

// Asset identity is independent of a tool Key, a preset, or a media filename.
const assetNames = { video: '视频模板', portrait: '人像资产' };
const assetsFor = (kind) => (S.assets || []).filter((a) => a.kind === kind);
const activeAssetKind = () => (f.kind === 'portrait' ? 'portrait' : 'video');
const activePeriod = () => (f.assetRange === 'week' ? 'week' : 'all');
const assetCounts = (a) =>
  a.stats?.[activePeriod()] || { calls: 0, success: 0, failed: 0, running: 0, cancelled: 0 };
const assetRate = (n) => (n.success + n.failed ? n.success / (n.success + n.failed) : null);
const assetPercentage = (n) => (assetRate(n) === null ? '—' : Number((100 * assetRate(n)).toFixed(1)) + '%');
const assetSize = (n) =>
  !n ? '—' : n > 1048576 ? (n / 1048576).toFixed(1) + ' MB' : Math.ceil(n / 1024) + ' KB';
const assetById = (id) => (S.assets || []).find((a) => a.id === id);
const assetRevision = (s) =>
  JSON.stringify([
    s.assets,
    (s.evaluations || []).filter((r) => r.asset_ids?.length).map((r) => [r.id, r.decision]),
    (s.tasks || []).filter((t) => t.asset_ids?.length).map((t) => [t.id, t.attempt, t.status]),
  ]);
function taskAssets(source, asset) {
  if (!can('assets.read')) return '';
  const ids = asset ? [asset.id] : source.asset_ids || [];
  if (!(S.assets || []).some((a) => a.enabled)) return '<div id="deliveryHint" role="status"></div>';
  const lists = Object.entries(assetNames)
    .map(([kind, name]) => {
      const choices = assetsFor(kind).filter((a) => a.enabled);
      const empty = choices.length ? '不使用' : '暂无可用素材';
      const chosen = choices.find((a) => ids.includes(a.id));
      return field(
        name,
        `<select data-task-asset="${kind}" ${choices.length ? '' : 'disabled'}>${options([['', empty], ...choices.map((a) => [a.id, a.name + ' · ' + a.id.slice(-6)])], chosen?.id || '')}</select>`,
      );
    })
    .filter(Boolean);
  if (!lists.length) return '';
  return `<div class="asset-pick"><div class="pair">${lists.join('')}</div>
    <div id="assetSelection"></div><div id="deliveryHint" role="status"></div></div>`;
}

function assetRoleLabel(roles) {
  return (
    ['video', 'portrait']
      .filter((k) => roles.includes(k))
      .map((k) => assetNames[k])
      .join(' + ') || '无需素材'
  );
}

function deliveryHint(key, server) {
  const hint = $('#deliveryHint');
  if (!hint) return;
  const selected = (selectedAssets().asset_ids || []).map(assetById).filter(Boolean);
  const preview = $('#assetSelection');
  const signature = selected.map((a) => a.id).join(',');
  if (preview && preview.dataset.selected !== signature) {
    preview.dataset.selected = signature;
    preview.innerHTML = selected
      .map((a) => {
        const thumb =
          a.kind === 'video'
            ? `<video muted playsinline preload="metadata" src="${esc(a.url)}#t=0.01"></video>`
            : `<img alt="" src="${esc(a.url)}">`;
        return `<div class="delivery-source"><span class="asset-thumb">${thumb}</span>
        <div><b>${esc(a.name)}</b><small>${assetNames[a.kind]} · ${assetSize(a.size)}</small></div></div>`;
      })
      .join('');
  }
  const mode = selected
    .map((a) => a.kind)
    .sort()
    .join(',');
  const pinned = server && S.servers.find((n) => n.id === server && n.online);
  const modes = pinned
    ? [nodeRoles(pinned, key)]
    : Object.hasOwn(S.asset_modes || {}, key)
      ? S.asset_modes[key]
      : [];
  const mismatch = !demo && key && modes.length && !modes.some((m) => m.join(',') === mode);
  hint.classList.toggle('delivery-missing', !!mismatch);
  if (demo) hint.textContent = selected.length ? '测试模式只记录选择，不向真实节点发送文件。' : '';
  else if (mismatch)
    hint.textContent =
      '当前节点支持「' +
      modes.map(assetRoleLabel).join('」或「') +
      '」。请调整选择，否则任务会等待匹配的节点。';
  else if (selected.length)
    hint.textContent =
      '领取任务的节点将自动读取所选素材，无需在 JSON 中填写链接。成片对有评测权限的成员可见。';
  else hint.textContent = '';
}

const nodeRoles = (node, key) => (Object.hasOwn(node.asset_inputs || {}, key) ? node.asset_inputs[key] : []);

function matchesSelection(node, key) {
  if (demo || !$('#deliveryHint')) return true;
  const roles = (selectedAssets().asset_ids || []).map((id) => assetById(id)?.kind).sort();
  if (roles.length && !node.capabilities.some((c) => c.name === key)) return false;
  return roles.join(',') === nodeRoles(node, key).join(',');
}
function selectedAssets() {
  if (!can('assets.read')) return {};
  const ids = $$('#popup [data-task-asset]')
    .map((el) => el.value)
    .filter(Boolean);
  return ids.length ? { asset_ids: ids } : {};
}
function assetLinks(record) {
  if (!can('assets.read')) return '';
  const rows = (record.asset_ids || []).map(assetById).filter(Boolean);
  return rows.map((a) => label(assetNames[a.kind], btn('asset-open', a.name, '', 'link', a.id))).join('');
}
function assetLibrary() {
  const kind = activeAssetKind();
  const tabs = Object.entries(assetNames)
    .map(
      ([k, title]) =>
        `<button type="button" data-act="asset-kind" data-id="${k}" aria-pressed="${k === kind}">${ico(k === 'video' ? 'film' : 'photo', 17)}${title}<small>${assetsFor(k).length}</small></button>`,
    )
    .join('');
  return `<div class="asset-heading"><div class="asset-tabs">${tabs}</div>
    <select id="assetRange" aria-label="调用统计周期">${options(
      [
        ['all', '全部时间'],
        ['week', '近 7 天'],
      ],
      activePeriod(),
    )}</select></div>
    <div class="asset-layout">
      <section class="box asset-shelf"><div class="asset-search">
        <label class="find">${ico('search', 16)}<input type="search" aria-label="搜索资产" placeholder="搜索名称或描述" id="assetFind" value="${esc(f.q)}"></label>
        <select id="assetSort" aria-label="资产排序">${options(
          [
            ['recent', '最新添加'],
            ['calls', '调用最多'],
            ['rate', '成功率最低'],
          ],
          f.assetSort || 'recent',
        )}</select>
      </div><div id="assetShelf">${assetShelf()}</div></section>
      <section id="assetPanel">${assetPanel()}</section>
    </div>`;
}
function assetShelf() {
  const rows = assetsFor(activeAssetKind()).filter((a) => match(f.q, a.name, a.description));
  const rank = (a) =>
    f.assetSort === 'calls'
      ? -assetCounts(a).calls
      : f.assetSort === 'rate'
        ? (assetRate(assetCounts(a)) ?? 2)
        : -(a.created || 0);
  rows.sort((a, b) => rank(a) - rank(b));
  const limit = 12,
    pages = Math.max(1, Math.ceil(rows.length / limit));
  const current = rows.findIndex((a) => a.id === f.asset);
  f.assetPage = Math.min(f.assetPage || (current >= 0 ? 1 + Math.floor(current / limit) : 1), pages);
  const items = rows.slice((f.assetPage - 1) * limit, f.assetPage * limit);
  if (!items.some((a) => a.id === f.asset)) {
    f.asset = items[0]?.id;
    f.resultPage = 1;
  }
  const pageButtons = pages > 1 ? assetPager(f.assetPage, pages, 'asset-page') : '';
  return `<div class="asset-items">${
    items
      .map((a) => {
        const n = assetCounts(a);
        const thumb =
          a.kind === 'video'
            ? `<video muted playsinline preload="metadata" aria-hidden="true" src="${esc(a.url)}#t=0.01"></video>`
            : `<img loading="lazy" alt="" src="${esc(a.url)}">`;
        return `<button type="button" class="asset-item" data-act="asset-open" aria-pressed="${f.asset === a.id}" data-id="${esc(a.id)}">
      <span class="asset-thumb">${thumb}</span><span><b>${esc(a.name)}</b>
      <small>${a.enabled ? '' : '已停用 · '}调用 ${n.calls} · 成功率 ${assetPercentage(n)}</small></span></button>`;
      })
      .join('') || '<p class="muted">暂无匹配资产</p>'
  }</div>${pageButtons}`;
}
function assetPager(pageNumber, pages, action) {
  return `<div class="asset-pages">${pageNumber > 1 ? shortcut(action, 'prev', '上一页', pageNumber - 1) : ''}<span>${pageNumber} / ${pages}</span>${pageNumber < pages ? shortcut(action, 'next', '下一页', pageNumber + 1) : ''}</div>`;
}
function assetPlayer(a) {
  return `<div class="asset-player" data-media-id="${esc(a.id)}">${
    a.kind === 'video'
      ? `<video controls playsinline preload="metadata" aria-label="${esc(a.name)}" src="${esc(a.url)}"></video>`
      : `<img alt="${esc(a.name)}" src="${esc(a.url)}">`
  }<span hidden>无法加载素材，请检查文件或登录状态。</span></div>`;
}
function assetPanel() {
  const a = assetById(f.asset);
  if (!a) {
    const name = assetNames[activeAssetKind()];
    return `<div class="box asset-empty">${ico(activeAssetKind() === 'video' ? 'film' : 'photo', 34)}
      <h3>${f.q ? '没有匹配的资产' : '还没有' + name}</h3>
      <p>${f.q ? '请换一个关键词。' : can('assets.write') ? '添加有使用授权的' + name + '后，就能查看内容、调用量和生成结果。' : '请联系有资产维护权限的成员添加素材。'}</p>
      ${!f.q && can('assets.write') ? btn('asset-new', '添加' + name, 'plus', 'primary') : ''}</div>`;
  }
  const n = assetCounts(a);
  const act =
    (can('assets.write') ? btn('asset-edit', '编辑', 'edit', '', a.id) : '') +
    (a.enabled && can('tasks.write') ? btn('asset-task', '用此素材新建任务', 'plus', 'light', a.id) : '');
  return `<div class="box asset-overview"><div class="asset-title">
    <div><h2>${esc(a.name)}</h2>${a.enabled ? chip('启用', 'green') : chip('停用')}</div>
    <div>${act}</div></div>
    <div class="asset-main">${assetPlayer(a)}
    <div class="asset-stats">
      <div class="asset-kpi"><span>调用量</span><strong>${n.calls}</strong><small>执行中 ${n.running} · 已取消 ${n.cancelled}</small></div>
      <div class="asset-kpi"><span>执行成功率</span><strong>${assetPercentage(n)}</strong><small>${n.success + n.failed ? '样本 ' + (n.success + n.failed) + ' 次' : '尚无成功或失败记录'}</small></div>
      <div class="asset-kpi"><span><i></i>执行成功</span><strong>${n.success}</strong></div>
      <div class="asset-kpi"><span><i></i>执行失败</span><strong>${n.failed}</strong></div>
    </div></div>
    <div class="asset-caption"><span>${esc(a.mime?.split('/').pop()?.toUpperCase())} · ${assetSize(a.size)}</span>
      <span>${esc(a.description || '暂未填写内容描述')}</span></div>
    <details class="asset-method"><summary>统计口径</summary><p>调用量按关联此资产并已启动的执行轮次统计，重试分开计数。成功率 = 成功次数 ÷（成功次数 + 失败次数）。排队、执行中和取消不计入成功率。已结束的调用按结束时间筛选，执行中按启动时间筛选。产出是否合格请查看评测结论。</p></details>
  </div>${assetResults(a)}`;
}
function assetResults(a) {
  const allowed = can('quality.read');
  const visible = allowed ? qAll() : can('tasks.read') ? S.tasks : [];
  const cutoff = activePeriod() === 'week' ? S.now - 7 * 86400 : 0;
  const results = visible
    .filter(
      (r) =>
        r.asset_ids?.includes(a.id) &&
        (r.finished || r.started || 0) >= cutoff &&
        (allowed || (['success', 'failed', 'cancelled'].includes(r.status) && r.started)),
    )
    .sort((x, y) => y.finished - x.finished);
  const pages = Math.max(1, Math.ceil(results.length / 6));
  const num = Math.min(f.resultPage || 1, pages);
  const rows = results.slice((num - 1) * 6, num * 6).map((r) => {
    const status = allowed ? r.execution : r.status;
    const act = allowed ? 'asset-result' : 'task';
    return row(act, r.id, [
      ident(r.name, (r.task || r.id) + ' · 第 ' + r.attempt + ' 次'),
      keyButton(r.key),
      statusTag({ status }),
      ...(allowed ? [qTag(r)] : []),
      date(r.finished),
      btn(act, allowed ? '查看结果' : '任务详情', '', 'link', r.id),
    ]);
  });
  const verdictCount = (decision) => results.filter((r) => r.decision === decision).length;
  const breakdown =
    allowed && results.length
      ? '<div class="asset-verdicts">' +
        ['pass', 'fail', 'review', 'unrated']
          .map((d) => {
            const count = verdictCount(d);
            return count ? chip(verdicts[d][0] + ' ' + count, verdicts[d][1]) : '';
          })
          .join('') +
        '</div>'
      : '';
  return `<div class="box asset-results"><div class="boxhead"><h3>${allowed ? '生成结果' : '已结束任务'}</h3>${breakdown}
    ${pages > 1 ? assetPager(num, pages, 'asset-results') : ''}</div>
    ${
      rows.length
        ? table(
            ['任务与轮次', '任务 Key', '执行状态', ...(allowed ? ['产出评测'] : []), '结束时间', '操作'],
            rows,
          )
        : `<p class="asset-none">${!allowed && !can('tasks.read') ? '当前账号可查看汇总数据，查看生成明细需要任务或评测权限。' : '所选时间内还没有生成结果。'}</p>`
    }
    ${!allowed && can('tasks.read') ? '<small class="asset-note">只显示每个任务最近一轮的执行状态。查看历次产出需要评测权限。</small>' : ''}
    </div>`;
}
function prepareAssetMedia() {
  const element = $('.asset-player video, .asset-player img');
  if (!element) return;
  const fail = () => {
    element.hidden = true;
    element.nextElementSibling.hidden = false;
  };
  element.onerror = fail;
  if (element.error || (element.tagName === 'IMG' && element.complete && !element.naturalWidth)) fail();
}
function refreshAssetShelf() {
  if (!$('#assetShelf')) return;
  $('#assetShelf').innerHTML = assetShelf();
  const root = $('#assetPanel');
  const media = root.querySelector('[data-media-id]');
  const next = document.createElement('template');
  next.innerHTML = assetPanel();
  if (media && media.dataset.mediaId === f.asset && next.content.querySelector('[data-media-id]')) {
    // Preserve playback across the five-second status poll by updating only the data.
    for (const cls of ['.asset-title', '.asset-stats', '.asset-caption', '.asset-results']) {
      root.querySelector(cls).replaceWith(next.content.querySelector(cls));
    }
  } else {
    root.replaceChildren(next.content);
    prepareAssetMedia();
  }
}

function editAsset(asset) {
  const kind = asset?.kind || activeAssetKind();
  const title = assetNames[kind];
  const isVideo = kind === 'video';
  const allowed = isVideo ? 'video/mp4,video/webm' : 'image/png,image/jpeg,image/webp';
  const accept = isVideo ? 'MP4、WebM' : 'PNG、JPEG、WebP';
  const meta =
    field('名称', input('name', asset?.name, '输入' + title + '名称', 'text', 'required maxlength="128"')) +
    field(
      '内容描述',
      textBox(
        'description',
        asset?.description || '',
        3,
        isVideo ? '场景、运镜、节奏和适用场景' : '适用范围和使用限制',
      ),
    );
  if (asset) {
    return edit(
      '编辑' + title,
      meta +
        checkBox('enabled', '允许新任务使用', asset.enabled) +
        warning('停用后保留历史结果，未下载的任务将无法获取此文件。更换文件请添加新资产。'),
      'asset.update',
      (d) => ({ ...d, id: asset.id, enabled: !!d.enabled }),
      '保存修改',
      true,
    );
  }
  show(
    '添加' + title,
    field(
      title + '文件',
      `<input id="assetUpload" type="file" name="file" accept="${allowed}" required>`,
      accept + '，最大 32 MB',
    ) +
      '<div id="assetFilePreview"></div>' +
      meta +
      warning(
        '请仅上传有使用授权的内容。当前环境内有资产查看权限的成员可查看原文件。在真实任务中选择此素材后，领取任务的执行节点可下载原件。',
      ) +
      reasonField(true),
    btn('close', '取消') + submit('添加资产'),
    true,
    async () => uploadAsset(kind),
  );
  const popup = $('#popup');
  popup.disposeMedia = () => {
    if (popup.assetURL) URL.revokeObjectURL(popup.assetURL);
  };
}
function previewAssetFile(el) {
  const form = el.form;
  const file = el.files[0];
  const area = $('#assetFilePreview');
  form.disposeMedia();
  area.replaceChildren();
  el.setCustomValidity('');
  if (!file) return;
  if (file.size === 0 || file.size > 32 * 1024 * 1024 || !el.accept.split(',').includes(file.type)) {
    el.setCustomValidity('请检查素材格式和大小，单个文件最大 32 MB。');
    el.reportValidity();
    return;
  }
  if (!form.elements.namedItem('name').value)
    form.elements.namedItem('name').value = file.name.replace(/\.[^.]+$/, '').slice(0, 128);
  form.assetURL = URL.createObjectURL(file);
  area.innerHTML = assetPlayer({
    id: 'draft',
    name: '本地文件预览',
    url: form.assetURL,
    kind: file.type.startsWith('video/') ? 'video' : 'portrait',
  });
}
async function uploadAsset(kind) {
  if (saving || !can('assets.write')) return;
  if (activeEnv === 'prod' && !demo && !window.confirm('将文件添加到生产环境的资产库，确认继续？')) return;
  const form = $('#popup'),
    data = new FormData(form);
  data.set('kind', kind);
  const headers = { 'X-CSRF-Token': csrf, ...reasonHeader(changeReason()) };
  saving = true;
  try {
    const r = await fetch('/api/assets', {
      method: 'POST',
      credentials: 'same-origin',
      headers,
      body: data,
      signal: AbortSignal.timeout(90000),
    });
    const obj = await r.json().catch(() => ({ error: '上传失败，请检查文件大小或登录状态' }));
    if (!r.ok || !obj.ok) throw Error(obj.error || '文件未保存');
    closeDialog();
    f = { kind, asset: obj.result.id };
    await reload(true);
    notify(assetNames[kind] + '已添加');
  } finally {
    saving = false;
  }
}
async function assetAction(act, id) {
  if (!can('assets.read')) return;
  const item = assetById(id);
  if (act === 'asset-kind' && Object.hasOwn(assetNames, id)) {
    if (id !== activeAssetKind()) route('assets', { kind: id, assetRange: activePeriod() });
    return;
  }
  if (act === 'asset-page' || act === 'asset-results') {
    if (act === 'asset-page') f.assetPage = Number(id);
    else f.resultPage = Number(id);
    return refreshAssetShelf();
  }
  if (act === 'asset-new' && can('assets.write')) {
    $('.asset-player video')?.pause();
    return editAsset();
  }
  if (act === 'asset-result' && can('quality.read')) {
    $('.asset-player video')?.pause();
    return displayRecord(id);
  }
  if (!item) throw Error('请刷新后重新选择资产');
  if (act === 'asset-open') {
    if (page !== 'assets' || $('#popup')) return route('assets', { kind: item.kind, asset: id });
    if (f.asset !== id) {
      f.asset = id;
      f.resultPage = 1;
      refreshAssetShelf();
    }
    if (matchMedia('(max-width: 760px)').matches) $('#assetPanel').scrollIntoView({ block: 'start' });
    return;
  }
  $('.asset-player video')?.pause();
  if (act === 'asset-edit' && can('assets.write')) return editAsset(item);
  if (act === 'asset-task' && can('tasks.write') && item.enabled)
    return newTask('', null, 'task', '', null, item);
}
