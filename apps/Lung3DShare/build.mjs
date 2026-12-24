import {build} from 'esbuild'
import {readFile,mkdir,writeFile,copyFile} from 'node:fs/promises'
const outdir='dist/share'
const src='apps/Lung3DShare/'
const read=path=>readFile(path,'utf8')
const template=await read('packages/workbench/index.html')
await mkdir(outdir,{recursive:true})
await build({entryPoints:[src+'admin.js',src+'view.js'],outdir,minify:true,bundle:true})
const logo=template.match(/<header>(<svg[\s\S]*?<\/svg>)/)[1]
const policy=`<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src data: blob:; connect-src 'self' data: blob: https://*.r2.cloudflarestorage.com https://up-z0.qiniup.com https://*.s3.cn-east-1.qiniucs.com; base-uri 'none'; form-action 'self'">`
await writeFile(outdir+'/index.html',(await read(src+'index.html')).replace('<!--policy-->',policy).replace('<!--logo-->',logo))
await copyFile(src+'admin.css',outdir+'/admin.css')
await writeFile(outdir+'/view.html',template
 .replace(/<meta http-equiv=.*/,policy+'<title>Lung3DShare</title><meta name="viewport" content="width=device-width,initial-scale=1">')
 .replace('</style>',await read('apps/web/viewer.css')+'\n'+await read(src+'view.css')+'</style>')
 .replace('<script>/*BUNDLE*/</script>','<script src="/view.js"></script>'))

if(process.env.VERCEL_ENV==='production'&&process.env.LUNG_CATALOG==='sqlite'){
  const {connectCatalog}=await import('../../deploy/Lung3DShare/sqlite.mjs')
  await connectCatalog(process.env).init()
  console.log('SQLite 目录已就绪')
}
