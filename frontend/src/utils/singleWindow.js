// 全站统一窗口策略：整个站点（含多标签页）最多只保留一个辅助窗口。
// 实现两层保护：
//   1) 同标签页内用 auxWin 句柄复用；
//   2) 跨标签页用 BroadcastChannel 询问已有辅助窗口，由它接管跳转，避免再开一个；
//   3) 辅助窗口启动时再做一次 hello/去重，极端并发下后开的窗口自动让位关闭。
const AUX_NAME = 'zg_aux_window'
const CHANNEL = 'zg_aux_singleton'
let auxWin = null

const canBC = () => typeof BroadcastChannel !== 'undefined'

// 仅辅助窗口调用：监听其他标签页的“打开预览”请求，由本窗口接管跳转
export function installAuxWindowGuard() {
  if (!canBC() || window.name !== AUX_NAME) return
  const myTs = Date.now() + Math.random()
  const bc = new BroadcastChannel(CHANNEL)
  let closing = false

  bc.onmessage = (e) => {
    const m = e.data || {}
    if (m.type === 'zg-open-aux' && m.url) {
      // 已有辅助窗口：自己跳转并聚焦，通知请求方不用再开窗
      if (m.url !== window.location.href) window.location.href = m.url
      window.focus()
      bc.postMessage({ type: 'zg-aux-taken', id: m.id })
    } else if (m.type === 'zg-aux-hello') {
      if (m.ts > myTs) {
        // 对方更新（刚开的重复窗口）：本窗口存活，接管对方要打开的地址
        if (m.url && m.url !== window.location.href) window.location.href = m.url
        window.focus()
      } else if (!closing) {
        // 本窗口是后开的重复窗口：让位并关闭自己
        closing = true
        setTimeout(() => { bc.close(); window.close() }, 120)
      }
    }
  }
  // 宣告自身存在：若已有旧辅助窗口，它会接管当前地址并让本窗口关闭
  bc.postMessage({ type: 'zg-aux-hello', ts: myTs, url: window.location.href })
}

// 打开/复用唯一辅助窗口：已有窗口时直接改地址并聚焦，不再新建
export function openSingleWindow(url) {
  if (auxWin && !auxWin.closed) {
    auxWin.location.href = url
    auxWin.focus()
    return auxWin
  }
  if (!canBC()) {
    auxWin = window.open(url, AUX_NAME)
    if (auxWin) auxWin.focus()
    return auxWin
  }
  // 先询问是否已有辅助窗口（可能由其他标签页或刷新前打开），有则让它接管
  const id = `${Date.now()}_${Math.random().toString(36).slice(2)}`
  const bc = new BroadcastChannel(CHANNEL)
  let taken = false
  bc.onmessage = (e) => {
    if (e.data?.type === 'zg-aux-taken' && e.data.id === id) {
      taken = true
      bc.close()
    }
  }
  bc.postMessage({ type: 'zg-open-aux', url, id })
  // 稍等应答：没有辅助窗口时才真正新建（仍在浏览器用户手势有效期内）
  setTimeout(() => {
    if (taken) return
    bc.close()
    auxWin = window.open(url, AUX_NAME)
    if (auxWin) auxWin.focus()
  }, 120)
  return null
}

// 下载文件：使用临时 a 标签直接下载，不打开任何窗口
export function downloadUrl(url) {
  const a = document.createElement('a')
  a.href = url
  a.download = ''
  a.rel = 'noopener'
  a.style.display = 'none'
  document.body.appendChild(a)
  a.click()
  a.remove()
}
