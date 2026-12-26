function preferenceWriter(write, fail){
 let last='', queue=Promise.resolve();
 return function save(values,initial=false){
  const serialized=JSON.stringify(values);
  if(last===serialized)return queue;
  last=serialized;
  if(!initial)queue=queue.then(()=>write(values)).catch(()=>{last='';fail()});
  return queue;
 };
}
if(typeof module!=='undefined')module.exports={preferenceWriter};
