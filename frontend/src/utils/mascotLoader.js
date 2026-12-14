/* 吉祥物脚本按需加载：three.min.js + mascot.js（3D 网格版）都在 public/ 下（构建后落在 dist 根）。
   - 默认加载 3D 版：mascot.js + mascot3d/{role}.bin|json|_{front,side,back}.webp
   - 浏览器不支持 WebGL（或 3D 脚本/模型加载失败）时，自动回退到 mascot2d.js（三视图精灵版）
   只加载一次，多个组件共用同一个 Promise；role 只影响「先预热哪个角色的模型」。 */
const BASE = import.meta.env.BASE_URL

let loading = null

function loadScript(src) {
  return new Promise((resolve, reject) => {
    const el = document.createElement('script')
    el.src = src
    el.onload = () => resolve()
    el.onerror = () => reject(new Error(`脚本加载失败：${src}`))
    document.head.appendChild(el)
  })
}

function hasWebGL() {
  try {
    const cv = document.createElement('canvas')
    return !!(cv.getContext('webgl') || cv.getContext('experimental-webgl'))
  } catch (e) { return false }
}

export function ensureMascot(role) {
  if (window.Mascot) return Promise.resolve(window.Mascot)
  if (loading) return loading
  loading = (async () => {
    if (!window.THREE) await loadScript(`${BASE}three.min.js`)
    if (hasWebGL()) {
      try {
        await loadScript(`${BASE}mascot.js`)
        if (window.Mascot) {
          const r = window.Mascot.ROLES[role] ? role : 'student'
          await window.Mascot.prepare(r)          // 模型或贴图拉不起来就抛错 → 回退 2D
          return window.Mascot
        }
      } catch (err) {
        console.warn('[吉祥物] 3D 版加载失败，回退 2D 版：', err)
      }
    }
    await loadScript(`${BASE}mascot2d.js`)
    return window.Mascot
  })().catch((err) => { loading = null; throw err })
  return loading
}

export default ensureMascot
