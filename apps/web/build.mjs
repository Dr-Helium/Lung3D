import {build} from 'esbuild'
import {readFile,mkdir,writeFile} from 'node:fs/promises'

const bundle=await build({entryPoints:['apps/web/main.js'],bundle:true,minify:true,write:false})
const css=await readFile('apps/web/viewer.css','utf8')
const html=(await readFile('packages/workbench/index.html','utf8'))
  .replace('<style>','<title>Lung3D · 模型查看器</title><meta name="viewport" content="width=device-width,initial-scale=1"><style>')
  .replace('</style>',()=>css+'</style>')
  .replace('/*BUNDLE*/',()=>bundle.outputFiles[0].text)
await mkdir('dist/web',{recursive:true})
await writeFile('dist/web/index.html',html)
