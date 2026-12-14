<template>
  <!-- KaTeX 实时渲染：tex=单个公式；text=多行文本（$...$ 行内公式，供手写精校预览） -->
  <div class="katex-block" v-html="html"></div>
</template>

<script setup>
import { computed } from 'vue'
import katex from 'katex'

const props = defineProps({
  tex: { type: String, default: '' },
  text: { type: String, default: '' }
})

const esc = s => String(s || '')
  .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')

function renderText(raw) {
  return String(raw || '').split('\n').map(line => {
    let out = '', last = 0
    const re = /\$([^$\n]+)\$/g
    let m
    while ((m = re.exec(line))) {
      out += esc(line.slice(last, m.index))
      try {
        out += katex.renderToString(m[1], { throwOnError: false, displayMode: false })
      } catch { out += esc(m[0]) }
      last = m.index + m[0].length
    }
    out += esc(line.slice(last))
    return out || '&nbsp;'
  }).join('<br/>')
}

const html = computed(() => {
  if (props.text) return renderText(props.text)
  try {
    return katex.renderToString(props.tex, { throwOnError: false, displayMode: true })
  } catch { return esc(props.tex) }
})
</script>
