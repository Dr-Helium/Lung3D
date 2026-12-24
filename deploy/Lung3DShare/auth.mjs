import {scrypt,timingSafeEqual,randomBytes,createHmac} from 'node:crypto'
import {promisify} from 'node:util'
import {fail} from './library.mjs'
import {conflict} from './storage.mjs'
const derive=(password,salt)=>promisify(scrypt)(password,salt,32,{N:131072,r:8,p:1,maxmem:192*1024*1024})
export async function hashPassword(password){
  const salt=randomBytes(16).toString('hex')
  return salt+':'+(await derive(password,salt)).toString('hex')
}
export function auth(env){
  const {ADMIN_USER:user,ADMIN_HASH:hash,SESSION_SECRET:secret}=env
  if(!user||!(/^[a-f0-9]{32}:[a-f0-9]{64}$/.test(hash))||!secret||secret.length<32)fail(503,'请先配置管理员凭据')
  const sign=exp=>createHmac('sha256',secret).update(JSON.stringify([user,hash,exp])).digest('hex')
  return {
    valid(cookie=''){
      const match=cookie.match(/(?:^|;\s*)__Host-lung=(\d{13})\.([a-f0-9]{64})(?:;|$)/)
      return !!match&&Number(match[1])>Date.now()&&timingSafeEqual(Buffer.from(sign(match[1])),Buffer.from(match[2]))
    },
    cookie(active){
      const exp=String(Date.now()+8*3600000)
      return '__Host-lung='+(active?exp+'.'+sign(exp):'')+'; Secure; HttpOnly; SameSite=Strict; Path=/; Max-Age='+(active?28800:0)
    },
    async login(store,body){
      const key='system/login.json'
      const old=await store.read(key)
      const guard=old?.value.until>Date.now()?old.value:{until:Date.now()+300000,count:0}
      if(++guard.count>10)fail(429,'尝试次数过多，请稍后再试')
      try{await store.write(key,guard,old?.etag)}catch(e){
        if(conflict(e))fail(429,'请稍后重试')
        throw e
      }
      const [salt,digest]=hash.split(':')
      if(typeof body.password!=='string'||!timingSafeEqual(await derive(body.password,salt),Buffer.from(digest,'hex'))||user!==body.user)fail(401,'用户名或密码错误')
      await store.remove(key)
    }
  }
}
