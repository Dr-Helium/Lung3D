import {createHmac,randomUUID} from 'node:crypto'
import {setTimeout as wait} from 'node:timers/promises'

// Kodo's URL-safe base64 preserves padding.
const encode=b=>Buffer.from(b).toString('base64').replaceAll('+','-').replaceAll('/','_')
export function grant(bucket,key,size,credentials){
  const policy=encode(JSON.stringify({scope:bucket+':'+key,insertOnly:1,
    fsizeMin:size,fsizeLimit:size,deadline:Math.floor(Date.now()/1000)+600}))
  const signature=encode(createHmac('sha1',credentials.secretAccessKey).update(policy).digest())
  return {url:'https://up-z0.qiniup.com',fields:{key,token:credentials.accessKeyId+':'+signature+':'+policy}}
}

function conflict(){
  return Object.assign(Error('Directory conflict'),{$metadata:{httpStatusCode:412}})
}
// Use exclusive creation for each JSON writer. Never steal a lock on timeout:
// a previous invocation could still be committing a change.
export function kodo(base,bucket,credentials,readOnly){
  const upload=(key,size)=>grant(bucket,key,size,credentials)
  async function create(key,value){
    const file=new Blob([JSON.stringify(value)])
    const {url,fields}=upload(key,file.size)
    const form=new FormData()
    form.set('token',fields.token)
    form.set('key',key)
    form.set('file',file,'record.json')
    const response=await fetch(url,{method:'POST',body:form,redirect:'error'})
    if(response.status===614)throw conflict()
    if(!response.ok)throw Object.assign(Error('Kodo upload failed'),{$metadata:{httpStatusCode:response.status}})
    if((await response.json()).key!==key)throw Error('Unexpected key')
  }
  return {...base,upload,
    async write(key,value,etag){
      if(readOnly)throw Error('Read-only')
      const lock=key+'.lock'
      const owner=randomUUID()
      for(let i=0;;i++){
        try{await create(lock,{owner});break}catch(e){
          if(e.$metadata?.httpStatusCode!==412||i>=3)throw e
          await wait(100*(i+1))
        }
      }
      try{
        if((await base.read(lock))?.value.owner!==owner)throw Error('Lock not visible')
        const current=await base.read(key)
        if(current?.etag!==etag)throw conflict()
        if(current)await base.replace(key,value)
        else await create(key,value)
      }finally{
        if((await base.read(lock))?.value.owner===owner)await base.remove(lock)
      }
    }
  }
}
