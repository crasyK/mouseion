// usage: node tsblocks.js file.ts -> JSON [{name,start,end}] (1-based lines, start includes leading comments)
const ts=require('/DATA/myfiles/Projects/Past/BioDize/repo/frontend/node_modules/typescript/lib/typescript.js');
const fs=require('fs');const f=process.argv[2];const src=fs.readFileSync(f,'utf8');
const sf=ts.createSourceFile(f,src,ts.ScriptTarget.Latest,true);
const line=p=>sf.getLineAndCharacterOfPosition(p).line+1;
const out=[];
function nm(n){ if(n.name&&n.name.getText) return n.name.getText(sf);
  if(ts.isVariableStatement(n)) return n.declarationList.declarations.map(d=>d.name.getText(sf)).join(',');
  if(ts.isExportAssignment(n)) return 'export default'; if(ts.isImportDeclaration(n)) return 'import';
  if(ts.isExpressionStatement(n)) return 'expr:'+n.expression.getText(sf).slice(0,30).replace(/\s+/g,' ');
  return ts.SyntaxKind[n.kind]; }
function nonempty(a,b){let c=0;const L=src.split('\n');for(let i=a-1;i<b;i++) if(L[i]&&L[i].trim()) c++; return c;}
function bodyOf(n){ // function-like body statements
  if(ts.isVariableStatement(n)){const d=n.declarationList.declarations[0]; if(d&&d.initializer&&(ts.isArrowFunction(d.initializer)||ts.isFunctionExpression(d.initializer))&&d.initializer.body&&d.initializer.body.statements) return d.initializer.body.statements;}
  if((ts.isFunctionDeclaration(n)||ts.isMethodDeclaration(n)||ts.isConstructorDeclaration(n))&&n.body) return n.body.statements;
  if(ts.isPropertyDeclaration(n)&&n.initializer&&ts.isArrowFunction(n.initializer)&&n.initializer.body.statements) return n.initializer.body.statements;
  return null;}
function emit(n,prefix,depth){
  const s=line(n.getFullStart()+ (n.getFullText(sf).length - n.getFullText(sf).trimStart().length)); const e=line(n.getEnd());
  const name=prefix+nm(n); const len=nonempty(s,e);
  if(ts.isClassDeclaration(n)&&len>40&&depth<2){ // header + members
    const ms=n.members; if(ms.length){ const hs=s, he=line(ms[0].getFullStart()+(ms[0].getFullText(sf).length-ms[0].getFullText(sf).trimStart().length))-1;
      out.push({name:name,start:hs,end:Math.max(hs,he)}); ms.forEach(m=>emit(m,name+'.',depth+1)); out.push({name:name+'}',start:line(n.getEnd()),end:line(n.getEnd())}); return; } }
  const b=bodyOf(n);
  if(b&&len>80&&b.length&&depth<3){ const fs0=b[0]; const hs=s, he=line(fs0.getFullStart()+(fs0.getFullText(sf).length-fs0.getFullText(sf).trimStart().length))-1;
    out.push({name:name,start:hs,end:Math.max(hs,he)}); b.forEach(st=>emit(st,name+'.',depth+1)); out.push({name:name+'}',start:line(n.getEnd()),end:line(n.getEnd())}); return; }
  out.push({name,start:s,end:e});
}
sf.statements.forEach(n=>emit(n,'',0));
// dedupe overlapping end lines (closing brace lines may be shared)
console.log(JSON.stringify(out));
