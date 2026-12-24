export async function request(op,args={}){
  const res=await fetch('/api/lung',{method:'POST',headers:{'Content-Type':'application/json','X-Lung':'1'},body:JSON.stringify({op,...args})})
  const result=await res.json()
  if(!res.ok)throw Object.assign(Error(result.error||'操作失败'),{status:res.status})
  return result
}
