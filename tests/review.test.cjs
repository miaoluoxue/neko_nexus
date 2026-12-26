const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm');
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
