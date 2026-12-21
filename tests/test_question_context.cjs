const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const source = fs.readFileSync('web/app.js', 'utf8');
assert.doesNotMatch(source, /askHuoyan|ask-intent|ask-example|data-form="ask"/);
console.log('Legacy question UI removed: PASS');
