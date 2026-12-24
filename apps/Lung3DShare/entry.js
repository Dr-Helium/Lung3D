// Mount only the selected page. A shared link never starts an admin session check.
window.addEventListener('hashchange',()=>location.reload())
const viewer=location.hash.length>1
const page=document.getElementById(viewer?'viewerPage':'adminPage')
document.body.replaceChildren(page.content)
if(viewer)import('./view.js')
else import('./admin.js')
