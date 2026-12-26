import test from 'node:test'
import assert from 'node:assert/strict'
import {index,library,limit,empty} from '../../deploy/Lung3DShare/library.mjs'
import {createHmac} from 'node:crypto'
import {auth,hashPassword} from '../../deploy/Lung3DShare/auth.mjs'
import {storage} from '../../deploy/Lung3DShare/storage.mjs'
import {handler} from '../../api/lung.mjs'
import {memory} from './mock.mjs'
const reserve={op:'reserve',size:34e6,name:'样例'}
test('reservation uses a fresh listing, retries conflicts and refuses partial checks',async()=>{
  const s=memory()
  s.objects.set('orphan',limit-50e6)
  const results=await Promise.allSettled([library(s,reserve,true),library(s,reserve,true)])
  assert.equal(results.filter(r=>r.status==='fulfilled').length,1)
  assert.equal(results.find(r=>r.reason).reason.status,413)
  s.inventory=async()=>{throw Error('listing failed')}
  await assert.rejects(library(s,reserve,true),/listing failed/)
  const list=await library(s,{op:'list'})
  assert.equal(list.items.length,1)
  assert.equal(list.used,limit-16e6)
})
test('pending, verification, rename, rotation, revoke and delete',async()=>{
  const s=memory()
  await assert.rejects(library(s,reserve),/直传验收/)
  const {upload}=await library(s,reserve,true)
  const model=upload.id,k='models/'+model+'.lung3d'
  const act=(op,args)=>library(s,{op,model,...args})
  await assert.rejects(act('view'),/不可用/)
  s.objects.set(k,7)
  await assert.rejects(act('finish'),/不符/)
  s.objects.set(k,reserve.size)
  assert.equal((await act('check')).used,reserve.size)
  const {token}=(await act('finish')).items[0]
  assert.match(token,/^[a-zA-Z]{12}$/)
  for(const invalid of ['x'.repeat(32),'x'.repeat(11),'x'.repeat(13),'123456789012']){
    await assert.rejects(act('share',{token:invalid}),/无效/)
  }
  await act('rename',{name:'新名称'})
  assert.equal((await act('share',{token})).name,'新名称')
  const other=(await act('rotate')).items[0].token
  assert.match(other,/^[a-zA-Z]{12}$/)
  assert.notEqual(other,token)
  await assert.rejects(act('share',{token}),/撤销/)
  await act('revoke')
  await assert.rejects(act('share',{token:other}),/撤销/)
  await assert.rejects(act('share',{token:undefined}),/撤销/)
  assert.ok((await act('view')).url)
  const deleted=await act('delete')
  assert.equal(deleted.items.length,0)
  assert.equal(s.objects.size,0)
  assert.ok(s.records.has('system/backup-0.json'))
  s.records.delete(index)
  await assert.rejects(act('list'),/目录/)
})
test('signed PUT binds length and create-only condition',async()=>{
  const s=storage({R2_ACCOUNT:'a'.repeat(32),R2_WRITE_KEY:'key',R2_WRITE_SECRET:'secret',R2_BUCKET:'example'})
  const url=new URL(await s.upload('models/sample',10))
  assert.equal(url.searchParams.get('X-Amz-SignedHeaders'),'content-length;host;if-none-match')
  assert.equal(url.searchParams.get('X-Amz-Expires'),'600')
})
test('persistent admin cookies survive time jumps but not credential changes',t=>{
  t.mock.timers.enable({apis:['Date'],now:Date.now()})
  const env={ADMIN_USER:'admin',ADMIN_HASH:'a'.repeat(32)+':'+ 'b'.repeat(64),SESSION_SECRET:'x'.repeat(40)}
  const session=auth(env)
  const cookie=session.cookie(true).split(';')[0]
  assert.notEqual(cookie,session.cookie(true).split(';')[0])
  const exp=String(Date.now()+8*3600000)
  const sig=createHmac('sha256',env.SESSION_SECRET).update(JSON.stringify([env.ADMIN_USER,env.ADMIN_HASH,exp])).digest('hex')
  const legacy='__Host-lung='+exp+'.'+sig
  assert.ok(session.valid(legacy))
  t.mock.timers.tick(10*365*86400000)
  assert.ok(!session.valid(legacy))
  assert.ok(session.valid(cookie))
  assert.ok(!session.valid(cookie.replace(/.$/,c=>c==='0'?'1':'0')))
  assert.ok(!auth({...env,SESSION_SECRET:'y'.repeat(40)}).valid(cookie))
  assert.ok(!auth({...env,ADMIN_HASH:'c'+env.ADMIN_HASH.slice(1)}).valid(cookie))
})
test('private API enforces session and origin, share uses read-only credentials',async()=>{
  const s=memory(),origin='https://share.test'
  const env={ADMIN_USER:'admin',ADMIN_HASH:await hashPassword('sample'),SESSION_SECRET:'a'.repeat(40),APP_ORIGIN:origin}
  let readonly=false
  const api=handler(env,(_,ro)=>{readonly=ro;return s})
  const invoke=async(body,cookie,from=origin)=>{
    const res={statusCode:200,setHeader(k,v){this[k]=v},end(data){this.body=JSON.parse(data)}}
    await api({method:'POST',body,headers:{'content-type':'application/json',origin:from,'x-lung':'1',cookie}},res)
    return res
  }
  assert.equal((await invoke({op:'list'})).statusCode,401)
  const session=await invoke({op:'login',user:'admin',password:'sample'})
  const cookie=session['Set-Cookie'].split(';')[0]
  assert.match(session['Set-Cookie'],/Max-Age=34560000$/)
  const list=await invoke({op:'list'},cookie)
  assert.equal(list.statusCode,200)
  assert.match(list['Set-Cookie'],/Max-Age=34560000$/)
  assert.ok(auth(env).valid(list['Set-Cookie'].split(';')[0]))
  assert.match((await invoke({op:'logout'},cookie))['Set-Cookie'],/Max-Age=0$/)
  assert.equal((await invoke({op:'list'},cookie,'https://example.com')).statusCode,403)
  assert.equal((await invoke({op:'delete'})).statusCode,401)
  assert.equal((await invoke({op:'settings',capacityGB:20})).statusCode,401)
  assert.equal((await invoke({op:'share',token:'x'.repeat(32)})).statusCode,404)
  assert.equal(readonly,true)
})
test('recovery keeps verified rows and invalidates all previous links',async()=>{
  const {recoveryPlan}=await import('../../deploy/Lung3DShare/recovery.mjs')
  const s=memory()
  await library(s,{op:'settings',capacityGB:20})
  await assert.rejects(library(s,{...reserve,size:500000001},true),/500 MB/)
  const {upload}=await library(s,reserve,true)
  s.objects.set('models/'+upload.id+'.lung3d',reserve.size)
  const {items}=await library(s,{op:'finish',model:upload.id})
  await library(s,{op:'revoke',model:upload.id})
  s.records.delete(index)
  const restored=await recoveryPlan(s)
  assert.equal(restored.items.length,1)
  assert.equal(restored.quota,19.5e9)
  await s.write(index,restored)
  await assert.rejects(library(s,{op:'share',token:items[0].token}),/撤销/)
})
test('300 models use a single directory read without listing files',async()=>{
  const s=memory(),db=empty()
  for(let i=0;i<300;i++)db.items.push({id:String(i).padStart(32,'0'),state:'ready',size:100,name:'测试'+i})
  s.records.get(index).value=db
  let calls=0
  const result=await library({read:k=>{calls++;return s.read(k)}},{op:'list'})
  assert.equal(calls,1)
  assert.equal(result.items.length,300)
})
test('Kodo uses Zhejiang, exact file grant and separate signed reader',async()=>{
  const env={STORAGE_PROVIDER:'qiniu',QINIU_BUCKET:'example-bucket',QINIU_REGION:'cn-east-1',
    QINIU_READ_KEY:'reader',QINIU_READ_SECRET:'read-secret',QINIU_WRITE_KEY:'admin',QINIU_WRITE_SECRET:'write-secret'}
  const s=storage(env),reader=storage(env,true)
  const {fields,url}=s.upload('models/demo',3400)
  assert.equal(url,'https://up-z0.qiniup.com')
  assert.equal(fields.key,'models/demo')
  const [access,,encoded]=fields.token.split(':')
  assert.equal(access,'admin')
  const policy=JSON.parse(Buffer.from(encoded,'base64url'))
  assert.equal(policy.scope,'example-bucket:models/demo')
  assert.equal(policy.fsizeLimit,3400)
  assert.equal(policy.fsizeMin,3400)
  assert.equal(policy.insertOnly,1)
  assert.ok(policy.deadline<=Date.now()/1000+600)
  const get=new URL(await reader.download('models/demo'))
  assert.equal(get.host,'example-bucket.s3.cn-east-1.qiniucs.com')
  assert.match(get.searchParams.get('X-Amz-Credential'),/^reader\//)
  await assert.rejects(reader.write('system/index.json',{}),/Read-only/)
  assert.throws(()=>storage({...env,QINIU_REGION:'unknown'}))
})
