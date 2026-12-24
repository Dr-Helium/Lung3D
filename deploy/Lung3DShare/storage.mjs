import {kodo} from './qiniu.mjs'
import {S3Client,GetObjectCommand,PutObjectCommand,HeadObjectCommand,DeleteObjectCommand,ListObjectsV2Command} from '@aws-sdk/client-s3'
import {getSignedUrl} from '@aws-sdk/s3-request-presigner'

export const conflict=e=>[409,412].includes(e.$metadata?.httpStatusCode)
export function storage(env=process.env,readOnly=false){
  const provider=env.STORAGE_PROVIDER||'r2'
  if(!['qiniu','r2'].includes(provider))throw Error('Unknown storage provider')
  const qiniu=provider==='qiniu'
  const prefix=provider.toUpperCase()+(readOnly?'_READ_':'_WRITE_')
  const Bucket=qiniu?env.QINIU_BUCKET:env.R2_BUCKET
  const accessKeyId=env[prefix+'KEY'],secretAccessKey=env[prefix+'SECRET']
  const credentials={accessKeyId,secretAccessKey}
  if(!Bucket||!accessKeyId||!secretAccessKey)throw Error('Missing storage configuration')
  if(qiniu){
    if(env.QINIU_REGION!=='cn-east-1'||!(/^[a-z0-9-]{3,63}$/.test(Bucket)))throw Error('Expected Kodo Zhejiang bucket')
  }else if(!(/^[a-f0-9]{32}$/i.test(env.R2_ACCOUNT||'')))throw Error('R2 config')
  const s3=new S3Client({
    region:qiniu?'cn-east-1':'auto',
    endpoint:qiniu?'https://s3.cn-east-1.qiniucs.com':'https://'+env.R2_ACCOUNT+'.r2.cloudflarestorage.com',
    forcePathStyle:!qiniu,credentials,maxAttempts:qiniu?1:3,
    requestChecksumCalculation:'WHEN_REQUIRED',responseChecksumValidation:'WHEN_REQUIRED'
  })
  const base={provider,
    async read(Key){
      try{
        const r=await s3.send(new GetObjectCommand({Bucket,Key}))
        return {value:JSON.parse(await r.Body.transformToString()),etag:r.ETag}
      }catch(e){if(e.name==='NoSuchKey'||e.$metadata?.httpStatusCode===404)return null;throw e}
    },
    async write(Key,value,etag){
      return s3.send(new PutObjectCommand({Bucket,Key,Body:JSON.stringify(value),
        ...(etag?{IfMatch:etag}:{IfNoneMatch:'*'})}))
    },
    async inventory(){
      const items=new Map()
      let token
      do{
        const r=await s3.send(new ListObjectsV2Command({Bucket,ContinuationToken:token}))
        for(const item of r.Contents||[])items.set(item.Key,item.Size)
        token=r.NextContinuationToken
        if(r.IsTruncated&&!token)throw Error('Incomplete listing')
      }while(token)
      return items
    },
    async size(Key){
      const r=await s3.send(new HeadObjectCommand({Bucket,Key}))
      return r.ContentLength
    },
    remove:Key=>s3.send(new DeleteObjectCommand({Bucket,Key})),
    download:Key=>getSignedUrl(s3,new GetObjectCommand({Bucket,Key}),{expiresIn:300}),
    async upload(Key,ContentLength){
      const url=await getSignedUrl(s3,new PutObjectCommand({Bucket,Key,ContentLength,IfNoneMatch:'*'}),
        {expiresIn:600,signableHeaders:new Set(['content-length','if-none-match'])})
      const signed=new URL(url).searchParams.get('X-Amz-SignedHeaders').split(';')
      if(!signed.includes('content-length')||!signed.includes('if-none-match'))throw Error('Unsigned constraint')
      return url
    }
  }
  if(!qiniu)return base
  base.replace=(Key,value)=>s3.send(new PutObjectCommand({Bucket,Key,Body:JSON.stringify(value)}))
  return kodo(base,Bucket,credentials,readOnly)
}
