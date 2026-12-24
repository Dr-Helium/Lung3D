import {browserViewer} from '../web/browser.js'
import {request} from './request.js'
const el=id=>document.getElementById(id)
const desk=el('desk')
const home=el('home')
for(const child of home.children)child.hidden=true
const info=document.createElement('p')
const retry=document.createElement('button')
retry.textContent='重新加载'
retry.onclick=()=>location.reload()
retry.hidden=true
home.append(info,retry)
const title=document.querySelector('header small')
title.textContent=''
document.querySelector('header strong').textContent='Lung3DShare'
el('three').textContent='三维'
el('snapshot').textContent='保存视图'
const tools=document.createElement('div')
tools.id='drawer'
desk.append(tools)
let current
for(const [label,section] of [['图层','scope'],['肺段','regionPanel'],['结节','targetLayers'],['收起',null]]){
  const b=document.createElement('button')
  b.textContent=label
  tools.append(b)
  b.onclick=()=>{
    const show=section&&current!==b
    current?.classList.remove('on')
    current=show?b:null
    desk.classList.toggle('expanded',!!show)
    if(show){
      b.classList.add('on')
      const target=el(section)
      const stack=el('controlStack')
      stack.scrollTop=0
      if(section!=='scope')stack.scrollTop=(target.getClientRects().length?target:el('emptyTargets')).getBoundingClientRect().top-stack.getBoundingClientRect().top-26
    }
  }
}
let start
el('ct').addEventListener('pointerdown',e=>{
  if(e.pointerType==='touch'&&!el('zoom').classList.contains('on')){
    start={id:e.pointerId,y:e.clientY,z:Number(el('slider').value)}
    el('ct').setPointerCapture(e.pointerId)
  }
})
el('ct').addEventListener('pointermove',e=>{
  if(start?.id!==e.pointerId)return
  const slider=el('slider')
  const z=Math.min(Number(slider.max),Math.max(0,start.z+Math.round((start.y-e.clientY)/6)))
  if(z!==Number(slider.value)){slider.value=z;slider.dispatchEvent(new Event('input'))}
})
el('ct').onlostpointercapture=()=>{start=null}
async function open(){
  info.textContent='正在获取模型…'
  const code=location.hash.slice(1)
  const load=browserViewer(()=>location.reload())
  const {url,name}=await (code.startsWith('admin/')?request('view',{model:code.slice(6)}):request('share',{token:code}))
  title.textContent=name
  document.title=name+' · Lung3DShare'
  info.textContent='正在下载 '+name+'…'
  const response=await fetch(url,{cache:'no-store',credentials:'omit'})
  if(!response.ok)throw Error('下载失败，请重新加载')
  const blob=await response.blob()
  info.textContent='正在打开模型…'
  retry.hidden=false
  await load(blob)
}
window.addEventListener('hashchange',()=>location.reload())
open().catch(e=>{
  info.textContent=e.status?e.message:'无法加载模型，请检查网络与 WebGL 支持'
  retry.hidden=false
})
