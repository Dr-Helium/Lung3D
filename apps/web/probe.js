import cors from './cors.json'
import {maxArchiveBytes} from '../../packages/format/javascript/zip.mjs'

async function api(path){
  const response=await fetch('/'+path,{method:'POST',headers:{'X-Lung3D':'probe'}})
  if(!response.ok)throw Error('请检查 local/.env.share 和本地服务')
  return response.json()
}

function transfer(method,url,file,meter){
  return new Promise((resolve,reject)=>{
    const upload=method==='PUT',xhr=new XMLHttpRequest()
    xhr.open(method,url)
    xhr.responseType='blob'
    xhr.timeout=600000
    xhr.setRequestHeader('X-Lung3D','probe')
    const start=performance.now()
    function report(bytes){
      const ms=Math.max(1,performance.now()-start)
      meter.querySelector('b').textContent=(bytes/1000/ms).toFixed(2)
      meter.querySelector('small').textContent=(ms/1000).toFixed(2)+' 秒'
      meter.querySelector('progress').value=bytes/file.size
    }
    ;(upload?xhr.upload:xhr).onprogress=e=>report(e.loaded)
    xhr.onerror=()=>reject(Error('连接失败，请检查本机服务、网络和凭据'))
    xhr.ontimeout=()=>reject(Error('传输超时'))
    xhr.onload=()=>{
      if(xhr.status<200||xhr.status>=300)return reject(Error('HTTP '+xhr.status+'，请检查凭据、桶名和权限'))
      report(upload?file.size:xhr.response.size)
      resolve(xhr.response)
    }
    xhr.send(upload?file:null)
  })
}

async function verify(file,copy){
  if(copy.size!==file.size)throw Error('下载大小不符')
  const chunk=4*1024*1024
  for(let i=0;i<file.size;i+=chunk){
    const [a,b]=await Promise.all([file,copy].map(async blob=>new Uint8Array(await blob.slice(i,i+chunk).arrayBuffer())))
    for(let j=0;j<a.length;j++)if(a[j]!==b[j])throw Error('下载内容不符')
  }
}

function sample(){
  const bytes=new Uint8Array(32000000)
  for(let i=0;i<bytes.length;i+=65536)crypto.getRandomValues(bytes.subarray(i,i+65536))
  return new Blob([bytes])
}

