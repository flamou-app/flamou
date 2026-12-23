// Traductions masquées : t("clé"…) ou trad("clé"…) alors que ce nom désigne ici une variable. La page planterait (« t is not a function »).
// node --expose-internals traductions_masquees.js fichier.js…
const acorn=require('internal/deps/acorn/acorn/dist/acorn'); const fs=require('fs');
for(const f of process.argv.slice(2)){const src=fs.readFileSync(f,'utf8');const ast=acorn.parse(src,{ecmaVersion:'latest',sourceType:'module',locations:true});
 const noms=(p,o)=>{if(!p)return;if(p.type==='Identifier')o.add(p.name);else if(p.type==='ObjectPattern')p.properties.forEach(x=>noms(x.value||x.argument,o));else if(p.type==='ArrayPattern')p.elements.forEach(x=>noms(x,o));else if(p.type==='AssignmentPattern')noms(p.left,o);else if(p.type==='RestElement')noms(p.argument,o)};
 const top=new Set();ast.body.forEach(n=>{if(n.type==='ImportDeclaration')n.specifiers.forEach(s=>top.add(s.local.name))});
 const enf=n=>{const r=[];for(const k in n){if(k==='loc')continue;const v=n[k];if(Array.isArray(v))v.forEach(x=>x&&x.type&&r.push(x));else if(v&&v.type)r.push(v)}return r};
 const decl=(n,o,fn)=>{ // déclarations de cette portée
  if(n.type==='VariableDeclaration'){n.declarations.forEach(d=>noms(d.id,o));}
  if(n.type==='FunctionDeclaration'||n.type==='ClassDeclaration')o.add(n.id&&n.id.name)};
 const go=(n,sc)=>{let s=sc;
  if(/Function/.test(n.type)){const o=new Set();n.params.forEach(p=>noms(p,o));s=[...sc,o]}
  if(n.type==='BlockStatement'||n.type==='SwitchStatement'){const o=new Set();(n.body||n.cases.flatMap(c=>c.consequent)).forEach(x=>decl(x,o));s=[...s,o]}
  if(/^For/.test(n.type)){const o=new Set();const d=n.init||n.left;if(d&&d.type==='VariableDeclaration')decl(d,o);s=[...s,o]}
  if(n.type==='CatchClause'&&n.param){const o=new Set();noms(n.param,o);s=[...s,o]}
  if(n.type==='CallExpression'&&n.callee.type==='Identifier'&&/^(t|trad)$/.test(n.callee.name)){const c=n.callee.name,a=n.arguments[0];
   if(a&&!(a.type==='Identifier')&&(s.some(o=>o.has(c))||!top.has(c)))if(!/i18n\.js$/.test(f))console.log(f.split('/').pop()+':'+n.loc.start.line,c,src.slice(n.start,n.start+70))}
  enf(n).forEach(x=>go(x,s))};go(ast,[])}
