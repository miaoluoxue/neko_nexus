const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm');
test('按开关使用时风险提示与权限独立，切回隔离恢复许可检查',()=>{
 const panel=fs.readFileSync('static/js/panel.js','utf8');
 const state={direct:true,enabled:true,disabled:[],blockedCategories:[]};
 const ctx={state};
 vm.runInNewContext(panel.slice(panel.indexOf('function sourceStatus('),panel.indexOf('function editWallpaper(')),ctx);
 const row={enabled:true,chat:true,permit:'blocked',category:'image',review:{warnings:['多个域名'],problems:[]}};
 assert.equal(ctx.sourceStatus(row),'已授权');
 assert.equal(ctx.sourceStatus({...row,chat:false}),'仅测试');
 state.blockedCategories=['image'];
 assert.equal(ctx.sourceStatus(row),'已停用');
 state.blockedCategories=[];
 state.direct=false;
 assert.equal(ctx.sourceStatus(row),'待许可');
 row.quarantine='用户手动隔离';
 assert.equal(ctx.sourceStatus(row),'隔离中');
});
test('点击审查调用本地后端并展示返回结果，保存后自动弹出',async()=>{
 const source=f=>fs.readFileSync('static/js/'+f+'.js','utf8');
 const panel=source('panel');
 const calls=[],shown=[];
 const ctx={state:{},busy:false,document:{body:{}},$:()=>({close(){}}),note(){},render(){},
  run:async change=>{calls.push(change);return {rows:[{id:'api'}],enabled:true,categories:{}}},category:''};
 vm.createContext(ctx);
 vm.runInContext(source('security')+'\n'+panel.slice(panel.indexOf('async function sync('),panel.indexOf('function openForm(')),ctx);
 ctx.showReview=(row,auto)=>shown.push([row.id,auto]);
 await ctx.reviewSource({id:'api'});
 await ctx.sync({action:'service_add',id:'api',row:{}});
 assert.equal(calls[0].action,'review');assert.equal(calls[0].id,'api');
 assert.deepEqual(shown,[['api',false],['api',true]]);
});
