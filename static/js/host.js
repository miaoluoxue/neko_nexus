const wait=ms=>new Promise(r=>setTimeout(r,ms));
async function run(change){
 const args=change?{revision:state.revision,change}:{};
 const res=await fetch('/runs',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({plugin_id:'neko_nexus',entry_id:'manage_sources',args}),signal:AbortSignal.timeout(6000)});
 if(!res.ok)throw Error('宿主未接受请求（HTTP '+res.status+'），请检查插件运行状态和权限。');
 const {run_id}=await res.json();if(!run_id)throw Error('未取得任务编号');
 const url='/runs/'+encodeURIComponent(run_id);
 for(let i=0;i<65;i++){
  await wait(300);
  const poll=await fetch(url,{signal:AbortSignal.timeout(4000)});
  if(!poll.ok)throw Error('读取任务状态失败（HTTP '+poll.status+'），请刷新核对。');
  const rec=await poll.json();
  if(['failed','cancelled','canceled','timeout'].includes(rec.status)){
   const code=rec.error?.code;
   const reason=typeof rec.error==='string'?rec.error:rec.error?.message;
   const label=rec.status==='timeout'?'管理任务超时':rec.status==='failed'?'管理任务失败':'管理任务已取消';
   const error=Error([label,code,reason].filter(Boolean).join(' · ').slice(0,300));
   if(rec.status==='failed')error.code=code;
   throw error;
  }
  if(rec.status!=='succeeded')continue;
  const exp=await fetch(url+'/export',{signal:AbortSignal.timeout(4000)});
  if(!exp.ok)throw Error('读取任务结果失败（HTTP '+exp.status+'），请刷新核对。');
  const {items=[]}=await exp.json();
  const part=items.find(v=>v.label==='trigger_response')||items.find(v=>v.json||v.json_data);
  if(!part)continue;
  const payload=part.json??part.json_data;
  const response=payload?.plugin_response??payload;
  let data=response?.data??response;
  while(data&&Object.keys(data).length===1&&data.value!==undefined)data=data.value;
  if(data?.error)throw Error(String(data.error));
  const valid=change?.action==='preferences'?data?.saved:
   change?.action==='test'?data?.image||data?.video||data?.output!==undefined:
   Array.isArray(data?.rows)&&data.categories&&typeof data.revision==='string';
  if(!valid)throw Error('没有可用的管理结果，请刷新核对。');
  return data;
 }throw Error('宿主回复超时，请刷新核对。');
}
