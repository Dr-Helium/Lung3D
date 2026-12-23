import * as T from 'three'
// Composite successive front surfaces in screen space. Opaque geometry is the
// final background and supplies a per-pixel upper depth bound for each pass.
export function depthRenderer(renderer,scene,cam,panel,dot){
 const targets=[],variants=new WeakMap(),dims=new T.Vector2()
 const prev={value:null},stop={value:null},first={value:true}
 const quadScene=new T.Scene(),quadCam=new T.OrthographicCamera(-1,1,1,-1,0,2)
 const copy=new T.ShaderMaterial({
  uniforms:{tex:{value:null}},transparent:true,depthWrite:false,depthTest:false,
  blending:T.CustomBlending,blendSrc:T.OneMinusDstAlphaFactor,blendDst:T.OneFactor,
  blendEquation:T.AddEquation,
  vertexShader:'varying vec2 p;void main(){p=uv;gl_Position=vec4(position.xy,0.,1.);}',
  fragmentShader:`uniform sampler2D tex;varying vec2 p;
    void main(){
      gl_FragColor=texture2D(tex,p);
      #include <colorspace_fragment>
      gl_FragColor.rgb*=gl_FragColor.a;
    }`
 })
 quadScene.add(new T.Mesh(new T.PlaneGeometry(2,2),copy))
 function target(i,w,h){
  if(!targets[i]){
   const t=new T.WebGLRenderTarget(w,h,{depthTexture:new T.DepthTexture(w,h,T.UnsignedIntType),colorSpace:T.SRGBColorSpace,minFilter:T.NearestFilter,magFilter:T.NearestFilter})
   targets[i]=t
  }
  targets[i].setSize(w,h)
  return targets[i]
 }
 function variant(src){
  if(!variants.has(src)){
   const m=src.clone()
   m.transparent=true;m.depthTest=true;m.depthWrite=true;m.blending=T.NoBlending
   m.side=src===panel.material?T.DoubleSide:T.FrontSide
   m.forceSinglePass=true
   m.onBeforeCompile=shader=>{
    Object.assign(shader.uniforms,{previousDepth:prev,opaqueDepth:stop,isFirstPass:first})
    shader.fragmentShader=`uniform sampler2D previousDepth, opaqueDepth;
    uniform bool isFirstPass;
    `+shader.fragmentShader.replace('#include <clipping_planes_fragment>',`
     #include <clipping_planes_fragment>
     ivec2 pixel=ivec2(gl_FragCoord.xy);
     if(gl_FragCoord.z>=texelFetch(opaqueDepth,pixel,0).r) discard;
     if(!isFirstPass && gl_FragCoord.z<=texelFetch(previousDepth,pixel,0).r+0.00000015) discard;
    `)
   }
   src.addEventListener('dispose',()=>m.dispose())
   variants.set(src,m)
  }
  const m=variants.get(src)
  m.opacity=src.opacity;m.clippingPlanes=src.clippingPlanes
  return m
 }
 function composite(t){
  renderer.setRenderTarget(null)
  copy.uniforms.tex.value=t.texture
  renderer.render(quadScene,quadCam)
 }
 function render(){
  const list=[];scene.traverseVisible(o=>{if(o.isMesh&&o!==dot)list.push(o)})
  const trans=list.filter(o=>o.material.opacity<1)
  if(!trans.length){renderer.render(scene,cam);return}
  const solid=list.filter(o=>o.material.opacity>=1)
  const saved=trans.map(o=>o.material),bg=scene.background,mark=dot.visible
  renderer.getDrawingBufferSize(dims)
  const factor=Math.min(1.35,Math.sqrt(2850000/(dims.x*dims.y)))
  const w=Math.max(1,Math.round(dims.x*factor)),h=Math.max(1,Math.round(dims.y*factor))
  const base=target(0,w,h),pair=[target(1,w,h),target(2,w,h)]
  renderer.autoClear=false
  try{
   dot.visible=false;scene.background=null
   renderer.setRenderTarget(null);renderer.setClearColor(0,0);renderer.clear()
   trans.forEach(o=>o.visible=false)
   renderer.setRenderTarget(base);renderer.setClearColor(0xffffff,1);renderer.clear()
   renderer.render(scene,cam)
   solid.forEach(o=>o.visible=false)
   trans.forEach((o,i)=>{o.material=variant(saved[i]);o.visible=true})
   renderer.setClearColor(0,0);stop.value=base.depthTexture
   for(let i=0;i<8;i++){
    const dst=pair[i%2]
    first.value=i===0;prev.value=i===0?base.depthTexture:pair[1-i%2].depthTexture
    renderer.setRenderTarget(dst);renderer.clear()
    renderer.render(scene,cam)
    composite(dst)
   }
   composite(base)
   if(mark){
    trans.forEach(o=>o.visible=false);dot.visible=true
    renderer.render(scene,cam)
   }
  }finally{
   trans.forEach((o,i)=>o.material=saved[i]);list.forEach(o=>o.visible=true)
   renderer.setRenderTarget(null);renderer.setClearColor(0,0);renderer.autoClear=true
   scene.background=bg;dot.visible=mark
  }
 }
 return {render,dispose(){
  targets.forEach(t=>t.dispose())
  quadScene.children[0].geometry.dispose();copy.dispose()
 }}
}
