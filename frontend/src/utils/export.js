/* 成果导出直链：JWT 走 query（后端 get_current_user 同时支持 Authorization 与 ?token=） */
export function exportUrl(path) {
  const token = localStorage.getItem('zg_token') || ''
  const sep = path.includes('?') ? '&' : '?'
  return `${path}${sep}token=${encodeURIComponent(token)}`
}

export function openExport(path) {
  window.open(exportUrl(path), '_blank')
}
