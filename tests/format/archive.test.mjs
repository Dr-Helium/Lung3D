import {test} from 'node:test'
import assert from 'node:assert/strict'
import {zipSync} from 'three/addons/libs/fflate.module.js'
import {openArchive} from '../../packages/format/javascript/archive.mjs'

const bytes=s=>new TextEncoder().encode(s)
const glb=new Uint8Array([103,108,84,70,2,0,0,0,12,0,0,0])
const image=bytes('JPEG placeholder')
function fixture(meta={},extra={}){
  return zipSync({
    'manifest.json':bytes(JSON.stringify({version:1,shape:[4,4,1],spacing:[1,1,1],origin:[0,0,0],...meta})),
    'model.glb':glb,
    'ct/0.jpg':[image,{level:0}],
    ...extra
  })
}
test('legacy archive with point-only targets and no optional meshes',async()=>{
  const targets=[{id:1,xyz:[1,2,0]}]
  const {payload,slice}=await openArchive(new Blob([fixture({targets})]))
  assert.deepEqual(payload.meta.targets,targets)
  assert.equal(payload.original,null)
  assert.equal(payload.regions,null)
  assert.deepEqual(new Uint8Array(await slice(0)),image)
  await assert.rejects(slice(1),/层号/)
})
test('optional meshes and run-length contours',async()=>{
  const targets=[{id:1,name:'右上叶结节',xyz:[1,2,0],runs:[[0,2,1,2]]}]
  const {payload}=await openArchive(new Blob([fixture({targets},{'surface.glb':glb,'regions.glb':glb,'lobar.glb':glb})]))
  assert.deepEqual(payload.meta.targets,targets)
  for(const key of ['model','original','regions','lobar'])assert.deepEqual(new Uint8Array(payload[key]),glb)
})
test('reject invalid metadata, incomplete CT series and invalid mesh',async()=>{
  for(const meta of [{version:2},{shape:[4,4,2]},{spacing:[1,0,1]},{targets:[{id:1,xyz:[1,2,0],runs:[[0,0,1,9]]}]}]){
    await assert.rejects(openArchive(new Blob([fixture(meta)])))
  }
  await assert.rejects(openArchive(new Blob([fixture({},{'model.glb':image})])),/GLB/)
  await assert.rejects(openArchive(new Blob([])),/ZIP/)
})
test('validate CT checksum lazily when reading a slice',async()=>{
  const data=Buffer.from(fixture())
  const pos=data.indexOf(image)
  assert.ok(pos>0)
  data[pos]^=1
  const {slice}=await openArchive(new Blob([data]))
  await assert.rejects(slice(0),/损坏/)
})
