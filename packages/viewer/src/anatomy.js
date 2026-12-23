export const lobeNames=['左上叶','左下叶','右上叶','右中叶','右下叶'], segNames=['S1 尖段','S2 后段','S3 前段','S4 外侧段','S5 内侧段','S6 背段','S7 内基底段','S8 前基底段','S9 外基底段','S10 后基底段','S1+2 尖后段','S3 前段','S4 上舌段','S5 下舌段','S6 背段','S7+8 前内基底段','S9 外基底段','S10 后基底段']
const parent=[-1,2,2,2,3,3,4,4,4,4,4,0,0,0,0,1,1,1,1]
const hues=['#429ad1','#9d80d9','#31b8a3','#eda346','#ae82c9','#4cc4bf','#78a1ed','#ef8d62','#e3bb50','#c889d4','#55cbb7','#ec8a9c','#9d9be4','#6ec659','#ce9454','#64a8da','#c687e2','#ef9967','#71c7a8','#eda845','#538fdd','#c584ca','#77b55f']

const defaultOpacity=50

// Labels use the same one-based display IDs as the original viewer.
export function anatomyControls(T,u,group,refresh,locked){
 const rows=[],blocks=[]
 const bind=(button,fn)=>{button.onclick=fn}
 const info=u.regionInfo
 u.regionList.replaceChildren()
 u.regionTools.hidden=!group
 u.regionList.hidden=!group
 u.regionPanel.hidden=false
 if(!group){
  info.textContent=locked?'此模型包没有肺叶数据，请用原始 DICOM 重新重建。':'本次未获得肺叶分割结果。'
  return null
 }
 function row(id,lobe,seg,host){
  const mesh=group.getObjectByName(id)
  if(!mesh)return
  const color=hues[seg?seg+4:lobe]
  const name=seg?segNames[seg-1]:lobeNames[lobe]
  const line=document.createElement('div')
  line.className='regionRow'
  line.innerHTML=`<button class="fold" aria-expanded="false">▸</button><label><input type="checkbox"><i></i><span></span></label><input type="range" min="0" max="100" value="${defaultOpacity}"><output>${defaultOpacity}%</output>`
  const [fold,label,slider,value]=line.children,box=label.firstChild
  label.lastChild.textContent=name
  slider.setAttribute('aria-label',lobeNames[lobe]+(seg?' '+name:'')+'不透明度')
  label.children[1].style.background=color;slider.style.accentColor=color
  if(seg)fold.hidden=true
  else fold.setAttribute('aria-label','展开'+name+'肺段')
  host.append(line)
  mesh.material.dispose()
  if(!mesh.geometry.attributes.normal)mesh.geometry.computeVertexNormals()
  mesh.material=new T.MeshStandardMaterial({color,roughness:.7,transparent:true,opacity:defaultOpacity/100,depthWrite:false})
  mesh.visible=false
  mesh.userData.region=true
  const item={mesh,box,slider,value,fold,lobe,seg,color,side:lobe>=2?1:2}
  rows.push(item)
  const update=()=>{
   if(box.checked){
    if(!+slider.value)slider.value=defaultOpacity
    for(const r of rows)if(r.lobe===lobe&&!!seg!==!!r.seg)r.box.checked=false
   }
   sync()
  }
  box.onchange=update
  slider.oninput=()=>{box.checked=+slider.value>0;update()}
  return item
 }
 for(const lobe of [2,3,4,0,1]){
  const root=document.createElement('div'),child=document.createElement('div')
  const head=row('Lobe'+(lobe+1),lobe,0,root)
  if(!head)continue
  child.className='segmentRows';child.hidden=true
  for(let i=1;i<=18;i++)if(parent[i]===lobe)row('Segment'+i,lobe,i,child)
  if(!child.children.length){
   head.fold.disabled=true;head.fold.textContent='–';head.fold.title='分支不足，未估算此叶肺段'
  }
  head.fold.onclick=()=>{
   child.hidden=!child.hidden;head.fold.textContent=child.hidden?'▸':'▾'
   head.fold.setAttribute('aria-expanded',String(!child.hidden))
  }
  root.append(child);u.regionList.append(root);blocks.push({root,side:head.side})
 }
 let side=0
 const n=blocks.length,count=rows.length-n
 info.textContent=n+' 叶 · '+count+' 段　肺段按分支估算，请复核。'
 if(count<18)info.textContent+=' 未匹配区域已省略。'
 const eligible=r=>!side||r.side===side
 function sync(nextSide=side){
  side=nextSide
  for(const b of blocks)b.root.hidden=!eligible(b)
  for(const r of rows){
   const a=+r.slider.value/100
   r.mesh.visible=eligible(r)&&r.box.checked&&a>0
   r.mesh.material.transparent=a<1
   r.mesh.material.opacity=a
   r.mesh.material.depthWrite=a===1
   r.value.textContent=r.slider.value+'%'
  }
  const leaves=rows.filter(eligible)
  u.allS.disabled=!leaves.some(r=>r.seg)
  u.allL.disabled=!leaves.length
  for(const [btn,kind] of [[u.allL,1],[u.allS,2],[u.noneR,0]]){
   const on=leaves.length&&leaves.every(r=>r.box.checked===(kind===(r.seg?2:1)))&&!btn.disabled
   btn.classList.toggle('on',!!on)
   btn.setAttribute('aria-pressed',String(!!on))
  }
  refresh()
 }
 function preset(kind){
  for(const r of rows)if(eligible(r)){
   r.box.checked=kind===(r.seg?2:1)
   if(r.box.checked)r.slider.value=defaultOpacity
  }
  sync()
 }
 bind(u.allL,()=>preset(1));bind(u.allS,()=>preset(2));bind(u.noneR,()=>preset(0))
 return {sync,rows,reset(){for(const r of rows)r.box.checked=false;sync(0)}}
}
