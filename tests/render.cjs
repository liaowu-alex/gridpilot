// Test pure views with a fixture supplied by test_render.py, without a browser.
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const fixture = JSON.parse(fs.readFileSync(0, 'utf8'));
const matches = {};
const context = vm.createContext({
  matches,
  document: {
    body: { dataset: { page: 'overview', mode: fixture.demo ? 'demo' : 'live' } },
    querySelector: (key) => (key === '#matches' ? matches : { content: '' }),
  },
  localStorage: { getItem: () => null },
  location: { hash: '' },
  URLSearchParams,
  fixture,
  assert,
});
for (const moduleName of [
  'icons',
  'core',
  'views',
  'dialogs',
  'quality',
  'media-ui',
  'video-review',
  'lab',
  'permissions',
  'auth-ui',
  'audit',
  'dispatch',
  'tools',
  'assets',
]) {
  const file = path.join(__dirname, '..', 'app', 'static', moduleName + '.js');
  vm.runInContext(fs.readFileSync(file, 'utf8'), context, { filename: file });
}
// T-012-01/03: exercise the CSV builder and checkbox handler without polling a server.
if (fixture.tasks.length) {
  const file = path.join(__dirname, '..', 'app', 'static', 'control.js');
  const source = fs.readFileSync(file, 'utf8');
  const start = source.indexOf('function exportCSV()');
  const stop = source.indexOf('function saveCSV(');
  assert.ok(start >= 0 && stop > start);
  vm.runInContext(source.slice(start, stop), context, { filename: file });
  const change = source.indexOf("document.addEventListener('change',");
  const end = source.indexOf('function hoverTrend(', change);
  assert.ok(change >= 0 && end > change);
  context.document.addEventListener = (name, handler) => {
    assert.equal(name, 'change');
    context.changeSelection = handler;
  };
  vm.runInContext(source.slice(change, end), context, { filename: file });
  vm.runInContext(
    `
let csvRows;
function refreshResults() {} // No browser paint in the VM. We render the table explicitly.
function pickValues(markup) {
 return [...markup.matchAll(/class="pick" value="([^"]+)"/g)].map(match=>({value:match[1]}));
}
function saveCSV([head,...rows]) {
 const cols=['任务 ID','任务名称','任务 Key',page==='quality'?'轮次':'主任务 ID'];
 for(const col of cols)assert.ok(head.includes(col),col);
 assert.ok(rows.every(row=>row.length===head.length));
 csvRows=rows.map(row=>Object.fromEntries(head.map((k,i)=>[k,row[i]])));
}
function checkTaskHeaders(html) {
 assert.ok(html.includes('<th>任务名称</th><th>任务 ID</th><th>任务 Key</th>'));
}
function checkCopyFields(html,id,key) {
 assert.ok(html.includes('aria-label="复制任务 ID '+id+'"'),id);
 assert.ok(html.includes('aria-label="复制任务 Key '+key+'"'),key);
}
function test_T012_AC1302() {
 const a={...fixture.tasks[0],id:'T-81001',name:'封面',key:'text.count',parent_id:'G-81001',
   status:'queued',held:false,product:'image',server:fixture.servers[0].id,priority:4};
 const b={...a,id:'T-81002',name:'插图',key:'pdf.extract',held:true,product:'pausewick',
   server:fixture.servers[1].id,priority:1};
 const group={...fixture.groups[0],id:a.parent_id,name:'样例图册',owner:'图册制作组',
   child_ids:[a.id,b.id],total:2,status:'queued',
   counts:{queued:1,held:1,success:0,failed:0,cancelled:0,running:0}};
 S={...fixture,tasks:[b,a],groups:[group]};
 page='tasks';
 assert.equal(countOf('queued'),1);
 assert.equal(countOf('held'),1);
 S.tasks=[b,{...a,held:true}];
 assert.equal(countOf('queued'),0);
 assert.equal(countOf('held'),2);
 S.tasks=[{...b,key:a.key},a];
 f={};
 const shared=taskTable(filtered());
 assert.ok(shared.includes('aria-label="复制任务 Key '+a.key+'"'));
 assert.ok(!shared.includes(b.key));
 S.tasks=[b,a];
 function check(filters,ids) {
   f={...filters};
   const roots=filtered(), tag=JSON.stringify(f);
   csvRows=null;
   exportCSV();
   assert.equal(csvRows.map(row=>row['任务 ID']).join(','),ids.join(','),'CSV '+tag);
   assert.ok(csvRows.every(row=>row['主任务 ID']===group.id),'CSV parent '+tag);
   for(const row of csvRows)assert.equal(row['任务 Key'],S.tasks.find(t=>t.id===row['任务 ID']).key);
   assert.equal(visibleTasks(roots).map(r=>r.id).join(','),ids.length?group.id:'','collapsed '+tag);
   const closed=taskTable(roots);
   assert.equal(pickValues(closed).length,0,'collapsed checkboxes '+tag);
   if(ids.length) {
     assert.match(closed,/id="pickall" disabled/);
     assert.match(closed,/1 已暂停/);
     checkTaskHeaders(closed);
     assert.match(closed,/2 种 Key/);
   }
   f.expanded=new Set([group.id]);
   assert.equal(visibleTasks(roots).map(r=>r.id).join(','),
     ids.length?[group.id,a.id,b.id].join(','):'','expanded '+tag);
   csvRows=null;
   exportCSV();
   assert.equal(csvRows.map(row=>row['任务 ID']).join(','),ids.join(','),'expanded CSV '+tag);
   const tableHtml=taskTable(roots);
   if(!ids.length) {
     assert.doesNotMatch(tableHtml,/id="pickall"|class="pick"/);
     return;
   }
   for(const task of [a,b])checkCopyFields(tableHtml,task.id,task.key);
   document.querySelectorAll=(selector)=>{
     assert.equal(selector,'.pick');
     return pickValues(tableHtml);
   };
   assert.doesNotMatch(tableHtml,/id="pickall" disabled/);
   const target={id:'pickall',checked:true,dataset:{},closest:()=>null};
   changeSelection({target});
   assert.equal([...selected].join(','),ids.join(','),'select all '+tag);
   assert.match(taskTable(roots),/id="pickall" checked/);
   changeSelection({target:{...target,checked:false}});
   assert.equal(selected.size,0);
   delete document.querySelectorAll;
 }
 check({q:group.name,status:'held',product:b.product,server:b.server,priority:'1'},[b.id]);
 check({q:group.id,status:'queued',priority:'4'},[a.id]);
 check({q:b.name},[b.id]);
 check({q:b.id},[b.id]);
 check({q:a.key},[a.id]);
 check({q:b.key.toUpperCase()},[b.id]);
 check({q:group.name},[a.id,b.id]);
 check({q:group.owner,status:'held'},[b.id]);
 check({status:'held',product:a.product},[]);
 check({status:'queued',q:b.id},[]);
 check({status:'queued',product:b.product},[]);
 check({q:group.id,status:'queued',server:b.server},[]);
 check({q:group.name,status:'queued',priority:'1'},[]);
 page='queue'; f={q:b.key};
 const queue=filtered();
 assert.equal(queue.map(t=>t.id).join(','),b.id);
 checkTaskHeaders(taskTable(queue));
 exportCSV();
 assert.equal(csvRows.length,1);
 assert.equal(csvRows[0]['任务 ID'],b.id);
 assert.equal(csvRows[0]['任务 Key'],b.key);
 assert.equal(csvRows[0]['主任务 ID'],group.id);
 page='overview';
 const recent=taskTable([a],true);
 checkTaskHeaders(recent);
 assert.ok(recent.includes('aria-label="复制任务 Key '+a.key+'"'));
 for(const q of [a.id,a.key]){
   searchResults(q);
   assert.ok(matches.innerHTML.includes(a.id+' · '+a.key));
   assert.ok(!matches.innerHTML.includes(b.id));
 }
 const unsafe=taskTable([{...a,key:'"><i>unsafe</i>'}],true);
 assert.ok(!unsafe.includes('<i>unsafe</i>'));
}
test_T012_AC1302();
S=fixture;
page='overview';
f={};
`,
    context,
    { filename: 'T-012-03-AC-1302.js' },
  );
}
// BUG-013 / T-012-07. Simulate a fresh snapshot, paging, and a batch before repaint.
if (fixture.tasks.length) {
  const file = path.join(__dirname, '..', 'app', 'static', 'control.js');
  const source = fs.readFileSync(file, 'utf8');
  const actions = source.indexOf('function showError(');
  const end = source.indexOf("document.addEventListener('click',");
  assert.ok(actions >= 0 && end > actions);
  vm.runInContext(
    `
(() => {
 ${source.slice(actions, end)}
 let confirmation, repaint;
 const confirmAction=(_title,_body,_verb,data)=>{confirmation=data.ids.join(',');};
 const refreshResults=()=>{repaint=pageResults();};
 const notify=()=>{};
 const window={scrollTo(){}};
 const a={...fixture.tasks[0],id:'T-90001',parent_id:'G-90001',name:'封面',status:'queued',held:false};
 const b={...a,id:'T-90002',name:'插图'};
 const others=Array.from({length:12},(_,i)=>({...a,id:'T-'+(91000+i),parent_id:null}));
 function reset() {
   const g={...fixture.groups[0],id:a.parent_id,name:'海边画册',child_ids:[a.id,b.id],
     total:2,status:'queued',counts:{queued:2,held:0,running:0,failed:0,cancelled:0,success:0}};
   S={...fixture,groups:[g],tasks:[{...b},{...a},...others]};
   page='tasks';
   f={status:'queued',expanded:new Set([a.parent_id])};
   selected=new Set([a.id,b.id]);
   confirmation=null;
   assert.ok(pageResults().includes('已选 2 项'));
 }
 function poll() {
   S.tasks[1].status='running';
   Object.assign(S.groups[0],{status:'running',counts:{queued:1,running:1,success:0}});
 }
 reset();
 poll();
 const html=pageResults();
 const observed={afterPoll:[...selected].join(','),batchBar:html.includes('已选 1 项')};
 reset();
 handle('toPage','2');
 assert.equal(f.p,2);
 observed.afterPage=[...selected].join(',');
 observed.pageHasBatch=repaint.includes('已选 ');
 reset();
 poll();
 batch('cancel');
 observed.partialBatch=confirmation;
 observed.partialSelection=[...selected].join(',');
 reset();
 poll();
 selected=new Set([a.id]);
 batch('cancel');
 observed.emptyBatch=confirmation;
 observed.emptySelection=selected.size;
 assert.deepEqual(observed,{
   afterPoll:b.id,batchBar:true,afterPage:'',pageHasBatch:false,
   partialBatch:b.id,partialSelection:b.id,emptyBatch:null,emptySelection:0
 });
 S=fixture;
 selected.clear();
 f={};
 page='overview';
})();
`,
    context,
    { filename: 'T-012-07-BUG-013.js' },
  );
}
vm.runInContext(
  `
S=fixture;
labData=fixture.example;
page='lab';
assert.match(listing(),/阻断发布/);
assert.ok(listing().includes('lab-narrow'));
assert.match(listing(),/2026-05-05/);
f={case:'P-05',mode:'trace'};
assert.match(listing(),/审批权限/);
assert.match(listing(),/财务专员/);
assert.match(listing(),/交接/);
f.mode='checks';
assert.match(listing(),/父节点序号/);
f={filter:'fixed'};
assert.match(listing(),/票据补录缺失费用/);
labData.report.cases[0].title='<img src=x>';
assert.ok(!listing().includes('<img src=x>'));
f={};
for(page of Object.keys(tabs)){
 const html=nav()+bar()+headActions()+(page==='overview'?overview():listing());
 assert.ok(html.includes(tabs[page][1]), page);
 assert.doesNotMatch(html,/NaN|Infinity|undefined/,page);
}
if(S.tasks.length){
 page='quality';
 const sample=qLinkedRecord('?task=T-10446&attempt=1');
 assert.ok(mediaSample(sample));
 const side=(mime)=>({url:'/a',mime,size:12345,source:'demo',name:'a'});
 const board=mediaBoard(sample,currentSpec(sample.key,sample.version),{input:side('image/png'),output:side('video/mp4')},'');
 assert.ok(board.includes('<video') && board.includes('controls') && board.indexOf('输入原图')<board.indexOf('输出视频'));
 checkCopyFields(board,sample.task,sample.key);
 const clip = n => ({...sample, task:'T-'+n, input:{motion_bucket_id:n, fps:7}});
 const file = n => ({...side('video/mp4'), name:'motion_'+n+'.mp4'});
 for (const [first,second] of [[80,160],[160,80]]) {
   const [left,right]=comparisonClips(clip(first),clip(second),{output:file(first)},file(second));
   assert.equal(left.title,'运动参数 80');
   assert.equal(right.title,'运动参数 160');
   assert.ok(comparisonOutput(left).includes('motion_80.mp4'));
   assert.ok(comparisonOutput(right).includes('motion_160.mp4'));
   assert.ok(!comparisonOutput(right).includes(' controls'));
   for(const clip of [left,right])checkCopyFields(comparisonOutput(clip),clip.row.task,clip.row.key);
 }
 assert.ok(comparisonControls(7).includes('下一帧'));
 assert.ok(!comparisonControls(0).includes('下一帧'));
 const record=qLinkedRecord('?task=T-10373&attempt=1');
 assert.equal(record.decision,'fail');
 assert.equal(qLinkedRecord('?task=T-10373&attempt=9'),null);
 assert.equal(record.execution,'success');
 const details=qDetailBody(record,currentSpec(record.key,record.version));
 checkCopyFields(details,record.task,record.key);
 assert.match(details,/width（1024）/);
 assert.match(details,/实际　960/);
 const stats=qStats(S.evaluations);
 assert.equal(stats.done,stats.pass+stats.fail);
 assert.equal(stats.calls,stats.outputs+stats.error+stats.cancelled);
 f={tab:'records',q:record.task};
 assert.ok(qualityView().includes('云端城市主题海报'));
 checkTaskHeaders(qualityView());
 checkCopyFields(qualityView(),record.task,record.key);
 qExport();
 assert.equal(csvRows.length,1);
 assert.equal(csvRows[0]['任务 ID'],record.task);
 assert.equal(csvRows[0]['任务 Key'],record.key);
 assert.equal(csvRows[0]['轮次'],record.attempt);
 f={tab:'records',q:record.key.toUpperCase()};
 const byKey=qRecordList();
 assert.ok(byKey.length>0&&byKey.every(r=>r.key===record.key));
 f={tab:'standards'};
 assert.ok(qualityView().includes('高清文生图'));
 assert.ok(qualityView().includes('aria-label="复制任务 Key '+record.key+'"'));
 f={};
 page='tasks';
 f={status:'running'};
 assert.ok(filtered().length>0&&filtered().every(t=>t.status==='running'||t.children?.some(c=>c.status==='running')));
 f={};
 const g=S.groups[0],kid=S.tasks.find(t=>t.id===g.child_ids[0]);
 const roots=filtered();
 assert.equal(roots.length,S.tasks.filter(t=>!t.parent_id).length+S.groups.length);
 assert.ok(roots.every(t=>!t.parent_id));
 assert.doesNotMatch(listing(),/全部执行项|task-tabs|focus-group|tree-child-name/);
 assert.doesNotMatch(headActions(),/新建主任务/);
 assert.ok(!listing().includes(kid.id));
 for(const q of [kid.name,kid.id,g.id,g.name]) {
    f={q};assert.ok(filtered().some(t=>t.id===g.id)&&!filtered().some(t=>t.id===kid.id));
 }
 f={q:kid.id,expanded:new Set([g.id])};
 const open=visibleTasks(filtered());
 assert.equal(open.length,g.total+1);
 assert.equal(open.slice(1).map(x=>x.id).join(','),g.child_ids.join(','));
 kid.name='<b>Example & text</b>';
 assert.ok(listing().includes('&lt;b&gt;Example &amp; text&lt;/b&gt;'));
 f={};
 page='queue';
 assert.equal(filtered().length,countOf('queued')+countOf('running'));
 chartMode='jobs';
 assert.ok(trend().includes('趋势图'));
 assert.ok(queueHint(S.tasks.find(t=>t.status==='queued')));
 checkTaskHeaders(taskTable(S.tasks));
 assert.match(queueSummary(),/50%/);
 assert.ok(S.queue_preview.length && S.groups[0].child_ids.length===4);
 assert.equal(splitChildren(['封面','插图 | {"width": 42}'].join(String.fromCharCode(10)))[1].input.width,42);
 assert.throws(()=>splitChildren('插图 | !'));
 assert.throws(()=>splitChildren(' '));
 assert.ok(filtered().every(t=>!t.children)&&filtered().some(t=>t.parent_id));
 assert.match(headActions(),/调整策略/);
 S.me={...S.me,role:'viewer',permissions:S.policy.roles.viewer};
 assert.match(headActions(),/调度规则/);
 assert.ok(!nav().includes('成员管理'));
 assert.ok(!headActions().includes('新建任务'));
 assert.ok(!listing().includes('pickall'));
 page='tasks';f={q:g.id,expanded:new Set([g.id])};
 assert.match(listing(),/tree-child-name/);
 assert.doesNotMatch(listing(),/flow-child|pickall|添加子任务/);
}else{
 assert.ok(overview().includes('等待更多采样'));
}
`,
  context,
);

