import {createViewer,loadModel,color,targetName} from '../../viewer/src/viewer.js'

export function startWorkbench(connect){
const u=Object.fromEntries([...document.querySelectorAll('[id]')].map(e=>[e.id,e]))
let meta,points=[],next=1,z,seq=0,displayed,archived=false,ready=false,mode,token=0
let reading=false,previousView='both'
let savedPoints=null,dirty=false,savePending=false
const post=connect({receive,opening,saving})
const viewer=createViewer(u,{
 onSnapshot:png=>post('snapshot',{png}),
 onTarget:p=>jumpTo(p),
 onPick:xyz=>{
  if(mode==='three')view('both')
  if(zoomed){focusPoint({xyz});positionFrame()}
  slice(xyz[2]);u.ct.scrollIntoView({block:'nearest'})
 }
})
const show=(e,b)=>e.hidden=!b
function wait(msg,p){
 show(u.overlay,true);u.stage.textContent=msg;u.error.textContent=''
 u.choices.replaceChildren();show(u.bar,true)
 if(p===undefined)u.bar.removeAttribute('value');else u.bar.value=p
 u.cancel.textContent='取消';u.cancel.onclick=reset
}
function checkChanges(){
 const changed=ready&&!archived&&JSON.stringify(points)!==savedPoints
 if(changed===dirty)return
 dirty=changed
 post('modelState',{dirty})
}
function reset(){post('reset');opening();show(u.overlay,false)}
function opening(){
 layoutBrowse(false);show(u.browse,false);viewer.clear()
 token++;seq++;active=null;displayed=null;u.vessels.checked=false;show(u.vesselMask,false);u.showEdges.checked=true;meta=null;points=[];next=1;ready=false
 savedPoints=null;savePending=false;checkChanges()
 jobStatus(false);zoom(false)
 u.notice.textContent='';show(u.desk,false);show(u.open,false);show(u.home,true)
 u.img.removeAttribute('src');u.win.selectedIndex=0
 wait('正在读取文件')
}
function saving(){savePending=true;wait('正在保存模型包');u.cancel.hidden=true}
function select(index){wait('读取轴位影像');post('select',{index})}
function fail(error){
 wait('未能完成操作');show(u.bar,false);u.error.textContent=error
 u.cancel.textContent='返回';u.cancel.onclick=()=>show(u.overlay,false)
}
async function receive(r){
 if(r.requestSave){
  if(!ready||archived||savePending||!u.overlay.hidden)return post('saveFinished',{ok:false})
  return post('save',{points})
 }
 if(savePending&&(r.saved||r.error||r.dead)){
  savePending=false
  if(r.saved){savedPoints=JSON.stringify(points);checkChanges()}
  post('saveFinished',{ok:!!r.saved})
 }
 if(!savePending)u.cancel.hidden=false
 if(r.snapshotSaved){u.notice.textContent='已保存三维视图';return}
 if(r.dead){reset();return fail('计算进程已退出，请重新打开文件。')}
 if(r.buildError){jobStatus(false);list();return fail(r.buildError)}
 if(r.error){if(meta)list();return fail(r.error)}
 if(r.lesion){
  show(u.overlay,false)
  active=r.lesion
  const index=points.findIndex(p=>p.id===active.id)
  if(index<0){points.push(active);next++}
  else{
   if(points[index].name)active.name=points[index].name
   points[index]=active
  }
  u.showEdges.checked=true;edited();return
 }
 if(r.stage&&building)return jobStatus(true,r.stage,r.percent)
 if(r.stage)return wait(r.stage+'　'+r.percent+'%',r.percent)
 if(r.groups){
  if(r.groups.length===1)return select(0)
  wait('选择 CT 序列');show(u.bar,false)
  r.groups.forEach(({number,shape,spacing},i)=>{
   let b=document.createElement('button')
   b.textContent='序列 '+number+'　'+(r.groups[i].sourceShape?'1024 → 512　':'')+shape[2]+' 层　层距 '+spacing[2].toFixed(2)+' mm'
   b.onclick=()=>select(i);u.choices.append(b)
  })
  return
 }
 if(r.image||r.imageURL){
  if(r.seq!==seq)return
  const im=new Image();im.src=r.imageURL||'data:image/jpeg;base64,'+r.image
  const overlay=new Image()
  if(r.vessels)overlay.src='data:image/png;base64,'+r.vessels
  await Promise.all([im.decode(),r.vessels?overlay.decode():null])
  if(r.seq===seq){
   if(r.vessels)u.vesselMask.src=overlay.src
   show(u.vesselMask,!!r.vessels)
   u.img.src=im.src;displayed=z;viewer.setSlice(z);u.frame.style.visibility='visible';marks()}
  return
 }
 show(u.overlay,false)
 if(r.saved){u.notice.textContent='已保存模型包';return}
 if(r.meta){
  meta=r.meta;archived=!!r.model;points=meta.targets||[];active=points[0]||null
  show(u.home,false);show(u.open,true);show(u.desk,true)
  const [w,h,n]=meta.shape
  u.meta.textContent=(meta.sourceShape?'1024 → 512　':w+' × '+h+'　')+n+' 层 · '+meta.spacing[2].toFixed(2)+' mm'
  u.slider.max=n-1;u.win.disabled=archived
  view('axial');slice(points[0]?.xyz[2]??Math.floor(n/2));list()
 }
 if(r.model){
  ready=true;checkChanges();jobStatus(false);list()
  u.save.textContent='保存模型包 · '+(r.size/1048576).toFixed(1)+' MiB'
  const version=token
  try{
   const assets=await loadModel(r)
   if(token!==version)return
   show(u.browse,!archived);view('both')
   viewer.renderModel(assets,{meta,locked:archived,points,displayed,initialSlice:z})
   if(archived)browse(true)
  }catch(e){if(version===token)fail('三维预览失败。'+e.message)}
 }
}
u.choose.onclick=()=>post('open',{kind:'dicom'})
u.reopen.onclick=()=>post('open',{kind:'model'})
u.open.onclick=()=>post('open')
u.save.onclick=()=>{
 if(!ready||reading||archived)return
 post('save',{points})
}
let zoomed=false,focusX=.5,focusY=.5,drag=null,moved=false
function focusPoint(p){
 focusX=p?(p.xyz[0]+.5)/meta.shape[0]:.5
 focusY=p?(p.xyz[1]+.5)/meta.shape[1]:.5
}
function positionFrame(){
 const w=u.frame.offsetWidth,h=u.frame.offsetHeight
 if(!w||!h)return
 const clamp=(center,n,view)=>{
  const edge=Math.min(.5,view/(2*n))
  return Math.max(edge,Math.min(1-edge,center))
 }
 focusX=clamp(focusX,w,u.ct.clientWidth)
 focusY=clamp(focusY,h,u.ct.clientHeight)
 u.frame.style.transform='translate('+(-focusX*100)+'%,'+(-focusY*100)+'%)'
}
function zoom(on){
 zoomed=on;drag=null;moved=false
 focusPoint(on?active:null)
 u.zoom.textContent=on?'返回全图':'局部放大'
 u.zoom.classList.toggle('on',on);show(u.zoomTip,on)
 cursor();resize()
}
function cursor(){
 u.frame.style.cursor=drag&&moved?'grabbing':ready&&!archived&&!reading?'crosshair':zoomed?'grab':'default'
}
u.zoom.onclick=()=>zoom(!zoomed)
u.frame.onpointerdown=e=>{
 moved=false
 if(!zoomed||e.button!==0)return
 drag={x:e.clientX,y:e.clientY,cx:focusX,cy:focusY,id:e.pointerId}
 u.frame.setPointerCapture(e.pointerId)
}
u.frame.onpointermove=e=>{
 if(!drag||drag.id!==e.pointerId)return
 const dx=e.clientX-drag.x,dy=e.clientY-drag.y
 if(!moved&&Math.hypot(dx,dy)<4)return
 moved=true
 focusX=drag.cx-dx/u.frame.offsetWidth
 focusY=drag.cy-dy/u.frame.offsetHeight
 positionFrame();cursor()
}
u.frame.onpointercancel=u.frame.onpointerup=()=>{drag=null;cursor()}
let building=false
function jobStatus(on,stage='',percent=0){
 building=on
 u.open.disabled=on
 show(u.job,on);show(u.build,!on&&!ready)
 u.jobBar.value=percent;u.jobPercent.textContent=percent+'%';u.jobStage.textContent=stage
 if(on)u.hint.textContent='可以继续翻层、切换窗位和放大影像。重建完成后可标记结节。'
}
u.stopJob.onclick=reset
u.build.onclick=()=>{
 if(building||ready)return
 jobStatus(true,'准备重建');post('build')
}

function slice(k){
 z=Math.max(0,Math.min(+u.slider.max,k));u.slider.value=z
 u.counter.textContent='第 '+(z+1)+' / '+meta.shape[2]+' 层'
 post('slice',{z,vessels:u.vessels.checked,seq:++seq,window:u.win.selectedIndex?[350,45]:[1500,-600]})
}
u.vessels.onchange=u.win.onchange=()=>slice(z)
u.slider.oninput=()=>slice(+u.slider.value)
let last=0
u.ct.onwheel=e=>{
 e.preventDefault()
 if(Date.now()-last>45&&e.deltaY){last=Date.now();slice(z-Math.sign(e.deltaY))}
}
window.onkeydown=e=>{
 if(!meta||!u.overlay.hidden)return
 if(e.key==='Escape'&&zoomed){zoom(false);return}
 if(e.target===u.win||e.target.type==='range')return
 if(['ArrowUp','ArrowDown'].includes(e.key)){e.preventDefault();slice(z+(e.key==='ArrowUp'?1:-1))}
}
let active=null
function estimate(seed){
 wait('正在结合血管标签分析相邻切片…')
 u.cancel.hidden=true
 post('segment',{seed})
}
function values(){
 u.rv.textContent=u.radius.value+' mm';u.gv.textContent=u.grow.value
}
for(const input of [u.radius,u.grow]){
 input.oninput=values
 input.onchange=()=>{
  if(active&&!archived)estimate({id:active.id,xyz:active.xyz,radius:+u.radius.value,grow:+u.grow.value})
 }
}
u.showEdges.onchange=marks
function marks(){
 u.marks.replaceChildren()
 const canvas=u.outline,[w,h]=meta.shape
 canvas.width=w*2;canvas.height=h*2
 if(!u.showEdges.checked)return
 const ctx=canvas.getContext('2d')
 ctx.scale(2,2)
 for(const p of points){
  const {id,xyz:[x,y,k],runs}=p
  if(runs){
   const rows=runs.filter(r=>r[0]===displayed)
   if(!rows.length)continue
   ctx.fillStyle=ctx.strokeStyle=color(p)
   ctx.globalAlpha=.16
   const pixels=new Set()
   for(const [,j,a,b] of rows){
    ctx.fillRect(a,j,b-a+1,1)
    for(let i=a;i<=b;i++)pixels.add(j*w+i)
   }
   ctx.globalAlpha=1;ctx.lineWidth=1;ctx.beginPath()
   for(const t of pixels){
    const i=t%w,j=Math.floor(t/w)
    if(!pixels.has(t-w)){ctx.moveTo(i,j);ctx.lineTo(i+1,j)}
    if(!pixels.has(t+w)){ctx.moveTo(i,j+1);ctx.lineTo(i+1,j+1)}
    if(!i||!pixels.has(t-1)){ctx.moveTo(i,j);ctx.lineTo(i,j+1)}
    if(i===w-1||!pixels.has(t+1)){ctx.moveTo(i+1,j);ctx.lineTo(i+1,j+1)}
   }
   ctx.stroke()
  }else if(k!==displayed)continue
  const el=document.createElement('span');el.className='mark'
  el.style.color=color(p)
  if(runs){el.style.border='none';el.style.boxShadow='none'}
  el.style.left=(x+.5)/w*100+'%';el.style.top=(y+.5)/h*100+'%'
  el.append(document.createElement('b'));el.firstChild.textContent=id;u.marks.append(el)
 }
}
function edited(){
 checkChanges()
 viewer.updateTargets(points)
 u.notice.textContent='标记已更新，可直接保存'
 u.save.textContent='保存模型包…'
 list()
}
u.frame.onclick=e=>{
 if(reading||moved||!ready||archived||displayed!==z)return
 const rect=u.frame.getBoundingClientRect()
 const x=Math.floor((e.clientX-rect.left)/rect.width*meta.shape[0]),y=Math.floor((e.clientY-rect.top)/rect.height*meta.shape[1])
 if(x<0||x>=meta.shape[0]||y<0||y>=meta.shape[1])return
 const hit=points.find(p=>p.runs?.some(([k,j,a,b])=>k===z&&j===y&&x>=a&&x<=b))
 if(hit){active=hit;list();return}
 estimate({id:next,xyz:[x,y,z],radius:12,grow:0})
}
function review(p){
 const messages={
  clear:'未见血管标签重叠',
  seed:'中心落在血管标签内，已保留原轮廓，请核对选点',
  internal:'血管标签局限在轮廓内，已保留原轮廓',
  large:'预计删减过多，已保留原轮廓，请复核',
  corrected:p.choice==='original'?'当前使用原轮廓':'血管修正后体素减少 '+p.removedPct+'%'
 }
 return messages[p.review]||'自动估算，请逐层复核'
}
u.compare.onclick=()=>{
 const p=active
 if(archived||!p?.originalRuns)return
 if(p.choice==='original'){
  p.runs=p.correctedRuns;delete p.correctedRuns;delete p.choice
 }else{
  p.correctedRuns=p.runs;p.runs=p.originalRuns;p.choice='original'
 }
 checkChanges()
 viewer.updateContour(p)
 u.notice.textContent='保存时使用当前轮廓'
 u.showEdges.checked=true;list()
}
function renameTarget(p){
 if(archived||reading)return
 if(active!==p)jumpTo(p)
 const label=u.list.querySelector('.active .rename')
 const input=document.createElement('input')
 const original=p.name
 input.id='targetName';input.autocomplete='off';input.maxLength=8
 input.title='名称最多 8 个字符'
 input.setAttribute('aria-label','结节 '+p.id+' 名称')
 input.placeholder='结节 '+p.id
 input.value=original||''
 function update(name){
  if(name)p.name=name
  else delete p.name
  checkChanges()
 }
 input.oninput=()=>update(input.value.trim())
 input.onkeydown=e=>{
  e.stopPropagation()
  if(e.isComposing||e.keyCode===229)return
  if(e.key!=='Escape'&&e.key!=='Enter')return
  e.preventDefault()
  if(e.key==='Escape')update(original)
  input.blur()
  label.focus()
 }
 input.onblur=()=>{
  label.textContent=targetName(p)
  input.replaceWith(label)
  if(p.name!==original)u.notice.textContent=dirty?'名称已更新，请保存模型包':''
 }
 label.replaceWith(input)
 input.focus();input.select()
}
function jumpTo(p){
 active=p
 if(mode==='three')view('both')
 if(reading)viewer.setPicked(p.xyz)
 if(zoomed){focusPoint(p);positionFrame()}
 list();slice(p.xyz[2])
}
function list(){
 u.desk.classList.toggle('hasTargets',points.length>0)
 show(u.addTip,ready&&!archived)
 marks();u.count.textContent=points.length;u.list.replaceChildren()
 for(const p of points){
  const row=document.createElement('div');row.className='row'
  const card=document.createElement('div')
  card.className='targetCard';card.style.color=color(p);card.classList.toggle('active',p===active)
  const label=document.createElement('button'),layers=document.createElement('button')
  label.className='rename';label.textContent=targetName(p);label.title='点击修改名称，最多 8 个字符'
  label.onclick=()=>renameTarget(p)
  layers.className='jump';layers.title='定位到结节中心层'
  layers.textContent=p.runs?(p.runs[0][0]+1)+'–'+(p.runs.at(-1)[0]+1)+' 层':'第 '+(p.xyz[2]+1)+' 层'
  if(['seed','large','internal'].includes(p.review))layers.textContent+=' ⚠'
  layers.onclick=()=>jumpTo(p)
  card.append(label,layers);row.append(card)
  if(!archived){
   const del=document.createElement('button');del.textContent='×';del.title='删除结节 '+p.id
   del.onclick=()=>{
    points=points.filter(a=>a!==p)
    if(active===p)active=points.at(-1)||null
    viewer.setPicked(null)
    edited()
   };row.append(del)
  }
  u.list.append(row)
 }
 show(u.build,!ready&&!building);show(u.save,ready&&!archived&&!reading);show(u.layers,ready)
 u.three.disabled=u.both.disabled=!ready
 show(u.vessels.parentElement,ready&&!archived)
 show(u.sectionToggle.parentElement,ready&&archived)
 show(u.showEdges.parentElement,ready)
 show(u.count.parentElement,ready)
 cursor()
 show(u.compare,!archived&&!reading&&!!active?.originalRuns)
 u.compare.textContent=active?.choice==='original'?'切换到修正轮廓':'切换到原轮廓'
 show(u.adjust,active&&!archived)
 show(u.radius.parentElement,!archived);show(u.grow.parentElement,!archived)
 if(active){u.radius.value=active.radius||12;u.grow.value=active.grow||0;values()}
 u.hint.textContent=!ready?'确认 CT 序列后开始重建。完成后可在 CT 图中标记结节。':archived?
  '只读模型包。':(active?.runs?
  ('#'+active.id+' 中心层 '+(active.xyz[2]+1)+' · '+review(active)+(active.clipped?'。初始轮廓触及边界。':'。')):
  active?'旧版点位，无轮廓。':'滚轮翻层，点击 CT 图中的结节中心即可添加。也可直接保存无结节模型。')
}
function view(name){
 mode=name;cursor()
 u.desk.classList.toggle('ctOnly',name==='axial')
 show(u.plane,reading&&name!=='axial');show(u.clip,reading&&name!=='axial')
 show(u.snapshot,reading&&name!=='axial')
 if(name==='axial')viewer.stopSpin()
 for(const key of ['axial','both','three'])u[key].classList.toggle('on',name===key)
 show(u.zoom,name!=='three');show(u.ct,name!=='three');show(u.scroll,name!=='three');show(u.scene,name!=='axial');show(u.win,!archived&&name!=='three')
 resize()
}
for(const key of ['axial','both','three'])u[key].onclick=()=>view(key)
function resize(){
 if(!meta)return
 let [w,h]=meta.shape
 w*=meta.spacing[0];h*=meta.spacing[1]
 const s=Math.min(u.ct.clientWidth/w,u.ct.clientHeight/h)*(zoomed?2.5:1)
 u.frame.style.width=w*s+'px';u.frame.style.height=h*s+'px'
 positionFrame()
 viewer.resize()
}
new ResizeObserver(resize).observe(u.views)
function layoutBrowse(on){
 reading=on
 u.desk.classList.toggle('reading',on)
 show(u.compare,!archived&&!on&&!!active?.originalRuns)
 show(u.stageTools,on);show(u.snapshot,on);show(u.save,!on&&ready&&!archived)
 u.browse.textContent=on?'返回制作':'查看模型'
 if(on)u.controlStack.scrollTop=0
}
function browse(on){
 if(on)previousView=mode
 layoutBrowse(on)
 view(on?'three':previousView)
 viewer.setReading(on)
}
u.browse.onclick=()=>{if(!archived)browse(!reading)}
u.resetView.onclick=()=>{zoom(false);viewer.fit();u.win.selectedIndex=0;slice(Math.floor(meta.shape[2]/2))}
}
