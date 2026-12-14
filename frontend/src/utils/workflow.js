/* 教师备课链路上下文：课程 / 大纲 / PPT / 习题 在一次备课流程中跨页面继承。
   只存 localStorage，不入后端契约，故对接口完全向下兼容。 */
const KEY = 'zg_wf_ctx'

export const WF_STEPS = [
  { key: 'prepare', name: '备课 / 解析', path: '/teacher/prepare' },
  { key: 'ppt', name: '课件', path: '' },
  { key: 'lecture', name: '讲稿 · 视频', path: '/teacher/lecture' },
  { key: 'review', name: '内容审查', path: '/teacher/review' },
  { key: 'quiz', name: '习题生成', path: '/teacher/quiz' }
]

export function loadCtx() {
  try { return JSON.parse(localStorage.getItem(KEY) || 'null') || {} } catch { return {} }
}

/* patch 中的空值不覆盖已有值（避免页面初始化时的 0/'' 冲掉上下文） */
export function saveCtx(patch = {}) {
  const next = { ...loadCtx() }
  Object.keys(patch).forEach(k => {
    const v = patch[k]
    if (v !== undefined && v !== null && v !== '' && v !== 0) next[k] = v
  })
  try { localStorage.setItem(KEY, JSON.stringify(next)) } catch { /* 隐私模式忽略 */ }
  return next
}

export function clearCtx() {
  try { localStorage.removeItem(KEY) } catch { /* ignore */ }
}

/* 生成跳转 query（只带非空项，保持 URL 干净） */
export function ctxQuery(ctx = {}) {
  const q = {}
  if (ctx.subject) q.subject = ctx.subject
  if (ctx.outline) q.outline = String(ctx.outline)
  if (ctx.ppt) q.ppt = String(ctx.ppt)
  if (ctx.quiz) q.quiz = String(ctx.quiz)
  return q
}
