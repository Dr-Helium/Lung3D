import {chromium} from 'playwright-core'
import {resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
import assert from 'node:assert/strict'

const files=process.argv.slice(2)
assert.ok(files.length,'Pass trusted .lung3d archives')
const browser=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']})
try{
  const page=await browser.newPage({offline:true})
  const errors=[]
  page.on('pageerror',e=>errors.push(e.message))
  page.on('request',req=>{if(/^https?:/.test(req.url()))errors.push('Unexpected network request')})
  await page.goto(pathToFileURL(resolve('dist/web/index.html')).href)
  assert.equal(await page.isVisible('#choose'),false)
  assert.equal(await page.isVisible('#reopen'),true)
  await Promise.all([page.waitForEvent('filechooser'),page.click('#reopen')])
  const input=page.locator('input[type=file]')
  await input.setInputFiles({name:'bad.lung3d',mimeType:'application/zip',buffer:Buffer.from('invalid')})
  await page.waitForSelector('#error:visible')
  await page.click('#cancel')
  for(const [i,file] of files.entries()){
    await page.setViewportSize(i%2?{width:390,height:844}:{width:1280,height:820})
    await input.setInputFiles(file)
    await page.waitForSelector('#desk.reading #scene canvas, #error:not(:empty)')
    assert.equal(await page.textContent('#error'),'')
    await page.waitForFunction(()=>document.querySelector('#img').naturalWidth>0)
    for(const id of ['save','upload','build'])assert.equal(await page.isVisible('#'+id),false)
    await page.evaluate(()=>{
      const slider=document.querySelector('#slider')
      for(const z of [1,3,0]){
        slider.value=z
        slider.dispatchEvent(new Event('input'))
      }
    })
    await page.waitForFunction(()=>document.querySelector('#counter').textContent.startsWith('第 1 /'))
    await page.evaluate(()=>document.querySelectorAll('.fold:enabled').forEach(b=>b.click()))
    const tracks=await page.locator('#controlStack input[type=range]:visible').evaluateAll(inputs=>inputs.map(el=>{
      const {x,width}=el.getBoundingClientRect()
      return [x,width]
    }))
    assert.ok(tracks[0][1]>0)
    for(const track of tracks)assert.deepEqual(track,tracks[0])
    await page.evaluate(()=>document.querySelectorAll('.fold[aria-expanded=true]').forEach(b=>b.click()))
    await page.click('#plane')
    await page.click('#clip')
    await page.click('#angles button:nth-child(2)')
    const metrics=await page.evaluate(()=>['body','#controlStack','#desk','#scene'].map(selector=>{
      const el=document.querySelector(selector)
      return [selector,el.clientWidth,el.scrollWidth,el.clientHeight]
    }))
    console.log(metrics)
    assert.ok(metrics.every(([,w,total,h])=>w>0&&h>0&&total<=w+1))
    assert.equal(await page.isVisible('#browse'),false)
    for(const [view,ct,scene] of [['axial',true,false],['both',true,true],['three',false,true]]){
      await page.click('#'+view)
      assert.equal(await page.isVisible('#ct'),ct)
      assert.equal(await page.isVisible('#scene'),scene)
    }
    if(await page.locator('#lobes button:enabled').count()){
      await page.click('#lobes button:enabled')
      const choice=page.locator('#lobes button:enabled').first()
      assert.equal(await choice.getAttribute('aria-pressed'),'true')
      await page.locator('.regionRow input[type=checkbox]').first().check()
      assert.equal(await choice.getAttribute('aria-pressed'),'true')
      assert.equal(await page.locator('.regionRow output').first().textContent(),'50%')
      await choice.click()
      assert.equal(await choice.getAttribute('aria-pressed'),'false')
      assert.equal(await page.locator('#regionList :checked').count(),1)
      await page.click('#sides button')
    }
    const snapshots=new Set()
    for(let i=0;i<2;i++){
      const [download]=await Promise.all([page.waitForEvent('download'),page.click('#snapshot')])
      const filename=download.suggestedFilename()
      assert.match(filename,/^Lung3D_\d{8}_\d{6}_\d{3}\.png$/)
      snapshots.add(filename)
    }
    assert.equal(snapshots.size,2)
    assert.deepEqual(errors,[])
  }
}finally{await browser.close()}
