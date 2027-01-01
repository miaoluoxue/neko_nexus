// All input is inert text. Never visit, execute or render pasted markup.
function parseDocument(raw){
 if(!raw.trim()||raw.length>262144)throw Error('请粘贴 256K 字符以内的脱敏接口文档。');
 const sensitive=/password|secret|token|cookie|authorization|api[_-]?key|bearer\s|ghp_|github_pat_|private key|sk-[\w-]{12,}|(?:^|[_-])(?:key|auth|pwd|sid|session)(?:$|[_-])/i;
 const reject=()=>{throw Error('发现疑似密钥或敏感参数，禁止导入。请脱敏后重试。')};
 const requests=new Map(),outputs=new Map(),urls=[];
 let section='',method='',format='',name='',sample='',pending='';
 const lines=raw.replace(/\r/g,'').split('\n');
 for(let i=0;i<lines.length;i++){
  const line=lines[i].trim().replace(/^[#|]+|\|$/g,'').replace(/^\*{2}([^*]+)\*{2}/,'$1').replace(/\x60/g,'').trim();
  if(!line||/^[-:|\s]+$/.test(line))continue;
  if(/^(参数名称|参数名|字段名|名称)[\s|]/.test(line)){
   if(/是否必|必填/.test(line))section='in';
   else if(/类型/.test(line))section='out';
   pending='';continue;
  }
  const h=line.match(/^(接口名称|请求地址|接口地址|请求示例|请求方式|请求方法|返回格式|响应格式|请求参数|返回参数|响应参数|返回示例|响应示例|返回样例|响应样例)\s*[:：]?\s*(.*)$/);
  if(h){
   pending=h[1];section='';
   if(/参数$/.test(pending)){section=pending==='请求参数'?'in':'out';pending='';continue}
   if(/^(返回|响应)(示例|样例)$/.test(pending))pending='';
  }
  const value=h?h[2]:line;
  if(!value)continue;
  if(/^[\[{]/.test(value)){
   if(sample)throw Error('请只保留一个返回示例。');
   let depth=0,quoted=false;
   const chunk=[];
   do{
    const part=!chunk.length&&h?lines[i].slice(lines[i].search(/[\[{]/)):lines[i];
    chunk.push(part);
    for(let j=0;j<part.length;j++){
     const c=part[j];
     if(quoted&&c==='\\'){j++;continue}
     if(c==='"')quoted=!quoted;
     if(!quoted)depth+=Number(c==='['||c==='{')-Number(c===']'||c==='}');
    }
   }while(depth>0&&++i<lines.length);
   sample=chunk.join('\n');section=pending='';continue;
  }
  if(pending){
   if(pending==='接口名称'){
    if(sensitive.test(value))reject();
    name=value.slice(0,80);
   }
   else if(/地址|请求示例/.test(pending)){
    const address=value.replace(/^GET\s+/i,'').trim();
    if(!/^https:\/\//i.test(address)||/\s/.test(address))throw Error('请求地址或示例必须是单个 HTTPS 地址。');
    urls.push(splitAddress(address));
   }else if(/方式|方法/.test(pending)){
    const m=value.toUpperCase();
    if(!['GET','POST'].includes(m)||method&&method!==m)throw Error('仅支持明确的 GET 或只读 POST JSON。');
    method=m;
   }else format=value.toLowerCase();
   pending='';continue;
  }
  if(/^https:\/\//i.test(line)){urls.push(splitAddress(line));continue}
  if(!section||/^(参数名|字段名|名称|参数\s|字段\s|是否必|参数类型|参数说明)/.test(line))continue;
  const [key,flag,...words]=line.split(/[|\s]+/);
  if(sensitive.test(key)||sensitive.test(words.join(' ')))reject();
  if(!/^[\p{L}\p{N}_-]{1,64}$/u.test(key))continue;
  if(!flag)continue;
  const map=section==='in'?requests:outputs;
  if(map.has(key))throw Error('表格中存在重复字段，请检查是否粘贴了多个接口。');
  const required=/^(是|必填|必须|true|yes|1)$/i.test(flag);
  if(section==='in'&&!required&&!/^(否|选填|可选|false|no|0)$/i.test(flag))throw Error('请求参数表请按「名称、是否必需、说明」粘贴。');
  map.set(key,{key,required,type:flag,desc:words.join(' ').slice(0,80)});
 }
 const site=urls[0];
 for(const u of urls){
  if(u.host!==site.host||u.path!==site.path)throw Error('请求地址与示例不一致，请只保留一个接口。');
  if(sensitive.test(decodeURIComponent(u.path)))reject();
  for(const [key,value] of Object.entries(u.query)){
   if(sensitive.test(key)||sensitive.test(value)||/[:][/][/]|@|[%\\\x00-\x1f]/.test(value))reject();
   if(!/^[\p{L}\p{N}_-]{1,64}$/u.test(key)||value.length>512)throw Error('示例参数名或长度无效。');
   if(!requests.has(key))requests.set(key,{key,desc:'请求示例',required:false});
   const param=requests.get(key);
   if(param.value!==undefined&&param.value!==value)throw Error('示例参数值冲突，请保留一个示例。');
   param.value=value;
  }
 }
 if(requests.size>20||outputs.size>64)throw Error('参数表过长，请精简后再导入。');
 if(!site&&!requests.size&&!outputs.size&&!sample)throw Error('未识别地址、参数表或 JSON 示例。');
 let list=false;
 if(sample){
  let obj;
  try{obj=JSON.parse(sample)}catch{throw Error('请输入完整 JSON 示例，移除注释和多余文字。')}
  function inspect(value,prefix,depth){
   if(depth>16)throw Error('返回示例嵌套过深。');
   if(typeof value==='string'&&sensitive.test(value))reject();
   if(!value||typeof value!=='object')return;
   for(const [key,v] of Object.entries(value)){
    if(sensitive.test(key))reject();
    const path=prefix?prefix+'.'+key:key;
    if(v&&typeof v==='object')inspect(v,path,depth+1);
    else if(!Array.isArray(value)&&/^[\p{L}\p{N}_-]+$/u.test(key)){
     if(!outputs.has(key)&&outputs.size<64)outputs.set(key,{key,desc:'',type:typeof v});
     const out=outputs.get(key);
     if(out&&!out.path)out.path=path;
    }
   }
  }
  inspect(obj,'',0);
  try{cardArrays(sample);list=true}catch{/* Not an object list. */}
 }
 return {site,method,format,name,requests:[...requests.values()],outputs:[...outputs.values()],sample,list};
}

function setupImport(apply){
 const source=$('docText'),preview=$('docPreview'),error=$('docError');
 source.oninput=()=>{preview.replaceChildren();error.textContent=''};
 $('docRead').onclick=()=>{
  source.oninput();
  try{
   const doc=parseDocument(source.value);
   const {site,method,format,requests,outputs,list}=doc;
   preview.append(node('strong','',[method||'请核对请求方式',site?'https://'+site.host+site.path:'需手填地址',format].join(' · ')));
   if(method==='POST')preview.append(node('small','danger','仅限只读 JSON 请求；示例参数将作为 JSON 请求体，保存前核对。'));
   if(outputs.length&&!doc.sample)preview.append(node('small','','仅有字段表，无法确定嵌套路径。请补充 JSON 示例，或在第三步手动核对字段。'));
   const controls=requests.map(p=>{
    const line=node('div','docParam'),mode=node('select'),value=node('input');
    const label=node('label','',p.key+' · '+(p.required?'必填':'可选'));
    label.append(node('small','',p.desc));
    for(const [id,title] of Object.entries({fixed:'固定参数',chat:'聊天动态输入',optional:'用户可选（填值才传）',skip:'不传递'})){
     if(!p.required||['fixed','chat'].includes(id))mode.add(new Option(title,id));
    }
    mode.value=p.value!==undefined?'fixed':p.required?'chat':'optional';
    value.value=p.value??'';value.placeholder='参数值';value.maxLength=512;
    mode.onchange=()=>{value.disabled=['chat','skip'].includes(mode.value)};
    mode.onchange();line.append(label,mode,value);preview.append(line);
    return {p,mode,value};
   });
   const mapping=node('select');
   mapping.add(new Option('保留手动配置','manual'));
   if(list)mapping.add(new Option('JSON 列表图 · 多条合一张','card'));
   if(format.includes('json')||doc.sample)mapping.add(new Option('结构化数据 · 请核对路径','json'));
   for(const kind of ['text','image','video'])mapping.add(new Option(labels[kind]+' · 直接返回',kind));
   for(const [i,out] of outputs.entries()){
    const media=/^(image|img|pic|cover|video|link|url|src)$/i.test(out.key);
    const title=[out.path||out.key,out.type,out.desc].filter(Boolean).join(' · ');
    preview.append(node('small','',title+(media?' · 媒体或链接默认关闭':'')));
    if(!media)mapping.add(new Option('文本 · '+title,'field:'+i));
    if(/^(image|img|pic|cover|video)$/i.test(out.key)){
     const kind=out.key==='video'?'video':'image';
     mapping.add(new Option(labels[kind]+' · 同域地址 '+title,kind+':'+i));
    }
   }
   mapping.value=list?'card':doc.sample||format.includes('json')?'json':/image|图片/.test(format)?'image':/video|视频/.test(format)?'video':/text|文本/.test(format)?'text':'manual';
   preview.append(node('strong','','交付建议'),mapping,node('small','','媒体需另选并审查，外链不交付。应用将替换对应草稿；聊天输入最多一个。'));
   preview.append(button('应用草稿，继续核对',()=>{
    try{
     const query=Object.create(null);
     let input='';
     for(const {p,mode,value} of controls){
      const v=value.value.trim();
      if(mode.value==='skip'||mode.value==='optional'&&!v)continue;
      if(mode.value==='chat'){
       if(input)throw Error('聊天输入只能有一个，其他必填项请设为固定参数。');
       input=p.key;continue;
      }
      if(!v)throw Error('请填写 '+p.key+' 的值。');
      if(/token|bearer\s|secret|password|ghp_|github_pat_|sk-[\w-]{12,}|:\/\/|@/i.test(v))throw Error('参数值疑似敏感信息，已阻止导入。');
      query[p.key]=/^(count|limit|size|page|offset|pagesize)$/i.test(p.key)&&/^(0|[1-9]\d{0,8})$/.test(v)?Number(v):v;
     }
     const [kind,index]=mapping.value.split(':');
     apply(doc,query,input,kind,outputs[index]);
     source.value='';source.oninput();$('docImport').open=false;
    }catch(e){error.textContent=e.message}
   },'primary'));
  }catch(e){error.textContent=e.message}
 };
}
