<template>
  <!-- 原创品牌标志「知识棱锥」：三节点知识网络 + 中心播放枢纽，寓意"知识网络 → 讲解演绎"闭环 -->
  <svg :width="size" :height="size" viewBox="0 0 48 48" fill="none" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="智构知演">
    <defs>
      <linearGradient :id="`zg-bg-${uid}`" x1="6" y1="4" x2="42" y2="44" gradientUnits="userSpaceOnUse">
        <stop stop-color="#6d7cff" />
        <stop offset=".55" stop-color="#4f46e5" />
        <stop offset="1" stop-color="#3b2ea8" />
      </linearGradient>
      <linearGradient :id="`zg-shine-${uid}`" x1="10" y1="6" x2="26" y2="24" gradientUnits="userSpaceOnUse">
        <stop stop-color="#ffffff" stop-opacity=".38" />
        <stop offset="1" stop-color="#ffffff" stop-opacity="0" />
      </linearGradient>
    </defs>

    <!-- 圆角方底 -->
    <rect x="1.5" y="1.5" width="45" height="45" rx="13" :fill="`url(#zg-bg-${uid})`" />
    <rect x="1.5" y="1.5" width="45" height="45" rx="13" :fill="`url(#zg-shine-${uid})`" />
    <rect x="2.75" y="2.75" width="42.5" height="42.5" rx="11.75" stroke="#ffffff" stroke-opacity=".16" stroke-width="1.5" />

    <!-- 知识网络连线（三角棱锥骨架） -->
    <g stroke="#ffffff" stroke-opacity=".85" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
      <path d="M24 12 L34.5 31" />
      <path d="M24 12 L13.5 31" />
      <path d="M13.5 31 L34.5 31" stroke-opacity=".55" />
      <path d="M24 12 L24 25.5" stroke-opacity=".5" />
      <path d="M13.5 31 L24 25.5" stroke-opacity=".5" />
      <path d="M34.5 31 L24 25.5" stroke-opacity=".5" />
    </g>

    <!-- 三顶点节点 -->
    <g fill="#ffffff">
      <circle cx="24" cy="12" r="3.1" />
      <circle cx="13.5" cy="31" r="2.7" />
      <circle cx="34.5" cy="31" r="2.7" />
    </g>

    <!-- 中心枢纽：播放三角（演绎） -->
    <path d="M20.9 22.3 L28.4 25.9 L20.9 29.5 Z" fill="#ffffff" />
  </svg>
</template>

<script setup>
let seq = 0
const props = defineProps({ size: { type: [Number, String], default: 38 } })
const uid = ++seq
</script>
