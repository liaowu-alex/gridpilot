'use strict';
const paths = {
  audit: 'M4 3h16v18H4z M8 8h8 M8 12h5 M8 16h3 M14 16l1.5 1.5 2.5-3',
  quality: 'M4 5h16v14H4z M8 15v-3 M12 15V8 M16 15v-5',
  grid: 'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
  server:
    'M4 3h16q1 0 1 1v5q0 1-1 1H4q-1 0-1-1V4q0-1 1-1z M4 14h16q1 0 1 1v5q0 1-1 1H4q-1 0-1-1v-5q0-1 1-1z M7 6.5h.5 M7 17.5h.5 M15 6.5h2 M15 17.5h2',
  task: 'M9 4H5v17h14V4h-4 M9 2h6v4H9z M8.5 13l2.5 2.5 5-5',
  queue: 'M4 5h16M4 11h11M4 17h7 M17 15l5 3-5 3z',
  layers: 'M2 7l10-5 10 5-10 5z M2 12l10 5 10-5 M2 17l10 5 10-5',
  bell: 'M18 10a6 6 0 1 0-12 0c0 5-2.5 6.5-2.5 7.5h17C20.5 16.5 18 15 18 10 M10 21q2 2 4 0 M12 2v2',
  warning: 'M10.3 4a2 2 0 0 1 3.4 0l8 14q1 2-1.7 2H4q-2.7 0-1.7-2z M12 9v4 M12 16.5v.1',
  clock: 'M21 12a9 9 0 1 1-9-9 9 9 0 0 1 9 9 M12 6v6l4 2',
  history: 'M3.5 11a8.5 8.5 0 1 1 .8 5 M3 5v6h6 M12 7v5l3 2',
  users:
    'M3 20v-2a5 5 0 0 1 5-5h3a5 5 0 0 1 5 5v2 M13 6.5a3.5 3.5 0 1 1-7 0 3.5 3.5 0 0 1 7 0 M17 4q5 2.5 0 6 M18 14q3 .5 3 5',
  sliders:
    'M4 6h6 M14 6h6 M4 12h10 M18 12h2 M4 18h2 M10 18h10 M10 4h4v4h-4z M14 10h4v4h-4z M6 16h4v4H6z',
  settings:
    'M10 2h4l.5 2.6 2.5 1.5 2.6-.8 2 3.4-2 2v2.6l2 2-2 3.4-2.6-.8-2.5 1.5L14 22h-4l-.5-2.6L7 18l-2.6.7-2-3.4 2-2v-2.6l-2-2 2-3.4 2.6.8 2.5-1.5z M15.5 12a3.5 3.5 0 1 1-7 0 3.5 3.5 0 0 1 7 0',
  arrow: 'M4 12h16 M14 6l6 6-6 6',
  next: 'M9 6l6 6-6 6',
  prev: 'M15 6l-6 6 6 6',
  down: 'M6 9l6 6 6-6',
  panel: 'M3 4h18v16H3z M9 4v16',
  menu: 'M3 5h18M3 12h18M3 19h18',
  search: 'M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0 M15 15l6 6',
  refresh: 'M20 9A8.5 8.5 0 0 0 4 8 M20 4v5h-5 M4 15a8.5 8.5 0 0 0 16 1 M4 20v-5h5',
  plus: 'M5 12h14M12 5v14',
  close: 'M6 6l12 12M6 18 18 6',
  ok: 'M5 12l5 5L20 7',
  check: 'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0 M8 12l3 3 5-6',
  play: 'M7 4l13 8-13 8z',
  pulse: 'M2 12h5l3-9 4 18 3-9h5',
  pause: 'M8 5v14 M16 5v14',
  chip: 'M5 5h14v14H5z M9 9h6v6H9z M9 2v3 M15 2v3 M9 19v3 M15 19v3 M2 9h3 M2 15h3 M19 9h3 M19 15h3',
  help: 'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M9.3 9a2.8 2.8 0 1 1 4 2.5Q12 12 12 14 M12 17v.2',
  up: 'M5 17 17 5 M7 5h10v10',
  more: 'M5 12h.2M12 12h.2M19 12h.2',
  dot: 'M12 12h.1',
  download: 'M12 3v12 M7 10l5 5 5-5 M4 15v5h16v-5',
  edit: 'M4 16 16 4q1.5-1.5 3 0l1 1q1.5 1.5 0 3L8 20l-5 1z M14 6l4 4',
  bin: 'M3 6h18 M9 3h6 M5 6l1 15h12l1-15 M10 10v7 M14 10v7',
  off: 'M12 2v9 M7 5a9 9 0 1 0 10 0',
  copy: 'M9 9h12v12H9z M5 15H3V3h12v2',
  cube: 'M12 2l9 5v10l-9 5-9-5V7z M3 7l9 5 9-5 M12 12v10',
  photo: 'M3 4h18v16H3z M3 17l6-6 5 5 3-3 4 4 M16 8a1 1 0 1 1-2 0 1 1 0 1 1 2 0',
  film: 'M2 5h14v14H2z M16 10l6-4v12l-6-4',
  wave: 'M4 9v6 M8 5v14 M12 2v20 M16 5v14 M20 9v6',
  file: 'M6 2h8l5 5v15H5V2z M14 2v6h5 M9 12h6M9 16h6',
  trend: 'M3 17l6-6 4 4 8-9 M15 6h6v6',
  logout: 'M10 4H4v16h6 M9 12h12M16 7l5 5-5 5',
  pin: 'M19 10q0 5-7 12-7-7-7-12a7 7 0 1 1 14 0 M15 10a3 3 0 1 1-6 0 3 3 0 1 1 6 0',
  list: 'M8 5h13M8 12h13M8 19h13 M3 5h.4M3 12h.4M3 19h.4',
};
function ico(name, size = 18) {
  return (
    '<svg aria-hidden="true" class="icon" width="' +
    size +
    '" height="' +
    size +
    '" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="' +
    (name === 'more' ? 3.6 : 1.8) +
    '" stroke-linecap="round" stroke-linejoin="round"><path d="' +
    (paths[name] || paths.cube) +
    '"/></svg>'
  );
}
