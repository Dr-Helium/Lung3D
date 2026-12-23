import test from 'node:test'
import assert from 'node:assert/strict'
import {Group,Mesh} from 'three'
import {tubeVariants} from '../../packages/viewer/src/lobe.mjs'

test('only available paths of the selected tube type join its layer',()=>{
 const full=new Group(),lobar=new Group()
 const add=(g,name)=>g.add(Object.assign(new Mesh(),{name}))
 add(full,'PA')
 add(lobar,'PA_Lobe3')
 add(lobar,'PV_Lobe2')
 assert.equal(tubeVariants(full,null,'PA').length,1)
 assert.deepEqual(tubeVariants(full,lobar,'PA').map(o=>o.userData.lobe),[undefined,'Lobe3'])
})
