const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const source = fs.readFileSync('web/app.js', 'utf8');
const handler = source.match(/else if \(action === "ask-intent"\)([\s\S]*?)\n  else if/)[1];
const fn = source.match(/async function askHuoyan\([\s\S]*?\n\}/)[0];
const calls = [];
const ctx = vm.createContext({state: {report: {id: 'r'}, ask: {question: 'old'}, claim: {kind: 'answer', answer: {question: '适合投资吗'}}},
  api: async (path, options) => { calls.push(JSON.parse(options.body)); return {question: '适合投资吗', intents: ['cash']}; },
  task: async (_, f) => f(), renderWorkspacePanel: () => {}, $: () => null,
  element: {closest: () => true}, id: 'cash'});
vm.runInContext(fn, ctx);
(async () => {
  await vm.runInContext(`(async () => { ${handler} })()`, ctx);
  assert.equal(calls[0].text, '适合投资吗');
  assert.equal(ctx.state.claim.answer.intents[0], 'cash');
  assert.equal(ctx.state.ask.question, 'old');
  console.log('Claim question alternatives preserve context: PASS');
})().catch(e => {console.error(e); process.exitCode = 1;});
