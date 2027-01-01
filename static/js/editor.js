function chooseCategory(id){
 const row=state.rows.find(r=>r.id===id);
 openForm('移动接口',`<strong id="moving"></strong><label>用途分类<select id="moveTo"></select></label><button class="primary">保存分类</button>`,()=>sync({action:'classify',id,value:$('moveTo').value}));
 $('moving').textContent=title(row);
 for(const [k,v] of Object.entries(state.categories))$('moveTo').add(new Option(v,k,false,k===row.category));
}
function categoryForm(id){
 openForm(id?'重命名分类':'新建分类',`<label>分类名称<input id="catName" maxlength="24" placeholder="如 旅行与出行" required></label><button class="primary">保存分类</button>`,()=>sync({action:id?'category_rename':'category_add',id:id||'',value:$('catName').value.trim()}));
 $('catName').value=state.categories[id]||'';
}
function categoryPage(root){
 for(const [id,name] of Object.entries(state.categories)){
  const line=node('article'), info=node('div','grow'), actions=node('div','actions');
  const count=state.rows.filter(r=>r.category===id).length;
  const fixed=state.presets.includes(id);
  info.append(node('strong','',name),node('small','',`${fixed?'预设':'自定义'} · ${count} 个接口`));
  actions.append(id===state.defaultCategory?node('span','badge','默认分类'):button('设为默认',()=>sync({action:'category_default',id})),button('改名',()=>categoryForm(id)));
  if(!fixed)actions.append(button('删除',()=>{if(confirm(`删除「${name}」？${count} 个接口将移到未分类，不会删除。`))sync({action:'category_delete',id})},'danger'));
  actions.append(toggle(!state.blockedCategories.includes(id),name,'category_switch',id));
  line.append(info,actions);root.append(line);
 }
}
function splitAddress(raw){
 const u=new URL(raw.trim());
 if(u.protocol!=='https:'||u.username||u.password||u.port||u.hash||!u.hostname.includes('.'))throw Error('请粘贴不带凭证、端口或片段的 HTTPS 地址。');
 const query=Object.create(null);
 for(const [key,value] of u.searchParams){
  if(/token|secret|password|authorization|apikey|cookie|(?:^|[_-])(?:key|auth|pwd|sid|session)(?:$|[_-])/i.test(key))throw Error('地址里可能有密钥，请先移除敏感参数。');
  if(key in query)throw Error('检测到重复参数，请分别核对后再填写。');
  query[key]=value;
 }
 return {host:u.hostname,path:u.pathname,query};
}
function edit(row={},copy=false){
 if(row.theme){
  editWallpaper(row,copy);
  if(state.imageOptions){
   for(const k of ['theme','shape']){
    $(k).replaceChildren(...Object.entries(state.imageOptions[k+'s']).map(([id,name])=>new Option(name,id,false,id===row[k])));
   }
  }
  return;
 }
 const existing=!!row.id&&!copy;
 const read=k=>$(k).value.trim();
 const uid=()=>Math.random().toString(36).slice(2,10);
 const code=existing?row.id:'api_'+uid();
 let step=0;
 openForm(existing?'编辑接口':copy?'复制接口':'接入 API',`
 <div id="progress"></div>
 <div class="steps">
 <fieldset id="stage0">
  <details id="docImport" class="paste">
   <summary>智能导入 API 文档</summary>
   <small>复制一个接口的脱敏文档：请求地址、示例、参数表和 JSON 示例。仅本页分析，不联网。请勿粘贴密钥。</small>
   <textarea id="docText" rows="6" spellcheck="false" maxlength="262144" placeholder="请求地址 https://api.example.org/news&#10;请求示例 https://api.example.org/news?count=10&#10;请求方式 GET&#10;返回格式 JSON"></textarea>
   <button id="docRead" type="button">识别文档</button>
   <div id="docPreview"></div><p id="docError" class="danger" role="alert"></p>
  </details>
  <small id="docStatus" role="status"></small>
  <label>接口名称<input id="apiName" maxlength="80" placeholder="如 城市天气、每日插画" required></label>
  <div><div class="caption">用途分类</div><div class="choices" id="categories"></div></div>
  <label id="customName" hidden>新分类名称<input id="newCategory" maxlength="24" placeholder="输入自定义分类名称"></label>
  <div class="line"><label class="grow">服务平台<select id="provider"></select></label><button id="newPlatform" type="button">＋ 自定义</button></div>
  <div class="grid" id="providerFields" hidden><label>平台编号<input id="platformKey" maxlength="64" placeholder="例如 my_api"></label><label>公网域名<input id="host" placeholder="api.example.org"></label></div>
  <div class="paste"><label>粘贴完整 API 地址<span class="hint">选填，自动拆分域名、路径和参数</span></label><div class="line"><input class="grow" id="urlBox" aria-label="完整 HTTPS 地址" placeholder="https://api.example.org/search?q=cat"><button id="parseUrl" type="button">识别</button></div></div>
  <label class="remember"><input id="remember" type="checkbox">将当前分类与平台设为下次默认</label>
 </fieldset>
 <fieldset id="stage1" hidden>
  <div class="grid"><label>请求方式<select id="method"><option>GET</option><option value="POST">POST · JSON</option></select></label><label>请求路径<input required id="path" placeholder="/v1/search" maxlength="180"></label></div>
  <pre id="address"></pre>
  <label>聊天输入对应的参数名<input id="input" placeholder="例如 keyword；无需输入时留空"></label>
  <div><div class="line"><strong>固定参数</strong><button type="button" id="addParam">＋ 参数</button></div><div id="params"></div></div>
  <small>仅使用无需密钥的只读接口。固定参数与聊天输入不能重名。</small>
 </fieldset>
 <fieldset id="stage2" hidden>
  <div><div class="caption">交付给猫娘的内容</div><div class="choices" id="types"></div></div>
  <label id="imageModeLabel" hidden>图片返回方式<select id="imageMode"><option value="raw">直接返回图片（含随机图）</option><option value="json">JSON 中的图片地址</option></select></label>
  <label id="fieldLabel">JSON 字段路径<input id="field" placeholder="如 data.items.0.title；直返时留空"></label><small id="delivery"></small>
 <div id="cardForm" hidden>
  <label>粘贴脱敏 JSON 返回示例（仅本页分析，不保存）<textarea id="cardSample" rows="3" maxlength="262144" placeholder='{"data":[{"title":"今日新闻","brief":"摘要","time":"12:30"}]}'></textarea></label>
  <div class="line"><button type="button" id="detect">识别列表</button><select class="grow" id="arrayPath" aria-label="列表路径"></select></div>
  <small>勾选 1–4 个字段，第一项为标题。可上移排序、修改标签，不加载图片或外链。</small>
  <div id="columns"></div>
  <label>最多展示条数（1–10）<input type="number" id="cardLimit" min="1" max="10"></label>
  <small>内容预览 · 长文在成图时省略，实际效果请保存后测试</small><pre id="cardPreview"></pre>
 </div>
  <label>什么时候使用<input id="description" maxlength="180" placeholder="告诉猫娘适用场景、需要什么输入"></label>
  <label>主人平时怎么说<input id="aliases" placeholder="借书、找本书、查馆藏"></label>
  <small>用顿号或逗号分开，最多十个。仅供本地匹配，不会把这句话发给接口。</small>
  <label>需要主人提供什么<input id="hint" maxlength="80" placeholder="只需要书名，不要借阅证号"></label>
  <details id="advanced"><summary>高级设置 · 备用源与优先级</summary><div class="grid"><label>接口编号<input id="id" pattern="[a-z][a-z0-9_]*" maxlength="64" required></label><label>优先级<input type="number" min="0" max="100" id="priority" required></label></div><label>能力编号<input id="capability" list="capabilities" pattern="[a-z][a-z0-9_]*" maxlength="64" required></label><datalist id="capabilities"></datalist><small>使用相同能力编号可组成备用源。编号只用小写字母、数字与下划线。</small></details>
  <div id="summary"></div><small>保存即自动审查，不联网。修改现有规则将暂停该接口。</small>
 </fieldset></div>
 <div class="wizardFoot"><div class="actions" id="extras"></div><div class="grow"></div><button type="button" id="back">上一步</button><button class="primary" id="forward">下一步</button></div>`,advance);
 $('form').noValidate=true;
 let cat=row.category||category||state.defaultCategory,kind=row.kind||'text';
 function choices(where,items,current,select){
  $(where).replaceChildren();
  for(const [id,label] of Object.entries(items)){
   const b=button(label,()=>{select(id);choices(where,items,id,select)},id===current?'chosen':'');
   if(where==='types'&&id==='link'){b.disabled=true;b.textContent+='（暂不支持）'}
   b.setAttribute('aria-pressed',String(id===current));$(where).append(b);
  }
 }
 choices('categories',{...state.categories,new:'＋ 自定义'},cat,id=>{cat=id;$('customName').hidden=id!=='new';if(id==='new')$('newCategory').focus()});
 $('imageMode').value=row.field?'json':'raw';
 const descriptions=new Map();
 const cardConfig=setupCards(row,descriptions);
 function kindChanged(id){
  kind=id;
  const media=kind==='image'||kind==='video';
  const raw=media&&$('imageMode').value==='raw';
  $('imageModeLabel').hidden=!media;
  $('imageModeLabel').firstChild.textContent=kind==='video'?'视频返回方式':'图片返回方式';
  $('imageMode').options[0].textContent=kind==='video'?'直接返回 MP4（含随机视频）':'直接返回图片（含随机图）';
  $('imageMode').options[1].textContent=kind==='video'?'JSON 中的视频地址':'JSON 中的图片地址';
  $('fieldLabel').hidden=raw||kind==='card';
  $('cardForm').hidden=kind!=='card';
  $('delivery').textContent=kind==='card'?'将多条记录合成一张聊天图片，不逐条发送。':kind==='video'?(raw?'直接读取视频。':'填写同域 HTTPS 视频地址字段，例如 data.url。')+'仅限 GET、3 MiB 以内 MP4。默认隔离，确认风险后可在面板手动播放，不发到聊天。':
   raw?'直接读取 JPEG、PNG 或 WebP。随机图通常使用 GET，无需聊天输入或 JSON 样本。':
   ({text:'随机文字直接返回纯文本时留空。若接口返回 JSON，填写文字字段，例如 data.text。',json:'留空时交付整个 JSON。',image:'填写图片地址所在字段，例如 data.url。仅接受同域 HTTPS 地址。',link:'暂不支持外链。'})[kind];
 }
 $('imageMode').onchange=()=>kindChanged(kind);
 choices('types',labels,kind,kindChanged);kindChanged(kind);
 $('aliases').value=(row.aliases||[]).join('、');$('hint').value=row.hint||'';
 $('apiName').value=(row.name||'')+(copy?' 副本':'');$('id').value=code;$('id').disabled=existing;
 $('capability').value=row.capability||code;$('priority').value=row.priority??50;
 for(const cap of new Set(state.rows.map(r=>r.capability).filter(Boolean)))$('capabilities').append(new Option(cap,cap));
 for(const k of ['description','input','field','path'])$(k).value=row[k]||'';
 $('method').value=row.method||'GET';
 for(const [id,host] of Object.entries(state.platforms))$('provider').add(new Option(`${id} · ${host}`,id));
 $('provider').add(new Option('自定义新平台','+'));
 $('provider').value=row.provider||state.defaultPlatform||Object.keys(state.platforms)[0]||'+';
 function updateHost(){const custom=read('provider')==='+';$('providerFields').hidden=!custom;$('newPlatform').hidden=custom;address()}
 $('provider').onchange=updateHost;
 $('newPlatform').onclick=()=>{$('provider').value='+';updateHost();$('host').focus()};
 function address(){$('address').textContent=read('method')+'  https://'+(read('provider')==='+'?read('host'):state.platforms[read('provider')])+(read('path')||'/')}
 updateHost();$('form').oninput=address;
 function parameter(key='',v=''){
  const line=node('div','param'),k=node('input'),val=node('input'),type=node('select');
  k.placeholder='参数名';k.value=key;val.placeholder='参数值';val.value=String(v);
  for(const [t,label] of Object.entries({string:'文本',number:'数字',boolean:'布尔'}))type.add(new Option(label,t));type.value=typeof v;
  line.append(k,type,val,button('移除',()=>line.remove()));$('params').append(line);
 }
 function fill(obj){$('params').replaceChildren();for(const [k,v] of Object.entries(obj))parameter(k,v)}
 fill(row.query||{});$('addParam').onclick=()=>parameter();
 function parse(){
  const info=splitAddress(read('urlBox'));
  applySite(info);
 }
 function applySite(info){
  const match=Object.keys(state.platforms).find(k=>state.platforms[k]===info.host);
  $('provider').value=match||'+';
  if(!match){$('host').value=info.host;$('platformKey').value='site_'+info.host.replace(/[^a-z0-9]/g,'_').slice(0,50)}
  $('path').value=info.path;fill(info.query);updateHost();$('urlBox').value='';$('err').textContent='';$('urlBox').placeholder='已识别 '+info.host+info.path;
 }
 $('parseUrl').onclick=()=>{try{parse()}catch(e){$('err').textContent=e.message}};
 setupImport((doc,query,input,type,out)=>{
  if(doc.site)applySite(doc.site);
  else if(read('urlBox'))parse();
  if(doc.method)$('method').value=doc.method;
  if(doc.name&&!read('apiName'))$('apiName').value=doc.name;
  if(doc.site||doc.requests.length){
   fill(query);$('input').value=input;
  }
  descriptions.clear();
  for(const item of doc.outputs)descriptions.set(item.key,item.desc);
  if(type!=='manual'){
   $('field').value=out?.path||out?.key||'';
   $('imageMode').value=out?'json':'raw';
   if(type==='card'){
    $('cardSample').value=doc.sample;
    $('detect').click();
   }
   kindChanged(type==='field'?'text':type);
   choices('types',labels,kind,kindChanged);
  }
  address();
  $('docStatus').textContent='已应用草稿 · '+$('address').textContent+' · '+labels[kind]+'。请核对名称、分类及后续配置，尚未保存。';
 });
 function params(){
  const q=Object.create(null);
  for(const line of $('params').children){const [k,t,v]=line.children;const key=k.value.trim();if(!key&&!v.value)continue;
   if(!key||key in q||key===read('input'))throw Error('请填写不重复的参数名。');
   if(t.value==='number'&&(!v.value.trim()||!Number.isFinite(Number(v.value))))throw Error('请填写有效数字。');
   if(t.value==='boolean'&&!['true','false'].includes(v.value))throw Error('布尔值请填写 true 或 false。');
   q[key]=t.value==='string'?v.value:JSON.parse(v.value);
  }return q;
 }
 function show(next){
  step=next;$('err').textContent='';$('progress').replaceChildren();
  ['分类与平台','请求参数','响应与交付'].forEach((name,i)=>{
   $('stage'+i).hidden=i!==step;
   const b=button(`${i+1}  ${name}`,()=>show(i),i===step?'chosen':'');b.disabled=i>=step;$('progress').append(b);
  });
  $('back').hidden=step===0;$('forward').textContent=step===2?'保存并审查':'下一步';$('extras').hidden=step!==0;
  $('summary').textContent=(cat==='new'?read('newCategory'):state.categories[cat])+'  /  '+$('address').textContent;
  document.querySelector('.steps').scrollTop=0;
 }
 function advance(){
  if(step===0&&read('urlBox'))parse();
  if(step===0&&!read('apiName'))throw Error('请先为接口取个名字。');
  if(cat==='new'&&!read('newCategory'))throw Error('请填写自定义分类。');
  if(read('provider')==='+'&&(!read('host')||!read('platformKey')))throw Error('请填写新平台编号和域名。');
  if(step===1){if(!read('path').startsWith('/'))throw Error('请求路径应以 / 开头。');params()}
  if(step<2)return show(step+1);
  if(kind==='link')throw Error('请改选支持的交付类型。');
  if(kind==='video'&&read('method')!=='GET')throw Error('请返回上一步，视频仅支持 GET。');
  const custom=read('provider')==='+';
  const r={id:read('id'),name:read('apiName'),kind,query:params(),priority:Number(read('priority')),provider:custom?read('platformKey'):read('provider')};
  for(const k of ['description','input','method','path','field','capability'])r[k]=read(k);
  if(kind==='card')Object.assign(r,cardConfig());
  if(kind==='image'||kind==='video'){
   if($('imageMode').value==='raw')r.field='';
   else if(!r.field)throw Error('请填写 JSON 中媒体地址的字段路径，或选择直接返回。');
  }
  const aliases=[...new Set(read('aliases').split(/[、，,]/).map(x=>x.trim()).filter(Boolean))];
  if(aliases.length)r.aliases=aliases;
  if(r.input&&read('hint'))r.hint=read('hint');
  sync({action:existing?'service_edit':'service_add',id:r.id,row:r,category:cat==='new'?'':cat,newCategory:cat==='new'?read('newCategory'):'',newHost:custom?read('host'):'',remember:$('remember').checked});
 }
 $('back').onclick=()=>show(step-1);
 if(existing)$('extras').append(button('复制',()=>edit(row,true)),button('删除',()=>{if(confirm('删除该接口？'))sync({action:'service_delete',id:row.id})},'danger'));
 show(0);
}
