import {pipeline} from 'node:stream/promises'
import {createServer} from 'node:http'
import {randomUUID} from 'node:crypto'
import {readFile} from 'node:fs/promises'
import {parseEnv} from 'node:util'
import {storage} from '../../deploy/Lung3DShare/storage.mjs'
import {maxArchiveBytes} from '../../packages/format/javascript/zip.mjs'

const host='127.0.0.1:8787'
const html=await readFile('dist/r2/index.html')
const pending=new Map()

async function bucket(){
  const env=parseEnv(await readFile('local/.env.share','utf8'))
  if(!/^[a-z0-9][a-z0-9-]{1,61}[a-z0-9]$/.test(env.R2_BUCKET||''))throw Error()
  env.STORAGE_PROVIDER='r2'
  return {store:storage(env),reader:storage(env,true)}
}

createServer(async(req,res)=>{
  function reply(code,data={}){
    res.writeHead(code,{'Content-Type':data===html?'text/html; charset=utf-8':'application/json',
      'Cache-Control':'no-store','Referrer-Policy':'no-referrer','X-Frame-Options':'DENY'})
    res.end(data===html?html:JSON.stringify(data))
  }
  if(req.headers.host!==host)return reply(403)
  if(req.method==='GET'&&req.url==='/')return reply(200,html)
  if(req.headers['x-lung3d']!=='probe'||(req.method!=='GET'&&req.headers.origin!=='http://'+host))return reply(403)
  try{
    if(req.method==='POST'&&req.url==='/ready'){await bucket();return reply(200)}
    const match=req.url.match(/^\/start\/(\d{1,9})$/)
    if(match&&req.method==='POST'){
      const size=Number(match[1])
      if(!size||size>maxArchiveBytes)return reply(400)
      const {store,reader}=await bucket()
      const id=randomUUID(),key='checks/'+id
      const put=await store.upload(key,size)
      pending.set(id,{store,reader,key,put,size})
      setTimeout(()=>pending.delete(id),1800000).unref()
      return reply(200,{put:'/put/'+id,id})
    }
    const [,action,id]=req.url.match(/^\/(put|get|remove)\/([a-f0-9-]+)$/)||[]
    const item=pending.get(id)
    if(!item)return reply(404)
    if(action==='put'&&req.method==='PUT'){
      if(Number(req.headers['content-length'])!==item.size||item.started)return reply(400)
      item.started=true
      const result=await fetch(item.put,{method:'PUT',body:req,duplex:'half',redirect:'error',
        headers:{'Content-Length':String(item.size),'If-None-Match':'*'}})
      await result.body?.cancel()
      item.uploaded=result.ok
      return reply(result.status)
    }
    if(!item.uploaded)return reply(409)
    if(action==='get'&&req.method==='GET'){
      const result=await fetch(await item.reader.download(item.key),{redirect:'error'})
      if(!result.ok){await result.body?.cancel();return reply(result.status)}
      res.writeHead(200,{'Content-Type':'application/octet-stream','Cache-Control':'no-store'})
      await pipeline(result.body,res)
      return
    }
    if(action!=='remove'||req.method!=='POST')return reply(405)
    await item.store.remove(item.key)
    pending.delete(id)
    reply(200)
  }catch{if(!res.headersSent)reply(503);else res.destroy()}
}).listen(8787,'127.0.0.1',()=>console.log('Lung3D R2   http://'+host+'/   Ctrl+C 停止'))
