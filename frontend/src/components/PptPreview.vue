<template>
  <!-- PPT 预览组件：把页面数据渲染成16:9卡片（前端侧预览，后端python-pptx出真实文件） -->
  <div class="ppt">
    <div v-if="pages.length" class="slide" :class="'layout-' + cur.layout">
      <div v-if="cur.layout === 'cover'" class="cover">
        <h1>{{ cur.title }}</h1>
        <p class="sub">{{ subjectName }} · 智构知演自动生成</p>
      </div>
      <template v-else>
        <div class="bar"><span>{{ cur.title }}</span></div>
        <Katex v-if="cur.formula" :tex="cur.formula" />
        <ul class="blist">
          <li v-for="(b, i) in cur.bullets" :key="i">{{ b }}</li>
        </ul>
        <div v-if="cur.image_suggestion" class="imgtip"><ZgIcon name="image" /> 配图建议：{{ cur.image_suggestion }}</div>
      </template>
      <div class="pager">{{ pageNo }} / {{ pages.length }}</div>
    </div>
    <el-empty v-else description="暂无页面" :image-size="60" />

    <div v-if="pages.length" class="ctrl">
      <el-button-group size="small">
        <el-button @click="go(-1)">◀ 上一页</el-button>
        <el-button @click="go(1)">下一页 ▶</el-button>
      </el-button-group>
      <span class="dots">
        <i v-for="(p, i) in pages" :key="i" :class="{ on: i === idx }" @click="idx = i"></i>
      </span>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, watch } from 'vue'
import Katex from'./Katex.vue'
import ZgIcon from '@/components/ZgIcon.vue'

const props = defineProps({
  pages: { type: Array, default: () => [] },
  subject: { type: String, default:'计算机' },
  start: { type: Number, default: 1 }
})
const idx = ref(Math.min(props.start, props.pages.length) - 1)
watch(() => props.start, v => { idx.value = v - 1 })
const cur = computed(() => props.pages[idx.value] || {})
const pageNo = computed(() => idx.value + 1)
const subjectName = computed(() => ({ cs:'计算机', math:'数学', physics:'物理', chemistry:'化学' }[props.subject] || props.subject))
function go(d) { idx.value = Math.max(0, Math.min(props.pages.length - 1, idx.value + d)) }
</script>

<style scoped lang="scss">
.slide {
  width: 100%; aspect-ratio: 16/9; background: #fff; border: 1px solid var(--zg-border);
  border-radius: 8px; position: relative; padding: 26px 34px; overflow: hidden;
}
.cover { height: 100%; display: flex; flex-direction: column; justify-content: center; align-items: center;
  background: linear-gradient(145deg, #16307a, #2b4fa8); color: #fff; border-radius: 6px; margin: -14px -22px; padding: 20px;
  h1 { font-size: 30px; margin: 0; } .sub { opacity: .8; margin-top: 12px; } }
.bar { border-bottom: 3px solid var(--zg-primary-light); padding-bottom: 8px; margin-bottom: 12px;
  span { font-size: 20px; font-weight: 700; color: var(--zg-primary); } }
.blist { margin: 0; padding-left: 18px; li { font-size: 15px; line-height: 2; color: #33415c; } }
.imgtip { position: absolute; bottom: 30px; right: 26px; font-size: 14px; color: #94a3b8;
  border: 1px dashed #cbd5e1; padding: 4px 8px; border-radius: 6px; }
.pager { position: absolute; bottom: 8px; left: 20px; font-size: 14px; color: #94a3b8; }
.ctrl { margin-top: 12px; display: flex; align-items: center; gap: 14px; }
.dots i { display: inline-block; width: 10px; height: 10px; border-radius: 50%; background: #cbd5e1; margin-right: 5px; cursor: pointer; }
.dots i.on { background: var(--zg-primary-light); }
</style>
