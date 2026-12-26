'use strict';

// Keep the visual order stable, even when the second result is opened first.
function comparisonClips(record, peer, media, peerOutput) {
  const clips = [
    { row: record, output: media.output },
    { row: peer, output: peerOutput },
  ];
  const motion = (c) => c.row.input?.motion_bucket_id;
  const byMotion =
    clips.every((c) => Number.isFinite(motion(c))) && motion(clips[0]) !== motion(clips[1]);
  clips.sort((a, b) =>
    byMotion
      ? motion(a) - motion(b)
      : a.row.task.localeCompare(b.row.task, 'en', { numeric: true }),
  );
  return clips.map((c, i) => ({
    ...c,
    letter: i ? 'B' : 'A',
    title: byMotion ? '运动参数 ' + motion(c) : c.row.task,
    fps: c.row.output?.video?.fps ?? c.row.input?.fps,
  }));
}

function comparisonOutput({ row, output, letter, title }) {
  return `<section class="ev-side" data-side="output">
    <div class="ev-caption"><b><i class="vr-letter">${letter}</i>${esc(title)}</b>${qTag(row)}</div>
    <div class="ev-frame">
      <video aria-label="${letter} · ${esc(title)}" muted playsinline disablepictureinpicture preload="auto" src="${esc(output.url)}"></video>
      <span class="ev-error" role="status" hidden>无法加载视频 ${letter}</span>
    </div>
    <div class="ev-meta"><a href="${esc(output.url)}" download="${esc(output.name)}">${ico('download', 14)}${esc(output.name)}</a><span>${esc(row.task)} · 第 ${row.attempt} 次</span></div>
  </section>`;
}

function comparisonControls(fps) {
  const iconButton = (name, icon, text) =>
    `<button type="button" class="btn bare square" data-sync="${name}" title="${text}" aria-label="${text}">${ico(icon, 17)}</button>`;
  return `<div class="vr-controls" role="group" aria-label="同步播放控制">
    <button class="btn primary" type="button" data-sync="play" disabled><span data-sync-icon></span><span data-sync-label>同步播放</span></button>
    ${iconButton('restart', 'refresh', '从头重播')}
    <input data-sync="seek" type="range" min="0" value="0" aria-label="两段视频的同步进度" disabled>
    <span data-sync="time"></span>
    ${fps ? `<div class="vr-steps">${iconButton('step-back', 'prev', '上一帧')}<span data-sync="frame"></span>${iconButton('step-next', 'next', '下一帧')}</div>` : ''}
  </div>
  <div class="vr-error" data-sync="error" role="alert" hidden></div>`;
}

