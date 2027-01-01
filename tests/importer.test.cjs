const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const context={URL};
for(const script of ['editor','cards','importer']){
 vm.runInNewContext(fs.readFileSync(require.resolve('../static/js/'+script+'.js'),'utf8'),context);
}
const read=context.parseDocument;
test('新闻文档：解析示例、中文表格、嵌套列表',()=>{
 const d=read("接口名称 央视新闻\n请求地址 https://example.org/api/new.php\n请求示例 https://example.org/api/new.php?count=10\n请求方式 GET\n返回格式 JSON\n请求参数\n参数名称\t是否必需\t参数说明\ncount\t否\t返回数据条数\n返回参数\n参数名称\t参数类型\t参数说明\ntitle\tstring\t新闻标题\ntime\tstring\t时间\nbrief\tstring\t简介\nimage\tstring\t图片\nurl\tstring\t新闻链接\n返回示例\n{\"code\":200,\"count\":10,\"data\":[{\"time\":\"12:30\",\"title\":\"标题\",\"brief\":\"摘要\",\"image\":\"https://example.org/a.jpg\",\"url\":\"https://example.org\"}]}");
 assert.equal(d.site.host,'example.org');
 assert.equal(d.method,'GET');
 assert.equal(d.requests[0].value,'10');
 assert.equal(d.requests[0].required,false);
 assert.equal(d.outputs[0].desc,'新闻标题');
 assert.equal(d.outputs[0].path,'data.0.title');
 assert.ok(d.list);
});
test('单独表格不猜默认值或数组路径',()=>{
 const d=read('| 参数名称 | 是否必须 | 参数说明 |\n|---|---|---|\n| count | 否 | 数量 |\n参数名称 参数类型 参数说明\ntitle string 标题');
 assert.equal(d.requests[0].value,undefined);
 assert.equal(d.outputs[0].path,undefined);
 assert.equal(d.list,false);
});
test('支持样本在表格前、括号转义、必填参数和 POST',()=>{
 const d=read('请求方式：POST\n返回示例\n{\n"msg":"[]}"\n}\n请求参数\nq 是 关键词');
 assert.equal(d.method,'POST');
 assert.equal(d.requests[0].required,true);
 assert.equal(d.outputs[0].path,'msg');
});
test('拒绝敏感参数、冲突、脚本地址和异常文档',()=>{
 for(const bad of ['请求参数\napi_key 是 密钥','https://example.org/a?%74oken=abc',
  '请求地址 https://a.example.org/\n请求示例 https://b.example.org/',
  '请求方式 DELETE','请求地址 javascript:alert(1)','{"secret":"x"}',
  '请求参数\na 否 A\na 否 B','返回示例\n{"data":[','a'.repeat(262145)]){
  assert.throws(()=>read(bad));
 }
});
