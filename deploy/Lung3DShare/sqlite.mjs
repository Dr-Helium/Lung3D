import {limit} from './library.mjs'
import {createClient} from '@libsql/client/web'
import {createCipheriv,createDecipheriv,createHash,randomBytes} from 'node:crypto'

export function connectCatalog(env){
  const {TURSO_DATABASE_URL:url,TURSO_AUTH_TOKEN:authToken,LUNG_CATALOG_KEY:key}=env
  if(!/^libsql:\/\//.test(url)||!authToken)throw Error('Missing Turso configuration')
  return catalog(createClient({url,authToken}),key)
}

const digest=token=>token?createHash('sha256').update(token).digest('hex'):null
const loginTable=`CREATE TABLE IF NOT EXISTS lung_login(
  singleton INTEGER PRIMARY KEY CHECK(singleton=1),until_ms INTEGER NOT NULL,
  attempts INTEGER NOT NULL,window_id TEXT NOT NULL)`
const schema=[loginTable,
  `CREATE TABLE lung_catalog(singleton INTEGER PRIMARY KEY CHECK(singleton=1),revision INTEGER NOT NULL,checked INTEGER NOT NULL,extra INTEGER NOT NULL,key_id TEXT NOT NULL,quota INTEGER NOT NULL DEFAULT ${limit})`,
  'CREATE TABLE lung_models(id TEXT PRIMARY KEY NOT NULL,size INTEGER NOT NULL CHECK(size>0),token_hash TEXT UNIQUE,payload TEXT NOT NULL)'
]
export function catalog(client,key){
  if(!/^[0-9a-f]{64}$/.test(key))throw Error('Invalid LUNG_CATALOG_KEY')
  const secret=Buffer.from(key,'hex')
  // Keep names and reusable links out of plaintext database exports.
  function encode({id,size,...data}){
    const iv=randomBytes(12)
    const cipher=createCipheriv('aes-256-gcm',secret,iv)
    cipher.setAAD(Buffer.from(id+':'+size))
    const body=Buffer.concat([cipher.update(JSON.stringify(data)),cipher.final()])
    return [id,size,digest(data.token),Buffer.concat([iv,cipher.getAuthTag(),body]).toString('base64')]
  }
  function decode({id,size,payload}){
    const bytes=Buffer.from(payload,'base64')
    const cipher=createDecipheriv('aes-256-gcm',secret,bytes.subarray(0,12))
    cipher.setAAD(Buffer.from(id+':'+size))
    cipher.setAuthTag(bytes.subarray(12,28))
    return {id,size,...JSON.parse(Buffer.concat([cipher.update(bytes.subarray(28)),cipher.final()]))}
  }
  const keyId=digest(secret)
  const list=[
    {sql:'SELECT revision,checked,extra,quota FROM lung_catalog WHERE singleton=1 AND key_id=?',args:[keyId]},
    'SELECT id,size,payload FROM lung_models ORDER BY rowid'
  ]
  function snapshot([meta,models]){
    if(!meta.rows.length)throw Error('Missing catalog')
    return {version:1,...meta.rows[0],items:models.rows.map(decode)}
  }
  return {
    async init(){
      const {rows}=await client.execute("SELECT name FROM sqlite_master WHERE name IN ('lung_catalog','lung_models')")
      if(!rows.length){
        await client.batch([...schema,
          {sql:'INSERT INTO lung_catalog(singleton,revision,checked,extra,key_id) VALUES(1,0,0,0,?)',args:[keyId]}
        ],'write')
        return
      }
      // Do not recreate missing tables or silently reset an existing catalog.
      const meta=await client.execute({sql:'SELECT 1 FROM lung_catalog WHERE singleton=1 AND key_id=?',args:[keyId]})
      if(rows.length!==2||meta.rows.length!==1)throw Error('SQLite 目录不完整或密钥不匹配')
      const columns=await client.execute('PRAGMA table_info(lung_catalog)')
      if(!columns.rows.some(column=>column.name==='quota')){
        await client.execute(`ALTER TABLE lung_catalog ADD COLUMN quota INTEGER NOT NULL DEFAULT ${limit}`)
      }
      await client.execute(loginTable)
    },
    async loginAttempt(now,duration,limit){
      // Serialize the check and increment. Rejected attempts never extend the window.
      const result=await client.execute({
        sql:`INSERT INTO lung_login VALUES(1,?,1,hex(randomblob(16)))
          ON CONFLICT(singleton) DO UPDATE SET
            attempts=CASE WHEN until_ms<=? THEN 1 ELSE attempts+1 END,
            window_id=CASE WHEN until_ms<=? THEN excluded.window_id ELSE window_id END,
            until_ms=CASE WHEN until_ms<=? THEN excluded.until_ms ELSE until_ms END
          WHERE until_ms<=? OR attempts<?
          RETURNING window_id`,
        args:[now+duration,now,now,now,now,limit]
      })
      return result.rows[0]?.window_id
    },
    async clearLogin(windowId){
      await client.execute({sql:'DELETE FROM lung_login WHERE window_id=?',args:[windowId]})
    },
    async testLogin(){
      await client.execute('SELECT attempts,until_ms,window_id FROM lung_login LIMIT 0')
    },
    async byId(id){
      const {rows}=await client.execute({sql:'SELECT id,size,payload FROM lung_models WHERE id=?',args:[id]})
      return rows.length?decode(rows[0]):null
    },
    async find(token){
      const {rows}=await client.execute({sql:'SELECT id,size,payload FROM lung_models WHERE token_hash=?',args:[digest(token)]})
      const row=rows.length?decode(rows[0]):null
      return row?.token===token?row:null
    },
    async load(){
      return snapshot(await client.batch(list,'read'))
    },
    async reserve(row){
      // Include pending uploads and deletion holds. Check and insert under one write lock.
      const [insert,,...result]=await client.batch([
        {sql:`INSERT INTO lung_models SELECT ?,?,?,? FROM lung_catalog
          WHERE key_id=? AND extra+(SELECT coalesce(sum(size),0) FROM lung_models)<=quota-?`,
          args:[...encode(row),keyId,row.size]},
        'UPDATE lung_catalog SET revision=revision+1 WHERE changes()=1',
        ...list
      ],'write')
      const db=snapshot(result)
      return insert.rowsAffected?db:null
    },
    async commit(before,db){
      // A write batch is atomic. Guard every mutation with the same revision,
      // then advance it last. A stale writer changes no rows and retries.
      const guard='EXISTS(SELECT 1 FROM lung_catalog WHERE revision=?)'
      const old=new Map(before.items.map(row=>[row.id,row]))
      const ops=[]
      for(const row of db.items){
        if(JSON.stringify(old.get(row.id))!==JSON.stringify(row)){
          ops.push({sql:'INSERT INTO lung_models SELECT ?,?,?,? WHERE '+guard+
            ' ON CONFLICT(id) DO UPDATE SET size=excluded.size,token_hash=excluded.token_hash,payload=excluded.payload',
            args:[...encode(row),before.revision]})
        }
        old.delete(row.id)
      }
      for(const id of old.keys())ops.push({sql:'DELETE FROM lung_models WHERE id=? AND '+guard,args:[id,before.revision]})
      ops.push({sql:'UPDATE lung_catalog SET revision=revision+1,checked=?,extra=?,quota=? WHERE revision=?',
        args:[db.checked,db.extra,db.quota,before.revision]})
      const result=await client.batch(ops,'write')
      return result.at(-1).rowsAffected===1
    }
  }
}
