import {build} from 'esbuild'
import {readFile,mkdir,writeFile,copyFile,rm} from 'node:fs/promises'
const outdir='dist/share'
const src='apps/Lung3DShare/'
const read=path=>readFile(path,'utf8')
const template=await read('packages/workbench/index.html')
await mkdir(outdir,{recursive:true})
await build({entryPoints:[src+'admin.js',src+'view.js'],outdir,minify:true,bundle:true,format:'esm'})
const logo='<img src="/lung.png" alt="" width="36" height="36">'
const viewer=template.slice(template.indexOf('<style>'),template.indexOf('<script>/*BUNDLE*/'))
  .replace(/<header><svg[\s\S]*?<\/svg>/,'<header>'+logo)
  .replace('</style>',await read('apps/web/viewer.css')+'\n'+await read(src+'view.css')+'</style>')
const policy=`<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; connect-src 'self' data: blob: https://*.r2.cloudflarestorage.com https://up-z0.qiniup.com https://*.s3.cn-east-1.qiniucs.com; base-uri 'none'; form-action 'self'">`
await writeFile(outdir+'/index.html',(await read(src+'index.html'))
  .replace('<!--policy-->',policy).replace('<!--logo-->',logo).replace('<!--viewer-->',()=>viewer))
for(const file of ['entry.js','admin.css','lung.png'])await copyFile(src+file,outdir+'/'+file)
await rm(outdir+'/view.html',{force:true})

if(process.env.VERCEL_ENV==='production'&&process.env.LUNG_CATALOG==='sqlite'){
  const {connectCatalog}=await import('../../deploy/Lung3DShare/sqlite.mjs')
  await connectCatalog(process.env).init()
  console.log('SQLite 目录已就绪')
}
