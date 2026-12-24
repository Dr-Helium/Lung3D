// Read-only check. Do not print credentials, signatures, keys or provider error bodies.
import {storage} from '../deploy/Lung3DShare/storage.mjs'
const status=e=>e.$metadata?.httpStatusCode
let step='检查配置'
try{
  if(process.env.STORAGE_PROVIDER!=='qiniu')throw Error()
  const admin=storage(),reader=storage(process.env,true)
  step='管理员列举空间'
  const files=await admin.inventory()
  console.log('管理员可列举，文件数',files.size)
  step='确认只读账号不能列举'
  let denied=false
  try{await reader.inventory()}catch(e){if(status(e)!==403)throw e;denied=true}
  if(!denied)throw Error()
  console.log('只读账号无法列举。尚未验证下载、写入及跨域。')
}catch(e){
  console.error(step+'未通过',status(e)||'请检查网络、配置和 IAM 策略')
  process.exitCode=1
}
