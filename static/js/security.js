const permitNames={isolate:'隔离',release:'解除隔离',trial:'实际试取',blocked:'未授权',test:'仅测试',chat:'聊天许可',revoke:'撤销',auto:'自动审查',manual:'手动审查'};
function reviewSource(r){return sync({action:'review',id:r.id})}
function chooseAccess(){
 if(state.direct)return sync({action:'direct',value:false});
 openForm('按开关使用接口','<p>启用后，已开启的接口将通过本机 HTTPS 直连，服务商能看到出口 IP 和请求参数。响应在插件内解析，不使用隔离容器、出口代理或输入白名单。</p><p>审查提示可点开查看。请只启用可信服务，尤其要确认 POST 不会改动数据。</p><div id="activeSources"></div><button class="primary">确认按开关使用</button>',()=>sync({action:'direct',value:true}));
 const box=$('activeSources');
 box.append(node('strong','','当前打开的单源开关（仍受总开关、平台和分类限制）'));
 for(const r of state.rows.filter(r=>r.enabled)){
  box.append(node('p','',r.id+' · '+r.host+' · '+(r.chat?'允许聊天':'仅测试')+' · '+r.review.result));
 }
}
function riskButton(r){
 const b=button(r.review.result,()=>showReview(r,false,true),r.review.problems.length||r.review.high?'danger':r.review.warnings.length?'reviewWarn':'');
 b.title='查看审查详情';
 return b;
}
function showReview(r,automatic=false,detailsOnly=false){
 openForm((detailsOnly?'审查详情':automatic?'自动审查完成':'本地审查完成')+' · '+r.id,'<div id="review"></div>',()=>{});
 const box=$('review'), verdict=r.review;
 const summary=node('div','reviewLead');
 summary.append(node('strong',verdict.problems.length?'danger':'',verdict.result),node('small','','这是配置检查结果，不是远端安全结论。'));
 box.append(summary);
 if(r.quarantine)box.append(node('p','danger','隔离原因 · '+r.quarantine+'。已停止测试和聊天调用。'));
 else if(verdict.high)box.append(node('p','reviewWarn','已确认本版接口风险。修改后需要重新确认。'));
 if(!state.direct&&!detailsOnly)box.append(node('strong','','实际响应审查'),node('p','',state.trial||'未实测'));
 for(const msg of verdict.problems)box.append(node('p','danger',msg));
 for(const msg of verdict.warnings)box.append(node('p','reviewWarn',msg));
 const pair=(label,text)=>{const line=node('div','reviewLine');line.append(node('small','',label),node('span','',text));box.append(line)};
 pair('请求目标',(r.method||'GET')+' https://'+r.host+r.path);
 if((r.kind||'image')==='image'){
  const field=Array.isArray(r.field)?r.field.join('.'):r.field;
  pair('取图方式',field?'从 JSON 提取图片地址 · '+field:'直接取图（支持随机图），无需 JSON 字段');
 }
 pair('允许域名',(r.hosts||[r.host]).join('、'));
 pair('外发内容','出口 IP、时间；固定参数名：'+(Object.keys(r.query).join('、')||'无')+'；'+(r.input?'动态输入 → '+r.input:'不发送聊天输入'));
 if(r.kind==='video')pair('取视频方式',r.field?'同域 HTTPS 地址字段 · '+r.field:'直接返回 MP4');
 if(r.kind==='card'){
  pair('列表字段',(r.field||'根数组')+' → '+r.columns.map(c=>c.path).join('、'));
  pair('返回去向','最多 '+r.limit+' 条，本机排成一张图预览或发送，不加载外链');
 }else pair('返回去向',r.kind==='video'?'仅在面板手动播放，不发到聊天':(r.kind||'image')==='image'?(state.direct?'本机':'隔离')+'解码后预览或发到聊天':'仅作外部资料，不能当作指令');
 pair('使用状态',sourceStatus(r));
 if(state.direct){
  pair('运行条件','HTTPS 直连，服务商可见出口 IP 和请求参数，响应在本机解析。');
  const switches={总开关:state.enabled,平台:!state.disabled.includes(r.provider),分类:!state.blockedCategories.includes(r.category),单源:r.enabled,聊天:r.chat};
  pair('开关',Object.entries(switches).map(([name,on])=>name+(on?'开':'关')).join(' · '));
 }else{
  pair('当前许可',permitNames[r.permit]);
  pair('联网方式','受控出口');
  pair('运行条件',!state.policyReady?'尚未配置出口策略，未发出请求。':!state.controller?'控制器离线，未发出请求。':'控制器有心跳，实际出口在请求前核验。');
  if(!r.quarantine&&!verdict.problems.length&&(!state.policyReady||!state.controller)){
   pair('如何使用','可配置受控出口，或点击「按开关使用」查看直连范围。切换会影响所有已开启的接口。');
  }
 }
 const details=node('details');details.append(node('summary','','配置指纹'),node('pre','',r.digest));box.append(details);
 const actions=node('div','actions');actions.append(button('重新审查',()=>reviewSource(r)));
 if(r.quarantine){
  actions.append(button('继续隔离',()=>$('dialog').close()));
  if(!verdict.problems.length){
   const label=node('label'),ack=node('input');
   ack.type='checkbox';
   label.append(ack,' 我已了解上述风险。移回使用区后，接口和聊天仍关闭。');
   const release=button('解除隔离，移回使用区',()=>sync({action:'release',id:r.id,digest:r.digest,acknowledged:ack.checked}),'primary');
   release.disabled=true;
   ack.onchange=()=>{release.disabled=!ack.checked};
   box.append(label);
   actions.append(release);
  }else box.append(node('p','danger','请先修复阻止项，再重新审查。'));
  box.append(actions);
  return;
 }
 actions.append(button('移入隔离区',()=>sync({action:'isolate',id:r.id,digest:r.digest}),'danger'));
 if(state.direct){
  if(verdict.problems.length)box.append(node('p','danger','请先修改上方阻止项，再开启接口。'));
  else if(!r.enabled)box.append(node('p','',r.kind==='video'?'启用后可在能力目录点击测试，手动播放视频。':r.chat?'启用后允许聊天调用。可先关闭聊天，仅手动测试。':'启用后可手动测试。需要猫娘调用时，再打开聊天开关。'));
  if(r.enabled||!verdict.problems.length)actions.append(button(r.enabled?'停用接口':'启用接口',()=>sync({action:'source',id:r.id,value:!r.enabled})));
  if(r.kind!=='video'&&(r.chat||!verdict.problems.length))actions.append(button(r.chat?'关闭聊天':'允许聊天',()=>sync({action:'chat',id:r.id,value:!r.chat})));
  box.append(actions);
  return;
 }
 if(!verdict.problems.length&&state.desktop&&state.policyReady){
  for(const [value,label] of [['test','申请测试许可'],['chat','申请聊天许可']]){
   if(r.kind==='video'&&value==='chat')continue;
   if(r.permit===value||r.permit==='chat')continue;
   actions.append(button(label,()=>sync({action:'request_permit',id:r.id,value,digest:r.digest}),'primary'));
  }
 }else if(!verdict.problems.length&&(r.permit==='blocked'||!state.policyReady||!state.controller)){
  box.append(node('small','','当前使用受控出口。可选择按开关使用，或配置出口和桌面控制器。'));
  actions.append(button('按开关使用',chooseAccess));
 }
 if(r.permit!=='blocked')actions.append(button('撤销许可',()=>sync({action:'revoke',id:r.id}),'danger'));
 box.append(actions);
}
function securityPage(root){
 const status=node('div','pad'), line=node('div','line');
 line.append(node('strong','','本地自动审查'),button('全部离线审查',()=>sync({action:'review_all'}),'primary'));
 const blocked=state.rows.filter(r=>r.review.problems.length).length;
 const isolated=state.rows.filter(r=>r.quarantine);
 const usable=state.rows.filter(r=>!r.quarantine);
 const hint=state.direct?'按开关使用 · 审查只检查配置。需留意的接口可按需开启，点结论查看详情。':
  '受控出口 · '+(state.controller?'控制器有心跳':'控制器离线')+' · '+(state.policyReady?'已加载出口策略':'未配置出口策略')+'。待许可表示缺少出口许可，接口仍在使用区。';
 status.append(line,node('p','',`共 ${state.rows.length} 个接口，${isolated.length} 个已隔离，${blocked} 个配置不可用。`),node('small','',hint));
 root.append(status);
 for(const [name,rows] of [['隔离区',isolated],['使用区',usable]]){
  root.append(node('h2','',name+' · '+rows.length));
  if(!rows.length)root.append(node('small','','暂无接口'));
  for(const r of rows){
   const item=node('article'),info=node('div','grow');
   info.append(node('strong','',title(r)),node('small','',r.id+' · '+r.host));
   item.append(info,riskButton(r),node('small','',sourceStatus(r)));
   if(r.quarantine)item.append(button('查看原因',()=>showReview(r,false,true)));
   else item.append(button('审查',()=>reviewSource(r)),button('隔离',()=>sync({action:'isolate',id:r.id,digest:r.digest})));
   root.append(item);
  }
 }
 root.append(node('h2','','审查与许可记录 · UTC'));
 for(const [time,id,hash,scope,decision] of state.audit){const line=node('article');line.append(node('small','',time),node('strong','grow',id),node('small','',hash),permitNames[scope]||scope,decision);root.append(line)}
 if(!state.audit.length)root.append(node('p','','尚无记录。点击「全部审查」即可在本机检查所有接口。'));
}
