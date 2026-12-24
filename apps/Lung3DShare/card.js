import qrcode from 'qrcode-generator'

export function makeCard(url,logo,name,description){
  const qr=qrcode(0,'M')
  qr.addData(url)
  qr.make()
  const canvas=document.createElement('canvas')
  canvas.width=1080
  canvas.height=540
  const ctx=canvas.getContext('2d')
  ctx.fillStyle='#fff'
  ctx.fillRect(0,0,1080,540)
  ctx.fillStyle='#192e40'
  const suffix=' · Lung3DShare'
  let size=54
  ctx.font='bold '+size+'px sans-serif'
  while(size>40&&ctx.measureText(name+suffix).width>590){
    size-=2
    ctx.font='bold '+size+'px sans-serif'
  }
  if(ctx.measureText(name+suffix).width<=590){
    ctx.fillText(name+suffix,54,139)
  }else{
    const chars=Array.from(name)
    while(chars.length&&ctx.measureText(chars.join('')+'…').width>590)chars.pop()
    ctx.fillText(chars.join('')+(chars.join('')===name?'':'…'),54,90)
    ctx.fillText(suffix.trim(),54,147)
  }
  ctx.fillStyle='#536a7b'
  ctx.font='40px sans-serif'
  ctx.fillText(description,54,228)
  ctx.fillStyle='#006e68'
  ctx.fillText('微信扫一扫或长按识别',54,334)
  const count=qr.getModuleCount()
  const step=Math.floor(420/(count+8))
  const offset=Math.floor((420-count*step)/2)
  ctx.fillStyle='#101c28'
  for(let y=0;y<count;y++)for(let x=0;x<count;x++){
    if(qr.isDark(y,x))ctx.fillRect(650+offset+x*step,offset+y*step,step,step)
  }
  ctx.fillStyle='#dfe7ec'
  ctx.fillRect(54,420,972,3)
  if(logo.naturalWidth)ctx.drawImage(logo,54,448,64,64)
  ctx.fillStyle='#536a7b'
  ctx.font='bold 40px sans-serif'
  ctx.fillText('Lung3DShare',logo.naturalWidth?138:54,495)
  return canvas
}
