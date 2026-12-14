const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const code = fs.readFileSync('web/app.js', 'utf8');
const ctx = vm.createContext({
  esc: v => String(v ?? '').replaceAll('<', '&lt;').replaceAll('"', '&quot;'),
  icon: () => '', formatDate: () => '',
  state: {reports: [{id:'r1',name:'<unsafe>',pages:1,source_type:'txt'}], report:null, selected: new Set()},
  openModal: (title,body,actions) => {ctx.dialog = title + body + actions;}
});
vm.runInContext(fs.readFileSync('web/insights.js', 'utf8'), ctx);
for (const name of ['intake', 'reportList', 'confirmDeleteReport']) {
  const match = code.match(new RegExp(`function ${name}\\([^)]*\\) \\{[\\s\\S]*?\\n\\}`));
  assert.ok(match, `${name} must exist`);
  vm.runInContext(match[0], ctx);
}
const intake = vm.runInContext('intake()', ctx);
assert.ok(!intake.includes('澄川制造'));
assert.ok(!intake.includes('diagnosis-demo'));
assert.match(vm.runInContext('reportList(state.reports)', ctx), /data-action="delete-report"/);
vm.runInContext('confirmDeleteReport("r1")', ctx);
assert.match(ctx.dialog, /不可恢复/);
assert.match(ctx.dialog, /原始文件/);
assert.match(ctx.dialog, /&lt;unsafe>/);
assert.match(ctx.dialog, /confirm-delete-report/);
assert.ok(!ctx.dialog.includes('<unsafe>'));
assert.match(code, /response.status === 204/);
console.log('Report management UI: PASS');