export function install(load){
  const panel=document.createElement('div')
  panel.id='probe'
  const meter=(id,label)=>`<div id="${id}">${label} <b>—</b> MB/s <small></small><progress max="1" value="0"></progress></div>`
  panel.innerHTML=`<style>
  #probe{background:#172432;border-bottom:var(--line);padding:14px 22px 10px;display:grid;
    grid-template-columns:auto 1fr 1fr auto;gap:8px 28px;align-items:center;font-variant-numeric:tabular-nums}
  #probe b{font-size:21px;margin:0 3px;color:var(--ink)}
  #probe progress{display:block;width:100%;height:5px;accent-color:var(--ink);margin-top:5px}
  #sent{--ink:var(--a)} #got{--ink:#92bdff}
  #probe small{float:right;line-height:26px}
  #probe output{grid-column:1/-1;color:#bdd0df;font-size:13px;user-select:text;overflow-wrap:anywhere}
  #guide{background:#172432;color:inherit;border:var(--line);border-radius:12px;padding:24px;line-height:1.7;user-select:text;max-width:94vw}
  #guide::backdrop{background:#050b13bb}
  #guide pre{overflow:auto;background:#101720;padding:14px}
  #guide button{float:right}
  @media(max-width:920px){
    #probe{grid-template-columns:1fr auto;gap:6px 12px;padding:10px;font-size:12px}
    #probe small{float:none;font-size:11px}
    #probe b{font-size:16px}
    #probe button,#probe select{padding:7px}
    #runProbe{grid-area:1/2}
    #got{grid-area:2/2}
  }
  @media(max-width:620px){#probe{grid-template-columns:1fr 1fr}#probe small{display:block;line-height:16px;height:16px}
    #probe select{max-width:100%}#home svg{width:110px}#home h1{margin-top:4px}}
  main{overflow:auto}
  </style>
  <div><button id="setup">R2 设置</button> <select aria-label="测速数据"><option>随机数据 · 32 MB</option><option disabled>当前模型</option></select></div>
  ${meter('sent','↑ 上传')}${meter('got','↓ 下载')}
  <button class="primary" id="runProbe">开始测速</button>
  <output>检查本机配置…</output>
  <dialog id="guide"><button>关闭</button><strong>Cloudflare R2 设置</strong>
  <p>新建私有 Standard 桶 lung3d-prod，使用默认管辖区。<br>在桶的 Settings → CORS Policy 中粘贴以下规则。</p>
  <pre>${JSON.stringify(cors,null,2)}</pre>
  <p>分别创建仅限该桶的只读和读写对象凭据。<br>在项目 local/.env.share 中填入以下配置并保存。</p>
  <pre>APP_ORIGIN=正式站点源
R2_ACCOUNT=账号 ID
R2_BUCKET=lung3d-prod
R2_READ_KEY=只读 Access Key ID
R2_READ_SECRET=只读 Secret Access Key
R2_WRITE_KEY=读写 Access Key ID
R2_WRITE_SECRET=读写 Secret Access Key</pre>
  完成 share:check 后刷新。测速经本机服务转发。中途关闭时请检查桶内 checks/。</dialog>`
  document.querySelector('header').after(panel)
  const $=s=>panel.querySelector(s)
  const source=$('select'),run=$('#runProbe'),status=$('output'),guide=$('dialog')
  $('#setup').onclick=()=>guide.showModal()
  $('dialog button').onclick=()=>guide.close()
  document.querySelector('header small').textContent='R2 传输测试'
  document.querySelector('#home .models p').textContent='打开 .lung3d 文件，对照三维模型与 CT。仅本地查看时不会上传。'
  let selected,busy=false
  function hint(){
    status.textContent=source.selectedIndex?'将上传完整模型包，含 CT。请仅使用已脱敏的测试模型。':'随机数据不含影像。测速后自动删除测试对象。'
  }
  source.onchange=hint
  run.disabled=true
  api('ready').then(hint,()=>status.textContent='尚未配置。点击「R2 设置」查看步骤，本地浏览可直接使用。').finally(()=>run.disabled=false)
  run.onclick=async()=>{
    const model=source.selectedIndex===1
    if(model&&!confirm('确认将 '+selected.name+' 完整上传至 R2？模型可能包含 CT 和个人信息，请确认已脱敏并获准上传。'))return
    busy=run.disabled=source.disabled=true
    for(const el of panel.querySelectorAll('b,small,progress')){
      if(el.tagName==='PROGRESS')el.value=0
      else el.textContent=el.tagName==='B'?'—':''
    }
    let id,phase='签名',uploaded=false
    try{
      const file=model?selected:sample()
      status.textContent='正在获取临时上传地址…'
      const ticket=await api('start/'+file.size)
      id=ticket.id
      phase='上传'
      status.textContent='正在上传至 R2…'
      await transfer('PUT',ticket.put,file,$('#sent'))
      uploaded=true
      phase='下载'
      status.textContent='正在从 R2 下载…'
      const get='/get/'+id
      const copy=await transfer('GET',get,file,$('#got'))
      phase='校验'
      status.textContent='正在逐字节校验…'
      await verify(file,copy)
      status.textContent='校验一致 · '+(file.size/1e6).toFixed(2)+' MB'+(model?' · 已请求打开下载的模型':'')
      if(model)await load(new File([copy],selected.name))
    }catch(e){
      status.textContent=phase+'失败 · '+e.message
      if(id&&!uploaded)status.textContent+=' · 请检查 checks/'+id+' 是否残留'
    }finally{
      if(uploaded){
        try{await api('remove/'+id);status.textContent+=' · 云端测试对象已删除'}
        catch{status.textContent+=' · 请手动删除 checks/'+id}
      }
      busy=run.disabled=source.disabled=false
    }
  }
  return async file=>{
    if(busy)return alert('请等本轮测速结束后再切换模型。')
    selected=null
    source.options[1].disabled=true
    source.options[1].textContent='当前模型 · '+(file.size/1e6).toFixed(1)+' MB'
    source.selectedIndex=0
    hint()
    await load(file)
    if(!document.querySelector('#desk').hidden&&file.size&&file.size<=maxArchiveBytes){
      selected=file
      source.options[1].disabled=false
    }
  }
}
