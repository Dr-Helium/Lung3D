import {auth} from '../deploy/Lung3DShare/auth.mjs'
import {library,fail,index} from '../deploy/Lung3DShare/library.mjs'
import {storage} from '../deploy/Lung3DShare/storage.mjs'

export function handler(env,connect=storage){
  return async(req,res)=>{
    res.setHeader('Content-Type','application/json; charset=utf-8')
    res.setHeader('Cache-Control','private, no-store')
    const send=data=>res.end(JSON.stringify(data))
    try{
      const h=req.headers
      if(req.method!=='POST'||!/^application\/json(?:;|$)/i.test(h['content-type']||'')||
        h.origin!==env.APP_ORIGIN||!env.APP_ORIGIN||h['x-lung']!=='1')fail(403,'请从本站打开')
      if(!req.body||Buffer.byteLength(JSON.stringify(req.body))>4096)fail(400,'请求无效')
      const {op}=req.body
      if(op==='share')return send(await library(connect(env,true),req.body))
      const session=auth(env)
      if(op==='logout'||op==='login'){
        if(op==='login')await session.login(connect(env),req.body)
        res.setHeader('Set-Cookie',session.cookie(op==='login'))
        return send({ok:true})
      }
      if(!session.valid(h.cookie))fail(401,'请登录')
      const store=connect(env)
      if(op==='test'){
        await Promise.all([store.size(index),connect(env,true).size(index)])
        return send({ok:true})
      }
      send(await library(store,req.body,env.STORAGE_PROVIDER==='qiniu'?env.QINIU_UPLOAD_VERIFIED==='yes':env.UPLOAD_VERIFIED==='yes'))
    }catch(e){
      res.statusCode=e.status||503
      send({error:e.status?e.message:'存储操作未完成，请检查连接并刷新列表'})
    }
  }
}
export default handler(process.env)
