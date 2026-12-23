// Full trees and their independently meshed paths share one layer control.
// An absent path must never substitute the full tree or a spatial crop.
export function tubeVariants(group,lobar,id){
 const full=group.getObjectByName(id)
 if(!full?.geometry)return []
 const variants=[full]
 for(let i=1;i<=5;i++){
  const key='Lobe'+i
  const mesh=lobar?.getObjectByName(id+'_'+key)
  if(!mesh?.geometry)continue
  mesh.userData.lobe=key
  variants.push(mesh)
 }
 return variants
}
