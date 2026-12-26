const {test}=require('node:test');
const assert=require('node:assert/strict');
const {preferenceWriter}=require('../static/js/preferences.js');
test('恢复偏好不回写，连续调整按顺序保存',async()=>{
 const rows=[];
 const save=preferenceWriter(async p=>{await new Promise(r=>setTimeout(r,p.tab===1?10:0)); rows.push(p.tab)},assert.fail);
 save({tab:0},true);save({tab:0});save({tab:1});await save({tab:2});
 assert.deepEqual(rows,[1,2]);
});
test('保存失败后允许重试',async()=>{
 let n=0,err=0;
 const save=preferenceWriter(()=>{if(!n++)throw Error()},()=>err++);
 await save({tab:2});await save({tab:2});assert.equal(err,1);assert.equal(n,2);
});
