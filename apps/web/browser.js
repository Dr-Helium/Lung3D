import {openArchive} from '../../packages/format/javascript/archive.mjs'
import {startWorkbench} from '../../packages/workbench/src/ui.js'

function snapshotName(){
  const now=new Date()
  const pad=n=>String(n).padStart(2,'0')
  const date=[now.getFullYear(),now.getMonth()+1,now.getDate()].map(pad).join('')
  const time=[now.getHours(),now.getMinutes(),now.getSeconds()].map(pad).join('')
  return 'Lung3D_'+date+'_'+time+'_'+String(now.getMilliseconds()).padStart(3,'0')+'.png'
}

export function browserViewer(choose){
  let load
  startWorkbench(({opening,receive})=>{
    let generation=0,readSlice,latest,activeURL
    function clear(){
      generation++
      readSlice=null
      if(activeURL)URL.revokeObjectURL(activeURL)
      activeURL=null
    }
    load=async file=>{
      clear()
      const current=generation
      opening()
      try{
        const {payload,slice}=await openArchive(file)
        if(current!==generation)return
        readSlice=slice
        await receive(payload)
      }catch(e){
        if(current===generation){
          clear()
          opening()
          await receive({error:'无法打开模型包。'+e.message})
        }
      }
    }

    async function display({z,seq}){
      const current=generation
      latest=seq
      let url
      try{
        const buffer=await readSlice(z)
        if(current!==generation||latest!==seq)return
        url=URL.createObjectURL(new Blob([buffer],{type:'image/jpeg'}))
        await receive({imageURL:url,seq})
        if(current!==generation||latest!==seq)return
        if(activeURL)URL.revokeObjectURL(activeURL)
        activeURL=url
        url=null
      }catch{
        if(current===generation&&latest===seq)await receive({error:'无法读取第 '+(z+1)+' 层 CT，请检查模型包。'})
      }finally{
        if(url)URL.revokeObjectURL(url)
      }
    }
    return (op,args)=>{
      if(op==='open')choose()
      if(op==='reset')clear()
      if(op==='slice'&&readSlice)return display(args)
      if(op==='snapshot'){
        const link=document.createElement('a')
        link.download=snapshotName()
        link.href='data:image/png;base64,'+args.png
        link.click()
      }
    }
  })
  return load
}
