import {makeCard} from './card.js'
import {downloadBlob} from './download.js'
import {request} from './request.js'
import {openArchive} from '../../packages/format/javascript/archive.mjs'
document.title='Lung3DShare · 模型管理'
const ui=Object.fromEntries([...document.querySelectorAll('[id]')].map(node=>[node.id,node]))
const progress=document.querySelector('progress')
const note=ui.send.querySelector('[role=status]')
const date=t=>new Date(t).toLocaleString('sv-SE').slice(0,16)
let entries=[],timer,capacityGB,provider
function message(text=''){
  clearTimeout(timer)
  ui.status.textContent=text
  if(text)timer=setTimeout(()=>ui.status.textContent='',6000)
}
function signedIn(ok){
  ui.login.hidden=ok
  ui.library.hidden=ui.logout.hidden=!ok
  if(!ok){
    entries=[]
    ui.rows.replaceChildren()
    ui.preferences.close()
    ui.wechat.close()
    ui.upload.close()
    ui.login.reset()
  }
}
async function run(fn,button){
  if(button)button.disabled=true
  message()
  try{await fn()}catch(e){
    if(e.status===401)signedIn(false)
    if(ui.preferences.open)ui.prefError.textContent=e.message
    else if(ui.upload.open)note.textContent=e.message
    else message(e.message)
  }finally{if(button)button.disabled=false}
}
function element(tag,text,cls=''){
  const node=document.createElement(tag)
  node.textContent=text
  node.className=cls
  return node
}
function button(label,fn,cls){
  const node=element('button',label,cls)
  node.onclick=()=>run(fn,node)
  return node
}
function update(data){
  signedIn(true)
  entries=data.items.map(row=>row.token&&!/^[a-zA-Z]{12}$/.test(row.token)?{...row,token:null}:row)
  capacityGB=data.capacityGB
  provider=data.provider
  ui.quota.textContent=' / '+data.limit/1e9+' GB'
  ui.meter.max=data.limit
  ui.meter.high=data.limit*.9
  ui.meter.value=data.used+data.reserve
  ui.used.textContent=((data.used+data.reserve)/1e9).toFixed(3)+' GB'
  ui.checked.textContent=data.checked?'含预留 · '+date(data.checked)+' 核对':'含预留 · 尚未核对'
  ui.total.textContent=entries.length+' 个'
  render()
}
async function refresh(op='list'){update(await request(op))}
ui.closeCard.onclick=()=>ui.wechat.close()
ui.wechat.onclose=()=>{
  ui.card.removeAttribute('src')
  ui.saveCard.removeAttribute('href')
  ui.card.alt=''
}
async function copyCard(canvas){
  const png=new Promise((resolve,reject)=>canvas.toBlob(blob=>blob?resolve(blob):reject()))
  await navigator.clipboard.write([new ClipboardItem({'image/png':png})])
}
async function wechat(url,name){
  const data={title:name+' · Lung3DShare',text:document.querySelector('meta[name=description]').content,url}
  const mobile=navigator.userAgentData?.mobile||matchMedia('(pointer:coarse) and (max-width:1024px)').matches
  if(mobile){
    if(!navigator.share||(navigator.canShare&&!navigator.canShare(data))){
      return message('当前浏览器不支持系统分享，请使用「复制链接」。')
    }
    try{await navigator.share(data)}
    catch(error){
      if(error.name!=='AbortError')message('无法打开系统分享，请使用「复制链接」。')
    }
    return
  }
  const canvas=makeCard(url,document.querySelector('header img'),name,data.text)
  if(navigator.clipboard?.write&&window.ClipboardItem){
    try{
      await copyCard(canvas)
      message('已复制二维码卡片，请在微信聊天框粘贴发送。')
      return
    }catch{
      // Offer a download if clipboard access is denied.
      if(ui.library.hidden)return
    }
  }
  ui.card.alt=data.title+'，'+data.text+'，分享二维码'
  ui.saveCard.href=ui.card.src=canvas.toDataURL()
  ui.wechat.showModal()
}
function copy(url){
  if(!navigator.clipboard)return prompt('请复制链接',url)
  return navigator.clipboard.writeText(url).then(()=>message('已复制链接'),()=>prompt('请复制链接',url))
}
function rename(row,label){
  const input=element('input','','edit')
  input.value=row.name
  input.maxLength=100
  input.setAttribute('aria-label','修改模型名称')
  label.replaceWith(input)
  input.focus()
  input.select()
  input.onkeydown=e=>{
    if(e.isComposing)return
    if(e.key==='Escape')input.value=row.name
    if(e.key==='Enter'||e.key==='Escape')input.blur()
  }
  input.onblur=()=>{
    const name=input.value.trim()
    input.replaceWith(label)
    if(!name||name===row.name)return
    run(async()=>{
      update(await request('rename',{model:row.id,name}))
      message('名称已更新')
    },label)
  }
}
async function saveFile(row,control){
  const file=await request('download',{model:row.id})
  const blob=await downloadBlob(file,(loaded,total)=>{
    control.textContent=total?Math.floor(loaded/total*100)+'%':'下载中'
  })
  const link=element('a','')
  link.href=URL.createObjectURL(blob)
  link.download=row.name+'.lung3d'
  link.click()
  setTimeout(()=>URL.revokeObjectURL(link.href),60000)
}
function closeMenus(){
  for(const menu of ui.rows.querySelectorAll('.expanded')){
    menu.classList.remove('expanded')
    menu.querySelector('.toggle').setAttribute('aria-expanded','false')
  }
}
document.addEventListener('click',e=>{if(!e.target.closest('.actions'))closeMenus()})
document.addEventListener('keydown',e=>{
  if(e.key==='Escape'){
    ui.rows.querySelector('.expanded .toggle')?.focus()
    closeMenus()
  }
})
function actionsFor(row){
  const model=row.id
  const actions=element('div','','actions')
  const menu=element('div','','menu')
  const toggle=element('button','操作','toggle')
  toggle.setAttribute('aria-expanded','false')
  toggle.onclick=()=>{
    const open=!actions.classList.contains('expanded')
    closeMenus()
    actions.classList.toggle('expanded',open)
    toggle.setAttribute('aria-expanded',String(open))
    if(open){
      const {top,bottom}=toggle.getBoundingClientRect()
      menu.classList.toggle('above',bottom+menu.offsetHeight>innerHeight&&top>menu.offsetHeight)
    }
  }
  const action=(label,fn,cls)=>{
    const control=button(label,async()=>{
      closeMenus()
      try{await fn(control)}finally{control.textContent=label}
    },cls)
    menu.append(control)
  }
  const change=async op=>update(await request(op,{model}))
  if(row.state==='pending')action('确认上传',()=>change('finish'))
  else if(!row.problem){
    const url=row.token?location.origin+'/#'+row.token:null
    action('查看',()=>window.open(url||'/#admin/'+model,'_blank','noopener'))
    action('下载',control=>saveFile(row,control))
    action(row.token?'更新链接':'生成链接',async()=>{
      if(row.token&&!confirm('更新后，旧链接将失效。已签发的下载地址最长仍可使用 5 分钟。继续吗？'))return
      await change('rotate')
      message('已生成新链接，可点击「复制链接」')
    })
    if(url){
      action('复制链接',()=>copy(url))
      action('分享',()=>wechat(url,row.name))
    }
  }
  action('删除',()=>{
    if(confirm('永久删除「'+row.name+'」并关闭分享？'))return change('delete')
  },'danger')
  actions.append(toggle,menu)
  return actions
}
const headers=document.querySelectorAll('[data-sort]')
const names=new Intl.Collator('zh',{numeric:true})
let sortKey='created',direction=-1
for(const header of headers){
  header.onclick=()=>{
    const key=header.dataset.sort
    direction=key===sortKey?-direction:key==='name'?1:-1
    sortKey=key
    render()
  }
}
function render(){
  const query=ui.search.value.trim().toLowerCase()
  const rows=entries.filter(r=>r.name.toLowerCase().includes(query))
  for(const header of headers){
    const active=header.dataset.sort===sortKey
    if(active)header.dataset.direction=direction===1?'asc':'desc'
    else delete header.dataset.direction
    const order=direction===1?'升序':'降序'
    header.setAttribute('aria-label',header.textContent+(active?'，当前'+order+'，点击反向排序':'，点击排序'))
  }
  rows.sort((a,b)=>direction*(sortKey==='name'?names.compare(a.name,b.name):a[sortKey]-b[sortKey]))
  ui.rows.replaceChildren()
  ui.empty.textContent=rows.length?'':entries.length?'没有匹配的模型':'暂无模型，上传已脱敏的 .lung3d 文件开始分享。'
  for(const row of rows){
    const line=element('div','','grid'),title=element('div','','title')
    const label=element('button',row.name,'modelName')
    label.title='点击重命名'
    label.onclick=()=>rename(row,label)
    title.append(label)
    if(row.problem)title.append(element('small',row.problem))
    else if(row.state==='pending')title.append(element('small','待确认 · 空间已预留'))
    else if(!row.token)title.append(element('small','分享已关闭'))
    line.append(title,element('span',(row.size/1e6).toFixed(1)+' MB','details'),element('span',date(row.created),'details'),actionsFor(row))
    ui.rows.append(line)
  }
}
ui.search.oninput=render
ui.login.onsubmit=e=>{
  e.preventDefault()
  run(async()=>{
    await request('login',Object.fromEntries(new FormData(ui.login)))
    ui.login.reset()
    await loadLibrary()
  },e.submitter)
}
ui.logout.onclick=()=>run(async()=>{await request('logout');signedIn(false)})
ui.refresh.onclick=()=>run(()=>refresh(),ui.refresh)
ui.check.onclick=()=>run(async()=>{await refresh('check');message('容量已核对')},ui.check)
ui.test.onclick=()=>run(async()=>{const {catalog}=await request('test');message(catalog==='sqlite'?'Turso SQLite 目录、登录限流表和对象存储连接正常':'JSON 目录连接正常')},ui.test)
ui.add.onclick=()=>{
  ui.send.reset()
  progress.hidden=true
  note.textContent=''
  ui.upload.showModal()
}
ui.close.onclick=()=>ui.upload.close()
ui.capacity.oninput=()=>{
  const gb=ui.capacity.valueAsNumber
  ui.available.textContent=ui.capacity.validity.valid?Number((gb-.5).toFixed(2))+' GB':'—'
  ui.prefError.textContent=''
}
ui.provider.onchange=()=>{
  ui.qiniu.hidden=ui.provider.value!=='qiniu'
}
ui.settings.onclick=()=>{
  message()
  ui.capacity.value=capacityGB
  ui.capacity.oninput()
  ui.provider.value=provider==='qiniu'?'qiniu':''
  ui.provider.onchange()
  ui.providerNote.textContent=provider==='qiniu'?'已连接七牛云。修改连接信息后需重新部署。':'当前使用 Cloudflare R2。选择服务仅查看配置说明。'
  ui.preferences.showModal()
}
ui.cancelSettings.onclick=()=>ui.preferences.close()
ui.configure.onsubmit=e=>{
  e.preventDefault()
  run(async()=>{
    update(await request('settings',{capacityGB:ui.capacity.valueAsNumber}))
    ui.preferences.close()
    message('模型库设置已保存')
  },e.submitter)
}
ui.file.onchange=()=>ui.name.value=ui.file.files[0]?.name.replace(/\.lung3d$/i,'')||''
function put({url,fields},file){
  return new Promise((resolve,reject)=>{
    const xhr=new XMLHttpRequest()
    xhr.open(fields?'POST':'PUT',url)
    let payload=file
    if(fields){
      payload=new FormData()
      payload.set('token',fields.token)
      payload.set('key',fields.key)
      payload.set('file',file,'model.lung3d')
    }else xhr.setRequestHeader('If-None-Match','*')
    xhr.upload.onprogress=e=>progress.value=e.loaded/(e.total||file.size)
    xhr.onload=()=>xhr.status===200?resolve():reject(Error('上传未完成，请核对列表'))
    xhr.onerror=xhr.ontimeout=()=>reject(Error('上传中断，可从列表确认或删除预留记录'))
    xhr.timeout=600000
    xhr.send(payload)
  })
}
ui.upload.oncancel=e=>{if(ui.close.disabled)e.preventDefault()}
ui.send.onsubmit=e=>{
  e.preventDefault()
  run(async()=>{
    const file=ui.file.files[0]
    const name=ui.name.value
    if(!file?.name.toLowerCase().endsWith('.lung3d'))throw Error('请选择 .lung3d 文件')
    ui.close.disabled=ui.file.disabled=ui.name.disabled=true
    try{
      note.textContent='正在本机校验模型包…'
      await openArchive(file)
      note.textContent='正在核对容量…'
      const result=await request('reserve',{size:file.size,name})
      update(result)
      progress.hidden=false
      progress.value=0
      note.textContent='正在上传…'
      await put(result.upload,file)
      update(await request('finish',{model:result.upload.id}))
      ui.search.value=''
      sortKey='created'
      direction=-1
      render()
      ui.upload.close()
      message('已上传，分享链接可复制')
    }finally{ui.close.disabled=ui.file.disabled=ui.name.disabled=false}
  },e.submitter)
}
window.addEventListener('pageshow',e=>{if(e.persisted)location.reload()})
async function loadLibrary(){
  ui.login.hidden=ui.loadError.hidden=true
  try{await refresh()}catch(e){
    if(e.status===401)return signedIn(false)
    ui.loadError.hidden=false
    throw e
  }
}
ui.retry.onclick=()=>run(loadLibrary,ui.retry)
run(loadLibrary)
