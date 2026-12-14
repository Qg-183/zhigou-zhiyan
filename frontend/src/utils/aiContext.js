/* 全局 AI 助手业务上下文：各页面把"用户当前在看的对象"写进来，
   提问时随请求上送（后端仅作理解用，不回显）。
   path 用于避免上一个页面残留的上下文串味。 */
import { reactive } from 'vue'

export const aiContext = reactive({ path: '', title: '', detail: '' })

export function setAiContext(patch = {}) {
  Object.assign(aiContext, patch)
}
