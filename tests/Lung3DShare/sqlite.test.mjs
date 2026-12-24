import test from 'node:test'
import assert from 'node:assert/strict'
import {createClient} from '@libsql/client'
import {catalog} from '../../deploy/Lung3DShare/sqlite.mjs'
import {library,empty,limit} from '../../deploy/Lung3DShare/library.mjs'
import {memory} from './mock.mjs'

const reserve={op:'reserve',size:34e6,name:'仅供测试的名称'}
async function initialize(t,s){
  const client=createClient({url:'file::memory:'})
  t.after(()=>client.close())
  const db=catalog(client,'12'.repeat(32))
  await db.init()
  assert.deepEqual(await db.load(),empty())
  s.catalog=db
  s.read=s.write=()=>assert.fail('unexpected JSON access')
  return client
}

test('SQLite initialization preserves existing links, encrypts names and tokens and rejects stale commits',async t=>{
  const s=memory()
  const client=await initialize(t,s)
  const model=(await library(s,reserve,true)).upload.id
  s.objects.set('models/'+model+'.lung3d',reserve.size)
  const {token}=(await library(s,{op:'finish',model})).items[0]
  await s.catalog.init()
  await assert.rejects(catalog(client,'11'.repeat(32)).init())
  const stale=await s.catalog.load()
  const raw=JSON.stringify((await client.execute('SELECT * FROM lung_models')).rows)
  assert.ok(!raw.includes(token)&&!raw.includes(reserve.name))
  await assert.rejects(catalog(client,'11'.repeat(32)).load())
  const share=token=>library(s,{op:'share',token})
  assert.equal((await share(token)).name,reserve.name)
  await library(s,{op:'rename',model,name:'新名称'})
  assert.equal((await share(token)).name,'新名称')
  const next=(await library(s,{op:'rotate',model})).items[0].token
  await assert.rejects(share(token),/撤销/)
  await library(s,{op:'revoke',model})
  assert.equal(await s.catalog.commit(stale,{...stale,items:[]}),false)
  assert.equal((await s.catalog.load()).items.length,1)
  await assert.rejects(share(next),/撤销/)
  await client.execute('DROP TABLE lung_models')
  await assert.rejects(s.catalog.init())
  await assert.rejects(share(token))
})

test('SQLite reserves atomically without listing objects and reconciles on demand',async t=>{
  const s=memory()
  s.objects.set('orphan',limit-50e6)
  const client=await initialize(t,s)
  await library(s,{op:'check'})
  const initial=await s.catalog.load()
  const inventory=s.inventory
  s.inventory=()=>assert.fail('unexpected inventory')
  const results=await Promise.allSettled([library(s,reserve,true),library(s,reserve,true)])
  assert.equal(results.filter(r=>r.status==='fulfilled').length,1)
  assert.equal(results.find(r=>r.reason).reason.status,413)
  const {items,used}=await library(s,{op:'list'})
  assert.equal(used,limit-16e6)
  assert.equal((await s.catalog.load()).revision,initial.revision+1)
  const model=items[0].id
  s.objects.set('models/'+model+'.lung3d',reserve.size)
  await library(s,{op:'finish',model})
  const result=await library(s,{op:'delete',model})
  assert.equal(result.items.length,0)
  assert.equal(result.used,used)
  s.inventory=inventory
  s.objects.delete('orphan')
  assert.equal((await library(s,{op:'check'})).used,reserve.size)
  assert.equal((await client.execute('SELECT sum(size) AS n FROM lung_models')).rows[0].n,reserve.size)
})
