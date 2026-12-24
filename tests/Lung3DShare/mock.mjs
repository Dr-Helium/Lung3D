import {index,empty} from '../../deploy/Lung3DShare/library.mjs'
export function memory(){
  const records=new Map(),objects=new Map()
  let rev=0
  const store={
    records,objects,
    async read(k){return structuredClone(records.get(k))},
    async write(k,value,etag){
      if(records.get(k)?.etag!==etag)throw Object.assign(Error('conflict'),{$metadata:{httpStatusCode:412}})
      records.set(k,{etag:String(++rev),value:structuredClone(value)})
    },
    async size(k){
      if(records.has(k))return 100
      if(!objects.has(k))throw Error('missing')
      return objects.get(k)
    },
    async remove(k){records.delete(k);objects.delete(k)},
    async inventory(){return new Map(objects)},
    async upload(k){return 'https://share.test/'+k},
    async download(k){return 'https://share.test/'+k}
  }
  store.write(index,empty())
  return store
}
