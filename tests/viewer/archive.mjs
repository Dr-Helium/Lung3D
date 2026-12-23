// Exercise the packaged HTML and Python worker offline, with a simulated WKWebView host.
import {chromium} from 'playwright-core'
import {execFileSync} from 'node:child_process'
import {resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
import assert from 'node:assert/strict'

const files=process.argv.slice(2)
assert.ok(files.length,'Pass one or more trusted local .lung3d archives')
const resources=resolve('dist/macos/Lung3D.app/Contents/Resources')
const browser=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']})
try{
 const page=await browser.newPage({viewport:{width:1100,height:760},offline:true})
 const errors=[]
 page.on('pageerror',e=>errors.push(e.message))
 await page.addInitScript(()=>{
  window.requests=[]
  window.webkit={messageHandlers:{desktop:{postMessage:r=>requests.push(r)}}}
 })
 await page.goto(pathToFileURL(resources+'/index.html').href)
 await page.click('#choose')
 await page.click('#reopen')
 assert.deepEqual(await page.evaluate(()=>requests.splice(0)),[
  {op:'open',kind:'dicom'},{op:'open',kind:'model'}
 ])
 for(const file of files){
  const input=[{op:'open',path:resolve(file)},{op:'slice',z:0,seq:1}].map(r=>JSON.stringify(r)).join('\n')+'\n'
  const output=execFileSync(resources+'/python/bin/python3.12',['-I','-B','-u',resources+'/engine.py'],
   {input,encoding:'utf8',maxBuffer:256*1024*1024})
  const [model,slice]=output.trim().split('\n').map(line=>JSON.parse(line))
  assert.ok(model.model&&slice.image)
  await page.evaluate(()=>{window.opening();window.payload={}})
  for(const key of ['model','original','regions','lobar']){
   const data=model[key]||''
   for(let i=0;i<data.length;i+=1024*1024){
    await page.evaluate(([k,s])=>{payload[k]=(payload[k]||'')+s},[key,data.slice(i,i+1024*1024)])
   }
  }
  await page.evaluate(async ({meta,size})=>{
   await window.receive({...payload,meta,size})
   delete window.payload
  },{meta:{...model.meta,targets:[
   {id:1,xyz:[50,50,0],name:'右上叶磨玻璃结节',runs:[[0,50,49,51]],originalRuns:[[0,50,48,52]]},
   {id:4,xyz:[60,60,0]}
  ]},size:model.size})
  const status=await page.evaluate(()=>({
   error:document.querySelector('#error').textContent,
   reading:document.querySelector('#desk').classList.contains('reading'),
   canvases:document.querySelectorAll('#scene canvas').length,
   angles:document.querySelector('#angles').children.length,
   regions:!document.querySelector('#regionList').hidden
  }))
  assert.deepEqual(status,{error:'',reading:true,canvases:1,angles:6,regions:!!model.regions})
  assert.equal(await page.locator('#regionList .tube,#layers button').count(),0)
  if(model.regions){
   assert.ok(await page.locator('#regionList output').evaluateAll(nodes=>nodes.length&&nodes.every(n=>n.textContent==='50%')))
  }
  await page.evaluate(()=>document.querySelectorAll('.fold:enabled').forEach(b=>b.click()))
  const geometry=await page.locator('#controlStack input[type=range]:visible').evaluateAll(inputs=>inputs.map(el=>{
   const {x,width}=el.getBoundingClientRect()
   return [x,width,el.nextElementSibling.getBoundingClientRect().right]
  }))
  assert.equal(geometry.length,5+await page.locator('.regionRow').count())
  assert.ok(geometry[0][1]>0)
  for(const row of geometry)assert.deepEqual(row,geometry[0])
  await page.evaluate(()=>document.querySelectorAll('.fold[aria-expanded=true]').forEach(b=>b.click()))
  const choices=page.locator('#lobes button:enabled')
  assert.equal((await choices.count())>0,!!(model.lobar&&model.regions))
  for(const choice of await choices.all()){
   await choice.click()
   assert.equal(await choice.getAttribute('aria-pressed'),'true')
   assert.equal(await page.locator('#regionList :checked').count(),0)
  }
  await page.click('#sides button')
  await page.evaluate(async response=>{
   const el=id=>document.getElementById(id)
   el('slider').value=0
   el('slider').dispatchEvent(new Event('input'))
   const request=requests.at(-1)
   if(request.op!=='slice'||request.z!==0)throw Error('Missing CT navigation request')
   await window.receive({...response,seq:request.seq})
   if(!el('img').src)throw Error('Missing CT image')
   for(const id of ['sectionToggle','plane','clip','homeView','snapshot'])el(id).click()
   if(!requests.at(-1).png?.startsWith('iVBOR'))throw Error('Missing PNG')
   requests.length=0
  },slice)
  for(const id of ['browse','save','targetName','addTip'])assert.equal(await page.isVisible('#'+id),false)
  await page.evaluate(()=>{document.getElementById('browse').click();document.getElementById('save').click()})
  assert.equal(await page.isVisible('#desk.reading'),true)
  assert.deepEqual(await page.evaluate(()=>requests),[])
  // Simulate a freshly reconstructed case using the same packaged GLBs.
  await page.evaluate(async meta=>{
   window.opening()
   await window.receive({meta:{...meta,targets:[]}})
  },model.meta)
  await page.evaluate(async model=>{
   await window.receive(model)
  },{model:model.model,original:model.original,size:model.size})
  assert.ok(await page.isVisible('#addTip'))
  const dirty=()=>page.evaluate(()=>requests.filter(r=>r.op==='modelState').at(-1)?.dirty)
  assert.equal(await dirty(),true)
  await page.evaluate(async ()=>{
   for(const id of [1,2])await window.receive({lesion:{id,xyz:[150,150,55+id],runs:[[55+id,150,148,152]]}})
  })
  assert.equal(await page.locator('#targetName').count(),0)
  await page.locator('#list .rename').first().click()
  assert.ok(await page.isVisible('#list .active #targetName'))
  await page.fill('#targetName','右上叶磨玻璃结节测试')
  assert.equal(await page.inputValue('#targetName'),'右上叶磨玻璃结节')
  await page.press('#targetName','Escape')
  assert.equal(await page.textContent('#list .active .rename'),'结节 1')
  await page.locator('#list .jump').last().click()
  assert.equal(await page.inputValue('#slider'),'57')
  assert.equal(await page.locator('#targetName').count(),0)
  await page.click('#list .active .rename')
  await page.fill('#targetName','右上叶结节')
  await page.press('#targetName','Enter')
  assert.equal(await page.textContent('#list .active .rename'),'#2 右上叶结节')
  await page.evaluate(()=>window.receive({lesion:{id:2,xyz:[150,150,57],runs:[[57,150,148,153]]}}))
  await page.click('#list .active .rename')
  assert.equal(await page.inputValue('#targetName'),'右上叶结节')
  await page.click('#save')
  assert.equal(await page.evaluate(()=>requests.at(-1).points[1].name),'右上叶结节')
  await page.evaluate(()=>{window.saving();return window.receive({saved:true})})
  assert.equal(await dirty(),false)
  await page.click('#browse')
  assert.equal(await page.textContent('#browse'),'返回制作')
  const rows=page.locator('#targetLayers .layerLine')
  assert.equal(await rows.count(),2)
  assert.equal(await rows.last().locator('.locate').textContent(),'#2 右上叶结节')
  assert.equal(await rows.first().locator('.locate').textContent(),'结节 1')
  assert.equal(await rows.getByText('单独').count(),0)
  const tracks=await rows.locator('input[type=range]').evaluateAll(inputs=>inputs.map(el=>{
   const {x,width}=el.getBoundingClientRect()
   return {x,width}
  }))
  assert.ok(tracks[0].width>0)
  assert.deepEqual(tracks[0],tracks[1])
  assert.deepEqual(await rows.locator('i').evaluateAll(els=>els.map(el=>el.style.backgroundColor)),['rgb(255, 203, 36)','rgb(255, 203, 36)'])
  await rows.first().locator('input[type=checkbox]').uncheck()
  await rows.last().locator('input[type=range]').evaluate(el=>{el.value=45;el.dispatchEvent(new Event('input'))})
  assert.equal(await rows.first().locator('input[type=checkbox]').isChecked(),false)
  assert.equal(await rows.last().locator('output').textContent(),'45%')
  await rows.last().locator('.locate').click()
  assert.equal(await page.locator('#slider').inputValue(),'57')
  assert.ok(await page.isVisible('#ct'))
  await page.click('#browse')
  assert.ok(await page.isVisible('#save'))
  await page.click('#browse')
  assert.equal(await rows.last().locator('output').textContent(),'45%')
  assert.equal(await rows.first().locator('input[type=checkbox]').isChecked(),false)
  assert.equal(await dirty(),false)
  await page.click('#browse')
  await page.click('#list .active .rename')
  await page.fill('#targetName','改名')
  assert.equal(await dirty(),true)
  await page.click('#count')
  assert.equal(await page.textContent('#list .active .rename'),'#2 改名')
  await page.click('#list .active .rename')
  await page.fill('#targetName','右上叶结节')
  assert.equal(await dirty(),false)
  await page.locator('#list .row').first().locator('button').last().click()
  assert.equal(await dirty(),true)
  await page.click('#browse')
  await page.evaluate(()=>window.receive({requestSave:true}))
  assert.deepEqual(await page.evaluate(()=>requests.at(-1).points.map(p=>p.id)),[2])
  await page.evaluate(()=>{window.saving();return window.receive({error:'模拟写入失败'})})
  assert.equal(await dirty(),true)
  assert.deepEqual(await page.evaluate(()=>requests.at(-1)),{op:'saveFinished',ok:false})
  await page.click('#cancel')
  await page.evaluate(()=>{window.saving();return window.receive({saved:true})})
  assert.equal(await dirty(),false)
  assert.deepEqual(await page.evaluate(()=>requests.at(-1)),{op:'saveFinished',ok:true})
  assert.deepEqual(errors,[])
  console.log('Archive playback OK')
 }
}finally{await browser.close()}
