// Loaded only by tests/test_layout.py. It never signs in or submits real data.
(async () => {
  const errors = [],
    notes = [],
    width = innerWidth;
  const check = (ok, reason) => {
    if (!ok) errors.push(reason);
  };
  const rect = (e) => e.getBoundingClientRect();
  // Keep the fixture's copy actions inside this iframe, away from the user's clipboard.
  const copied = [];
  Object.defineProperty(navigator, 'clipboard', {
    value: { writeText: async (value) => copied.push(value) },
  });
  function taskColumns(selector) {
    const headers = $$(selector + ' thead th').map((el) => el.textContent.trim());
    const start = headers.indexOf('任务名称');
    check(start >= 0 && headers[start + 1] === '任务 ID' && headers[start + 2] === '任务 Key',
      page + ' 名称、ID、Key 顺序');
    for (const row of $$(selector + ' tbody tr')) {
      check(row.cells.length === headers.length, page + ' 表头与内容对齐');
      const task = S.tasks.find((t) => t.id === row.dataset.id);
      if (!task) continue; // Parent rows summarize their children's keys.
      check(row.cells[start + 1]?.querySelector('.id-copy')?.textContent.trim() === task.id,
        page + ' 任务 ID 值');
      check(row.cells[start + 2]?.querySelector('.key-copy')?.textContent.trim() === task.key,
        page + ' 任务 Key 值');
    }
  }
  function copyFields(container, task) {
    const before = copied.length;
    $(container + ' [data-act=flow-copy]').click();
    $(container + ' [data-act=flow-copy-key]').click();
    check(copied.length === before + 2 && copied[before] === task.id && copied[before + 1] === task.key,
      container + ' 复制完整 ID 与 Key');
  }
  function rows(selector, actions = '', horizontal = null) {
    const nodes = $$(selector),
      bands = new Map();
    check(nodes.length >= 2, selector + ' 数量');
    for (const node of nodes) {
      const y = Math.round(rect(node).top);
      if (!bands.has(y)) bands.set(y, []);
      bands.get(y).push(node);
      check(node.scrollWidth <= node.clientWidth + 1, selector + ' 内部溢出');
    }
    const groups = [...bands.values()];
    if (horizontal !== null) check(groups[0].length > 1 === horizontal, selector + ' 分栏');
    let diff = 0;
    for (const group of groups) {
      for (const el of group) {
        diff = Math.max(diff, Math.abs(rect(group[0]).bottom - rect(el).bottom));
        if (actions) {
          const a = group[0].querySelector(actions),
            b = el.querySelector(actions);
          diff = Math.max(diff, Math.abs(rect(a).bottom - rect(b).bottom));
        }
      }
    }
    check(diff <= 1, selector + ' 底部差 ' + diff);
    return groups[0].length === 1 ? '单列' : '差 ' + diff + ' px';
  }
  function open(k) {
    page = k;
    f = {};
    paint();
    check(document.documentElement.scrollWidth <= width + 1, k + ' 整页溢出');
  }
  try {
    S = await (await fetch('/sample')).json();
    await document.fonts.ready;
    if (
      window === parent &&
      ['tasks', 'queue', 'users', 'overview', 'servers'].includes(location.hash.slice(1))
    ) {
      open(location.hash.slice(1));
      return;
    }
    for (const [first, simulation] of [
      [true, false],
      [false, false],
      [false, true],
    ]) {
      $('#app').innerHTML = authMarkup(first, simulation);
      check(document.documentElement.scrollWidth <= width + 1, '登录溢出');
      const form = $('.entry form');
      check(
        form &&
          form.querySelector('[name=username]') &&
          form.querySelector('[name=password]') &&
          !form.querySelector('[name=role]'),
        '登录字段',
      );
      check(rect(form.querySelector('button[type=submit]')).right <= width + 1, '登录按钮');
      check((getComputedStyle($('.signal-art')).display === 'none') === width <= 880, '登录插图');
      check(form.id === (first ? 'setup' : 'login'), '登录入口');
    }
    $('#app').innerHTML = '';
    open('settings');
    const dropdown = rect($('#prefs select')).height;
    const threshold = rect($('#prefs input')).height;
    check(dropdown >= 37 && Math.abs(threshold - dropdown) <= 1, '偏好字段高度');
    notes.push('字段 ' + dropdown + '/' + threshold + ' px');
    notes.push('设置 ' + rows('.settings > .box', '.settings-actions', width > 760));
    open('assets');
    const clip = S.assets.find((a) => a.kind === 'video');
    const player = $('#assetPanel video');
    check(clip && player && player.controls && $('.asset-item[aria-pressed=true]'), '视频模板预览');
    check(clip.stats.all.calls === 1 && $('#assetPanel .asset-results').textContent.includes('T-10446'),
      '视频模板调用与结果归属');
    check(assetPercentage({success:1,failed:1,running:1}) === '50%' &&
      assetPercentage({success:0,failed:0,cancelled:1}) === '—', '执行成功率口径');
    check(rows('.asset-kpi').length, '统计卡对齐');
    refreshAssetShelf();
    check(player === $('#assetPanel video'), '刷新保留播放器');
    await assetAction('asset-task', clip.id);
    check(selectedAssets().asset_ids?.[0] === clip.id && !$('#popup [name=key]').value, '关联资产不指定工具');
    check($('#assetSelection .delivery-source') && $('#deliveryHint').textContent.includes('测试模式'), '素材预览与测试模式');
    const double = { ...clip, id:'portrait-check', kind:'portrait', name:'预览验证', mime:'image/png' };
    closeDialog();
    S.assets.push(double);
    newTask('', null, 'task', '', null, clip);
    const face = $('#popup [data-task-asset="portrait"]');
    face.value = double.id;
    face.dispatchEvent(new Event('change', {bubbles:true}));
    check(selectedAssets().asset_ids.length===2 && $$('#assetSelection .delivery-source').length===2 &&
        $('.dialogbody').scrollWidth <= $('.dialogbody').clientWidth+1, '双素材选择与预览');
    closeDialog();
    S.assets.pop();
    await assetAction('asset-kind', 'portrait');
    check($('.asset-empty') && !$('#assetPanel video'), '人像库初始为空');
    editAsset();
    check($('#assetUpload').accept.includes('image/png') && !$('#assetUpload').accept.includes('video'),
      '人像库文件格式');
    closeDialog();
    open('assets');
    const adminRights = S.me.permissions;
    S.me.permissions = ['assets.read'];
    open('assets');
    check(!$('.asset-results table') && !$('[data-act=asset-edit]') && !$('[data-act=asset-task]') &&
      !$('.asset-results').innerText.includes('T-10446'), '仅有资产查看权不暴露任务或操作');
    S.me.permissions = adminRights;
    notes.push('视频预览、统计、人像、授权');
    open('tools');
    const registered = S.tools.find((t) => t.key === 'txt2img');
    check(registered && $('.tool-list .key-copy'), '工具列表与 Key');
    check(document.documentElement.scrollWidth <= width + 1, '工具列表溢出');
    const fits = () => $('.dialogbody').scrollWidth <= $('.dialogbody').clientWidth + 1;
    editTool();
    check(fits() && !$('#popup [name=key]').readOnly, '工具注册与 Key');
    closeDialog();
    editTool(registered);
    check(fits() && $('#popup [name=key]').readOnly, '编辑工具锁定 Key');
    closeDialog();
    toolDetails(registered);
    check(fits() && $('#popup [data-act="tool-bind"]'), '工具详情与绑定');
    closeDialog();
    editNode();
    const binding = $('#popup .bind-key[value="txt2img"]');
    binding.click();
    check(readBindings().length === 1 && readBindings()[0].name === 'txt2img' && fits(), '服务器选择工具');
    closeDialog();
    open('templates');
    $('.titlebar [data-act=edittemplate]').click();
    const choose = (el, value) => {
      el.value = value;
      el.dispatchEvent(new Event('change', {bubbles: true}));
    };
    const toolChoice = $('#toolChoice');
    check(!toolChoice.checkValidity(), '未选择工具不能存为新模板');
    choose(toolChoice, registered.key);
    const form = $('#popup').elements;
    check(form.key.value === registered.key && form.key.readOnly && fits(), '模板自动绑定只读 Key');
    check(form.input.value === JSON.stringify(registered.input, null, 2), '模板自动载入参数');
    form.input.value = '{"prompt":"保留本次调整"}';
    choose(toolChoice, 'upscale');
    check(form.key.value === 'upscale' && form.input.value !== '{"prompt":"保留本次调整"}', '工具切换');
    choose(toolChoice, registered.key);
    check(form.input.value === '{"prompt":"保留本次调整"}', '保留工具参数草稿');
    closeDialog();
    const sampleTool = { ...registered, key: 'text.count', name: '文本统计', input: {text:'hello'}, output: {characters:5} };
    S.tools.push(sampleTool);
    editStandard('text.count');
    check($('#popup [name=sampleOut]').value === JSON.stringify(sampleTool.output, null, 2) &&
      $('#popup [name=checkPath]').value === 'characters', '工具预填评测样例');
    closeDialog();
    newTask('', null, 'task', '', sampleTool);
    check($('#popup [name=key]').readOnly && $('#popup [name=key]').value === 'text.count' &&
      JSON.parse($('#popup [name=input]').value).text === 'hello', '自定义任务选择工具');
    closeDialog();
    S.tools.pop();
    notes.push('工具绑定与模板');
    notes.push('模板 ' + rows('.tpls > article', '.btnrow', width > 720));
    open('overview');
    rows('.tiles > .box');
    rows('.charts > .box');
    $('.overviewTable [data-id=tasks]').click();
    taskColumns('.overviewTable');
    open('quality');
    rows('.tiles > .box');
    const admin = S.me;
    S.me = { ...admin, role: 'tester', permissions: ['quality.read'] };
    f = { tab: 'records', q: 'T-10373' };
    paint();
    const record = qRecordList()[0];
    check(!canPage('tasks') && record.task === f.q, '仅评测查看权限查询任务');
    copyFields('#qResults tbody tr', { id: record.task, key: record.key });
    check(!$('#popup'), '复制不打开评测详情');
    S.me = admin;
    open('tasks');
    chooseEnvironment();
    check(
      $$('.environment-option').length === 3 && $$('.environment-option[href]').length === 2,
      '环境切换',
    );
    closeDialog();
    check(!$('.focus-group') && !$('.task-tabs') && !$('.tree-child'), '初始折叠');
    check(
      $$('.titlebar .actions .primary').length === 1 &&
        !$('.titlebar').textContent.includes('新建主任务'),
      '唯一新建入口',
    );
    const g = S.groups[0],
      trigger = () => treeButton(g.id);
    check(!!trigger() && trigger().getAttribute('aria-expanded') === 'false', '主任务行');
    const parents = $$('#results tbody tr').length;
    const lastRoot = $('#results tbody tr:last-child').dataset.id,
      pager = $('.pager').textContent;
    trigger().closest('tr').click();
    check(
      !$('#popup') &&
        $$('.tree-child').length === g.total &&
        trigger().getAttribute('aria-expanded') === 'true',
      '原位展开',
    );
    check(
      $$('.tree-child').every((r, i) => r.dataset.id === g.child_ids[i] && r.querySelector('.bar')),
      '进度及顺序',
    );
    check(trigger().closest('tr').nextElementSibling.dataset.id === g.child_ids[0], '紧随父行');
    check(
      $('.pager').textContent === pager && $('#results tbody tr:last-child').dataset.id === lastRoot,
      '顶层分页',
    );
    check(
      $$('.tree-child').every(
        (r) =>
          rect(r.querySelector('.flow-name')).left > rect(trigger().querySelector('.flow-name')).left,
      ),
      '缩进',
    );
    check(!$('.tree-parent .pick'), '主任务不可作为执行项选择');
    taskColumns('#results');
    const firstChild = S.tasks.find((t) => t.id === g.child_ids[0]);
    const initialKey = firstChild.key;
    firstChild.key = 'tool.long.' + 'x'.repeat(75) + '&"统计';
    paint();
    check($$('.tree-child').length === g.total, '自动刷新保留展开');
    copyFields('.tree-child', firstChild);
    check(!$('#popup') && trigger().getAttribute('aria-expanded') === 'true', '复制不打开详情或折叠');
    check(document.documentElement.scrollWidth <= width + 1, '长 Key 导致整页溢出');
    $('.tree-child').click();
    check($('#popup')?.dataset.id === g.child_ids[0], '子项详情');
    copyFields('#popup', firstChild);
    check($('.dialogbody').scrollWidth <= $('.dialogbody').clientWidth + 1, '详情长 Key 溢出');
    firstChild.key = initialKey;
    $('#popup [data-act=flow-group]').click();
    check(!$('#popup') && trigger().getAttribute('aria-expanded') === 'true', '从详情返回父行');
    $('.tree-child .pick').click();
    check(selected.has(g.child_ids[0]), '子任务可选');
    trigger().click();
    check(
      !$('.tree-child') && !selected.size && $$('#results tbody tr').length === parents,
      '收起与取消所选',
    );
    $('#find').value = g.child_ids[1];
    $('#find').dispatchEvent(new Event('input', { bubbles: true }));
    check(
      $$('#results tbody tr').length === 1 && !!trigger() && !$('.tree-child'),
      '按子任务查询只显示父行',
    );
    trigger().click();
    check($$('.tree-child').length === g.total, '检索后展开全组');
    $('.tree-parent [data-act=flow-child]').click();
    check(!!$('#popup') && !$('#splitTask'), '追加子任务不允许再次拆分');
    closeDialog();
    $('.titlebar [data-act=newtask]').click();
    const formData = () => new FormData($('#popup'));
    check($('#popup [name=key]').closest('label').textContent.includes('任务 Key'), '新建任务的 Key');
    check(!formData().has('children') && $('#splitFields').hidden, '默认独立任务');
    $('#splitTask').click();
    check(formData().has('children') && !$('#splitFields').hidden, '拆分为子任务');
    check($('.dialogbody').scrollWidth <= $('.dialogbody').clientWidth + 1, '新建任务溢出');
    $('#splitTask').click();
    check(!formData().has('children'), '取消拆分');
    closeDialog();
    notes.push('行内展开与搜索');
    open('queue');
    taskColumns('#results');
    notes.push('任务 ID / Key 展示与复制');
    editPolicy();
    check($$('#productEdits .product-edit').length === S.scheduler.products.length, '策略产品');
    check(!!$('#weightP1') && $$('#productEdits input').every((x) => x.checkValidity()), '策略输入');
    $('#weightP1').value = 7;
    refreshShares();
    check($('#shareProjection').textContent.includes('58.3%'), '权重预览');
    check($('.dialogbody').scrollWidth <= $('.dialogbody').clientWidth + 1, '策略溢出');
    notes.push('主子任务 / 策略 / 环境');
    closeDialog();
    open('users');
    check(
      Math.abs(rect($('.filters .find')).height - rect($('.filters select')).height) <= 1,
      '成员筛选高度',
    );
    showPolicies();
    check($('.dialogbody').scrollWidth <= $('.dialogbody').clientWidth + 1, '权限表溢出');
    closeDialog();
    editMember();
    const role = $('#popup [name=role]');
    role.value = 'designer';
    role.dispatchEvent(new Event('change'));
    const box = (k) => $('#grantList [data-permission="' + k + '"]');
    check(box('templates.write').checked && !box('servers.read').checked, '岗位');
    box('servers.write').click();
    check(box('servers.read').checked && !$('#roleRestore').hidden, '管理依赖');
    box('servers.read').click();
    check(!box('servers.write').checked && $('#roleRestore').hidden, '取消查看');
    box('lab.import').click();
    $('#roleRestore').click();
    check(!box('lab.read').checked && box('templates.write').checked, '重置');
    check($('.dialogbody').scrollWidth <= $('.dialogbody').clientWidth + 1, '抽屉溢出');
    check($('#popup .change-reason').required, '授权原因');
    closeDialog();
    page = 'audit';
    $('#view').innerHTML = auditView();
    const entry = {
      id: 23,
      at: 12345,
      actor: '管理员',
      label: '调整成员权限或状态',
      target: '林溪',
      reason: '核对模板对应的节点负载。'.repeat(12),
      reason_source: 'user',
      result: '新增 servers.read',
      status: 'success',
      before: { permissions: ['templates.read'] },
      after: { permissions: ['templates.read', 'servers.read'] },
    };
    auditItems = [entry];
    $('#auditRows').innerHTML = auditRows({ items: auditItems, total: 1, more: false }, 0);
    check(document.documentElement.scrollWidth <= width + 1, '审计页面溢出');
    auditAction('audit-detail', '23');
    check(
      $('.dialogbody').textContent.includes(entry.reason) &&
        $('.audit-diff').textContent.includes('服务器 · 查看'),
      '审计变更前后',
    );
    check($('.dialogbody').scrollWidth <= $('.dialogbody').clientWidth + 1, '审计详情溢出');
    closeDialog();
    check(!$('.dialogbody'), '详情关闭');
    notes.push('登录、总览、评测、授权、变更详情');
  } catch (err) {
    errors.push(String(err));
  }
  parent.postMessage({ width, errors, notes }, location.origin);
})();
