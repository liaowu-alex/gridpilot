'use strict';

function authPassword(name, label, hint, autocomplete) {
  return `<div class="auth-field">
    <label for="auth-${name}">${label}</label>
    <div class="auth-secret">
      <input type="password" id="auth-${name}" name="${name}" required ${autocomplete === 'new-password' ? 'minlength="10"' : ''} maxlength="160"
        placeholder="${hint}" autocomplete="${autocomplete}" spellcheck="false" autocapitalize="none">
      <button type="button" aria-controls="auth-${name}" aria-label="显示${label}">
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true">
          <path d="M2 12Q12-3 22 12 12 27 2 12Z"/><circle cx="12" cy="12" r="3"/>
          <path class="auth-slash" d="M3 3L21 21"/>
        </svg>
      </button>
    </div>
  </div>`;
}

function authCredentials(first) {
  const email = `<div class="auth-field">
    <label for="auth-email">邮箱</label>
    <input type="email" id="auth-email" name="email" required maxlength="120"
      placeholder="name@example.com" autocomplete="email" spellcheck="false" autocapitalize="none">
  </div>`;
  const username = `<div class="auth-field">
    <label for="auth-username">${first ? '用户名' : '账号'}</label>
    <input type="text" id="auth-username" name="username" required minlength="2" maxlength="${first ? 40 : 120}"
      placeholder="${first ? '2 至 40 个字符' : '用户名或邮箱'}" autocomplete="username" spellcheck="false" autocapitalize="none">
  </div>`;
  if (!first) return username + authPassword('password', '密码', '请输入密码', 'current-password');
  return (
    username +
    email +
    authPassword('password', '密码', '10 至 160 个字符', 'new-password') +
    authPassword('confirm', '确认密码', '请再次输入密码', 'new-password')
  );
}

function signIn(first) {
  const app = $('#app');
  app.innerHTML = authMarkup(first, demo);
  document.title = app.querySelector('h1').textContent + ' · GridPilot';
  const form = app.querySelector('form');
  const error = form.querySelector('.fieldError');
  form.addEventListener('input', () => {
    error.hidden = true;
  });
  for (const toggle of form.querySelectorAll('.auth-secret button')) {
    const field = toggle.previousElementSibling;
    const label = field.labels[0].textContent;
    toggle.addEventListener('click', () => {
      const reveal = field.type === 'password';
      toggle.setAttribute('aria-pressed', String(reveal));
      field.type = reveal ? 'text' : 'password';
      toggle.setAttribute('aria-label', (reveal ? '隐藏' : '显示') + label);
    });
  }
}

// A local vector drawing. One finite entrance animation, no timers or external artwork.
function signalArt() {
  const lines = (n, draw) => Array.from({ length: n }, (_, i) => draw(i / (n - 1), i)).join('');
  const ribbon = (n, curve, ink) =>
    `<g fill="none" stroke="url(#${ink})">${lines(n, (t, i) => `<path d="${curve(t).replace(/\d+\.\d+/g, (x) => Number(x).toFixed(1))}" opacity="${(0.27 + 0.64 * Math.pow(t, 3)).toFixed(2)}" stroke-width="${i === n - 1 ? 2 : 1}"/>`)}</g>`;
  return `<div class="signal-art" aria-hidden="true">
  <svg viewBox="0 0 780 940" preserveAspectRatio="xMidYMid slice">
  <defs>
    <linearGradient id="arc" x1="0" y1="0.2" x2="1" y2="0.42">
      <stop stop-color="#7791ff"/><stop offset=".32" stop-color="#5adeff"/><stop offset=".62" stop-color="#deeaff"/><stop offset="1" stop-color="#7895ff"/>
    </linearGradient>
    <linearGradient id="swell" x1="0" y1="0.4" x2=".96" y2="0.3">
      <stop stop-color="#536bff"/><stop offset=".42" stop-color="#6c6aff"/><stop offset=".74" stop-color="#69ccfe"/><stop offset="1" stop-color="#e9f9ff"/>
    </linearGradient>
    <pattern id="dust" width="24" height="24" patternUnits="userSpaceOnUse"><circle cx="12" cy="12" r=".85" fill="white" fill-opacity=".19"/></pattern>
  </defs>
  <rect width="780" height="940" fill="url(#dust)"/>
  <g class="art-wave">
    ${ribbon(54, (t) => `M-40 ${550 + 270 * t} C165 ${836 - 140 * t} 337 ${120 + 690 * t} 557 ${370 + 100 * t} S815 ${685 - 530 * t} 914 260`, 'swell')}
    ${ribbon(86, (t) => `M-80 ${400 - 230 * t} C121 ${395 - 230 * t} 200 ${845 - 170 * t} 397 ${555 + 4 * t} S615 ${208 - 220 * t} 900 ${440 - 230 * t}`, 'arc')}
    ${ribbon(37, (t) => `M-40 ${463 - 214 * t} C176 ${455 - 251 * t} 225 ${855 - 290 * t} 479 ${481 - 210 * t} S736 ${450 + 17 * t} 905 ${182 + 320 * t}`, 'arc')}
  </g>
  ${[
    [151, 324],
    [397, 557],
    [603, 259],
  ]
    .map(
      ([x, y]) =>
        `<g transform="translate(${x} ${y})" fill="white"><circle r="12" opacity=".14"/><circle r="4"/></g>`,
    )
    .join('')}
  </svg>
  <div class="art-sign"><b>GridPilot</b><span>算力调度与产出评测</span></div>
  </div>`;
}
function authMarkup(first, simulated) {
  const title = first ? '创建管理员账号' : '登录工作区';
  return `<section class="entry">
   <div class="entry-main">
    <div class="entry-head"><div class="entry-mark"><img src="/static/mark.svg" width="33" height="33" alt="">GridPilot</div>
    <span>${envTitle(activeEnv, simulated)}</span></div>
    <form id="${first ? 'setup' : 'login'}" method="post" aria-labelledby="auth-title">
      <h1 id="auth-title">${title}</h1>
      ${first ? '<p>首次使用，请先为这个工作区设置管理员。</p>' : ''}
      ${authCredentials(first)}
      <p class="fieldError" role="alert" hidden></p>
      <button class="btn primary" type="submit"><span>${first ? '创建并进入工作区' : '登录'}</span>${ico('arrow', 18)}</button>
      ${!first ? `<details><summary>${simulated ? '在哪里查看演示账号？' : '无法登录？'}</summary><p>${simulated ? `初始账号和密码保存在本机项目目录的 <code>instance/${activeEnv === 'test' ? 'demo' : 'demo-' + activeEnv}-accounts.txt</code>。修改密码后请使用新密码。` : '请联系工作区管理员开通账号或重置密码。'}</p></details>` : ''}
    </form>
    <div class="entry-foot">GridPilot <span>v2.5.3</span></div>
   </div>
   ${signalArt()}
  </section>`;
}
