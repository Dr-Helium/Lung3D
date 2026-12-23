import * as T from 'three'
import {triTable} from 'three/examples/jsm/objects/MarchingCubes.js'
import {mergeVertices} from 'three/examples/jsm/utils/BufferGeometryUtils.js'
const corners=[[0,0,0],[1,0,0],[1,1,0],[0,1,0],[0,0,1],[1,0,1],[1,1,1],[0,1,1]]
const edges=[[0,1],[1,2],[2,3],[3,0],[4,5],[5,6],[6,7],[7,4],[0,4],[1,5],[2,6],[3,7]]
export function surface(runs,[dx,dy,dz]){
 let x=Infinity,y=Infinity,k=Infinity,X=0,Y=0,K=0
 for(const [z,j,start,end] of runs){
  x=Math.min(x,start);X=Math.max(X,end);y=Math.min(y,j);Y=Math.max(Y,j);k=Math.min(k,z);K=Math.max(K,z)
 }
 x--;y--;k--
 const w=Math.max(X-x,Y-y)+2,d=K-k+2
 if(w*w*d>16000000)throw Error('结节范围过大')
 const mask=new Uint8Array(w*w*d)
 for(const [z,j,start,end] of runs){
  const row=((z-k)*w+j-y)*w-x
  mask.fill(1,row+start,row+end+1)
 }
 const wh=w*w,verts=[],q=corners.map(([i,j,l])=>i+j*w+l*wh)
 for(let z=0;z<d-1;z++)for(let j=0;j<w-1;j++)for(let i=0;i<w-1;i++){
 const t=z*wh+j*w+i
 let code=0
 for(let n=0;n<8;n++)code|=mask[t+q[n]]<<n
 if(!code||code===255)continue
 for(let b=code*16;triTable[b]!==-1;b++){
 const [u,v]=edges[triTable[b]],m=corners[u],n=corners[v]
 verts.push((x+i+(m[0]+n[0])*.5)*dx,(k+z+(m[2]+n[2])*.5)*dz,-(y+j+(m[1]+n[1])*.5)*dy)
 }}
 if(!verts.length)throw Error('未形成连续轮廓，请重新选点。')
 let geo=new T.BufferGeometry();geo.setAttribute('position',new T.Float32BufferAttribute(verts,3))
 geo=mergeVertices(geo);const v=geo.attributes.position.array,idx=geo.index.array
 for(let pass=0;pass<3;pass++){
 let b=new Float32Array(v.length),num=new Uint16Array(v.length/3)
 for(let t=0;t<idx.length;t++){
 let i=idx[t],j=idx[t%3===2?t-2:t+1];num[i]++
 for(let a=0;a<3;a++)b[3*i+a]+=v[3*j+a]
 }
 for(let i=0;i<v.length;i++)v[i]=v[i]*.55+.45*b[i]/num[Math.floor(i/3)]
 }
 geo.scale(.001,.001,.001);geo.computeVertexNormals();return geo
}
