import {request} from './request.js'
import {openArchive} from '../../packages/format/javascript/archive.mjs'
const ui=Object.fromEntries([...document.querySelectorAll('[id]')].map(node=>[node.id,node]))
const progress=document.querySelector('progress')
const note=ui.send.querySelector('[role=status]')
const date=t=>new Date(t).toLocaleString('sv-SE').slice(0,16)
let entries=[],timer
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
    ui.options.close()
    ui.upload.close()
    ui.login.reset()
  }
}
async function run(fn,button){
  if(button)button.disabled=true
  message()
  try{await fn()}catch(e){
    if(e.status===401)signedIn(false)
    if(ui.upload.open)note.textContent=e.message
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
  entries=data.items
  ui.meter.value=data.used+data.reserve
  ui.used.textContent=((data.used+data.reserve)/1e9).toFixed(3)+' GB'
  ui.checked.textContent=data.checked?'含预留 · '+date(data.checked)+' 核对':'含预留 · 尚未核对'
  ui.total.textContent=entries.length+' 个'
  render()
}
async function refresh(op='list'){update(await request(op))}
function copy(token){
  const url=location.origin+'/view.html#'+token
  return navigator.clipboard.writeText(url).then(()=>message('已复制分享链接'),()=>prompt('请复制分享链接',url))
}
function options(row){
  const model=row.id
  const action=(label,fn,cls)=>button(label,()=>{ui.options.close();return fn()},cls)
  const change=async(op,args={})=>update(await request(op,{model,...args}))
  const menu=ui.options.querySelector('div')
  ui.options.querySelector('h2').textContent=row.name
  menu.replaceChildren()
  if(row.state==='ready'&&!row.problem){
    menu.append(action('下载模型',async()=>{
      const {url}=await request('download',{model})
      const response=await fetch(url)
      if(!response.ok)throw Error('下载失败，请重试')
      const link=element('a','')
      link.href=URL.createObjectURL(await response.blob())
      link.download=row.name+'.lung3d'
      link.click()
      setTimeout(()=>URL.revokeObjectURL(link.href),60000)
    }),action('重命名',()=>{
      const name=prompt('名称会在分享页显示',row.name)
      if(name!==null)return change('rename',{name})
    }))
    if(row.token)menu.append(action('撤销分享',()=>{
      if(confirm('停止发放新授权？已签发的读取地址最长还可使用 5 分钟。'))return change('revoke')
    }))
    menu.append(action(row.token?'重新生成链接':'开启分享',()=>{
      if(!row.token||confirm('重新生成后旧链接将失效，继续吗？'))return change('rotate')
    }))
  }
  menu.append(action('删除模型',()=>{
    if(confirm('永久删除「'+row.name+'」并关闭分享？'))return change('delete')
  },'danger'))
  ui.options.showModal()
}
function render(){
  const query=ui.search.value.trim().toLowerCase()
  const rows=entries.filter(r=>r.name.toLowerCase().includes(query))
  rows.sort(({name:(a,b)=>a.name.localeCompare(b.name,'zh'),date:(a,b)=>b.created-a.created,size:(a,b)=>b.size-a.size})[ui.sort.value])
  ui.rows.replaceChildren()
  ui.empty.textContent=rows.length?'':entries.length?'没有匹配的模型':'暂无模型，上传已脱敏的 .lung3d 文件开始分享。'
  for(const row of rows){
    const line=element('div','','grid'),title=element('b',row.name),actions=element('div','','actions')
    if(row.problem)title.append(element('small',row.problem))
    else if(row.state==='pending'){
      title.append(element('small','待确认 · 空间已预留'))
      actions.append(button('确认上传',async()=>update(await request('finish',{model:row.id}))))
    }else{
      actions.append(button('查看',()=>window.open('/view.html#admin/'+row.id,'_blank','noopener')))
      if(row.token)actions.append(button('复制链接',()=>copy(row.token)))
      else title.append(element('small','分享已关闭'))
    }
    actions.append(button('更多',()=>options(row)))
    line.append(title,element('span',(row.size/1e6).toFixed(1)+' MB','details'),element('span',date(row.created),'details'),actions)
    ui.rows.append(line)
  }
}
ui.search.oninput=ui.sort.onchange=render
ui.login.onsubmit=e=>{
  e.preventDefault()
  run(async()=>{
    await request('login',Object.fromEntries(new FormData(ui.login)))
    ui.login.reset()
    await refresh()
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
ui.back.onclick=()=>ui.options.close()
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
      ui.sort.value='date'
      render()
      ui.upload.close()
      message('已上传，分享链接可复制')
    }finally{ui.close.disabled=ui.file.disabled=ui.name.disabled=false}
  },e.submitter)
}
window.addEventListener('pageshow',e=>{if(e.persisted)location.reload()})
run(async()=>{
  try{await refresh()}catch(e){signedIn(false);if(e.status!==401)throw e}
})
