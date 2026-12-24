import {randomBytes,randomInt} from 'node:crypto'
import {maxArchiveBytes} from '../../packages/format/javascript/zip.mjs'
import {conflict} from './storage.mjs'

const margin=500_000_000
export const limit=10e9-margin
export const index='system/index.json'
export const empty=()=>({version:1,revision:0,quota:limit,items:[],checked:0,extra:0})
const id=()=>randomBytes(24).toString('base64url')
const letters='ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz'
function shareToken(items){
  let token
  do{
    token=Array.from({length:12},()=>letters[randomInt(letters.length)]).join('')
  }while(items.some(row=>row.token===token))
  return token
}
const key=row=>'models/'+row.id+'.lung3d'
const backup=n=>'system/backup-'+n+'.json'
const indexLimit=1_000_000
// Bound growth of the index, two rotating snapshots and the login guard.
const overhead=3*indexLimit+4096
const reserved=new Set([index,backup(0),backup(1),'system/login.json'])
export function fail(status,message){throw Object.assign(Error(message),{status})}
function title(name){
  if(typeof name!=='string'||!name.trim()||name.length>100||/[\x00-\x1f/\\]/.test(name))fail(400,'请输入 1 至 100 字的有效名称')
  return name.trim()
}
function usage(db){return db.extra+db.items.reduce((sum,r)=>sum+r.size,0)}
function summary(db,store){
  return {items:db.items.filter(r=>r.state!=='removed'),checked:db.checked,
    used:usage(db),limit:db.quota??limit,capacityGB:((db.quota??limit)+margin)/1e9,provider:store.provider,reserve:store.catalog?0:overhead}
}
async function load(store){
  const data=store.catalog?{value:await store.catalog.load(),etag:'sqlite'}:await store.read(index)
  if(!data?.etag||data.value?.version!==1||!Array.isArray(data.value.items)||
    !Number.isSafeInteger(data.value.revision)||data.value.items.some(r=>
      !/^[\w-]{32}$/.test(r.id)||!Number.isSafeInteger(r.size)||r.size<1||
      !['pending','ready','removed'].includes(r.state)))fail(503,'目录未初始化或已损坏，请检查存储')
  return data
}
async function reconcile(store,db){
  const files=await store.inventory()
  if(!store.catalog)for(const k of reserved)files.delete(k)
  for(const r of db.items){
    const k=key(r)
    const size=files.get(k)
    if(r.state==='ready'&&size!==r.size)r.problem=size===undefined?'文件缺失':'大小不符'
    else delete r.problem
    if(size!==undefined&&size<=r.size)files.delete(k)
  }
  db.extra=0
  for(const bytes of files.values()){
    if(!Number.isSafeInteger(bytes)||bytes<0)fail(503,'无法核对存储空间')
    db.extra+=bytes
  }
  db.checked=Date.now()
}
// A delete is recorded before touching the object. Retain its reservation until
// the upload URL has expired. Failed deletes are retried on reconciliation.
async function cleanup(store,db){
  for(const r of db.items.filter(r=>r.state==='removed')){
    await store.remove(key(r))
    if(Date.now()>r.until)db.items.splice(db.items.indexOf(r),1)
  }
}
async function download(store,row){
  if(row?.state!=='ready'||row.problem)fail(404,'模型不可用或分享链接已撤销')
  return {name:row.name,size:row.size,url:await store.download(key(row))}
}
export async function library(store,{op,model,name,size,token,capacityGB},uploadEnabled=false){
  if(op==='share'&&!(typeof token==='string'&&/^[a-zA-Z]{12}$/.test(token)))fail(404,'分享链接无效或已撤销')
  if(op==='share'&&store.catalog)return download(store,await store.catalog.find(token))
  if(store.catalog&&(op==='view'||op==='download')){
    if(typeof model!=='string'||!/^[-_a-zA-Z0-9]{32}$/.test(model))fail(404,'模型不可用')
    return download(store,await store.catalog.byId(model))
  }
  let item,upload
  if(op==='reserve'){
    if(!uploadEnabled)fail(503,'尚未通过存储直传验收，上传未开放')
    if(!Number.isSafeInteger(size)||size<1)fail(400,'文件大小无效')
    if(size>maxArchiveBytes)fail(413,'模型包最多 500 MB')
    item={id:id(),name:title(name),size,state:'pending',created:Date.now(),until:Date.now()+900_000}
    const grant=await store.upload(key(item),size)
    upload={id:item.id,...(typeof grant==='string'?{url:grant}:grant)}
    if(store.catalog){
      const db=await store.catalog.reserve(item)
      if(!db)fail(413,'空间不足，已计入在途上传与目录预留')
      return {...summary(db,store),upload}
    }
  }
  for(let attempt=0;attempt<6;attempt++){
    const {value:db,etag}=await load(store)
    const row=db.items.find(r=>r.state!=='removed'&&(op==='share'?r.token===token:r.id===model))
    if(op==='list')return summary(db,store)
    if(['share','view','download'].includes(op)){
      return download(store,row)
    }
    const before=structuredClone(db)
    if(op==='settings'){
      const bytes=Math.round(capacityGB*1e9)
      if(!Number.isSafeInteger(bytes)||bytes<=margin||bytes/1e9!==capacityGB)fail(400,'容量必须大于 0.5 GB')
      db.quota=bytes-margin
      if(usage(db)+(store.catalog?0:overhead)>db.quota)fail(400,'可用限额不能低于当前已用及预留容量')
    }else if(op==='check'||op==='reserve'||(op==='cleanup'&&store.catalog)){
      await cleanup(store,db)
      if(!store.catalog||op==='check')await reconcile(store,db)
      if(op==='reserve'){
        if(usage(db)+overhead+size>(db.quota??limit))fail(413,'空间不足，已计入在途上传与目录预留')
        db.items.push(item)
      }
    }else{
      if(!row)fail(404,'未找到模型，请刷新列表')
      if(op==='delete'){
        row.state='removed'
        delete row.token
      }else if(op==='finish'){
        if(row.state==='ready')return summary(db,store)
        if(await store.size(key(row))!==row.size)fail(409,'文件大小不符，请删除后重新上传')
        row.state='ready'
        row.token=shareToken(db.items)
      }else if(op==='rename')row.name=title(name)
      else if(row.state!=='ready')fail(409,'上传未完成')
      else if(op==='revoke')delete row.token
      else if(op==='rotate')row.token=shareToken(db.items)
      else fail(400,'未知操作')
    }
    db.revision++
    if(store.catalog){
      if(!await store.catalog.commit(before,db))continue
    }else{
      if(!await saveJson(store,before,db,etag))continue
    }
    if(op==='delete')return library(store,{op:store.catalog?'cleanup':'check'})
    return {...summary(db,store),upload}
  }
  fail(409,'目录正在更新，请刷新后重试')
}
async function saveJson(store,before,db,etag){
  if(Buffer.byteLength(JSON.stringify(db))>indexLimit)fail(413,'模型目录过大')
  try{
    const slot=backup(before.revision%2)
    const last=await store.read(slot)
    if(!last||last.value.revision<before.revision)await store.write(slot,before,last?.etag)
    await store.write(index,db,etag)
  }catch(e){if(conflict(e))return false;throw e}
  return true
}
