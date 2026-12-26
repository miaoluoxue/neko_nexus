const wait=ms=>new Promise(r=>setTimeout(r,ms));
async function run(change){
 const args=change?{revision:state.revision,change}:{};
 const res=await fetch('/runs',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({plugin_id:'neko_nexus',entry_id:'manage_sources',args}),signal:AbortSignal.timeout(6000)});
 if(!res.ok)throw Error('宿主未接受请求，请检查插件运行状态和权限。');
 const {run_id}=await res.json();if(!run_id)throw Error('未取得任务编号');
 const url='/runs/'+encodeURIComponent(run_id);
 for(let i=0;i<65;i++){
  await wait(300);const rec=await (await fetch(url,{signal:AbortSignal.timeout(4000)})).json();
  if(['failed','cancelled','canceled','timeout'].includes(rec.status))throw Error('管理任务失败，请检查宿主日志。');
  if(rec.status!=='succeeded')continue;
  const exp=await fetch(url+'/export',{signal:AbortSignal.timeout(4000)});if(!exp.ok)continue;
  const {items=[]}=await exp.json();const part=items.find(v=>v.label==='trigger_response')||items.find(v=>v.json);if(!part)continue;
  const response=part.json.plugin_response||part.json;let data=response.data||response;
  while(data&&Object.keys(data).length===1&&data.value!==undefined)data=data.value;
  if(data.error)throw Error(String(data.error));if(!data.saved&&!data.rows&&!data.image&&!('output' in data))throw Error('没有可用的管理结果。');return data;
 }throw Error('宿主回复超时，请刷新核对。');
}
