import {build} from 'esbuild'
import {readFile,mkdir,writeFile} from 'node:fs/promises'

const probe=process.argv.includes('--r2')
const dir=probe?'dist/r2':'dist/web'
const bundle=await build({define:{R2_TEST:String(probe)},entryPoints:['apps/web/main.js'],bundle:true,minify:true,write:false})
const css=await readFile('apps/web/viewer.css','utf8')
let html=(await readFile('packages/workbench/index.html','utf8'))
  .replace('<style>','<title>Lung3D · 模型查看器</title><meta name="viewport" content="width=device-width,initial-scale=1"><style>')
  .replace('</style>',()=>css+'</style>')
  .replace('/*BUNDLE*/',()=>bundle.outputFiles[0].text)
if(probe)html=html.replace('connect-src data: blob:',"connect-src data: blob: 'self'")
  .replace('Lung3D · 模型查看器','Lung3D · R2 测速')
await mkdir(dir,{recursive:true})
await writeFile(dir+'/index.html',html)
