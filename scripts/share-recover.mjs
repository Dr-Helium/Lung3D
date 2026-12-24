import {storage} from '../deploy/Lung3DShare/storage.mjs'
import {index} from '../deploy/Lung3DShare/library.mjs'
import {recoveryPlan} from '../deploy/Lung3DShare/recovery.mjs'
const store=storage()
const plan=await recoveryPlan(store)
console.log('可恢复模型',plan.items.length,'未关联文件占用（字节）',plan.extra)
if(process.argv.includes('--apply')){
  // Only create a missing index, never replace existing data.
  await store.write(index,plan)
  console.log('已恢复，所有分享已关闭。请在后台核对容量。')
}
