import {chromium} from 'playwright-core'
import assert from 'node:assert/strict'

const browser=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']})
try{
  const page=await browser.newPage()
  page.setDefaultTimeout(60000)
  const errors=[]
  page.on('pageerror',e=>errors.push(e.message))
  const origin='http://127.0.0.1:8787'
  const url='/put/test'
  // Chromium omits Blob bodies from intercepted PUTs. Retain the bytes in the test page.
  await page.addInitScript(()=>{
    const send=XMLHttpRequest.prototype.send
    XMLHttpRequest.prototype.send=function(body){
      if(body instanceof Blob){
        window.uploaded=body
        return send.call(this,'mock')
      }
      return send.call(this,body)
    }
  })
  let data,removed=0,corrupt=false
  await page.route('**/*',async route=>{
    const req=route.request(),path=new URL(req.url()).pathname
    if(req.url()===origin+'/')return route.continue()
    if(path===url||path==="/get/test"){
      if(req.method()==='PUT'){
        assert.equal(req.headers()['x-lung3d'],'probe')
        const encoded=await page.evaluate(()=>new Promise(resolve=>{
          const reader=new FileReader()
          reader.onload=()=>resolve(reader.result.split(',')[1])
          reader.readAsDataURL(window.uploaded)
        }))
        data=Buffer.from(encoded,'base64')
      }
      if(req.method()==='GET'&&corrupt)data[0]^=1
      return route.fulfill({headers:{'Access-Control-Allow-Origin':origin},body:req.method()==='GET'?data:''})
    }
    if(!req.url().startsWith(origin+'/'))return route.abort()
    if(path==='/remove/test')removed++
    return route.fulfill({json:{id:'test',put:url}})
  })
  await page.goto(origin)
  await page.click('#setup')
  await page.click('#guide button')
  async function run(){
    await page.click('#runProbe')
    await page.waitForSelector('#runProbe:enabled')
    return page.textContent('#probe output')
  }
  assert.match(await run(),/校验一致.*已删除/)
  assert.equal(data.length,32000000)
  corrupt=true
  assert.match(await run(),/下载内容不符.*已删除/)
  assert.equal(removed,2)
  if(process.argv[2]){
    corrupt=false
    await page.locator('input[type=file]').setInputFiles(process.argv[2])
    await page.waitForSelector('#desk.reading #scene canvas')
    assert.equal(await page.locator('#probe select').evaluate(e=>e.selectedIndex),0)
    await page.selectOption('#probe select',{index:1})
    page.once('dialog',d=>d.accept())
    assert.match(await run(),/校验一致.*已删除/)
    await page.waitForFunction(()=>document.querySelector('#img').naturalWidth>0)
    assert.equal(removed,3)
  }
  assert.deepEqual(errors,[])
  console.log('R2 browser mock passed')
}finally{await browser.close()}
