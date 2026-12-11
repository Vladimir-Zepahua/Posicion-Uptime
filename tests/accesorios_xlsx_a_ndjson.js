// Convierte el Excel real a NDJSON {n, c:[17 textos]} con la misma lectura que el navegador (cellText).
const X=require('xlsx'), fs=require('fs');
const [,, src, out]=process.argv;
const wb=X.readFile(src,{cellNF:true,cellDates:false}); const ws=wb.Sheets[wb.SheetNames[0]];
const rg=X.utils.decode_range(ws['!ref']);
function cellText(cell){
  if (!cell || cell.t==='z' || cell.t==='e') return '';
  if (cell.t==='n'){ const g=!cell.z||cell.z==='General'; if (g&&Number.isInteger(cell.v)&&Math.abs(cell.v)<1e21) return String(cell.v); return cell.w!=null?String(cell.w):String(cell.v); }
  if (cell.t==='b') return cell.w!=null?String(cell.w):(cell.v?'TRUE':'FALSE');
  if (cell.v==null) return cell.w!=null?String(cell.w):'';
  return cell.w!=null&&cell.t!=='s'?String(cell.w):String(cell.v);
}
const lines=[]; let n=0;
for (let r=rg.s.r+1;r<=rg.e.r;r++){ const c=[]; let any=false;
  for (let q=0;q<17;q++){ const v=cellText(ws[X.utils.encode_cell({r,c:q})]); c.push(v); if(v.trim()) any=true; }
  if(!any) continue; n++; lines.push(JSON.stringify({n,c})); }
fs.writeFileSync(out, lines.join('\n')+'\n'); console.log('registros', n);
