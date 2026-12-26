// T-012-06: keep the real export and serializer, replace the browser download target.
const assert = require('node:assert/strict');
const { Blob, resolveObjectURL } = require('node:buffer');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const root = path.join(__dirname, '..', 'app', 'static');
let download;
const context = vm.createContext({
  fixture: JSON.parse(fs.readFileSync(0, 'utf8')),
  location: { hash: '' },
  localStorage: { getItem: () => null },
  document: {
    body: { dataset: { mode: 'live', environment: 'test', page: 'tasks' } },
    querySelector: () => ({ content: '' }),
    createElement(tag) {
      assert.equal(tag, 'a');
      return {
        click() {
          assert.equal(download, undefined);
          assert.match(this.download, /^GridPilot-test-tasks-\d\d-\d\d\.csv$/);
          download = resolveObjectURL(this.href);
          assert.ok(download instanceof Blob);
          assert.match(download.type, /^text\/csv;\s*charset=utf-8;?$/i);
        },
      };
    },
  },
  Blob,
  URL,
  URLSearchParams,
  setTimeout: (callback) => callback(), // Revoke the URL immediately after click().
});

for (const file of ['core.js', 'views.js', 'permissions.js', 'dispatch.js']) {
  vm.runInContext(fs.readFileSync(path.join(root, file), 'utf8'), context, { filename: file });
}
const source = fs.readFileSync(path.join(root, 'control.js'), 'utf8');
const start = source.indexOf('function exportCSV()');
const end = source.indexOf('async function handle(', start);
assert.ok(start >= 0 && end > start);
vm.runInContext(source.slice(start, end), context, { filename: 'control.js' });
vm.runInContext(
  "S=fixture; page='tasks'; f={q:'T-10003',expanded:new Set(['G-10001'])}; exportCSV();",
  context,
);
assert.ok(download, 'The CSV export must trigger a download');
download.arrayBuffer().then((buffer) => process.stdout.write(Buffer.from(buffer)));
