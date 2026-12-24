// Use the catalog size when the storage response doesn't expose Content-Length.
export function downloadBlob({url,size},progress){
  return new Promise((resolve,reject)=>{
    const xhr=new XMLHttpRequest()
    xhr.open('GET',url)
    xhr.responseType='blob'
    xhr.onprogress=e=>progress(e.loaded,e.lengthComputable?e.total:size)
    xhr.onerror=xhr.onabort=xhr.ontimeout=()=>reject(Error('下载中断，请重试'))
    xhr.onload=()=>{
      if(xhr.status!==200||!xhr.response.size||(size&&xhr.response.size!==size)){
        reject(Error('下载失败或文件不完整，请重试'))
        return
      }
      resolve(xhr.response)
    }
    progress(0,size)
    xhr.send()
  })
}
