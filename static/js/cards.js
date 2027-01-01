// Samples stay in the editor. Only paths and display settings are submitted.
function cardArrays(raw){
 if(raw.length>262144)throw Error('样本过长，请只保留几条记录。');
 let root;
 try{root=JSON.parse(raw)}catch{throw Error('请粘贴完整的 JSON 返回示例。')}
 const lists=new Map();
 function walk(obj,path,depth,max,visit){
  if(!obj||typeof obj!=='object'||Array.isArray(obj)||depth===max)return;
  for(const [key,value] of Object.entries(obj)){
   if(!/^[\p{L}\p{N}_-]+$/u.test(key)||/password|secret|token|cookie|authorization|apikey|^(key|auth|pwd|sid|session)$/i.test(key))continue;
   const next=path?path+'.'+key:key;
   if(next.length>(max===12?180:80))continue;
   visit(next,value);
   walk(value,next,depth+1,max,visit);
  }
 }
 function collect(path,items){
  if(!Array.isArray(items)||lists.size>=32)return;
  const fields=new Set();
  for(const item of items.slice(0,10)){
   walk(item,'',0,8,(key,v)=>{
    if(fields.size<64&&['string','number','boolean'].includes(typeof v))fields.add(key);
   });
  }
  if(fields.size)lists.set(path,{items:items.slice(0,10),fields:[...fields]});
 }
 collect('',root);walk(root,'',0,12,collect);
 if(!lists.size)throw Error('没有找到含文字或数字字段的对象列表，请检查样本。');
 return lists;
}

function setupCards(row,descriptions){
 const select=$('arrayPath'), box=$('columns'), limit=$('cardLimit'), preview=$('cardPreview');
 let lists=new Map();
 limit.value=row.limit??10;
 function read(){
  const columns=[];
  for(const line of box.children){
   const [label,input]=line.children;
   if(label.firstChild.checked)columns.push({path:label.firstChild.value,label:input.value.trim()});
  }
  const n=Number(limit.value);
  if(!columns.length||columns.length>4)throw Error('请选择 1–4 个列表字段。');
  if(!Number.isInteger(n)||n<1||n>10)throw Error('展示条数应为 1–10 的整数。');
  return {field:select.value,columns,limit:n};
 }
 function update(){
  try{
   const {field,columns,limit}=read(), data=lists.get(field);
   if(!data){preview.textContent='可重新粘贴示例以预览或更换字段。';return}
   preview.textContent=data.items.slice(0,limit).map((item,i)=>{
    const cells=columns.map(({path,label})=>{
     const v=path.split('.').reduce((o,k)=>o&&typeof o==='object'&&Object.hasOwn(o,k)?o[k]:undefined,item);
     if(!['number','string','boolean'].includes(typeof v))return '';
     if(/:\/\/|www\.|data:|file:|javascript:|[\w-]+\.[a-z]{2,}\b/i.test(v))throw Error('所选字段包含外链，请取消勾选。');
     return (label?label+' · ':'')+String(v).slice(0,63);
    }).filter(Boolean);
    return cells.length?(i+1)+'. '+cells.join('\n'):'';
   }).filter(Boolean).join('\n\n');
  }catch(e){preview.textContent=e.message}
 }
 function show(saved=[]){
  box.replaceChildren();
  const fields=lists.get(select.value)?.fields||[];
  const defaults=['title','name','brief','time'].filter(k=>fields.includes(k)).slice(0,3);
  const keys=new Set([...saved.map(c=>c.path),...defaults,...fields]);
  for(const path of keys){
   const line=node('div','line'),label=node('label','remember grow'),check=node('input'),input=node('input');
   const old=saved.find(c=>c.path===path);
   check.type='checkbox';check.value=path;check.checked=saved.length?!!old:defaults.includes(path);
   label.append(check,path);
   input.maxLength=12;input.placeholder='标签（可留空）';
   input.value=old?.label??(descriptions.get(path.split('.').pop())||'').slice(0,12);
   if(descriptions.has(path.split('.').pop())&&/^(image|img|pic|video|url|link|cover|src)$/i.test(path.split('.').pop())){
    check.disabled=true;check.checked=false;input.disabled=true;label.title='媒体和外链不在列表图中加载';
   }
   line.append(label,input,button('上移',()=>{if(line.previousElementSibling)box.insertBefore(line,line.previousElementSibling);update()}));
   box.append(line);
  }
  update();
 }
 if(row.kind==='card'){select.add(new Option(row.field||'根数组',row.field));show(row.columns)}
 box.oninput=limit.oninput=update;
 select.onchange=()=>show();
 $('detect').onclick=()=>{
  try{
   lists=cardArrays($('cardSample').value);
   select.replaceChildren();
   for(const path of lists.keys())select.add(new Option(path||'根数组',path));
   if(lists.has(row.field))select.value=row.field;
   show(row.kind==='card'&&select.value===row.field?row.columns:[]);
   $('err').textContent='';
  }catch(e){$('err').textContent=e.message}
 };
 return read;
}
