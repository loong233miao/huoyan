const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const ctx = vm.createContext({
  esc: v => String(v ?? '').replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('"', '&quot;'),
  icon: () => '',
  data: {
    complete: true, updated_at: '2026-11-18T18:24:00+08:00', counts: {2025: 5410},
    total: 5410, page_size: 24, page: 1,
    rows: [{name: '<test>', code: '600519', year: 2025, board: 'sh', date: '2026-04-21', id: '1',
      url: 'https://static.cninfo.com.cn/finalpage/2026-04-21/1.PDF'}]
  }
});
vm.runInContext(fs.readFileSync('web/market.js', 'utf8'), ctx);
assert.throws(() => vm.runInContext('verifyCatalog(data, "q1")', ctx), /服务版本|不匹配/);
assert.match(vm.runInContext('catalogView()', ctx), /全部年度/);
assert.match(vm.runInContext('catalogView()', ctx), /首字母.*zjxc/);
assert.match(vm.runInContext('catalogView()', ctx), /name="kind".*半年报.*三季报/);
const html = vm.runInContext('catalogResults(data)', ctx);
assert.match(html, /5,410/);
assert.match(html, /目录收录不等于已下载分析/);
assert.match(html, /第 1 \/ 226 页/);
assert.match(html, /data-action="market-import"/);
assert.ok(!html.includes('<test>'));
ctx.data.rows[0].report_id = 'saved';
assert.match(vm.runInContext('catalogResults(data)', ctx), /data-action="market-open" data-id="saved"/);
ctx.data.rows[0].report_id = null;
ctx.data.rows[0].kind = 'h1';
ctx.data.kind = 'h1';
assert.doesNotThrow(() => vm.runInContext('verifyCatalog(data, "h1")', ctx));
assert.throws(() => vm.runInContext('verifyCatalog({...data, kind:"q1"}, "q1")', ctx), /不匹配/);
assert.match(vm.runInContext('catalogResults(data)', ctx), /半年报.*data-kind="h1"/);
console.log('Annual catalog UI: PASS');
