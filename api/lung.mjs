import {connectCatalog} from '../deploy/Lung3DShare/sqlite.mjs'
import {auth} from '../deploy/Lung3DShare/auth.mjs'
import {library,fail,index} from '../deploy/Lung3DShare/library.mjs'
import {storage} from '../deploy/Lung3DShare/storage.mjs'

export function handler(env,connect=storage){
  let catalog
  function models(readOnly=false){
    const store=connect(env,readOnly)
    if(env.LUNG_CATALOG==='sqlite'){
      catalog??=connectCatalog(env)
      return {...store,catalog}
    }
    if(env.LUNG_CATALOG&&env.LUNG_CATALOG!=='json')throw Error('Unknown catalog')
    return store
  }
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
      if(op==='share')return send(await library(models(true),req.body))
      const session=auth(env)
      if(op==='logout'||op==='login'){
        if(op==='login')await session.login(models(),req.body)
        res.setHeader('Set-Cookie',session.cookie(op==='login'))
        return send({ok:true})
      }
      if(!session.valid(h.cookie))fail(401,'请登录')
      // Refresh the browser lifetime on library visits, including valid legacy sessions.
      if(op==='list')res.setHeader('Set-Cookie',session.cookie(true))
      const store=models()
      if(op==='test'){
        const reader=connect(env,true)
        if(store.catalog){
          const [db]=await Promise.all([store.catalog.load(),store.catalog.testLogin()])
          const model=db.items.find(row=>row.state==='ready'&&!row.problem)
          if(model){
            const key='models/'+model.id+'.lung3d'
            await Promise.all([store.size(key),reader.size(key)])
          }else await store.inventory()
        }else await Promise.all([store.size(index),reader.size(index)])
        return send({ok:true,catalog:store.catalog?'sqlite':'json'})
      }
      send(await library(store,req.body,env.STORAGE_PROVIDER==='qiniu'?env.QINIU_UPLOAD_VERIFIED==='yes':env.UPLOAD_VERIFIED==='yes'))
    }catch(e){
      res.statusCode=e.status||503
      send({error:e.status?e.message:'存储操作未完成，请检查连接并刷新列表'})
    }
  }
}
export default handler(process.env)
