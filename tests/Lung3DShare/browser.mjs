import {chromium} from 'playwright-core'
import {readFile} from 'node:fs/promises'
import {handler} from '../../api/lung.mjs'
import {hashPassword} from '../../deploy/Lung3DShare/auth.mjs'
import {memory} from './mock.mjs'
import {catalog} from '../../deploy/Lung3DShare/sqlite.mjs'
import {createClient} from '@libsql/client'
import assert from 'node:assert/strict'
const sample=await readFile(process.argv[2])
const browser=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']})
const s=memory(),origin='https://share.test'
const client=createClient({url:'file::memory:'})
const db=catalog(client,'ab'.repeat(32))
await db.init()
s.catalog=db
s.provider='qiniu'
const api=handler({APP_ORIGIN:origin,ADMIN_USER:'test',ADMIN_HASH:await hashPassword('local-test'),SESSION_SECRET:'x'.repeat(40),UPLOAD_VERIFIED:'yes'},()=>s)
const errors=[]
let pauseDownload
async function pageFor(viewport){
  const page=await browser.newPage({viewport,hasTouch:true,serviceWorkers:'block'})
  page.setDefaultTimeout(12000)
  page.on('pageerror',e=>{errors.push(e.message);console.error(e.message)})
  await page.route('**/*',async route=>{
    const req=route.request()
    const url=new URL(req.url())
    if(url.origin!==origin)return route.abort()
    const path=url.pathname
    if(path==='/api/lung'){
      const headers={}
      const res={statusCode:200,setHeader(k,v){headers[k]=v},end(data){this.body=data}}
      await api({headers:await req.allHeaders(),method:req.method(),body:req.postDataJSON()},res)
      return route.fulfill({headers,status:res.statusCode,body:res.body})
    }
    if(path.startsWith('/models/')){
      if(req.method()==='PUT'){
        s.objects.set(path.slice(1),req.postDataBuffer().length)
        return route.fulfill({body:''})
      }
      if(pauseDownload)await pauseDownload
      return route.fulfill({body:sample})
    }
    const file=path==='/'?'index.html':path.slice(1)
    if(!['index.html','entry.js','lung.png','admin.css','admin.js','view.js'].includes(file))return route.abort()
    return route.fulfill({path:'dist/share/'+file})
  })
  return page
}
try{
  const mobile={width:390,height:844},desktop={width:1280,height:820}
  const page=await pageFor(desktop)
  await page.goto(origin)
  await page.waitForSelector('header img')
  assert.equal(await page.getAttribute('link[rel="icon"]','href'),'/lung.png')
  await page.waitForFunction(()=>document.querySelector('header img').naturalWidth===256)
  await page.fill('[name=user]','test')
  await page.fill('[name=password]','local-test')
  await page.click('#login button')
  await page.click('#test')
  await page.waitForSelector('#status:text("Turso SQLite")')
  await page.click('#settings')
  await page.selectOption('#provider','')
  assert.equal(await page.isVisible('#qiniu'),false)
  await page.selectOption('#provider','qiniu')
  assert.ok(await page.isVisible('#qiniu'))
  await page.fill('#capacity','20')
  assert.equal(await page.textContent('#available'),'19.5 GB')
  await page.screenshot({path:'local/share-settings.png'})
  await page.click('#configure .primary')
  await page.waitForSelector('#quota:text("19.5 GB")')
  await page.reload()
  await page.waitForSelector('#quota:text("19.5 GB")')
  await page.click('#add')
  await page.setInputFiles('#file',{name:'demo.lung3d',mimeType:'application/octet-stream',buffer:sample})
  assert.equal(await page.locator('#send input[type=checkbox]').count(),0)
  await page.click('#send .primary')
  await page.waitForSelector('#rows button:text("复制链接")')
  await page.click('.modelName')
  await page.fill('.edit','取消改名')
  await page.press('.edit','Escape')
  assert.equal(await page.textContent('.modelName'),'demo')
  await page.click('.modelName')
  await page.fill('.edit','教学模型 01')
  await page.press('.edit','Enter')
  await page.waitForSelector('.modelName:text("教学模型 01")')
  assert.deepEqual(await page.locator('.menu button').allTextContents(),['查看','下载','更新链接','复制链接','分享到微信','删除'])
  const file=page.waitForEvent('download')
  await page.click('.menu button:text("下载")')
  assert.equal((await file).suggestedFilename(),'教学模型 01.lung3d')
  await page.screenshot({path:'local/share-desktop.png'})
  await page.click('#settings')
  await page.fill('#capacity','0.51')
  await page.click('#configure .primary')
  await page.waitForSelector('#prefError:text("低于")')
  await page.click('#cancelSettings')
  await page.setViewportSize({width:320,height:630})
  await page.click('#settings')
  assert.ok(await page.locator('#preferences').evaluate(d=>d.scrollWidth<=d.clientWidth))
  await page.click('#cancelSettings')
  await page.setViewportSize(mobile)
  assert.ok(await page.evaluate(()=>document.body.scrollWidth<=innerWidth))
  await page.screenshot({path:'local/share-admin.png'})
  const token=(await db.load()).items[0].token
  assert.match(token,/^[a-zA-Z]{12}$/)
  await page.evaluate(()=>Object.defineProperty(navigator,'clipboard',{value:{writeText:async value=>window.copied=value}}))
  await page.click('.toggle')
  await page.click('.menu button:text("复制链接")')
  const link=await page.evaluate(()=>window.copied)
  assert.equal(link,origin+'/#'+token)
  await page.evaluate(()=>{
    window.open=url=>window.viewURL=url
    Object.defineProperty(navigator,'share',{value:async data=>window.shared=data})
  })
  await page.click('.toggle')
  await page.click('.menu button:text("查看")')
  assert.equal(await page.evaluate(()=>window.viewURL),link)
  await page.click('.toggle')
  await page.click('.menu button:text("分享到微信")')
  await page.waitForFunction(()=>document.querySelector('#card').naturalWidth===1080)
  assert.ok(await page.locator('#wechat').evaluate(d=>d.scrollWidth<=d.clientWidth))
  await page.click('#sendLink')
  assert.deepEqual(await page.evaluate(()=>window.shared),{title:'肺部三维重建模型 · Lung3DShare',url:link})
  const card=page.waitForEvent('download')
  await page.click('#saveCard')
  assert.equal((await card).suggestedFilename(),'Lung3DShare.png')
  await page.click('#closeCard')
  const adminViewer=await pageFor(desktop)
  await adminViewer.context().addCookies(await page.context().cookies(origin))
  await adminViewer.goto(origin+'/#admin/'+(await db.load()).items[0].id)
  await adminViewer.waitForSelector('#scene canvas')
  await adminViewer.close()
  const guest=await pageFor(mobile)
  let resume
  pauseDownload=new Promise(resolve=>{resume=resolve})
  const pageRequest=guest.waitForRequest(req=>req.isNavigationRequest())
  const shareRequest=guest.waitForRequest(req=>req.url()===origin+'/api/lung')
  await guest.goto(link)
  assert.equal((await pageRequest).url(),origin+'/')
  assert.equal((await shareRequest).method(),'POST')
  assert.deepEqual((await shareRequest).postDataJSON(),{op:'share',token})
  await guest.waitForSelector('#home progress:visible')
  assert.equal(await guest.locator('#home progress').evaluate(el=>el.max),sample.length)
  await guest.screenshot({path:'local/share-progress.png'})
  resume()
  pauseDownload=null
  await guest.waitForSelector('#scene canvas')
  assert.equal(await guest.isVisible('aside'),false)
  assert.ok((await guest.locator('#scene').boundingBox()).height>650)
  assert.deepEqual(await guest.locator('#drawer button').allTextContents(),['图层','肺段','结节'])
  for(const label of ['图层','肺段','结节']){
    const target=guest.locator('#drawer button',{hasText:label})
    await target.click()
    assert.ok(await guest.isVisible('aside'))
    await target.click()
    assert.equal(await guest.isVisible('aside'),false)
  }
  await guest.click('#drawer button:text("图层")')
  await guest.click('#drawer button:text("结节")')
  assert.equal(await guest.textContent('#drawer .on'),'结节')
  await guest.click('#drawer button:text("结节")')
  const [snapshot]=await Promise.all([guest.waitForEvent('download'),guest.click('#snapshot')])
  assert.match(snapshot.suggestedFilename(),/^Lung3D_\d{8}_\d{6}_\d{3}\.png$/)
  await guest.click('#both')
  await guest.waitForFunction(()=>document.querySelector('#img').naturalWidth>0)
  for(const size of [mobile,{width:844,height:390},desktop]){
    await guest.setViewportSize(size)
    await guest.waitForFunction(()=>document.querySelector('#ct').clientWidth>0)
    const ct=await guest.locator('#ct').boundingBox(),scene=await guest.locator('#scene').boundingBox()
    assert.ok(size===mobile?scene.y>ct.y:scene.x>ct.x)
  }
  await page.click('.toggle')
  await page.screenshot({path:'local/share-menu.png'})
  page.once('dialog',d=>d.accept())
  await page.click('.menu button:text("更新链接")')
  await page.waitForSelector('#status:text("已生成新链接")')
  assert.notEqual((await db.load()).items[0].token,token)
  await guest.reload()
  await guest.waitForSelector('#home p:text("撤销")')
  await db.reserve({id:'x'.repeat(32),name:'教学模型 00',state:'pending',size:1,created:1})
  await page.click('#refresh')
  await page.waitForSelector('#rows .grid:nth-child(2)')
  const first=()=>page.locator('#rows .modelName').first().evaluate(b=>b.firstChild.textContent)
  const newest=await first()
  assert.notEqual(newest,'教学模型 00')
  for(const [key,expected] of [['created','教学模型 00'],['created',newest],['name','教学模型 00'],['name',newest],['size',newest],['size','教学模型 00']]){
    await page.click('[data-sort='+key+']')
    assert.equal(await first(),expected)
    assert.equal(await page.locator('[data-direction]').count(),1)
    if(key==='name')await page.setViewportSize(desktop)
  }
  page.once('dialog',d=>d.accept())
  await page.locator('.menu button:text("删除")').first().click()
  await page.waitForSelector('#rows .grid:nth-child(2)',{state:'detached'})
  assert.equal(await first(),newest)
  assert.deepEqual(errors,[])
  console.log('Lung3DShare browser checks passed')
}finally{client.close();await browser.close()}
