import {openArchive} from '../../packages/format/javascript/archive.mjs'
import {startWorkbench} from '../../packages/workbench/src/ui.js'

const picker=document.createElement('input')
picker.type='file'
picker.accept='.lung3d'
picker.hidden=true
document.body.append(picker)
document.querySelector('header small').textContent='模型查看器'
document.querySelector('#home h1').textContent='浏览肺部三维模型'
document.querySelector('#home p').textContent='选择本机的 .lung3d 文件，对照三维模型与轴位 CT。文件仅在浏览器中读取。'
document.querySelector('#choose').textContent='打开 .lung3d 文件'
document.querySelector('#open').textContent='打开模型'
document.querySelector('#snapshot').textContent='保存视图'

startWorkbench(({opening,receive})=>{
  let generation=0,readSlice,latest,activeURL
  function clear(){
    generation++
    readSlice=null
    if(activeURL)URL.revokeObjectURL(activeURL)
    activeURL=null
  }
  picker.onchange=async()=>{
    const file=picker.files[0]
    if(!file)return
    picker.value=''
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
    if(op==='open')picker.click()
    if(op==='reset')clear()
    if(op==='slice'&&readSlice)return display(args)
    if(op==='snapshot'){
      const link=document.createElement('a')
      link.download='Lung3D.png'
      link.href='data:image/png;base64,'+args.png
      link.click()
    }
  }
})
