'use strict';

// Display labels live here. The server supplies the presets, dependencies and effective permissions.
const accessGroups = [
  ['tasks', '任务与调度', { read: '查看', write: '调度' }],
  ['assets', '资产库', { read: '查看', write: '添加与维护' }],
  ['tools', '工具管理', { read: '查看', write: '注册与维护' }],
  ['templates', '任务工具', { read: '查看', write: '编辑' }],
  ['quality', '产出评测', { read: '查看', review: '复核', publish: '发布标准' }],
  ['lab', '回归测试', { read: '查看', run: '运行', import: '导入' }],
  ['servers', '服务器', { read: '查看', write: '管理' }],
  ['alerts', '告警', { read: '查看', ack: '确认' }],
  ['events', '操作日志', { read: '查看' }],
  ['members', '成员权限', { manage: '管理' }],
  ['tokens', '节点令牌', { manage: '管理' }],
];
const roleHelp = {
  admin: '管理所有模块、成员授权与节点令牌。',
  operator: '创建与调度任务、复核产出、运行回归并处理告警。',
  designer: '维护任务工具和资产库，配置默认参数。',
  tester: '制定评测标准、复核产出、导入轨迹和运行回归。',
  ops: '注册工具、维护服务器、查看任务和处理告警。节点令牌由管理员签发。',
  viewer: '查看任务、任务工具、评测和回归结果。',
};
function canPage(k) {
  if (!Object.hasOwn(tabs, k)) return false;
  if (['overview', 'account', 'settings'].includes(k)) return true;
  if (k === 'audit') return isAdmin();
  if (k === 'users') return can('members.manage');
  return can((k === 'queue' ? 'tasks' : k) + '.read');
}
function memberActions(u) {
  if (u.id === S.me.id) return '当前账号';
  return btn('edituser', '管理', '', 'link', u.id);
}
function membersView() {
  const active = S.users.filter((u) => u.active).length;
  return `<div class="member-info"><span>已启用 <b>${active}</b> / ${S.users.length} 人</span><span>个人授权 <b>${S.users.filter((u) => u.custom).length}</b> 人</span><a href="#audit">查看变更记录 ${ico('arrow', 15)}</a></div>
 <section class="box">${filterbar()}<div id="results">${pageResults()}</div></section>`;
}
function roleOverview() {
  const entries = [
    ['assets', (S.assets || []).length + ' 项资产', can('quality.read') ? '查看视频模板与人像资产的调用和生成结果' : '查看视频模板、人像和调用统计'],
    ['tools', toolList().filter((t) => t.enabled).length + ' 个已启用', '查看调用方式、输入参数和输出样例'],
    [
      'templates',
      S.templates.filter((t) => t.enabled).length + ' 个已启用',
      can('templates.write') ? '配置工具类型和默认参数' : '查看工具类型和默认参数',
    ],
    ['tasks', countOf('running') + ' 个运行中', countOf('queued') + ' 个任务正在排队'],
    [
      'quality',
      S.evaluations.filter((e) => e.decision === 'review').length + ' 条待复核',
      '对照标准查看输入和产出',
    ],
    ['lab', can('lab.run') ? '运行回归' : '查看报告', '对照基线检查版本变化'],
    ['servers', S.servers.length + ' 个节点', '查看连接状态与资源使用情况'],
    ['alerts', alerts().filter((a) => !a.ack).length + ' 条未确认', '仅显示可访问模块的告警'],
    ['events', S.events.length + ' 条记录', '查看操作历史'],
  ];
  const cards = entries
    .filter(([k]) => canPage(k))
    .map(
      ([k, value, info]) => `<a class="box access-card" href="#${k}">
 <span>${ico(tabs[k][0])}${tabs[k][1]}${ico('arrow', 16)}</span><strong>${esc(value)}</strong><small>${esc(info)}</small></a>`,
    )
    .join('');
  return (
    `<div class="access-intro"><div><b>${esc(S.me.username)}</b>${pill(roles[S.me.role])}${S.me.custom ? chip('已调整', 'blue') : ''}</div>${btn('my-permissions', '我的权限', 'quality')}</div>` +
    (cards
      ? `<div class="access-grid">${cards}</div>`
      : empty('尚未分配业务权限', '请联系管理员开通所需模块。'))
  );
}
function visibleGuide() {
  const steps = [
    ['tools.write', '工具管理', '注册执行端已支持的工具，配置默认输入和输出样例，再到服务器管理绑定任务 Key。'],
    ['templates.write', '任务工具', '选择已接入的执行端工具，保存常用的输入参数。'],
    ['assets.read', '资产库', '查看视频模板和人像。每项资产可按调用次数、生成结果和执行成功率跟踪。'],
    [
      'tasks.read',
      '任务中心',
      '用名称查找工作，用编号定位记录。点任务行展开或收起子任务，核对每一项进度，点击编号可复制。',
    ],
    [
      'tasks.write',
      '提交与调度',
      '在「新建任务」里勾选「拆分为子任务」，每行填一个子任务。到调度队列点「调整」，修改任务优先级或暂停派发。',
    ],
    [
      'members.manage',
      '调度策略',
      '在调度队列点「调整策略」，按产品设置等级和各等级的启动份额。优先卡只在所属产品内生效，等待达到保护时间后按入队先后执行。',
    ],
    ['quality.review', '人工复核', '进入评测中心，打开待复核的记录，核对输入、输出和标准后提交结论。'],
    ['quality.publish', '评测标准', '在评测中心新建标准，先用样本试评，再发布新版本。'],
    ['lab.read', '回归测试', '对照基线与候选版本，查看失败用例、调用链和判定依据。'],
    ['servers.write', '服务器管理', '添加节点并配置支持的任务类型。进入维护状态后停止领取新任务。'],
    [
      'members.manage',
      '成员管理',
      '添加成员，选择岗位，按需调整权限。离开的成员可以停用，记录会保留。',
    ],
  ];
  return (
    steps
      .filter(([scope]) => can(scope))
      .map(([, title, info]) => `<h4>${title}</h4><p>${info}</p>`)
      .join('') + '<h4>我的权限</h4><p>点击右上角账号查看可用功能。需要其他权限时，请联系管理员。</p>'
  );
}
function groupRights(grants, [mod, , actions]) {
  return Object.entries(actions)
    .filter(([action]) => grants.includes(mod + '.' + action))
    .map(([, label]) => label)
    .join('、');
}
function permissionsSummary(user) {
  const rows = accessGroups.map((g) => [g[1], groupRights(user.permissions, g)]).filter(([, v]) => v);
  return (
    `<div class="access-summary">${pill(roles[user.role])} ${user.custom ? '已按个人调整' : '使用岗位默认权限'}</div>` +
    (rows.length ? rows.map(([k, v]) => label(k, v)).join('') : warning('尚未分配业务权限。')) +
    '<p class="hint">所有成员均可修改个人偏好。需要调整权限时请联系管理员。</p>'
  );
}
function myPermissions() {
  show('我的权限', permissionsSummary(S.me), btn('close', '知道了', '', 'primary'));
}
function policyMatrix() {
  const presets = S.policy.roles;
  return `<div class="access-matrix"><p>这里列出六个岗位的默认权限。成员的实际权限以「管理」中勾选的项目为准。</p>
 <div class="overflow"><table><thead><tr><th>模块</th>${Object.values(roles)
   .map((name) => `<th>${name}</th>`)
   .join('')}</tr></thead>
 <tbody>${accessGroups
   .map(
     (g) =>
       `<tr><th scope="row">${g[1]}</th>${Object.keys(roles)
         .map((r) => `<td>${groupRights(presets[r], g) || '<span aria-label="无权限">—</span>'}</td>`)
         .join('')}</tr>`,
   )
   .join('')}</tbody></table></div>
 <p>调度任务需要查看任务工具。查看服务器不会同时获得管理权限。变更记录、优先卡、调度策略的修改、成员及令牌管理仅限管理员。</p></div>`;
}
function showPolicies() {
  show('角色权限', policyMatrix(), btn('close', '关闭', '', 'primary'));
}
function changeGrant(current, scope, on, requires) {
  const next = new Set(current);
  function change(key) {
    if (on === next.has(key)) return;
    if (on) {
      next.add(key);
      for (const need of requires[key] || []) change(need);
    } else {
      next.delete(key);
      for (const [k, needs] of Object.entries(requires)) if (needs.includes(key)) change(k);
    }
  }
  change(scope);
  return next;
}
function sameGrants(set, items) {
  return set.size === items.length && items.every((i) => set.has(i));
}
function permissionRows(role, selected) {
  return accessGroups
    .map(([key, title, actions]) => {
      const fixed = ['members', 'tokens'].includes(key);
      return `<div role="group" aria-label="${title}" class="access-row"><b>${title}</b><div>${
        fixed && role !== 'admin'
          ? '<small>仅管理员</small>'
          : Object.entries(actions)
              .map(([action, name]) => {
                const k = key + '.' + action;
                return `<label><input type="checkbox" data-permission="${k}" aria-label="${title} · ${name}" ${selected.has(k) ? 'checked' : ''} ${role === 'admin' ? 'disabled' : ''}>${name}</label>`;
              })
              .join('')
      }</div></div>`;
    })
    .join('');
}
const repeatPassword = () =>
  field(
    '确认密码',
    input(
      'confirm',
      '',
      '再次输入密码',
      'password',
      'required minlength="10" maxlength="160" autocomplete="new-password"',
    ),
  );
