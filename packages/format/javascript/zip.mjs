// Lung3D v1 uses single-disk ZIP32. Index only the directory so CT remains on disk.
export const maxArchiveBytes=500_000_000
const crcTable = Uint32Array.from({length:256}, (_, n) => {
  for(let bit=0; bit<8; bit++) n = (n>>>1) ^ ((n&1) ? 0xedb88320 : 0)
  return n
})

function check(ok) {
  if(!ok) throw Error('模型包损坏或 ZIP 格式不受支持')
}

export async function indexZip(file) {
  if(file.size>maxArchiveBytes) throw Error('模型包过大，最多 500 MB')
  const view = async (start,length) => {
    check(start>=0 && start+length<=file.size)
    return new DataView(await file.slice(start,start+length).arrayBuffer())
  }
  const tailSize=Math.min(file.size,65557)
  const tail=await view(file.size-tailSize,tailSize)
  let end=tailSize-22
  while(end>=0 && (tail.getUint32(end,true)!==0x06054b50 || end+22+tail.getUint16(end+20,true)!==tailSize)) end--
  check(end>=0 && tail.getUint32(end+4,true)===0)
  const count=tail.getUint16(end+10,true)
  const length=tail.getUint32(end+12,true), offset=tail.getUint32(end+16,true)
  check(count===tail.getUint16(end+8,true) && length<=8_000_000 && offset+length===file.size-tailSize+end)
  const dir=await view(offset,length), entries=new Map()
  const decoder=new TextDecoder('utf-8',{fatal:true})
  let pos=0,total=0
  for(let i=0;i<count;i++){
    check(pos+46<=length && dir.getUint32(pos,true)===0x02014b50)
    const method=dir.getUint16(pos+10,true), crc=dir.getUint32(pos+16,true)
    const packed=dir.getUint32(pos+20,true), size=dir.getUint32(pos+24,true)
    const n=dir.getUint16(pos+28,true), start=dir.getUint32(pos+42,true)
    check(!(dir.getUint16(pos+8,true)&1) && (method===0 || method===8) && pos+46+n<=length)
    const name=decoder.decode(new Uint8Array(dir.buffer,pos+46,n))
    check(!entries.has(name) && start+30+packed<=offset)
    total+=size
    if(total>700_000_000) throw Error('模型包解压后过大')
    entries.set(name,{method,crc,packed,size,start})
    pos+=46+n+dir.getUint16(pos+30,true)+dir.getUint16(pos+32,true)
  }
  check(pos===length)

  async function read(name,limit=700_000_000) {
    if(!entries.has(name)) throw Error('模型包缺少 '+name)
    const {method,crc,packed,size,start}=entries.get(name)
    check(size<=limit)
    const header=await view(start,30)
    check(header.getUint32(0,true)===0x04034b50 && header.getUint16(8,true)===method)
    const n=header.getUint16(26,true), data=start+30+n+header.getUint16(28,true)
    check(data+packed<=offset && decoder.decode((await view(start+30,n)).buffer)===name)
    let stream=file.slice(data,data+packed).stream()
    if(method===8) stream=stream.pipeThrough(new DecompressionStream('deflate-raw'))
    const reader=stream.getReader(), bytes=new Uint8Array(size)
    let used=0,sum=-1
    try {
      while(true){
        const {value,done}=await reader.read()
        if(done) break
        check(used+value.length<=size)
        bytes.set(value,used)
        used+=value.length
        for(let i=0;i<value.length;i++) sum=(sum>>>8)^crcTable[(sum^value[i])&255]
      }
    } finally { await reader.cancel() }
    check(used===size && (~sum>>>0)===crc)
    return bytes.buffer
  }
  return {has:name=>entries.has(name),read}
}
