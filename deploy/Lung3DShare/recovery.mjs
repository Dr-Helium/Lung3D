import {index,empty} from './library.mjs'

// Run with uploads stopped. Never restore old bearer links or unconfirmed files.
export async function recoveryPlan(store){
  const files=await store.inventory()
  const candidates=[]
  for(const slot of [0,1]){
    try{
      const saved=(await store.read('system/backup-'+slot+'.json'))?.value
      if(saved?.version===1&&Number.isSafeInteger(saved.revision)&&Array.isArray(saved.items))candidates.push(saved)
    }catch(e){if(!(e instanceof SyntaxError))throw e}
  }
  const best=candidates.sort((a,b)=>b.revision-a.revision)[0]
  if(!best)throw Error('未找到可用的备份')
  const result=empty()
  result.revision=best.revision+1
  if(Number.isSafeInteger(best.quota)&&best.quota>0)result.quota=best.quota
  for(const row of best.items){
    if(row.state!=='ready'||!/^[\w-]{32}$/.test(row.id)||!Number.isSafeInteger(row.size)||typeof row.name!=='string')continue
    const file='models/'+row.id+'.lung3d'
    if(files.get(file)!==row.size)continue
    result.items.push({...row,token:undefined,problem:undefined})
    files.delete(file)
  }
  for(const [key,size] of files)if(![index,'system/backup-0.json','system/backup-1.json','system/login.json'].includes(key))result.extra+=size
  result.checked=Date.now()
  return result
}
