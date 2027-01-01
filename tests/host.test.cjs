const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm');
const source=name=>fs.readFileSync('static/js/'+name+'.js','utf8');
const panel=source('panel');
const snapshot={revision:'r1',rows:[],categories:{},enabled:true};
const pending={status:'failed',error:{code:'NOT_READY',message:'not running'}};
const success={status:'succeeded'};
const exported={items:[{label:'trigger_response',json_data:{data:{value:snapshot}}}]};

function setup(...responses){
 const nodes={dialog:{close(){}},output:{textContent:'旧结果'}};
 const calls=[],notes=[],delays=[];
 const ctx={state:null,busy:false,category:'',document:{body:{}},AbortSignal,
  $:id=>nodes[id]??={},note:s=>notes.push(s),restoreUI(){},render(){},
  setTimeout(fn,ms){delays.push(ms);fn()},
  async fetch(url,options){
   if(url==='/runs'){
    calls.push(JSON.parse(options.body));
    return {ok:true,json:async()=>({run_id:'job'})};
   }
   const next=responses.shift();
   if(!next)throw Error('意外请求 '+url);
   return typeof next==='number'?{ok:false,status:next}:{ok:true,json:async()=>next};
  }};
 vm.createContext(ctx);
 vm.runInContext(source('host')+'\n'+panel.slice(panel.indexOf('async function sync('),panel.indexOf('function openForm(')),ctx);
 return {ctx,calls,notes,nodes,delays};
}

test('首次读取等待宿主启动，恢复后自动加载目录',async()=>{
 const {ctx,calls,notes,delays}=setup(pending,pending,success,exported);
 await ctx.sync();
 assert.equal(ctx.state,snapshot);
 assert.equal(calls.length,3);
 assert.ok(calls.every(c=>!c.args.change));
 assert.equal(delays.filter(d=>d===2000).length,2);
 assert.match(notes[1],/等待插件启动/);
});

test('等待有上限，超限后可手动刷新',async()=>{
 const {ctx,calls,notes,nodes}=setup(...Array(11).fill(pending),success,exported);
 await ctx.sync();
 assert.equal(calls.length,11);
 assert.match(notes.at(-1),/NOT_READY.*not running/);
 assert.equal(nodes.master.disabled,true);
 await ctx.sync();
 assert.equal(ctx.state,snapshot);
});

test('保存、审查、授权及测试失败均不重复提交，清除旧测试结果',async()=>{
 for(const action of ['global','review','request_permit','test']){
  const {ctx,calls,nodes,notes}=setup(pending);
  ctx.state=snapshot;
  await ctx.sync({action});
  assert.equal(calls.length,1);
  assert.match(notes.at(-1),/NOT_READY/);
  if(action==='test')assert.equal(nodes.output.textContent,'本次测试失败');
 }
});

test('任务拒绝、取消及 HTTP 错误保留原因',async()=>{
 for(const [responses,pattern] of [
  [[{status:'failed',error:{code:'DENIED',message:'权限不足'}}],/DENIED.*权限不足/],
  [[{status:'canceled'}],/取消/],[[404],/HTTP 404/],[[success,403],/HTTP 403/]
 ]){
  const {ctx,calls,notes}=setup(...responses);
  await ctx.sync();
  assert.match(notes.at(-1),pattern);
  assert.equal(calls.length,1);
 }
});

test('不完整的导出结果不会覆盖原目录',async()=>{
 const {ctx,notes}=setup(success,{items:[{label:'trigger_response',json:{saved:true}}]});
 ctx.state=snapshot;
 await ctx.sync();
 assert.match(notes.at(-1),/没有可用/);
 assert.equal(ctx.state,snapshot);
});