function editMember(u) {
  if (!can('members.manage') || u?.id === S.me.id) return;
  const presets = S.policy.roles;
  let role = u?.role || 'viewer',
    grants = new Set(u?.permissions || presets[role]);
  const identity = u
    ? `<div class="access-owner">${ident(u.username, u.email)}</div>`
    : userField() + emailField() + pair(passwordField(), repeatPassword());
  const form = `<div class="access-form">${identity}
 ${
   u
     ? pair(
         roleField(u),
         field(
           '账号状态',
           select(
             'active',
             [
               ['1', '启用'],
               ['0', '停用'],
             ],
             u.active ? '1' : '0',
           ),
         ),
       )
     : roleField()
 }
 <div id="roleAdvice"></div>
 <div class="access-heading"><h3>模块权限</h3><span id="accessStatus" aria-live="polite"></span><button type="button" class="btn link" id="roleRestore">恢复角色默认</button></div>
 <div id="grantList">${permissionRows(role, grants)}</div>
 <p class="hint">勾选操作会自动补齐所需的查看权限。取消查看时，依赖它的操作也会取消。告警只显示已授权模块的数据。</p>
 <div id="roleConfirm"></div>${reasonField(true, u ? '例如，允许模板设计师查看服务器负载' : '例如，为新成员开通测试权限')}</div>`;
  const reset = u ? btn('member-password', '重置密码', '', 'danger', u.id) : '';
  show(
    u ? '管理成员' : '添加成员',
    form,
    reset + btn('close', '取消') + submit(u ? '保存变更' : '添加成员'),
    true,
    async (d) => {
      const permissions = [...grants].sort();
      let data = { role, ...(role === 'admin' ? {} : { permissions }) };
      if (role === 'admin' && u?.role !== 'admin' && !d.approve) throw Error('请确认授予管理员权限');
      if (u) {
        const active = d.active === '1';
        if (role === u.role && sameGrants(grants, u.permissions)) {
          if (active === Boolean(u.active)) {
            closeDialog();
            return;
          }
          data = { id: u.id, active };
        } else Object.assign(data, { id: u.id, active });
      } else {
        if (d.password !== d.confirm) throw Error('两次输入的密码不一致');
        Object.assign(data, {
          username: d.username,
          email: d.email,
          password: d.password,
        });
      }
      await send(u ? 'member.update' : 'member.create', data);
    },
  );
  function sync() {
    for (const el of $$('#grantList [data-permission]')) el.checked = grants.has(el.dataset.permission);
    const standard = sameGrants(grants, presets[role]);
    $('#accessStatus').textContent = standard ? '岗位默认' : '已调整';
    $('#roleRestore').hidden = standard;
    $('#roleAdvice').innerHTML = warning(
      standard ? roleHelp[role] : '已调整个人权限，以当前勾选为准。切换角色将应用新岗位的默认权限。',
    );
  }
  function loadRole() {
    $('#grantList').innerHTML = permissionRows(role, grants);
    $('#roleConfirm').innerHTML =
      role === 'admin' && u?.role !== 'admin'
        ? checkBox('approve', '确认授予全部权限，包括成员管理与节点令牌', false)
        : '';
    sync();
  }
  $('#popup [name=role]').addEventListener('change', (e) => {
    role = e.target.value;
    grants = new Set(presets[role]);
    loadRole();
  });
  $('#roleRestore').addEventListener('click', () => {
    grants = new Set(presets[role]);
    sync();
    $('#popup [name=role]').focus();
  });
  $('#grantList').addEventListener('change', (e) => {
    if (!e.target.dataset.permission || role === 'admin') return;
    grants = changeGrant(grants, e.target.dataset.permission, e.target.checked, S.policy.requires);
    sync();
  });
  loadRole();
}
function resetMemberPassword(u) {
  if (!u || !can('members.manage') || u.id === S.me.id) return;
  show(
    '重置成员密码',
    warning(`重置后，${u.username} 在所有设备上的登录都会失效。`) +
      passwordField() +
      repeatPassword() +
      reasonField(true),
    btn('close', '取消') + submit('确认重置'),
    false,
    async (d) => {
      if (d.password !== d.confirm) throw Error('两次输入的密码不一致');
      await send('member.password', { id: u.id, password: d.password });
    },
  );
}
