import {test} from 'node:test'
import assert from 'node:assert/strict'
import {connectDesktop} from '../../packages/bridge/src/desktop.mjs'

for(const platform of ['macOS','WebView2']){
 test(platform+' desktop messages',()=>{
  const requests=[],events=[]
  const transport={
   postMessage:request=>requests.push(request),
   addEventListener(name,fn){assert.equal(name,'message');this.dispatch=data=>fn({data})}
  }
  const mac=platform==='macOS'
  const host=mac?{webkit:{messageHandlers:{desktop:transport}}}:{chrome:{webview:transport}}
  const post=connectDesktop(host,{
   receive:data=>events.push(data),opening:()=>events.push('open'),saving:()=>events.push('save')
  })
  post('open')
  post('slice',{seq:3,z:7})
  assert.deepEqual(requests,[{op:'open'},{op:'slice',seq:3,z:7}])
  const reply={image:'jpeg',seq:3}
  if(mac){
   host.opening();host.receive(reply);host.saving()
  }else{
   transport.dispatch({event:'opening'});transport.dispatch(reply);transport.dispatch({event:'saving'})
  }
  assert.deepEqual(events,['open',reply,'save'])
 })
}