// A fixed fixture intentionally retains other modules' rows to catch UI-only leaks.
vm.runInContext(
  `
f={};
const {roles:presets,requires}=S.policy;
S.me={...S.me,role:'admin',permissions:presets.admin};
for (const sim of [false,true]){
 const login=authMarkup(false,sim);
 assert.match(login,/id="login"/);
 assert.match(login,/name="username"/);
 assert.match(login,/name="password"/);
 assert.doesNotMatch(login,/name="role"|demoLogin|以此身份查看/);
 assert.ok(!login.includes('/demo/'));
 assert.doesNotMatch(memberActions({id:4,username:'周屿',role:'ops',active:1}),/以此身份查看/);
 assert.match(settingsView(),/退出登录/);
}
assert.match(authMarkup(true,false),/id="setup"/);
assert.match(authMarkup(true,false),/name="confirm"/);
assert.match(reasonField(true),/required/);
assert.equal(reasonHeader('分配权限')['X-Change-Reason'],encodeURIComponent('分配权限'));
const auditSample={at:12345,actor:'ops_admin',label:'调整权限',id:12,reason:'<img src=x>',status:'success',target:'林溪'};
const changes=auditRows({items:[auditSample],total:21,more:true},0);
assert.match(changes,/林溪/);
assert.match(changes,/audit-page/);
assert.doesNotMatch(changes,/<img src=x>/);
assert.match(auditDiff({permissions:['templates.read']},{permissions:['templates.read','servers.read']}),/服务器 · 查看/);
assert.doesNotMatch(auditDiff({permissions:['templates.read']},{permissions:['templates.read','servers.read']}),/任务工具/);
assert.match(auditRows({items:[],total:0},0),/暂无变更记录/);
assert.deepEqual(Object.keys(presets).sort(),Object.keys(roles).sort());
const all=[...permissionRows('admin',new Set(presets.admin)).matchAll(/data-permission="([^"]+)"/g)].map(m=>m[1]).sort();
assert.equal(all.join(','),[...presets.admin].sort().join(','));
assert.doesNotMatch(permissionRows('designer',new Set(presets.designer)),/data-permission="(?:tokens|members)[.]/);
assert.match(policyMatrix(),/模板设计师/);
assert.match(policyMatrix(),/发布标准/);
for(const [role,rights] of Object.entries(presets)){
 S.me={...S.me,role,permissions:rights};
 const may=(p)=>rights.includes(p);
 assert.equal(canPage('toString'),false);
 assert.equal(canPage('assets'),may('assets.read'));
 assert.equal(canPage('tools'),may('tools.read'));
 assert.equal(canPage('queue'),may('tasks.read'));
 assert.equal(canPage('servers'),may('servers.read'));
 assert.equal(canPage('users'),role==='admin');
 assert.equal(canPage('audit'),role==='admin');
 assert.equal(nav().includes('变更记录'),role==='admin');
 assert.equal(nav().includes('服务器管理'),may('servers.read'));
 assert.equal(bar().includes('查看告警'),may('alerts.read'));
 assert.ok(permissionsSummary(S.me).includes(roles[role]));
 for(page of Object.keys(tabs).filter(canPage)){
  f={};
  const body=headActions()+(page==='overview'?overview():listing());
  assert.doesNotMatch(body,/NaN|Infinity|undefined/,role+page);
  if(page==='settings')assert.equal(body.split('class="settings-actions"').length,3);
  if(!may('tasks.write'))assert.doesNotMatch(body,/data-act="(newtask|batch)"/);
  if(!may('assets.write'))assert.doesNotMatch(body,/data-act="asset-(new|edit)"/);
  if(!may('tools.write'))assert.doesNotMatch(body,/data-act="tool-(new|edit)"/);
  if(!may('templates.write'))assert.doesNotMatch(body,/data-act="(edittemplate|cloneTpl)"/);
  if(!may('quality.publish'))assert.doesNotMatch(body,/data-act="qa-(new|edit)"/);
  if(!may('lab.import'))assert.doesNotMatch(body,/data-act="lab-import"/);
  if(!may('servers.read'))assert.doesNotMatch(body,/href="#servers"|data-act="server"/);
 }
}
const grant=changeGrant(new Set(presets.designer),'servers.read',true,requires);
assert.ok(grant.has('servers.read') && !grant.has('servers.write') && !grant.has('tokens.manage'));
const imported=changeGrant(grant,'lab.import',true,requires);
assert.ok(imported.has('lab.read') && imported.has('lab.run'));
assert.ok(sameGrants(changeGrant(imported,'lab.read',false,requires),Array.from(grant)));
const dispatched=changeGrant(new Set(),'tasks.write',true,requires);
assert.ok(dispatched.has('templates.read')&&dispatched.has('tasks.read'));
assert.ok(!changeGrant(dispatched,'templates.read',false,requires).has('tasks.write'));
S.me={...S.me,role:'tester',permissions:[],custom:true};
assert.match(overview(),/尚未分配业务权限/);
assert.doesNotMatch(nav(),/任务中心|服务器管理|评测中心|回归测试|任务工具|资产库/);
`,
  context,
);
vm.runInContext(
  `
let examined=0;
for(const projected of fixture.sparse){
 S=projected;
 searchResults('');
 assert.equal(matches.innerHTML.includes('服务器管理'),can('servers.read'));
 assert.equal(matches.innerHTML.includes('成员管理'),can('members.manage'));
 for(page of Object.keys(tabs).filter(canPage)){
  f={};
  const html=nav()+bar()+headActions()+(page==='overview'?overview():listing());
  assert.doesNotMatch(html,/NaN|Infinity|undefined/,S.me.permissions.join(' ')+page);
  if(!can('servers.read'))assert.doesNotMatch(html,/href="#servers"|data-act="server"/);
  if(!can('quality.read'))assert.doesNotMatch(html,/href="#quality"|data-act="qa-spec"/);
  examined++;
 }
}
assert.ok(examined>=110);
`,
  context,
);
