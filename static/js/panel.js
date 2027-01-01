const $=id=>document.getElementById(id);
const pages=['能力目录','服务平台','适配实验室','聊天授权','调用记录','分类管理','安全审查'];
const tips=['按用途归类，点击接口旁的分类可移动。点击审查结论查看风险，聊天开关可单独设置。','绑定 HTTPS 域名。暂停服务平台不会改变单个接口的开关。','粘贴脱敏样本，选择要交给猫娘的内容。分析只在本页进行。','允许猫娘在对话中调用指定接口。停用接口后授权仍保留。','仅保留本次运行最近 80 次通用接口调用，不记录原文和响应。','分类与服务平台相互独立。停用分类不会重置单个接口的开关。','保存时自动检查，点击审查可随时复查。审查不等于授权。'];
const labels={text:'文本',json:'结构化数据',card:'JSON 列表图',image:'图片',video:'短视频',link:'链接解析'};
const paths=['M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z','M3 4h18v6H3zM3 14h18v6H3zM6 7h1M6 17h1','M8 3h8m-6 0v7L4 20h16l-6-10V3M8 14h8','M3 4h18v13H10l-6 4v-4H3zM8 10l3 3 5-6','M3 12a9 9 0 1 0 3-6L3 9m0-5v5h5m4-2v6l4 2'];
paths.push('M3 4h7l3 3h8v13H3zM3 10h18');
paths.push('M12 2L3 6v5q0 7 9 11 9-4 9-11V6zM8 12l3 3 5-6');
const figures={image:'M3 4h18v16H3zM3 17l6-6 5 5 3-3 4 4M15 8h1',text:'M4 6h16M4 12h16M4 18h9',json:'M9 3H6v7l-3 2 3 2v7h3M15 3h3v7l3 2-3 2v7h-3',video:'M3 5h18v14H3zM10 9l5 3-5 3z',link:'M9 15l6-6M10 7l3-3a5 5 0 0 1 7 7l-3 3m-3 3-3 3a5 5 0 0 1-7-7l3-3'};
let state,tab=0,category='',busy=false;
figures.card=figures.image;
const node=(tag,cls='',text='')=>{const e=document.createElement(tag);e.className=cls;e.textContent=text;return e};
function icon(path){const span=node('span');span.innerHTML=`<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="${path}"/></svg>`;return span.firstChild}
function button(text,fn,cls=''){const b=node('button',cls,text);b.type='button';b.onclick=fn;return b}
function toggle(flag,label,action,id){const el=node('input');el.type='checkbox';el.checked=flag;el.setAttribute('aria-label',label);el.onchange=()=>{el.checked=flag;sync({action,id,value:!flag})};return el}
function note(text=''){$('note').textContent=text;$('note').hidden=!text}
async function sync(change){
 if(busy)return;busy=true;document.body.ariaBusy='true';$('master').disabled=true;$('err').textContent='';note(change?.action?.startsWith('review')?'正在本地审查…':'正在处理…');
 const output=change?.action==='test'?$('output'):null;
 if(output)output.textContent='正在测试…';
 try{
 let result;
 const deadline=Date.now()+30000;
 for(let retry=0;;retry++){
  try{result=await run(change);break}
  catch(e){
   if(change||state||e.code!=='NOT_READY')throw e;
   if(retry>=10||Date.now()+2000>=deadline)throw Error('插件尚未就绪，请启动猫枢后点击“刷新配置”。 '+e.message);
   note('正在等待插件启动……（自动重试 '+(retry+1)+'/10）');
   await wait(2000);
  }
 }
 if(result.error)throw Error(result.error);
 if(change?.action==='test'){
  note();
  if(!output||output!==$('output'))return;
  output.replaceChildren();
  if(result.image){const img=node('img');img.src='data:image/jpeg;base64,'+result.image;output.append(img)}
  else if(result.video){
   const video=node('video');
   video.controls=true;video.preload='none';video.playsInline=true;
   video.style.width='100%';video.style.maxHeight='48vh';
   video.onerror=()=>{if(output.contains(video))output.textContent='浏览器无法播放此视频，请检查编码或文件完整性。'};
   video.src='data:video/mp4;base64,'+result.video;
   output.append(video);
  }
  else output.textContent=result.output;
  return;
 }
 const firstLoad=!state;state=result;if(firstLoad)restoreUI(state.preferences||{});if(!state.categories[category])category='';if(change?.row){category='';$('search').value='';$('scope').value='';$('kindFilter').value=''}$('dialog').close();$('master').checked=state.enabled;$('add').disabled=false;note(state.enabled?'':'总开关已关闭。下级开关已保留，测试和聊天均暂停。');render();
 if(change?.action==='review'||change?.row){
  const row=state.rows.find(r=>r.id===change.id);
  if(row)showReview(row,!!change.row);
 }else if(change?.action==='isolate')note('已移入隔离区，测试和聊天已关闭。');
 else if(change?.action==='release')note('已移回使用区。单源和聊天仍关闭，请按需开启。');
 else if(change?.action==='review_all')note(`本地审查完成：共 ${state.rows.length} 个，未向第三方发送请求。`);
 else if(change?.action==='request_permit')note('请在本机系统窗口确认。确认后点击刷新，超时不会新增许可。');
 }catch(e){
  if(output){
   if(output!==$('output')){note();return}
   output.textContent='本次测试失败';
  }
  if(!state){$('mode').textContent='安全状态未知';$('sub').textContent='接口配置未加载，请点击右上角刷新配置。'}
  if($('dialog').open){$('err').textContent=e.message;note()}else note(e.message)
 }
 finally{busy=false;document.body.ariaBusy='false';$('master').disabled=!state}
}
function openForm(title,html,submit){$('form').noValidate=false;$('form').oninput=null;$('heading').textContent=title;$('err').textContent='';$('form').innerHTML=html;$('form').onsubmit=e=>{e.preventDefault();try{submit()}catch(e){$('err').textContent=e.message}};if(!$('dialog').open)$('dialog').showModal()}
function platform(){openForm('添加服务平台',`<label>平台编号<input id="pid" required pattern="[a-z][a-z0-9_]*" placeholder="例如 my_service"></label><label>公网域名<input id="domain" required placeholder="api.example.com"></label><small>只填可信 HTTPS 域名，不含路径、端口或密钥。</small><button class="primary">保存平台</button>`,()=>sync({action:'platform_add',id:$('pid').value.trim(),host:$('domain').value.trim()}))}
const title=r=>r.name||((r.theme==='anime'?'二次元':'萌系')+(r.shape==='portrait'?'竖屏':'横屏')+'壁纸');
function sourceStatus(r){
 if(r.quarantine)return '隔离中';
 if(r.kind==='link'||r.review.problems.length)return '已停用';
 if(!state.enabled||!r.enabled||state.blockedCategories.includes(r.category)||state.disabled.includes(r.provider))return '已停用';
 if(!state.direct&&r.permit==='blocked')return '待许可';
 return r.chat&&(state.direct||r.permit==='chat')?'已授权':'仅测试';
}
function editWallpaper(row={},copy=false){
 const legacy=!!row.theme,existing=!!row.id&&!copy,locked=existing&&row.builtin;
 openForm(locked?'内置来源详情':existing?'编辑接口':legacy?'复制壁纸来源':'接入 API',`<fieldset id="inputs"><legend>能力定义</legend>
 <div class="grid"><label>平台<select id="provider" required></select></label><label>接口编号<input id="id" required pattern="[a-z][a-z0-9_]*" placeholder="如 city_lookup_1"></label></div>
 ${legacy?'<div class="grid"><label>壁纸主题<select id="theme"><option value="anime">二次元</option><option value="moe">萌系</option></select></label><label>方向<select id="shape"><option value="landscape">横屏</option><option value="portrait">竖屏</option></select></label></div>':`<div class="grid"><label>名称<input id="name" required placeholder="如 城市查询"></label><label>能力编号 · 相同编号可换源<input id="capability" required pattern="[a-z][a-z0-9_]*" placeholder="city_lookup"></label></div><label>何时使用<input id="description" placeholder="向猫娘说明用途与所需输入"></label>`}</fieldset>
 <fieldset id="req"><legend>请求与参数</legend><div class="grid"><label>请求方式<select id="method"><option>GET</option><option value="POST">POST · JSON</option></select></label><label>请求路径<input id="path" required placeholder="/v1/search"></label></div><small id="url"></small>
 <label>固定参数 · JSON 对象<textarea id="query" rows="2" spellcheck="false"></textarea></label>
 ${legacy?'':`<div class="grid"><label>聊天输入映射到<input id="input" placeholder="如 keyword，留空不传"></label><label>优先级 · 越大越优先<input id="priority" type="number" min="0" max="100" required></label></div>`}</fieldset>
 <fieldset id="response"><legend>响应与交付</legend><div class="grid"><label>返回类型<select id="kind"></select></label><label>JSON 字段路径<input id="field" placeholder="如 data.items.0.title"></label></div><small id="delivery"></small></fieldset>
 <small>仅限无需认证的只读服务，不填密钥。通用接口保存后请重新启用并授权。</small><div class="actions" id="ops"></div>`,()=>{
 const read=id=>$(id).value.trim();const r={id:read('id'),provider:read('provider'),path:read('path'),query:JSON.parse(read('query')||'{}')};
 if(legacy)Object.assign(r,{theme:read('theme'),shape:read('shape'),field:read('field')?read('field').split('.'):[]});
 else Object.assign(r,{name:read('name'),description:read('description'),capability:read('capability'),input:read('input'),priority:Number(read('priority')),kind:read('kind'),field:read('field'),method:read('method')});
 sync({action:(legacy?'':'service_')+(existing?'edit':'add'),id:r.id,row:r});
 });
 for(const p of legacy?state.fixed:Object.keys(state.platforms))$('provider').add(new Option(p,p));
 for(const [v,t] of Object.entries(labels))$('kind').add(new Option(t,v));
 for(const [k,v] of Object.entries(row))if(['theme','shape','provider','path','id','method','input','priority','name','capability','description','kind'].includes(k)&&$(k))$(k).value=v;
 if(!legacy)$('priority').value=row.priority??50;
 $('id').disabled=existing;if(copy)$('id').value=row.id+'_copy';$('field').value=legacy?row.field.join('.'):row.field||'';$('query').value=JSON.stringify(row.query||{});
 if(legacy){$('kind').value='image';$('kind').disabled=$('method').disabled=true}
 const update=()=>{$('url').textContent='https://'+state.platforms[$('provider').value]+($('path').value||'/');$('delivery').textContent=({text:'纯文本交给猫娘；填字段时从 JSON 提取。',json:'将结构化数据交给猫娘组织回复。',image:'直返留空；填字段时取图片地址，提交聊天图片。',video:'仅面板预览 MP4。',link:'将解析出的 HTTPS 链接交给猫娘。'})[$('kind').value]};
 $('form').oninput=update;update();
 if(locked){for(const k of ['inputs','req','response'])$(k).disabled=true}else $('ops').append(node('button','primary','保存接口'));
 if(existing){$('ops').append(button('复制为新接口',()=>edit(row,true)));if(!locked)$('ops').append(button('删除接口',()=>{if(confirm('删除此接口？'))sync({action:legacy?'delete':'service_delete',id:row.id})},'danger'))}
}
function test(r){openForm('测试 · '+title(r),`<pre id="testUrl"></pre>${r.input?'<label>模拟输入<input required id="testVal" maxlength="500"></label>':''}<small>使用已保存规则发起一次请求，不发送到聊天。</small><button class="primary">执行测试</button><pre id="output">等待响应</pre>`,()=>sync({action:'test',id:r.id,value:$('testVal')?.value||''}));$('testUrl').textContent=(r.method||'GET')+' https://'+r.host+r.path}
function lab(){const box=node('div','pad');$('page').append(box);box.innerHTML=`<strong>响应样本</strong><textarea id="sample" rows="7" maxlength="65536" aria-label="响应样本"></textarea><div class="pick" id="pick"></div><label>当前提取路径 <input id="route" placeholder="单击上方字段"></label><pre id="read"></pre><div class="actions"><button id="adopt" class="primary">用这个字段接入 API</button></div>`;
 $('sample').value=JSON.stringify({data:{items:[{title:'示例标题',url:'https://media.example.org/video.mp4'}]}},null,2);
 function analyze(){const raw=$('sample').value;$('pick').replaceChildren();$('route').value='';$('read').textContent='';let data;
 try{data=JSON.parse(raw)}catch{$('read').textContent='未识别为 JSON，将按纯文本处理。';return}
 function walk(v,path){if(path.length>12||$('pick').childElementCount>=48)return;
 if(v!==null&&typeof v==='object'){for(const [k,t] of Object.entries(v))if(/^[\p{L}\d_-]+$/u.test(k))walk(t,[...path,k]);return}
 $('pick').append(button(path.join('.')||'根值',()=>{$('route').value=path.join('.');$('read').textContent=String(v)}))}
 walk(data,[]);$('pick').firstChild?.click()}
 $('route').readOnly=true;$('sample').oninput=analyze;analyze();$('adopt').onclick=()=>edit({field:$('route').value,kind:/\.mp4\b/.test($('read').textContent)?'video':/^https:/.test($('read').textContent)?'link':'text'});
}
function render(){if(!state)return;persistUI();const root=$('page');root.replaceChildren();$('title').textContent=pages[tab];$('sub').textContent=tips[tab];$('nav').replaceChildren();
 $('work').dataset.page=tab;
 $('columns').hidden=![0,3].includes(tab);
 $('columns').replaceChildren(...['接口 / 平台','分类','返回类型','权限',tab===3?'聊天授权':'操作'].map(x=>node('span','',x)));
 $('health').disabled=false;
 $('accessMode').disabled=false;
 $('accessMode').textContent=state.direct?'改用受控出口':'按开关使用';
 $('accessMode').onclick=chooseAccess;
 $('mode').textContent=window.demoMode?'离线演示':state.direct?'按开关使用 · HTTPS 直连':!state.controller?'受控出口 · 控制器离线':!state.policyReady?'出口未配置':'出口按请求核验';
 $('health').onclick=()=>$('nav').querySelector('[data-page="6"]').click();
 for(const i of [0,5,1,2,3,6,4]){
 const p=pages[i];if(i===0||i===3)$('nav').append(node('small','navLabel',i===0?'接口管理':'权限与运行'));
 const b=button(p,()=>{tab=i;category='';$('search').value='';$('scope').value='';$('kindFilter').value='';render()},tab===i?'current':'');b.dataset.page=i;b.setAttribute('aria-current',tab===i?'page':'false');b.prepend(icon(paths[i]));if(i===6){const n=state.rows.filter(r=>r.review.problems.length||r.review.warnings.length).length;if(n)b.append(node('span','pending',n))}$('nav').append(b)}
 $('add').hidden=tab>1;$('add').textContent=tab===1?'＋ 添加平台':'＋ 接入 API';$('add').onclick=tab===1?platform:()=>edit();$('filter').hidden=$('tabs').hidden=![0,3].includes(tab);
 if(state.issues?.length)note('已隔离异常配置：'+state.issues.slice(0,3).join('；'));
 if(tab===6)return securityPage(root);
 if(tab===5){$('add').hidden=false;$('add').textContent='＋ 新建分类';$('add').onclick=()=>categoryForm();return categoryPage(root)}
 if(tab===2)return lab();
 if(tab===1){for(const [id,host] of Object.entries(state.platforms)){const e=node('article'),info=node('div','grow');info.append(node('strong','',id),node('small','',host));e.append(icon(paths[1]),info,`${state.rows.filter(r=>r.provider===id).length} 个接口`);e.append(id===state.defaultPlatform?node('span','badge','默认平台'):button('设为默认',()=>sync({action:'default_platform',id})));if(!state.fixed.includes(id))e.append(button('移除',()=>{if(confirm('移除此平台？'))sync({action:'platform_delete',id})}));e.append(toggle(!state.disabled.includes(id),id,'provider',id));root.append(e)}return}
 if(tab===4){for(const event of state.events){const e=node('article');e.append(node('small','',event.time),node('strong','grow',event.id),event.origin,event.ms+' ms',event.status);root.append(e)}if(!root.childNodes.length)root.append(node('div','pad','暂无通用调用记录。测试一个自定义接口后刷新查看。'));return}
 $('tabs').replaceChildren();for(const [k,t] of Object.entries({'':'全部',...state.categories})){$('tabs').append(button(t+' '+state.rows.filter(r=>!k||r.category===k).length,()=>{category=k;render()},category===k?'current':''))}
 for(const r of state.rows){const kind=r.kind||'image',label=title(r)+(kind==='link'?'（暂不支持）':''),st=sourceStatus(r);if(category&&r.category!==category||$('kindFilter').value&&$('kindFilter').value!==kind||$('scope').value&&st!==$('scope').value||![label,state.categories[r.category],r.provider,r.id,r.capability,r.host].join(' ').toLowerCase().includes($('search').value.toLowerCase().trim()))continue;
 const e=node('article'),g=node('div','glyph '+kind),details=node('div','grow'),buttons=node('div','actions');g.append(icon(figures[kind]));details.append(node('strong','',label),node('small','',r.provider+' / '+(r.capability||r.id)+' · '+(r.builtin?'内置':'自定义')));
 e.className='entry';e.dataset.status=st;const type=node('div','kind',labels[kind]);type.append(node('small','',r.method||'GET'));e.append(g,details,button(state.categories[r.category]||'未分类',()=>chooseCategory(r.id),'catChip'),type,node('span','tag '+(st==='已授权'?'yes':''),st));
 if(r.quarantine){
  buttons.append(button('查看隔离原因',()=>showReview(r,false,true)));
  if(!r.builtin)buttons.append(button('编辑',()=>edit(r)));
 }else if(tab===3&&kind==='video')buttons.append(riskButton(r),'仅面板预览');
 else if(tab===3)buttons.append(riskButton(r),'允许猫娘使用',toggle(r.chat,label+' 授权','chat',r.id));else{
  if(st!=='待许可'){
   const first=button('测试',()=>test(r));
   first.disabled=st==='已停用';
   buttons.append(first);
  }
  buttons.append(riskButton(r));
  buttons.append(button(r.builtin?'详情':'编辑',()=>edit(r)),toggle(r.enabled,label,'source',r.id));
 }e.append(buttons);root.append(e)}
 if(!root.childNodes.length){$('columns').hidden=true;const empty=node('div','pad empty');empty.append(icon(paths[0]),node('strong','','没有匹配的接口'),button('清除筛选',()=>$('nav').querySelector('.current').click()));root.append(empty)}
}
for(const [k,v] of Object.entries(labels))$('kindFilter').add(new Option(v,k));
$('kindFilter').onchange=render;
$('dialog').onclose=()=>{$('output')?.querySelector('video')?.pause();$('form').oninput=null};$('close').onclick=()=>$('dialog').close();$('master').onchange=()=>{const value=$('master').checked;$('master').checked=state.enabled;sync({action:'global',value})};$('refresh').onclick=()=>sync();$('search').oninput=render;$('scope').onchange=render;
const skinNames=['glass','blueprint','candy','retro','diner','deepsea','swiss','postal','ink','anime','guofeng'];
function useSkin(name){
 const skin=skinNames.includes(name)?name:'glass';
 document.documentElement.dataset.skin=skin;
 if($('skin'))$('skin').value=skin;
 try{localStorage.setItem('neko-nexus-skin',skin)}catch{}
}
if($('skin'))$('skin').onchange=()=>useSkin($('skin').value);
let savedSkin='glass';
try{savedSkin=localStorage.getItem('neko-nexus-skin')||'glass'}catch{}
try{const q=new URLSearchParams(location.search).get('skin');if(q)savedSkin=q}catch{}
useSkin(savedSkin);
function theme(dark){
 document.documentElement.dataset.theme=dark?'dark':'light';
 $('appearance').replaceChildren(icon(dark?'M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1 1m12 12 1 1M5 19l1-1M18 6l1-1M17 12a5 5 0 1 1-10 0 5 5 0 1 1 10 0':'M20 15a9 9 0 0 1-11-11A9 9 0 1 0 20 15Z'));
 $('appearance').title=dark?'切换浅色':'切换深色';
}
let themeChoice='system';
const prefersDark=()=>window.matchMedia?.('(prefers-color-scheme: dark)').matches||false;
const storeUI=preferenceWriter(value=>run({action:'preferences',value}),()=>note('界面偏好未写入，请检查目录权限。'));
function persistUI(initial=false){
 if(!state||window.demoMode)return;
 return storeUI({skin:document.documentElement.dataset.skin,theme:themeChoice,tab,category,kind:$('kindFilter').value,scope:$('scope').value},initial);
}
function restoreUI(p){
 tab=pages[p.tab]?p.tab:0;
 category=Object.hasOwn(state.categories,p.category)?p.category:'';
 $('scope').value=p.scope||'';$('kindFilter').value=p.kind||'';
 if(p.skin)useSkin(p.skin);
 themeChoice=p.theme||'system';
 theme(themeChoice==='dark'||(themeChoice==='system'&&prefersDark()));
 persistUI(true);
}
theme(prefersDark());
$('appearance').onclick=()=>{themeChoice=document.documentElement.dataset.theme==='dark'?'light':'dark';theme(themeChoice==='dark');persistUI()};
if($('skin'))$('skin').onchange=()=>{useSkin($('skin').value);persistUI()};
sync();