function showVideoComparison(record, peer, media, peerOutput, draft) {
  const clips = comparisonClips(record, peer, media, peerOutput);
  const [a, b] = clips;
  const fps = a.fps === b.fps && Number.isFinite(a.fps) && a.fps > 0 ? a.fps : 0;
  const spec = record.version ? currentSpec(record.key, record.version) : null;
  const latest = currentSpec(record.key);
  const canJudge = (row) => can('quality.review') && row.decision === 'review';
  const editable = clips.some((c) => canJudge(c.row));
  const drafts = new Map([[record.id, draft]]);
  let active = clips.find((c) => c.row.id === record.id);
  const title = (c) => c.letter + ' · ' + c.title;
  const body = `<div class="vr-stage" data-fps="${fps}">
    <div class="vr-strip">
      ${mediaSide(record, 'input', media.input)}
      ${clips.map(comparisonOutput).join('')}
    </div>
    ${comparisonControls(fps)}
  </div>
  ${spec?.manual ? `<div class="ev-standard"><b>${ico('quality', 17)}复核标准 · v${spec.version}</b><span>${esc(spec.manual)}</span></div>` : ''}
  <div class="vr-editor" id="reviewBlock">
    <div class="vr-targets" role="group" aria-label="复核对象">
      <span>复核对象</span>
      ${clips.map((c) => `<button type="button" data-clip="${c.letter}">${esc(title(c))}</button>`).join('')}
    </div>
    <div class="vr-fields"></div>
  </div>
  <details class="ev-fold"><summary>查看输入参数与执行记录</summary><div class="vr-log"></div></details>`;

  async function submitOne(d) {
    const { row } = active;
    if (!canJudge(row)) return;
    if (!d.judgement || !d.note.trim()) throw Error('请选择复核结论，并填写复核意见');
    if (d.judgement === 'pass') mediaCheck(row, { input: media.input, output: active.output });
    const other = active === a ? b : a;
    const reviewer = S.me.id;
    await send('quality.review', {
      id: row.id,
      passed: d.judgement === 'pass',
      note: d.note.trim(),
    });
    // send() closes on success only. Do not reopen after a session or role change.
    if (
      !popup.isConnected &&
      S?.me?.id === reviewer &&
      can('quality.review') &&
      qAll().some((r) => r.id === other.row.id && r.decision === 'review') &&
      !$('.dialog')
    ) {
      await displayRecord(other.row.id, drafts.get(other.row.id));
    }
  }
  show('视频对比复核', body, '<div class="vr-actions"></div>', false, editable ? submitOne : null);
  const popup = $('#popup');
  popup.classList.add('q-wide', 'ev-review', 'vr-dialog');
  const subtitle = document.createElement('span');
  subtitle.className = 'vr-subtitle';
  subtitle.textContent = qToolName(record.key);
  $('#dlgtitle').after(subtitle);
  const fields = popup.querySelector('.vr-fields');
  const buttons = [...popup.querySelectorAll('[data-clip]')];
  function switchTo(clip) {
    if (saving) return;
    if (popup.elements.note)
      drafts.set(active.row.id, {
        note: popup.elements.note.value,
        judgement: popup.elements.judgement.value,
      });
    active = clip;
    const { row } = active;
    const saved = drafts.get(row.id);
    buttons.forEach((b) =>
      b.setAttribute('aria-pressed', String(b.dataset.clip === active.letter)),
    );
    popup.querySelector('.fieldError').hidden = true;
    let actions = canPage('tasks') ? btn('task', '原任务', 'task', 'bare', row.task) : '';
    if (canJudge(row)) {
      fields.innerHTML =
        field(
          '判定',
          select(
            'judgement',
            [
              ['', '请选择结论'],
              ['pass', '合格'],
              ['fail', '未达标'],
            ],
            saved?.judgement || '',
          ),
        ) +
        field(
          '复核意见',
          textBox(
            'note',
            saved?.note || '',
            2,
            '记录 ' + title(clip) + ' 的表现，如主体、背景或跳帧位置',
          ),
        );
      actions += submit('提交 ' + title(clip) + ' 的复核');
    } else {
      fields.innerHTML = `<div class="vr-verdict">${qTag(row)} ${row.review ? esc(row.review.actor) + ' · ' + date(row.review.at, 'long') + '<p>' + esc(row.review.note) + '</p>' : esc(row.reason)}</div>`;
      if (row.decision === 'unrated') {
        if (latest?.enabled && can('quality.review'))
          actions += btn(
            'qa-backfill',
            '按 v' + latest.version + ' 补评',
            'refresh',
            'primary',
            row.id,
          );
        if (!latest && can('quality.publish'))
          actions += btn('qa-new', '建立标准', 'plus', 'primary', row.key);
      }
    }
    popup.querySelector('.vr-actions').innerHTML = actions || btn('close', '关闭');
    popup.querySelector('.vr-log').innerHTML = qDetailBody(row, spec, true);
  }
  buttons.forEach((button, i) => {
    button.onclick = () => switchTo(clips[i]);
  });
  switchTo(active);
  mediaBind(record, media);
  popup.disposeMedia = bindVideoSync(popup.querySelector('.vr-stage'));
}
