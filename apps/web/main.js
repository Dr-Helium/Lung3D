import {browserViewer} from './browser.js'

const picker=document.createElement('input')
picker.type='file'
picker.accept='.lung3d'
picker.hidden=true
document.body.append(picker)
document.querySelector('header small').textContent='模型查看器'
document.querySelector('#home .models h1').textContent='浏览肺部三维模型'
document.querySelector('#home .models p').textContent='选择本机的 .lung3d 文件，对照三维模型与轴位 CT。文件仅在浏览器中读取。'
document.querySelector('#open').textContent='打开模型'
document.querySelector('#snapshot').textContent='保存视图'

const load=browserViewer(()=>picker.click())
const select=R2_TEST?require('./probe.js').install(load):load
picker.onchange=()=>{
  const file=picker.files[0]
  picker.value=''
  if(file)select(file)
}
