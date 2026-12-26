'use strict';
// A preview always belongs to the evaluation id, never just a task id or filename.
const mediaSample = (r) =>
  demo && r.simulated && r.task === 'T-10446' && r.attempt === 1 && r.key === 'img2vid';
const mediaPath = (id) => 'evaluations/' + encodeURIComponent(id) + '/media';
function mediaSide(r, side, item) {
  const input = side === 'input';
  const video = item ? item.mime.startsWith('video/') : !input && r.key === 'img2vid';
  const label = side === 'template_video' ? '视频模板' : input && item?.source === 'asset' ? '输入人像' :
    input ? '输入原图' : video ? '输出视频' : item ? '输出图片' : '输出产物';
  const accept = input
    ? 'image/jpeg,image/png,image/webp'
    : r.key === 'img2vid'
      ? 'video/mp4,video/webm'
      : 'image/jpeg,image/png,image/webp,video/mp4,video/webm';
  let contents,
    source = '';
  if (item) {
    source = { demo: '测试素材', worker: '节点回传', upload: '手动关联', asset: '资产库' }[item.source];
    const size =
      item.size >= 1048576
        ? (item.size / 1048576).toFixed(2) + ' MiB'
        : Math.ceil(item.size / 1024) + ' KiB';
    contents = `<div class="ev-frame">${
      video
        ? `<video aria-label="${label}" controls playsinline preload="auto" src="${esc(item.url)}"></video>`
        : `<button class="ev-zoom" type="button" title="点击放大${label}" aria-label="放大${label}"><img alt="${label}" src="${esc(item.url)}"><span>${ico('up', 16)}放大</span></button>`
    }
       <span class="ev-error" role="status" hidden>无法加载${label}，请检查文件格式或登录状态。</span></div>
       <div class="ev-meta"><a href="${esc(item.url)}" download="${esc(item.name)}">${ico('download', 14)}${esc(item.name)}</a><span>${size}</span></div>`;
  } else {
    const attach = can('quality.review') && !r.review && !mediaSample(r);
    contents = `<div class="ev-frame ev-absent">${ico(video ? 'film' : 'photo', 25)}<b>${mediaSample(r) ? '测试文件缺失' : '本轮未关联' + label}</b>
      ${
        attach
          ? `<input type="file" hidden accept="${accept}" aria-label="选择${label}"><button type="button" class="btn ev-pick">${ico('plus', 16)}关联${label}</button>
        <small>单份上限 32 MiB，绑定后不能替换</small>`
          : '<small>没有可供预览的文件</small>'
      }</div>`;
  }
  return `<section class="ev-side" data-side="${side}"><div class="ev-caption"><b>${ico(video ? 'film' : 'photo', 17)}${label}</b><span>${esc(source)}</span></div>${contents}</section>`;
}
function mediaBoard(r, s, media, fields) {
  const sample = mediaSample(r);
  const hint = sample
    ? '向右缓移 · 5 秒 / 24 fps · 本地渲染示例，非模型实测'
    : r.simulated
      ? '测试任务 · 附件与预置测量值分开显示'
      : qToolName(r.key);
  const locked = r.key === 'img2vid' && (!media.input || !media.output);
  const sourceVideo = media.template_video ? mediaSide(r, 'template_video', media.template_video) : '';
  const still = !sourceVideo || media.input || r.key === 'img2vid' ? mediaSide(r, 'input', media.input) : '';
  return `<div class="ev-heading"><div><strong>${esc(sample ? '晨谷热气球' : r.name)}</strong>${qMediaIdentity(r)}</div>${qTag(r)}</div>
 <div class="ev-hint">${esc(hint)}</div>
 <div class="ev-pair${sourceVideo && still ? ' ev-triple' : ''}">${sourceVideo}${still}${mediaSide(r, 'output', media.output)}</div>
 ${s?.manual ? `<div class="ev-standard"><b>${ico('quality', 17)}复核标准 · v${s.version}</b><span>${esc(s.manual)}</span></div>` : ''}
 ${locked && fields ? warning('原图和视频尚未齐全。可填写退回理由，补齐并核对后才能判为合格。') : ''}
 ${fields}
 ${r.review ? `<div class="q-verdict">${qTag(r)} ${esc(r.review.actor)} · ${date(r.review.at, 'long')}<p>${esc(r.review.note)}</p></div>` : ''}
 <details class="ev-fold"><summary>${r.total ? `自动检查 · ${r.passed}/${r.total} 项通过` : '无自动检查'}　查看输入参数与执行记录</summary>${qDetailBody(r, s, true)}</details>`;
}
function mediaBind(r, media) {
  const popup = $('#popup');
  for (const area of popup.querySelectorAll('.ev-side')) {
    const { side } = area.dataset;
    const image = area.querySelector('img'),
      video = area.querySelector('video');
    const error = () => {
      area.classList.add('ev-broken');
      area.querySelector('.ev-error').hidden = false;
    };
    if (image || video) {
      (image || video).addEventListener('error', error);
      if ((image?.complete && !image.naturalWidth) || video?.error) error();
    }
    const zoom = area.querySelector('.ev-zoom');
    if (zoom)
      zoom.onclick = async () => {
        if (document.fullscreenElement) return document.exitFullscreen();
        try {
          await zoom.requestFullscreen();
        } catch {
          window.open(media[side].url, '_blank', 'noopener');
        }
      };
    const picker = area.querySelector('input');
    if (!picker) continue;
    const button = area.querySelector('.ev-pick');
    button.onclick = () => picker.click();
    picker.onchange = async () => {
      const [file] = picker.files;
      picker.value = '';
      if (!file) return;
      if (!file.size || file.size > 32 * 1024 * 1024)
        return notify('请选择有效文件，最大 32 MiB', true);
      if (
        !window.confirm(
          `将「${file.name}」关联为 ${r.task} 第 ${r.attempt} 次的${side === 'input' ? '输入' : '输出'}，保存后不能替换。确认关联？`,
        )
      )
        return;
      const body = new FormData();
      body.append('file', file);
      popup.dataset.uploading = 'true';
      const buttons = popup.querySelectorAll('.ev-pick,button[type=submit]');
      buttons.forEach((b) => (b.disabled = true));
      const label = button.innerHTML;
      button.textContent = '上传中…';
      try {
        const res = await fetch('/api/' + mediaPath(r.id) + '/' + side, {
          method: 'POST',
          credentials: 'same-origin',
          headers: { 'X-CSRF-Token': csrf },
          body,
        });
        const result = await res.json();
        if (!res.ok || !result.ok) throw Error(result.error || '关联失败');
        if (!popup.isConnected) return;
        const note = popup.elements.note?.value,
          judgement = popup.elements.judgement?.value;
        await displayRecord(r.id, { note, judgement });
        notify('已关联本轮素材');
      } catch (err) {
        notify(err.message, true);
      } finally {
        delete popup.dataset.uploading;
        buttons.forEach((b) => (b.disabled = false));
        button.innerHTML = label;
      }
    };
  }
}
function mediaCheck(r, media) {
  if ($('#popup')?.dataset.uploading) throw Error('请等素材上传完成');
  if (r.key === 'img2vid' && (!media.input || !media.output)) throw Error('请先补齐本轮原图和视频');
  if ($('.ev-broken')) throw Error('素材加载失败，请核实文件后再通过');
  if (
    $$('.ev-side img').some((img) => !img.naturalWidth) ||
    $$('.ev-side video').some((v) => v.readyState < 2)
  )
    throw Error('请先加载并查看本轮素材');
}
