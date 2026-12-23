import {tubeVariants} from './lobe.mjs'
import {anatomyControls,lobeNames} from './anatomy.js'
import {depthRenderer} from './depth.js'
import {surface} from './lesion.js'
import * as T from 'three'
import {OrbitControls} from 'three/addons/controls/OrbitControls.js'
import {GLTFLoader} from 'three/addons/loaders/GLTFLoader.js'

export const targetName=p=>typeof p.name==='string'&&p.name.trim()?'#'+p.id+' '+p.name.trim():'结节 '+p.id
export const color=()=>'#ffcb24'

// Parse both desktop base64 payloads and binary GLBs supplied by a browser.
export async function loadModel({model, original, regions, lobar}) {
 const loader=new GLTFLoader()
 async function load(data){
  if(!data)return null
  const buffer=typeof data==='string'?Uint8Array.from(atob(data),c=>c.charCodeAt(0)).buffer:data
  return (await loader.parseAsync(buffer,'')).scene
 }
 return {group:await load(model),raw:await load(original),regions:await load(regions),lobar:await load(lobar)}
}

// One instance per set of viewer controls. The host owns case selection and CT navigation.
export function createViewer(u,{onPick,onSnapshot,onTarget}){
 let renderer,camera,controls,scene,model,span=.3
 const show=(e,b)=>e.hidden=!b
 let meta,locked,displayed,initialSlice
 // Intersect the archived segmentation surface with the current axial plane.
 // Store each mesh in CT voxel coordinates once, without estimating labels from JPEG.
 let sections=[], anatomy=null,regionGroup=null
 function prepareSections(group,regions=false){
  group.updateMatrixWorld(true)
  const layers=regions?anatomy.rows.map(r=>[r.mesh.name,r.color]):[['PA','#377ffa'],['PV','#fa515d'],['Airway','#eeeeea']]
  for(const [name,color] of layers){
   const mesh=group.getObjectByName(name)
   if(!mesh?.geometry)continue
   const geom=mesh.geometry, pos=geom.attributes.position
   const vertices=new Float32Array(pos.count*3),v=new T.Vector3()
   const [dx,dy,dz]=meta.spacing
   for(let i=0;i<pos.count;i++){
    v.fromBufferAttribute(pos,i).applyMatrix4(mesh.matrixWorld)
    vertices.set([v.x*1000/dx+.5,-v.z*1000/dy+.5,v.y*1000/dz],i*3)
   }
   const idx=geom.index?.array||Uint32Array.from({length:pos.count},(_,i)=>i)
   const bins=Array.from({length:meta.shape[2]},()=>[])
   for(let t=0;t<idx.length;t+=3){
    const a=vertices[idx[t]*3+2],b=vertices[idx[t+1]*3+2],c=vertices[idx[t+2]*3+2]
    const lo=Math.max(0,Math.ceil(Math.min(a,b,c))),hi=Math.min(bins.length,Math.ceil(Math.max(a,b,c)))
    for(let k=lo;k<hi;k++)bins[k].push(t)
   }
   sections.push({vertices,idx,bins,color,region:regions?mesh:null})
  }
 }
 function drawSection(){
  const canvas=u.sectionMap
  const visible=sections.filter(s=>s.region?s.region.visible:locked&&u.sectionToggle.checked)
  if(!meta||!visible.length||displayed==null){show(canvas,false);return}
  const [w,h]=meta.shape
  canvas.width=w*2;canvas.height=h*2
  const ctx=canvas.getContext('2d');ctx.scale(2,2)
  ctx.lineWidth=1.45;ctx.lineCap='round';ctx.globalAlpha=.9
  for(const {vertices:p,idx,bins,color} of visible){
   ctx.beginPath();ctx.strokeStyle=color
   for(const t of bins[displayed]){
    let start=true
    for(let j=0;j<3;j++){
     const a=idx[t+j]*3,b=idx[t+(j+1)%3]*3
     if((p[a+2]>displayed)===(p[b+2]>displayed))continue
     const r=(displayed-p[a+2])/(p[b+2]-p[a+2])
     const x=p[a]+r*(p[b]-p[a]),y=p[a+1]+r*(p[b+1]-p[a+1])
     if(start)ctx.moveTo(x,y);else ctx.lineTo(x,y)
     start=false
    }
   }
   ctx.stroke()
  }
  show(canvas,true)
 }
 u.sectionToggle.onchange=drawSection

 let reading=false,spinning=false,frameID,plane,marker,peel
 let layerRows=[],startPoint=null,picked=null
 const sidePlane=new T.Plane()
 let side=0,currentLobe=null
 function selectLobe(mesh){
  currentLobe=mesh
  for(const row of layerRows)if(row.id==null)row.apply()
  for(const button of u.lobes.children){
   button.setAttribute('aria-pressed',String(button.value===mesh?.name))
  }
 }

 function setSide(index,lobe=null){
  if(currentLobe!==lobe)selectLobe(lobe)
  side=index
  anatomy?.sync(index)
  Array.from(u.sides.children).forEach((b,i)=>b.classList.toggle('on',!lobe&&i===index))
  const center=new T.Box3().setFromObject(model.children[0]).getCenter(new T.Vector3())
  const sign=index===1?-1:1
  sidePlane.normal.set(sign,0,0);sidePlane.constant=-sign*center.x
  updatePlane()
 }
 Array.from(u.sides.children).forEach((b,i)=>b.onclick=()=>setSide(i))
 const cut=new T.Plane(new T.Vector3(0,-1,0),0)
 u.snapshot.onclick=()=>{
  spin(false);draw()
  const src=renderer.domElement
  const canvas=document.createElement('canvas')
  canvas.width=src.width;canvas.height=src.height
  const ctx=canvas.getContext('2d')
  ctx.fillStyle='#fff';ctx.fillRect(0,0,src.width,src.height);ctx.drawImage(src,0,0)
  onSnapshot(canvas.toDataURL('image/png').split(',')[1])
 }
 function spin(on){
  cancelAnimationFrame(frameID);spinning=on
  u.spin.textContent=on?'Ⅱ 暂停':'▷ 旋转'
  if(!controls)return
  controls.autoRotate=on
  const tick=()=>{if(spinning){controls.update();frameID=requestAnimationFrame(tick)}}
  if(on)tick()
 }
 u.spin.onclick=()=>spin(!spinning)
 const directions=[[0,0,1],[0,0,-1],[1,0,0],[-1,0,0],[0,1,0],[0,-1,0]]
 function setAngle(i){
  spin(false)
  const d=Math.max(.55,camera.position.distanceTo(controls.target))
  camera.position.copy(controls.target).addScaledVector(new T.Vector3(...directions[i]),d)
  camera.up.set(0,i<4?1:0,i===4?-1:i===5?1:0)
  controls.update()
  for(const [j,b] of [...u.angles.children].entries())b.classList.toggle('on',i===j)
  draw()
 }
 for(const [i,title] of ['前面','背面','左侧','右侧','上方','下方'].entries()){
  const b=document.createElement('button');b.textContent=title;b.onclick=()=>setAngle(i);u.angles.append(b)
 }
 u.homeView.onclick=()=>{
  spin(false);picked=null;u.clip.classList.remove('on');u.plane.classList.remove('on')
  for(const row of layerRows){row.box.checked=true;row.range.value=100;row.apply()}
  anatomy?.reset();fit();setAngle(0);setSide(0)
 }
 function updatePlane(){
  if(!model||!plane)return
  const [w,h]=meta.shape,[dx,dy,dz]=meta.spacing
  const height=(displayed??initialSlice)*dz/1000
  plane.position.set((w-1)*dx/2000,height,-(h-1)*dy/2000)
  plane.visible=reading&&u.plane.classList.contains('on')
  cut.constant=height
  renderer.clippingPlanes=[]
  if(reading&&side)renderer.clippingPlanes.push(sidePlane)
  if(reading&&u.clip.classList.contains('on'))renderer.clippingPlanes.push(cut)
  const linked=reading&&picked&&picked[2]===displayed
  show(u.aim,!!linked);marker.visible=!!linked
  if(linked){
   const [x,y]=picked
   u.aim.style.left=(x+.5)/w*100+'%';u.aim.style.top=(y+.5)/h*100+'%'
   marker.position.set(x*dx/1000,height,-y*dy/1000)
  }
  draw()
 }
 for(const b of [u.plane,u.clip])b.onclick=()=>{b.classList.toggle('on');updatePlane()}
 function bindPick(){
  const el=renderer.domElement
  el.onpointerdown=e=>{startPoint=[e.clientX,e.clientY]}
  el.onpointerup=e=>{
   if(!reading||!startPoint||Math.hypot(e.clientX-startPoint[0],e.clientY-startPoint[1])>4)return
   const rect=el.getBoundingClientRect(),ray=new T.Raycaster()
   ray.setFromCamera({x:2*(e.clientX-rect.left)/rect.width-1,y:1-2*(e.clientY-rect.top)/rect.height},camera)
   const meshes=[]
   model.traverseVisible(o=>{if(o.isMesh&&o.material.opacity>0&&(!o.userData.region||o.material.opacity>=.7))meshes.push(o)})
   const hit=ray.intersectObjects(meshes,false).find(h=>renderer.clippingPlanes.every(p=>p.distanceToPoint(h.point)>=0))
   if(!hit)return
   spin(false)
   const {x,y,z:depth}=hit.point
   picked=[x,-depth,y].map((v,i)=>Math.min(meta.shape[i]-1,Math.max(0,Math.round(v*1000/meta.spacing[i]))))
   onPick(picked)
  }
 }
 function layer(objects,name,color,target,state){
  const line=document.createElement('div'),label=document.createElement('label'),box=document.createElement('input'),swatch=document.createElement('i')
  const range=document.createElement('input'),value=document.createElement('output')
  line.className='layerLine'
  box.type='checkbox';box.checked=true;swatch.style.background=color
  range.type='range';range.value=100;range.setAttribute('aria-label',name+'不透明度')
  range.style.accentColor=color;value.textContent='100%'
  const jump=target?document.createElement('button'):null
  const apply=()=>{
   if(target){
    const title=targetName(target)
    jump.textContent=title
    jump.title=title+' · 定位到 CT 第 '+(target.xyz[2]+1)+' 层'
    box.setAttribute('aria-label','显示'+title)
    range.setAttribute('aria-label',title+'不透明度')
   }
   const editingTarget=target&&!reading
   const a=editingTarget?1:+range.value/100
   for(const obj of objects){
    obj.visible=!!editingTarget||box.checked&&a>0&&(!!target||obj.userData.lobe===currentLobe?.name)
    obj.traverse(m=>{
     if(!m.isMesh)return
     m.material.opacity=a;m.material.transparent=a<1;m.material.depthWrite=a===1
    })
   }
   value.textContent=range.value+'%'
  }
  if(state){box.checked=state.box.checked;range.value=state.range.value}
  apply()
  layerRows.push({box,range,apply,id:target?.id,editVisible:true,readVisible:true,readOpacity:100})
  range.oninput=()=>{box.checked=+range.value>0;apply();draw()}
  box.onchange=()=>{if(box.checked&&!+range.value)range.value=100;apply();draw()}
  label.append(box,swatch)
  line.append(label)
  if(target){
   jump.className='locate';jump.onclick=()=>onTarget(target)
   line.append(jump)
  }else label.append(name)
  line.append(range,value)
  ;(target?u.targetLayers:u.layers).append(line)
 }

 function draw(){
  if(!scene||!u.scene.clientWidth)return
  if(peel)peel.render();else renderer.render(scene,camera)
  if(reading){
   const unit=u.scene.clientHeight*camera.zoom/(camera.top*2000)
   const n=[50,20,10,5,2,1].find(x=>x*unit<112)||1
   u.scale.style.width=n*unit+'px';u.scale.textContent=n+' mm'
   u.magnification.textContent=Math.round(camera.zoom*100)+'%'
  }
 }
 function dispose(){
  anatomy=null;regionGroup=null;show(u.regionPanel,false);u.regionList.replaceChildren()
  u.allL.onclick=u.allS.onclick=u.noneR.onclick=null
  sections=[];spin(false);peel?.dispose();peel=null;plane=marker=null;layerRows=[]
  controls?.dispose()
  scene?.traverse(o=>{o.geometry?.dispose();o.material?.dispose()})
  show(u.sides,false);currentLobe=null;u.lobes.replaceChildren();u.targetLayers.replaceChildren()
  scene=model=controls=null
  u.layers.replaceChildren()
 }
 function refreshTargets(targets,points){
  const states=new Map(layerRows.map(r=>[r.id,r]))
  layerRows=layerRows.filter(r=>r.id==null)
  u.targetLayers.replaceChildren()
  for(const child of targets.children){child.geometry.dispose();child.material.dispose()}
  targets.clear()
  for(const p of points){
   const add=mesh=>{
    targets.add(mesh)
    layer([mesh],targetName(p),color(p),p,states.get(p.id))
   }
   if(p.runs){
    const lesion=new T.Mesh(surface(p.runs,meta.spacing),new T.MeshStandardMaterial({color:color(p),roughness:.5,side:T.DoubleSide}))
    lesion.name='lesion-'+p.id
    add(lesion);continue
   }
   const [x,y,k]=p.xyz.map((v,i)=>v*meta.spacing[i]/1000)
   const dot=new T.Mesh(new T.SphereGeometry(.004,32,16),new T.MeshBasicMaterial({color:color(p),depthTest:false}))
   dot.renderOrder=10;dot.position.set(x,k,-y);add(dot)
  }
 }
 function projection(){
  const aspect=u.scene.clientWidth/Math.max(1,u.scene.clientHeight)
  const half=span*.5/Math.min(1,aspect||1)
  camera.top=half;camera.bottom=-half;camera.right=half*aspect;camera.left=-camera.right
  camera.updateProjectionMatrix()
 }
 function renderModel({group,raw,regions,lobar},options){
  dispose()
  ;({meta,locked,displayed,initialSlice}=options)
  if(!renderer){
   renderer=new T.WebGLRenderer({antialias:true,alpha:true})
   renderer.setPixelRatio(Math.min(2,devicePixelRatio));u.scene.append(renderer.domElement)
  }
  camera=new T.OrthographicCamera(-1,1,1,-1,.001,8)
  scene=new T.Scene();model=new T.Group();scene.add(model, camera)
  model.add(group)
  if(raw)model.add(raw)
  scene.add(new T.HemisphereLight(0xe6efff,0xa3afca,.72))
  for(const [x,y,z,power] of [[5,7,6,2.35],[-5,1,2,.48],[1,3,-5,1.12]]){
   const light=new T.DirectionalLight(0xffffff,power)
   light.position.set(x,y,z);camera.add(light,light.target)
  }
  controls=new OrbitControls(camera,renderer.domElement)
  controls.minZoom=.45;controls.maxZoom=12;controls.addEventListener('change',draw)
  const targets=new T.Group();model.add(targets)
  targets.name='targets'
  if(lobar)model.add(lobar)
  const tubes=[]
  const layers=[['PA','肺动脉','#1545d6'],['PV','肺静脉','#d42619'],['Airway','支气管','#eaeae8']]
  for(const [id,name,color] of layers){
   const variants=tubeVariants(group,lobar,id)
   if(!variants.length)continue
   tubes.push(variants)
   for(const obj of variants){
    obj.material.dispose()
    if(!obj.geometry.attributes.normal)obj.geometry.computeVertexNormals()
    obj.material=new T.MeshStandardMaterial({color,roughness:.385,side:T.DoubleSide})
   }
   layer(variants,name,color)
  }
  refreshTargets(targets,options.points)
  bindPick()
  controls.addEventListener('start',()=>{spin(false);for(const b of u.angles.children)b.classList.remove('on')})
  controls.autoRotateSpeed=1.4
  renderer.clippingPlanes=[]
  plane=new T.Mesh(new T.PlaneGeometry(meta.shape[0]*meta.spacing[0]/1000,meta.shape[1]*meta.spacing[1]/1000),new T.MeshBasicMaterial({color:0x36cace,opacity:.16,side:T.DoubleSide,transparent:true,depthWrite:false}))
  plane.rotation.x=-Math.PI/2;plane.visible=false
  marker=new T.Mesh(new T.SphereGeometry(.0016,24,16),new T.MeshBasicMaterial({color:0x13cfad,depthTest:false,transparent:true}))
  marker.visible=false;marker.renderOrder=20
  scene.add(plane,marker)
  peel=depthRenderer(renderer,scene,camera,plane,marker)
  u.clip.classList.remove('on');u.plane.classList.remove('on')
  if(raw)raw.visible=false
  resize();fit();setAngle(0);setSide(0)
  show(u.sides,true)
  regionGroup=regions
  if(regions)model.add(regions)
  anatomy=anatomyControls(T,u,regions,()=>{drawSection();draw()},locked)
  if(anatomy){
   u.scopeNote.textContent=lobar?'按末梢估算归属，沿原树保留主干。':'无分支追踪数据，请用原始 DICOM 重新重建。'
   for(const {mesh,lobe,seg} of anatomy.rows){
    if(seg)continue
    const b=document.createElement('button')
    b.textContent=lobeNames[lobe];b.value=mesh.name;b.setAttribute('aria-pressed','false')
    const available=tubes.filter(group=>group.some(o=>o.userData.lobe===mesh.name)).length
    b.disabled=!available
    if(available<tubes.length&&lobar)u.scopeNote.textContent='部分管道缺少可追踪分支，仅显示已匹配路径。'
    b.onclick=()=>setSide(0,currentLobe===mesh?null:mesh)
    u.lobes.append(b)
   }
   prepareSections(regions,true)
   anatomy.sync(0)
   fit()
  }
  if(locked){prepareSections(raw||group);drawSection()}
 }
 function fit(){
  if(!model)return
  const box=new T.Box3().setFromObject(model.children[0])
  if(regionGroup)box.expandByObject(regionGroup)
  const size=box.getSize(new T.Vector3())
  span=Math.max(size.x,size.y,size.z)*1.13
  camera.zoom=1;projection()
  box.getCenter(controls.target);camera.position.copy(controls.target)
  camera.position.z+=Math.max(.55,size.z*1.2)
  camera.up.set(0,1,0);controls.update();draw()
 }

 function resize(){
  if(renderer&&u.scene.clientWidth){
   projection()
   renderer.setSize(u.scene.clientWidth,u.scene.clientHeight)
   draw()
  }
 }

 function updateTargets(points){
  if(model){
   refreshTargets(model.getObjectByName('targets'),points);draw()
  }
 }
 function updateContour(p){
  const mesh=model?.getObjectByName('lesion-'+p.id)
  if(mesh){
   const nextGeometry=surface(p.runs,meta.spacing)
   mesh.geometry.dispose();mesh.geometry=nextGeometry;draw()
  }
 }
 return {
  renderModel,resize,fit,updateTargets,updateContour,stopSpin:()=>spin(false),
  setPicked(xyz){picked=xyz},
  setSlice(index){
   displayed=index
   drawSection()
   if(reading)updatePlane()
  },
  setReading(on){
   if(reading===on)return
   reading=on
   for(const r of layerRows){
    if(r.id==null){
     if(on){
      r.editVisible=r.box.checked
      r.box.checked=r.readVisible;r.range.value=r.readOpacity
     }else{
      r.readVisible=r.box.checked;r.readOpacity=r.range.value
      r.box.checked=r.editVisible;r.range.value=100
     }
    }
    r.apply()
   }
   if(!on){
    spin(false)
    if(model){
     setSide(0)
     anatomy?.reset()
    }
   }
   updatePlane()
  },
  clear(){
   dispose()
   meta=null;displayed=null;picked=null;reading=false
   u.sectionToggle.checked=false;show(u.sectionMap,false)
  }
 }
}
