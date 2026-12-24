// Use only synthetic bytes under a fresh random key. Redact SDK failures.
import {randomUUID} from 'node:crypto'
import assert from 'node:assert/strict'
import {storage,conflict} from '../deploy/Lung3DShare/storage.mjs'
import {index,empty} from '../deploy/Lung3DShare/library.mjs'
const origin=process.env.APP_ORIGIN
const init=process.argv.includes('--init')
const key='checks/'+randomUUID()
let step='配置'
function cors(r){
  if(origin)assert.ok([origin,'*'].includes(r.headers.get('access-control-allow-origin')))
}
async function main(){
  assert.equal(process.env.STORAGE_PROVIDER,'qiniu')
  if(init)assert.equal(new URL(origin).origin,origin)
  const admin=storage(),reader=storage(process.env,true)
  const files=await admin.inventory()
  if(init&&!files.has(index))assert.equal(files.size,0)
  const {url,fields}=admin.upload(key,4)
  const put=async text=>{
    const body=new FormData()
    body.set('token',fields.token)
    body.set('key',fields.key)
    body.set('file',new Blob([text]),'test.bin')
    return fetch(url,{method:'POST',body,headers:origin?{Origin:origin}:{},redirect:'error'})
  }
  if(origin){
    step='上传预检'
    const r=await fetch(url,{method:'OPTIONS',headers:{Origin:origin,'Access-Control-Request-Method':'POST'}})
    cors(r)
    assert.match(r.headers.get('access-control-allow-methods')||'',/POST/i)
  }
  try{
    step='拒绝超量'
    assert.equal((await put('12345')).status,413)
    step='上传四字节测试对象'
    const result=await put('1234')
    assert.equal(result.status,200)
    cors(result)
    step='拒绝覆盖'
    assert.equal((await put('5678')).status,614)
    step='私有签名下载'
    const get=await fetch(await reader.download(key),{headers:origin?{Origin:origin}:{},redirect:'error'})
    assert.equal(get.status,200)
    cors(get)
    assert.equal(await get.text(),'1234')
    assert.equal(await reader.size(key),4)
    step='只读用户写入拒绝'
    await assert.rejects(reader.replace(key,4321),e=>e.$metadata?.httpStatusCode===403)
    step='目录版本冲突'
    await assert.rejects(admin.write(key,{},'"invalid"'),conflict)
    step='目录并发写入'
    const {etag}=await admin.read(key)
    const writes=await Promise.allSettled([admin.write(key,{n:1},etag),admin.write(key,{n:2},etag)])
    assert.equal(writes.filter(r=>r.status==='fulfilled').length,1)
    assert.ok(conflict(writes.find(r=>r.status==='rejected').reason))
    step='确认写入结果'
    assert.ok([1,2].includes((await reader.read(key)).value.n))
  }finally{
    try{await admin.remove(key)}catch(e){
      if(e.$metadata?.httpStatusCode!==404){console.error('测试对象清理失败');throw e}
    }
  }
  step='清理检查'
  const after=await admin.inventory()
  assert.ok(!after.has(key)&&!after.has(key+'.lock'))
  console.log('直传限额、禁止覆盖、签名下载、读写隔离和并发更新通过，已清理测试对象。')
  if(init){
    step='初始化目录'
    if(!files.has(index))await admin.write(index,empty())
    assert.equal((await reader.read(index)).value.version,1)
    console.log('跨域及目录检查通过，可配置 QINIU_UPLOAD_VERIFIED=yes。')
  }else console.log('未初始化目录。正式域名确定后另测跨域。')
}
main().catch(e=>{
  console.error(step+'失败',e.$metadata?.httpStatusCode??(typeof e.actual==='number'?e.actual:e.code||'请检查网络或权限'))
  process.exitCode=1
})
