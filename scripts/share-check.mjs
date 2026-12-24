import {randomUUID} from 'node:crypto'
import assert from 'node:assert/strict'
import {storage,conflict} from '../deploy/Lung3DShare/storage.mjs'
import {index,empty} from '../deploy/Lung3DShare/library.mjs'
assert.notEqual(process.env.STORAGE_PROVIDER,'qiniu','请运行 npm run share:qiniu')
const store=storage(),reader=storage(process.env,true)
const key='checks/'+randomUUID()
const origin=process.env.APP_ORIGIN
assert.equal(new URL(origin).origin,origin)
const files=await store.inventory()
if(!files.has(index))assert.equal(files.size,0,'首次初始化必须使用空的专用桶')
const url=await store.upload(key,4)
const put=body=>fetch(url,{method:'PUT',headers:{Origin:origin,'If-None-Match':'*'},body})
function cors(r){
  assert.equal(r.headers.get('access-control-allow-origin'),origin,'请设置正式站点的 R2 CORS')
}
try{
  const preflight=await fetch(url,{method:'OPTIONS',headers:{Origin:origin,'Access-Control-Request-Method':'PUT','Access-Control-Request-Headers':'if-none-match'}})
  cors(preflight)
  assert.match(preflight.headers.get('access-control-allow-headers')||'',/if-none-match/i)
  assert.equal((await put('12345')).status,403,'未确认 R2 拒绝超量写入')
  const good=await put('1234')
  assert.ok(good.ok,'直传失败')
  cors(good)
  assert.equal((await put('5678')).status,412,'未确认禁止覆盖')
  const get=await fetch(await reader.download(key),{headers:{Origin:origin}})
  cors(get)
  assert.equal(await get.text(),'1234')
  await assert.rejects(reader.write(key,{},undefined),e=>e.$metadata?.httpStatusCode===403)
  await assert.rejects(store.write(key,{},'"invalid"'),conflict)
  await store.write(key,{ok:true},(await store.read(key)).etag)
}finally{await store.remove(key)}
if(!files.has(index))await store.write(index,empty())
assert.equal((await reader.read(index)).value.version,1)
console.log('R2 直传、跨域、权限及条件写入检查通过，可设置 UPLOAD_VERIFIED=yes')
