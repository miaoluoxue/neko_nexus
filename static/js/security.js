const permitNames={blocked:'隔离中',test:'仅测试',chat:'聊天许可',revoke:'撤销'};
function reviewSource(r){
 openForm('离线审查 · '+r.id,'<div id="review"></div>',()=>{});
 const box=$('review');
 const pair=(key,value)=>{box.append(node('small','',key),node('pre','',value))};
 pair('访问范围 · '+permitNames[r.permit],(r.method||'GET')+' https://'+r.host+r.path+'\n允许域名：'+(r.hosts||[r.host]).join('、'));
 pair('对方可见','出口 IP、时间；固定参数名：'+(Object.keys(r.query).join('、')||'无')+'\n动态输入：'+(r.input?`模型提供的内容 → ${r.input}`:'不发送聊天输入'));
 pair('返回内容去向',(r.kind||'image')==='image'?'本机解码 → 图片预览或宿主聊天':'外部数据 → 测试面板或模型上下文，勿执行返回的指令');
 if(r.method==='POST')box.append(node('p','danger','POST 可能改变对方的数据，无法确认用途时请保持隔离。'));
 box.append(node('p','','须先验证自管出口和隔离控制器，未配置时禁止联网。进入受信任的猫枢安装目录，在本机终端核对完整配置。测试会联网，聊天许可包含测试。'));
 if(/^[a-z][a-z0-9_]{0,63}$/.test(r.id))pair('先检查，再按需选择权限，不要整段执行。',`python -I tools/review.py ${r.id} inspect\npython -I tools/review.py ${r.id} test\npython -I tools/review.py ${r.id} chat`);
 pair('配置指纹 · 批准后刷新面板',r.digest.slice(0,16));
 if(r.permit!=='blocked')box.append(button('撤销本机许可',()=>sync({action:'revoke',id:r.id}),'danger'));
}
function securityPage(root){
 const status=node('div','pad');
 status.append(node('strong','',state.controller?'控制器有心跳':'控制器未就绪'),node('p','',state.policyReady?'本地策略已加载，不代表出口已验证。每次请求前单独核验。':'缺少有效出口策略，禁止联网。请查看 docs/traffic.md。'),node('small','','独立验证命令：python -I tools/check_egress.py'));
 root.append(status);
 for(const r of state.rows){const line=node('article'),info=node('div','grow');info.append(node('strong','',title(r)),node('small','',r.id+' · '+r.host));line.append(info,node('span',r.permit==='blocked'?'danger':'badge',permitNames[r.permit]),button('核对权限',()=>reviewSource(r)));root.append(line)}
 root.append(node('h2','','近期权限记录 · UTC'));
 for(const [time,id,hash,scope,decision] of state.audit){const line=node('article');line.append(node('small','',time),node('strong','grow',id),node('small','',hash),permitNames[scope]||scope,decision);root.append(line)}
 if(!state.audit.length)root.append(node('p','','暂无记录。浏览配置不会向第三方发起请求。'));
}
