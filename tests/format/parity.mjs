import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
import {openAsBlob} from 'node:fs'
import {execFileSync} from 'node:child_process'
import {openArchive} from '../../packages/format/javascript/archive.mjs'

assert.ok(process.argv.length>2,'Pass trusted .lung3d archives')
const digest=data=>createHash('sha256').update(new Uint8Array(data)).digest('hex')
for(const file of process.argv.slice(2)){
  const {payload,slice}=await openArchive(await openAsBlob(file))
  const reference=JSON.parse(execFileSync('python3',['-B','-c',`
import sys,zipfile,json,hashlib
with zipfile.ZipFile(sys.argv[1]) as archive:
    print(json.dumps(dict(meta=json.loads(archive.read("manifest.json")),
        hashes={name:hashlib.sha256(archive.read(name)).hexdigest() for name in archive.namelist()})))
`,file],{maxBuffer:32_000_000}))
  assert.deepEqual(payload.meta,reference.meta)
  for(const [key,name] of [['model','model.glb'],['original','surface.glb'],['regions','regions.glb'],['lobar','lobar.glb']]){
    assert.equal(payload[key]?digest(payload[key]):undefined,reference.hashes[name])
  }
  for(let z=0;z<payload.meta.shape[2];z++)assert.equal(digest(await slice(z)),reference.hashes['ct/'+z+'.jpg'])
  console.log('Manifest, meshes and '+payload.meta.shape[2]+' slices match Python')
}
