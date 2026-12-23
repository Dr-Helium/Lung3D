// Swift calls the three named callbacks directly. WebView2 uses structured messages:
// {event: 'opening' | 'saving'} or a worker response object.
export function connectDesktop(host, {receive, opening, saving}) {
  const desktop = host.webkit?.messageHandlers?.desktop
  if (desktop) {
    Object.assign(host, {receive, opening, saving})
    return (op, args) => desktop.postMessage({...args, op})
  }
  const webview = host.chrome?.webview
  if (webview) {
    webview.addEventListener('message', ({data}) => {
      if (data.event === 'opening') return opening()
      if (data.event === 'saving') return saving()
      return receive(data)
    })
    return (op, args) => webview.postMessage({...args, op})
  }
  throw new Error('需要在 Lung3D 桌面应用中打开工作区')
}
