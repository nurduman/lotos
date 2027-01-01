// Строковые литералы app.js для scripts/i18n_extract.py: [{k:'q'|'tpl', t:'текст, вставки ${} → \u0000'}].
// Нужен парсер acorn: npm i --prefix /tmp/acorn acorn acorn-walk, затем NODE_PATH=/tmp/acorn/node_modules.
const fs = require('fs');
const acorn = require('acorn'), walk = require('acorn-walk');
const src = fs.readFileSync(process.argv[2], 'utf8');
const ast = acorn.parse(src, { ecmaVersion: 'latest', sourceType: 'script' });
const out = [];
walk.full(ast, n => {
  if (n.type === 'Literal' && typeof n.value === 'string') out.push({ k: 'q', t: n.value });
  if (n.type === 'TemplateLiteral') out.push({ k: 'tpl', t: n.quasis.map(q => q.value.cooked ?? q.value.raw).join('\u0000') });
});
process.stdout.write(JSON.stringify(out));
