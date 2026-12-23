import {indexZip} from './zip.mjs'

function validate(meta){
  if(meta?.version!==1) throw Error('不支持此模型包版本')
  const triple=(v,test)=>Array.isArray(v)&&v.length===3&&v.every(test)
  const valid=ok=>{if(!ok) throw Error('模型包的影像或标记信息无效')}
  valid(triple(meta.shape,n=>Number.isInteger(n)&&n>0&&n<=65535))
  valid(triple(meta.spacing,n=>Number.isFinite(n)&&n>0)&&triple(meta.origin,Number.isFinite))
  valid(Array.isArray(meta.targets??[]))
  const inBounds=(n,i)=>Number.isInteger(n)&&n>=0&&n<meta.shape[i]
  for(const p of meta.targets??[]){
    valid(Number.isInteger(p?.id)&&triple(p.xyz,inBounds))
    for(const runs of [p.runs,p.originalRuns,p.correctedRuns]){
      if(runs==null) continue
      valid(Array.isArray(runs)&&runs.length)
      for(const row of runs){
        valid(Array.isArray(row)&&row.length===4)
        const [z,y,a,b]=row
        valid(inBounds(z,2)&&inBounds(y,1)&&inBounds(a,0)&&inBounds(b,0)&&a<=b)
      }
    }
  }
}

export async function openArchive(file){
  const zip=await indexZip(file)
  const meta=JSON.parse(new TextDecoder().decode(await zip.read('manifest.json',16_000_000)))
  validate(meta)
  for(let z=0;z<meta.shape[2];z++){
    if(!zip.has('ct/'+z+'.jpg')) throw Error('模型包缺少第 '+(z+1)+' 层 CT')
  }
  async function mesh(name){
    const bytes=await zip.read(name)
    const header=new DataView(bytes)
    if(bytes.byteLength<12 || header.getUint32(0,true)!==0x46546c67 ||
       header.getUint32(4,true)!==2 || header.getUint32(8,true)!==bytes.byteLength)
      throw Error(name+' 不是有效的 GLB 模型')
    return bytes
  }
  const model=await mesh('model.glb')
  const original=zip.has('surface.glb')?await mesh('surface.glb'):null
  const regions=zip.has('regions.glb')?await mesh('regions.glb'):null
  const lobar=zip.has('lobar.glb')?await mesh('lobar.glb'):null
  async function slice(z){
    if(!Number.isInteger(z)||z<0||z>=meta.shape[2]) throw Error('CT 层号超出范围')
    return zip.read('ct/'+z+'.jpg',32_000_000)
  }
  return {payload:{meta,model,original,regions,lobar,size:file.size},slice}
}
