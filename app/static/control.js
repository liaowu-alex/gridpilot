'use strict';
let loadingState = false,
  saving = false,
  trendIndex = 0,
  offlineNotice = false;
async function reload(manual = false) {
  const current = ++revision;
  loadingState = true;
  try {
    const s = await api('state');
    if (current !== revision) return;
    lastUpdate = Date.now();
    offlineNotice = false;
    if (s.login) {
      closeDialog();
      clearAudit();
      S = null;
      labClear();
      qFetch++;
      selected.clear();
      f = {};
      signIn(s.setup);
      return;
    }
    const directLink = !S && page === 'quality' && !location.hash && location.search;
    const priorRole = S?.me?.role;
    const changed =
      S &&
      (priorRole !== s.me.role ||
        S.me.id !== s.me.id ||
        JSON.stringify(S.me.permissions) !== JSON.stringify(s.me.permissions));
    if (!S || changed || manual) labClear();
    if (changed) {
      clearAudit();
      closeDialog();
      qFetch++;
      selected.clear();
      f = {};
    }
    const previousLibrary = page === 'assets' && S && assetRevision(S);
    S = s;
    if (directLink && canPage('quality')) {
      const linked = qLinkedRecord(location.search);
      if (linked) {
        f = { tab: 'records', q: linked.task };
        paint();
        await displayRecord(linked.id);
        return;
      }
      if (new URLSearchParams(location.search).has('task')) notify('没有找到对应的评测记录', true);
    }
    if (changed) {
      paint();
      return;
    }
    const live = $('#popup[data-record]');
    if (live) {
      const { record, id } = live.dataset;
      const item = get(record, id);
      if (item) {
        (record === 'tasks' ? taskDetails : serverDetails)(item, true);
        paint();
        return;
      }
      closeDialog();
    }
    // Polling should not restart a playing video or discard an asset selection.
    if (page === 'assets' && !manual && previousLibrary && $('#assetShelf') && !$('.dialog')) {
      if (previousLibrary !== assetRevision(S)) refreshAssetShelf();
      return;
    }
    if (!$('.dialog') && !['INPUT', 'SELECT', 'TEXTAREA'].includes(document.activeElement.tagName))
      paint();
    else if (!$('#body')) paint();
    if (manual) notify('数据已刷新');
  } catch (err) {
    if (!S)
      $('#app').innerHTML =
        `<div class="loading">${esc(err.message)}${btn('refresh', '重新连接', 'refresh')}</div>`;
    if (manual || !offlineNotice) notify(err.message, true);
    offlineNotice = true;
  } finally {
    if (current === revision) loadingState = false;
  }
}
function route(dest, data = {}) {
  if (page === 'audit') clearAudit();
  if (page === 'lab' && dest !== 'lab') labClear();
  page = dest;
  selected.clear();
  f = data;
  closeDialog();
  document.body.classList.remove('mobileOpen');
  if (location.hash !== '#' + dest) history.pushState(null, '', '#' + dest);
  document.activeElement?.blur();
  paint();
  window.scrollTo(0, 0);
}
window.addEventListener('hashchange', () =>
  route(location.hash.slice(1) || document.body.dataset.page),
);
function refreshResults() {
  const target = $('#results');
  if (!target) return;
  const scroll = target.querySelector('.overflow')?.scrollLeft;
  target.innerHTML = pageResults();
  if (scroll && target.querySelector('.overflow'))
    target.querySelector('.overflow').scrollLeft = scroll;
}
function showError(err) {
  const inline = $('.fieldError');
  if (inline) {
    inline.textContent = err.message;
    inline.hidden = false;
    inline.scrollIntoView({ block: 'nearest' });
  } else notify(err.message, true);
}
async function send(action, data) {
  if (saving) return;
  saving = true;
  try {
    if (
      activeEnv === 'prod' &&
      !demo &&
      !window.confirm('即将写入生产环境。请核对操作对象，确认继续？')
    )
      throw Error('已取消写入生产环境');
    const author = S.me.id;
    const r = await api('action/' + action, data, action === 'quality.review' ? '' : changeReason());
    selected.clear();
    closeDialog();
    document.activeElement?.blur();
    if (action === 'demo.reset') labClear();
    if (action === 'asset.update') f.q = '';
    if (action === 'task.create') {
      const parentId = r.result.child_ids ? r.result.id : r.result.parent_id;
      route('tasks', parentId ? { expanded: new Set([parentId]) } : {});
    }
    if (action === 'scheduler.update') f = {};
    if (action === 'server.create' || action === 'template.create' || action === 'tool.create') route(page);
    await reload();
    if (S?.me?.id !== author) return;
    if (action === 'tool.create' && toolByKey(r.result.key)) return toolDetails(toolByKey(r.result.key));
    if (action === 'token.issue' && can('tokens.manage')) {
      show(
        '保存节点令牌',
        warning('请记录节点 ID 和令牌。这是令牌唯一一次完整显示，关闭后只能重新签发。') +
          field('节点 ID', input('sid', data.id, '', 'text', 'readonly')) +
          field('节点令牌', input('key', r.result.token, '', 'text', 'readonly')),
        btn('copyToken', '复制令牌', 'copy') + btn('close', '已保存', '', 'primary'),
      );
    } else if (action === 'server.create' && !demo && get('servers', r.result.id))
      serverDetails(get('servers', r.result.id));
    else if (action === 'scheduler.update') notify('调度策略已更新，下次领取生效');
    else
      notify(
        action === 'task.create'
          ? `任务 ${r.result.id} 已提交`
          : action === 'demo.reset'
            ? '测试数据已恢复'
            : '操作已完成',
      );
  } finally {
    saving = false;
  }
}
function batch(action) {
  // Polling may have replaced the snapshot before the table was repainted.
  const previous = selected.size;
  updateResultPage();
  if (selected.size !== previous) refreshResults();
  if (!selected.size) return notify('当前页已无选中的任务，请重新选择。');
  const ids = [...selected],
    n = ids.length;
  if (action === 'change') {
    edit(
      '调整 ' + n + ' 项任务',
      priorityField(2) + warning('仅排队或已暂停的任务可以调整。'),
      'task.batch',
      (d) => ({ ids, action: 'update', priority: +d.priority }),
      '批量调整',
    );
    return;
  }
  const title = { resume: '恢复', hold: '暂停', retry: '重试', cancel: '取消' }[action];
  const data = ['resume', 'hold'].includes(action)
    ? { ids, action: 'update', held: action === 'hold' }
    : { ids, action };
  confirmAction(
    '批量' + title,
    '确定' +
      title +
      '这 ' +
      n +
      ' 个任务？如果有任务状态不符合条件，本次操作将全部撤回。' +
      (action === 'cancel' ? '已经提交的本机计算可能继续运行。' : ''),
    'task.batch',
    data,
    '确认' + title,
    action === 'cancel',
  );
}
function exportCSV() {
  const roots = filtered(),
    task = ['tasks', 'queue'].includes(page);
  const rows = page === 'tasks' ? matchedExecutions(roots) : roots;
  const parentNames = new Map((S.groups || []).map((g) => [g.id, g.name]));
  const scores = queueMap();
  const cols = task
    ? [
        '任务 ID',
        '任务 Key',
        '任务名称',
        '主任务 ID',
        '主任务名称',
        '所属产品',
        '战略等级',
        '优先卡',
        '参考顺位',
        '派发依据',
        '状态',
        '优先级',
        ...(canPage('servers') ? ['节点'] : []),
        '进度',
        '提交人',
        '提交时间',
        '耗时',
      ]
    : page === 'servers'
      ? ['名称', '地址', '区域', '状态', 'GPU', '显存 GB', '利用率', '并发上限', '最近心跳']
      : ['时间', '操作人', '操作', '对象', '详情'];
  const line = (r) =>
    task
      ? [
          r.id,
          r.key,
          r.name,
          r.parent_id,
          parentNames.get(r.parent_id),
          productOf(r).name,
          productOf(r).tier,
          r.priority_card ? '是' : '否',
          scores.get(r.id)?.rank,
          scores.get(r.id)?.reason,
          stages[taskStage(r)][0],
          prios[r.priority],
          ...(canPage('servers')
            ? [r.server ? get('servers', r.server)?.name || r.server : '自动分配']
            : []),
          pct(r.progress),
          r.owner,
          date(r.created, 'long'),
          duration(r),
        ]
      : page === 'servers'
        ? [
            r.name,
            r.host,
            r.region,
            { online: '在线', maintenance: '维护', offline: '离线' }[byStatus(r)],
            r.gpu,
            r.vram,
            r.online ? pct(r.usage) : '',
            r.slots,
            date(r.heartbeat, 'long'),
          ]
        : [date(r.at, 'long'), r.actor, r.action, r.target, r.detail];
  saveCSV([cols, ...rows.map(line)], page);
}
function saveCSV(values, key) {
  const quote = (v) =>
    '"' +
    String(v ?? '')
      .replace(/^\s*[=+\-@\t\r]/, (s) => "'" + s)
      .replaceAll('"', '""') +
    '"';
  const body = values.map((r) => r.map(quote).join(',')).join('\r\n');
  const a = document.createElement('a');
  a.download =
    'GridPilot-' + (demo ? 'demo-' : '') + activeEnv + '-' + key + '-' + date(S.now, 'day') + '.csv';
  a.href = URL.createObjectURL(new Blob(['\ufeff', body], { type: 'text/csv;charset=utf-8;' }));
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 3000);
}
async function handle(act, id) {
  const n = get('servers', id),
    t = get('tasks', id),
    tpl = get('templates', id);
  if (act.startsWith('asset-')) return assetAction(act, id);
  if (act.startsWith('tool-')) return toolAction(act, id);
  if (act.startsWith('lab-')) return labAction(act.slice(4), id);
  if (act.startsWith('qa-')) return qualityAction(act.slice(3), id);
  if (act === 'env-picker') return chooseEnvironment();
  if (act.startsWith('flow-')) return dispatchAction(act, id);
  if (act.startsWith('audit-')) return auditAction(act, id);
  switch (act) {
    case 'close':
      return closeDialog();
    case 'menu':
      document.body.classList.toggle(
        matchMedia('(max-width: 920px)').matches ? 'mobileOpen' : 'compact',
      );
      return;
    case 'goto':
      return route(id);
    case 'stage':
      return route('tasks', { status: id });
    case 'guide':
      return guide();
    case 'profile':
      return show(
        '当前账号',
        `<div class="person">${esc(S.me.username)} ${pill(roles[S.me.role])}</div><p>${esc(S.me.email)}</p>`,
        btn('goto', '个人资料', 'users', '', 'account') +
          btn('goto', '工作区设置', 'settings', '', 'settings') +
          btn('my-permissions', '我的权限', 'quality') +
          btn('logout', '退出登录', 'logout', 'danger'),
      );
    case 'refresh':
      document.activeElement.blur();
      return reload(true);
    case 'export':
      return exportCSV();
    case 'search':
      return quickSearch();
    case 'homeTab':
      homeTab = id;
      return paint(false);
    case 'trend':
      chartMode = id;
      return paint(false);
    case 'clear':
      f = {};
      selected.clear();
      return paint(false);
    case 'toPage':
      f.p = +id;
      refreshResults();
      window.scrollTo(0, 0);
      return;
    case 'deselect':
      selected.clear();
      return refreshResults();
    case 'batch':
      return batch(id);
    case 'server':
      return serverDetails(n);
    case 'editserver':
      return editNode(n);
    case 'maintenance':
      return confirmAction(
        n.enabled ? '进入维护' : '恢复接单',
        n.enabled
          ? '节点将暂停领取新任务，已在执行的任务可继续完成。'
          : '节点恢复在线后可以继续领取匹配的任务。',
        'server.update',
        { id, enabled: !n.enabled },
      );
    case 'deleteServer':
      return confirmAction(
        '移除服务器',
        `确定移除 ${n.name}？该操作会撤销节点令牌，不会关闭或删除实际机器。`,
        'server.delete',
        { id },
        '移除',
        true,
      );
    case 'issue':
    case 'revoke':
      return confirmAction(
        act === 'issue' ? '签发节点令牌' : '撤销节点令牌',
        `${n.name} 的旧令牌将立即失效，执行端需要使用新令牌重新连接。`,
        'token.' + act,
        { id },
        '继续',
        true,
      );
    case 'copyToken':
      await navigator.clipboard.writeText($('#popup [name=key]').value);
      notify('令牌已复制');
      return;
    case 'task':
      return taskDetails(t);
    case 'newtask':
      return newTask(id);
    case 'duplicate':
      return newTask(t.template, t);
    case 'dispatch':
      return dispatch(t);
    case 'hold':
      return confirmAction(t.held ? '恢复任务' : '暂停任务', t.name, 'task.update', {
        id,
        held: !t.held,
      });
    case 'cancel':
      return confirmAction(
        '取消任务',
        `确定取消「${t.name}」？管理台将停止接收结果，执行端已启动的任务可能继续运行。`,
        'task.cancel',
        { id },
        '取消任务',
        true,
      );
    case 'retry':
      return confirmAction(
        '重试任务',
        `「${t.name}」将使用原参数重新排队，保留历史操作记录。`,
        'task.retry',
        { id },
        '重新排队',
      );
    case 'template':
      return templateDetails(tpl);
    case 'edittemplate':
      return editTemplate(tpl);
    case 'cloneTpl':
      return editTemplate(tpl, true);
    case 'deleteTpl':
      return confirmAction(
        '删除任务工具',
        `确定删除「${tpl.name}」？已提交的任务会保留参数。`,
        'template.delete',
        { id },
        '删除',
        true,
      );
    case 'event': {
      const e = get('events', id),
        go = ['task', 'server', 'template'].find((k) => get(k + 's', e.target));
      show(
        e.action,
        label('操作人', esc(e.actor)) +
          label('时间', date(e.at, 'long')) +
          label('对象', esc(e.target)) +
          `<pre>${esc(e.detail)}</pre>`,
        go ? btn(go, '查看关联对象', 'arrow', 'primary', e.target) : '',
      );
      return;
    }
    case 'ack':
      return confirmAction('确认告警', '将这条告警标记为已确认。', 'alert.ack', { id });
    case 'policy-matrix':
      return showPolicies();
    case 'my-permissions':
      return myPermissions();
    case 'member-password':
      return resetMemberPassword(get('users', id));
    case 'edituser':
      return editMember(get('users', id));
    case 'logout':
      await api('auth/logout', {});
      broadcastSession();
      location.replace('/');
      return;
    case 'resetDemo':
      return confirmAction(
        '恢复示例数据',
        '将清空新增任务、节点、资产库上传内容、评测素材和回归报告，恢复预置测试数据。账号、权限和变更记录会保留。',
        'demo.reset',
        {},
        '确认恢复',
        true,
      );
  }
}
document.addEventListener('click', (e) => {
  if (saving) return;
  if (!S) {
    if (e.target.closest('[data-act=refresh]')) reload(true);
    return;
  }
  if (e.target.closest('input,textarea,select')) return;
  if (e.target.classList.contains('shade')) {
    if (!popupSubmit) closeDialog();
    return;
  }
  const link = e.target.closest('a[href^="#"]');
  if (link && !e.metaKey && !e.ctrlKey) {
    e.preventDefault();
    route(link.hash.slice(1));
    return;
  }
  const el = e.target.closest('[data-act]');
  if (!el) return;
  e.preventDefault();
  if (el.dataset.act === 'flow-remove' && isAdmin()) {
    el.closest('.product-edit')?.remove();
    return;
  }
  if (el.dataset.act === 'qa-remove') {
    $('#qRules').dataset.edited = 'true';
    el.closest('.q-rule').remove();
    qUpdate();
    return;
  }
  handle(el.dataset.act, el.dataset.id || '').catch(showError);
});
document.addEventListener('submit', async (e) => {
  e.preventDefault();
  const form = e.target,
    d = Object.fromEntries(new FormData(form)),
    button = e.submitter;
  if (button) button.disabled = true;
  try {
    if (form.id === 'auditSearch') return await applyAuditFilter(d);
    if (form.id === 'popup') {
      if (popupSubmit) await popupSubmit(d);
      else if ($('#matches')) $('#matches button')?.click();
    } else if (form.id === 'prefs') {
      Object.assign(prefs, { interval: +d.interval, limit: d.limit ? +d.limit : prefs.limit });
      localStorage.setItem(prefsKey, JSON.stringify(prefs));
      paint();
      notify('偏好已保存');
    } else if (form.id === 'account') await send('account.update', d);
    else if (['login', 'setup'].includes(form.id)) {
      if (form.id === 'setup' && d.password !== d.confirm) throw Error('两次输入的密码不一致');
      delete d.confirm;
      await api('auth/' + form.id, d);
      broadcastSession();
      location.reload();
    }
  } catch (err) {
    showError(err);
  } finally {
    if (button) button.disabled = false;
  }
});
document.addEventListener('input', (e) => {
  const el = e.target;
  if (el.closest('#dispatchEditor')) refreshShares();
  if (el.closest('#qRules')) $('#qRules').dataset.edited = 'true';
  if (el.closest('.q-editor')) qUpdate();
  if (el.id === 'assetFind') {
    f.q = el.value;
    f.assetPage = 1;
    return refreshAssetShelf();
  }
  if (el.id === 'qualityFind') {
    f.q = el.value;
    f.p = 1;
    qualityRows();
    return;
  }
  if (el.id === 'find') {
    f.q = el.value;
    f.p = 1;
    if (page === 'tasks') delete f.expanded;
    selected.clear();
    refreshResults();
  }
  if (el.name === 'query') searchResults(el.value);
  if (el.name === 'key' && $('#available')) updateTarget(el.value);
});
function updateTarget(key) {
  if (!canPage('servers')) return available();
  const sel = $('#popup [name=server]');
  sel.innerHTML = options(targets(key), sel.value);
  available();
}
document.addEventListener('change', (e) => {
  const el = e.target;
  if (!S) return;
  if (el.id === 'assetSort' || el.id === 'assetRange') {
    f[el.id] = el.value;
    f.assetPage = 1;
    return refreshAssetShelf();
  }
  if (el.id === 'assetUpload') return previewAssetFile(el);
  if (el.dataset.taskAsset) return available();
  if (el.id === 'splitTask') {
    const body = $('#splitFields');
    body.hidden = !el.checked;
    body.querySelector('textarea').disabled = !el.checked;
    el.setAttribute('aria-expanded', String(el.checked));
    return;
  }
  if (el.name === 'product' && el.closest('#popup')) {
    const pass = $('#popup [name=priority_card]');
    if (pass?.checked) {
      pass.checked = false;
      notify('已取消原产品的优先卡。如需给新产品授权，请重新勾选。');
    }
  }
  if (el.id === 'toolChoice') return changeTool(el);
  if (el.classList?.contains('bind-key')) return changeBinding(el);
  qualityChange(el);
  if (el.dataset.filter) {
    f[el.dataset.filter] = el.value;
    if (page === 'tasks') delete f.expanded;
    f.p = 1;
    selected.clear();
    refreshResults();
  }
  if (el.id === 'chartRange') {
    chartRange = el.value;
    paint(false);
  }
  if (el.id === 'pickall' || el.classList.contains('pick')) {
    for (const c of el.id === 'pickall' ? $$('.pick') : [el])
      el.checked ? selected.add(c.value) : selected.delete(c.value);
    refreshResults();
  }
  if (el.name === 'template' && $('#available')) {
    const tpl = get('templates', el.value),
      fields = $('#popup').elements;
    applyTemplate(fields, tpl);
  }
  if (el.name === 'server' && $('#available')) available();
});
function hoverTrend(idx) {
  trendIndex = Math.max(0, Math.min(idx, plotted.length - 1));
  const item = plotted[trendIndex],
    cursor = $('.cursor'),
    ratio = trendIndex / (plotted.length - 1),
    usage = chartMode === 'usage';
  cursor.hidden = false;
  cursor.style.left = ratio * 100 + '%';
  const tip = $('.tip');
  tip.style.left = ratio > 0.56 ? '-143px' : '12px';
  tip.innerHTML =
    date(item.at) +
    item.values
      .map(
        (v, i) =>
          `<div>${dot(i ? 'green' : 'blue')}${(usage ? ['GPU', 'CPU'] : ['运行中', '排队中'])[i]} <b>${usage ? pct(v) : (v ?? '—')}</b></div>`,
      )
      .join('');
}
document.addEventListener('pointermove', (e) => {
  const p = e.target.closest('.plot');
  if (!p) return;
  const r = p.getBoundingClientRect();
  hoverTrend(Math.round(((e.clientX - r.x) / r.width) * (plotted.length - 1)));
});
document.addEventListener('pointerout', (e) => {
  const p = e.target.closest('.plot');
  if (p && !p.contains(e.relatedTarget)) $('.cursor').hidden = true;
});
document.addEventListener('keydown', (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k' && S && !$('.dialog')) {
    e.preventDefault();
    quickSearch();
  }
  if (e.key === 'Escape' && !saving && !document.fullscreenElement) {
    closeDialog();
    document.body.classList.remove('mobileOpen');
  }
  if (e.target.classList.contains('plot') && ['ArrowLeft', 'ArrowRight'].includes(e.key)) {
    e.preventDefault();
    hoverTrend(trendIndex + (e.key === 'ArrowRight' ? 1 : -1));
  }
  if (e.key === 'Tab' && $('.dialog')) {
    const items = $$(
      '.dialog :is(input:not([hidden]),button,select,textarea,summary,video[controls],a[href]):not([disabled])',
    );
    if (e.shiftKey && document.activeElement === items[0]) {
      e.preventDefault();
      items.at(-1).focus();
    } else if (!e.shiftKey && document.activeElement === items.at(-1)) {
      e.preventDefault();
      items[0].focus();
    }
  }
});
const sessionSignal = 'gridpilot-session-' + demo;
function broadcastSession() {
  try {
    localStorage.setItem(sessionSignal, String(Date.now()));
  } catch {}
}
window.addEventListener('storage', (e) => {
  if (e.key === sessionSignal) location.reload();
});
window.addEventListener('pageshow', (e) => {
  if (e.persisted) location.reload();
});
// Even with polling paused for editing, recheck the session when returning
// to a tab and at least every 30s. Avoid fetching the entire workspace.
let checkingSession = false;
async function recheckSession() {
  if (!S || saving || loadingState || checkingSession || document.hidden) return;
  checkingSession = true;
  const before = S.me;
  try {
    const response = await fetch('/api/auth/status', {
      cache: 'no-store',
      credentials: 'same-origin',
      signal: AbortSignal.timeout(7000),
    });
    if (!response.ok) return;
    const s = await response.json();
    if (S?.me !== before) return;
    if (
      s.login ||
      s.id !== before.id ||
      s.role !== before.role ||
      !sameGrants(new Set(before.permissions), s.permissions)
    )
      location.reload();
  } catch {
    /* Full data refresh handles connection errors. */
  } finally {
    checkingSession = false;
  }
}
document.addEventListener('visibilitychange', recheckSession);
window.addEventListener('focus', recheckSession);
setInterval(() => {
  if (Date.now() - lastUpdate > 15000) recheckSession();
}, 30000);
setInterval(() => {
  if (
    S &&
    prefs.interval &&
    Date.now() - lastUpdate >= prefs.interval * 1000 &&
    !document.hidden &&
    !saving &&
    !loadingState &&
    (!$('.dialog') || $('#popup[data-record]')) &&
    !['account', 'settings', 'lab', 'audit'].includes(page) &&
    (!$('.plot:hover') || $('#popup[data-record]')) &&
    !document.activeElement.matches('input,textarea,select,.plot') &&
    !getSelection()?.toString()
  )
    reload();
}, 1000);
reload();
