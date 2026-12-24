import {hashPassword} from '../deploy/Lung3DShare/auth.mjs'
import {randomBytes} from 'node:crypto'
const password=randomBytes(18).toString('base64url')
console.log('请保存管理员密码（仅显示一次）',password)
console.log('ADMIN_HASH='+await hashPassword(password))
console.log('SESSION_SECRET='+randomBytes(32).toString('hex'))
