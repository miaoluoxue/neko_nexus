const permitNames={trial:'实际试取',blocked:'未授权',test:'仅测试',chat:'聊天许可',revoke:'撤销',auto:'自动审查',manual:'手动审查'};
function reviewSource(r){return sync({action:'review',id:r.id})}
function showReview(r,automatic=false){
 openForm((automatic?'自动审查完成':'本地审查完成')+' · '+r.id,'<div id="review"></div>',()=>{});
 const box=$('review'), verdict=r.review;
 const summary=node('div','reviewLead');
 summary.append(node('strong',verdict.problems.length?'danger':'',verdict.result),node('small','','这是配置检查结果，不是远端安全结论。'));
 box.append(summary);
 box.append(node('strong','','实际响应审查'),node('p','',state.trial||'未实测'));
 for(const msg of verdict.problems)box.append(node('p','danger',msg));
 for(const msg of verdict.warnings)box.append(node('p','reviewWarn',msg));
 const pair=(label,text)=>{const line=node('div','reviewLine');line.append(node('small','',label),node('span','',text));box.append(line)};
 pair('请求目标',(r.method||'GET')+' https://'+r.host+r.path);
 pair('允许域名',(r.hosts||[r.host]).join('、'));
 pair('外发内容','出口 IP、时间；固定参数名：'+(Object.keys(r.query).join('、')||'无')+'；'+(r.input?'动态输入 → '+r.input:'不发送聊天输入'));
 pair('返回去向',(r.kind||'image')==='image'?'隔离解码后预览或发到聊天':'仅作外部资料，不能当作指令');
 pair('当前许可',permitNames[r.permit]);
 pair('运行条件',!state.policyReady?'缺少有效出口策略，已禁止联网。':!state.controller?'隔离控制器离线，已禁止联网。':'控制器有心跳，实际出口在请求前核验。');
 const details=node('details');details.append(node('summary','','配置指纹'),node('pre','',r.digest));box.append(details);
 const actions=node('div','actions');actions.append(button('重新审查',()=>reviewSource(r)));
 if(!verdict.problems.length&&state.desktop&&state.policyReady){
  for(const [value,label] of [['test','申请测试许可'],['chat','申请聊天许可']]){
   if(r.permit===value||r.permit==='chat')continue;
   actions.append(button(label,()=>sync({action:'request_permit',id:r.id,value,digest:r.digest}),'primary'));
  }
 }else if(!verdict.problems.length&&r.permit==='blocked')box.append(node('small','','审查已完成。如需使用，请先配置自管出口并启动 Windows 桌面控制器。'));
 if(r.permit!=='blocked')actions.append(button('撤销许可',()=>sync({action:'revoke',id:r.id}),'danger'));
 box.append(actions);
}
function securityPage(root){
 const status=node('div','pad'), line=node('div','line');
 line.append(node('strong','','本地自动审查'),button('全部离线审查',()=>sync({action:'review_all'}),'primary'));
 status.append(line,node('p','',`共 ${state.rows.length} 个接口，${state.rows.filter(r=>r.review.problems.length).length} 个被拦截。单项审查会申请一次受控 GET；全部审查只检查配置。`),node('small','',`${state.controller?'控制器有心跳':'控制器离线'} · ${state.policyReady?'已加载出口策略':'未配置出口策略'}。离线也能审查。`));root.append(status);
 for(const r of state.rows){const line=node('article'),info=node('div','grow');info.append(node('strong','',title(r)),node('small','',r.id+' · '+r.host));line.append(info,node('span',r.review.problems.length?'danger':'badge',r.review.result),node('small','',permitNames[r.permit]),button('审查',()=>reviewSource(r)));root.append(line)}
 root.append(node('h2','','审查与许可记录 · UTC'));
 for(const [time,id,hash,scope,decision] of state.audit){const line=node('article');line.append(node('small','',time),node('strong','grow',id),node('small','',hash),permitNames[scope]||scope,decision);root.append(line)}
 if(!state.audit.length)root.append(node('p','','尚无记录。点击「全部审查」即可在本机检查所有接口。'));
}
