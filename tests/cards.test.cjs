const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const context={};
vm.runInNewContext(fs.readFileSync(require.resolve('../static/js/cards.js'),'utf8'),context);

test('列表识别：嵌套对象、多数组、忽略敏感字段和无效键',()=>{
 const lists=context.cardArrays(JSON.stringify({result:{items:[{title:'A',meta:{time:'12:00'},token:'x','x.y':2},{price:0}]},other:[{ok:false}]}));
 assert.deepEqual([...lists.keys()],['result.items','other']);
 assert.deepEqual([...lists.get('result.items').fields],['title','meta.time','price']);
});
test('根数组和空样本',()=>{
 assert.ok(context.cardArrays('[{"title":"A"}]').has(''));
 for(const raw of ['[]','{','{"data":[]}','[1,2]'])assert.throws(()=>context.cardArrays(raw));
});
