<template>
  <!-- 原创手绘矢量图标集（智构知演设计规范）：1.8px 圆角描边、currentColor 随主题 -->
  <svg class="zi" :width="sz" :height="sz" viewBox="0 0 24 24" fill="none"
       stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"
       aria-hidden="true"><g v-html="paths"/></svg>
</template>

<script setup>
const props = defineProps({
  name: { type: String, required: true },
  size: { type: String, default: '1.15em' }
})
const sz = props.size

const ICONS = {
  // —— 内容生产 ——
  video:   '<rect x="2.5" y="7" width="13.5" height="10.5" rx="2.5"/><path d="M16 11.2l5.2-3.1v8l-5.2-3.1"/>',
  film:    '<rect x="3" y="5" width="18" height="14" rx="2.5"/><path d="M7.8 5v14M16.2 5v14" stroke-opacity=".55"/><path d="M3 9.5h4.8M3 14.5h4.8M16.2 9.5H21M16.2 14.5H21" stroke-opacity=".55"/>',
  tv:      '<rect x="3" y="6.5" width="18" height="12.5" rx="2.5"/><path d="M8.5 3 12 6.5 15.5 3"/>',
  play:    '<rect x="3" y="5" width="18" height="14" rx="3"/><path d="M10.4 9.2v5.6l4.8-2.8z" fill="currentColor" stroke="none"/>',
  mind:    '<circle cx="12" cy="4.8" r="2"/><circle cx="5" cy="12" r="2"/><circle cx="19" cy="12" r="2"/><circle cx="12" cy="19.5" r="2"/><path d="M10.6 6.3 6.4 10.5M13.4 6.3l4.2 4.2M6.4 13.5l4.2 4.2M17.6 13.5l-4.2 4.2M7 12h10"/>',
  edit:    '<path d="M4.5 19.5l.9-3.6L16.7 5a2.15 2.15 0 0 1 3 3L8.4 18.9l-3.9.6z"/><path d="M14.5 7.2l2.6 2.6"/>',
  write:   '<path d="M4.5 19.5l.9-3.6L16.7 5a2.15 2.15 0 0 1 3 3L8.4 18.9l-3.9.6z"/><path d="M4 22h9" stroke-opacity=".8"/>',
  camera:  '<path d="M4.5 8h3.2l1.8-2.8h5L16.3 8h3.2A1.5 1.5 0 0 1 21 9.5v9a1.5 1.5 0 0 1-1.5 1.5H4.5A1.5 1.5 0 0 1 3 18.5v-9A1.5 1.5 0 0 1 4.5 8z"/><circle cx="12" cy="13.5" r="3.6"/>',
  image:   '<rect x="3.5" y="5" width="17" height="14" rx="2.5"/><circle cx="9" cy="10" r="1.8"/><path d="M5 17l4.6-4.2 3.7 3.2 2.8-2.4 3.4 3.1"/>',
  page:    '<path d="M6 3.5h7.5L19 9v11.5H6z"/><path d="M13.5 3.5V9H19"/><path d="M9 13h6M9 16.5h6"/>',
  memo:    '<rect x="9.5" y="2.8" width="5" height="3.4" rx="1"/><path d="M10.5 4.5H6.5a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2h11a2 2 0 0 0 2-2v-13a2 2 0 0 0-2-2h-4z"/><path d="M8.6 11h6.8M8.6 15h4.8"/>',
  notebook:'<rect x="5" y="3.5" width="14.5" height="17" rx="2"/><path d="M8.6 3.5v17"/><path d="M11.4 8.2h5M11.4 12h5"/>',
  book:    '<path d="M12 6.2C10 4.7 7.2 4.3 4.4 4.6v13c2.8-.3 5.6.1 7.6 1.6 2-1.5 4.8-1.9 7.6-1.6v-13c-2.8-.3-5.6.1-7.6 1.6z"/><path d="M12 6.2v13"/>',

  // —— 教学人物 ——
  teacher: '<rect x="13.2" y="3" width="8" height="6.6" rx="1.2"/><path d="M15.4 5.2h3.6M15.4 7.3h2.4" stroke-opacity=".8"/><circle cx="8" cy="6.8" r="2.6"/><path d="M3.4 16.5c.8-3 2.7-4.8 4.6-4.8 1.2 0 2.3.6 3.2 1.6"/><path d="M4.5 21c.6-2.4 1.9-4 3.5-4s2.9 1.6 3.5 4"/>',
  student: '<path d="M12 4.2l8.4 3.4-8.4 3.4-8.4-3.4z"/><path d="M7.4 10.4v3.9c0 1.6 2 2.9 4.6 2.9s4.6-1.3 4.6-2.9v-3.9"/><path d="M19.7 8.6v4.8"/>',
  grad:    '<path d="M12 4.2l8.4 3.4-8.4 3.4-8.4-3.4z"/><path d="M7.4 10.4v3.9c0 1.6 2 2.9 4.6 2.9s4.6-1.3 4.6-2.9v-3.9"/>',
  users:   '<circle cx="9" cy="8.2" r="3.2"/><path d="M3.5 19.6c.8-3.6 3-5.6 5.5-5.6s4.7 2 5.5 5.6"/><path d="M15.8 5.4a3.1 3.1 0 0 1 .6 6M17.4 14.3c1.9.9 3.2 2.7 3.8 5.3" stroke-opacity=".8"/>',

  // —— 状态与操作 ——
  check:   '<path d="M4.8 12.6l4.7 4.7L19.2 7.4"/>',
  checkc:  '<circle cx="12" cy="12" r="8.8"/><path d="M8 12.4l2.9 2.9 5.3-5.8"/>',
  cross:   '<circle cx="12" cy="12" r="8.8"/><path d="M8.8 8.8l6.4 6.4M15.2 8.8l-6.4 6.4"/>',
  close:   '<path d="M6.5 6.5l11 11M17.5 6.5l-11 11"/>',
  warn:    '<path d="M12 4.2 3.4 19.6h17.2z"/><path d="M12 10v4.6"/><circle cx="12" cy="17.2" r=".7" fill="currentColor" stroke="none"/>',
  block:   '<circle cx="12" cy="12" r="8.6"/><path d="M6.4 17.6 17.6 6.4"/>',
  bolt:    '<path d="M13.2 2.8 5.6 13.2h5.2L10 21.2l7.6-10.4h-5.2z"/>',
  refresh: '<path d="M19.8 12a7.8 7.8 0 1 1-2.3-5.6"/><path d="M19.6 3.2v3.6H16"/>',
  download:'<path d="M12 4v10.2"/><path d="M7.8 10.4 12 14.6l4.2-4.2"/><path d="M5 19.5h14"/>',
  save:    '<path d="M4.5 5.5a1 1 0 0 1 1-1H17l3.5 3.5v12a1 1 0 0 1-1 1H5.5a1 1 0 0 1-1-1z"/><path d="M8 4.5v5h7.5v-5"/><path d="M7.5 15.5h9v5h-9z"/>',
  send:    '<path d="M21 3.5 3.5 10.2l7.1 3 3 7.3z"/><path d="M21 3.5 10.6 13.2"/>',
  trash:   '<path d="M4.5 6.8h15"/><path d="M9.8 6.8V4.2h4.4v2.6"/><path d="M6.4 6.8l1 13.4h9.2l1-13.4"/><path d="M10.2 10.6v6M13.8 10.6v6" stroke-opacity=".8"/>',
  search:  '<circle cx="11" cy="11" r="6.4"/><path d="M15.8 15.8l4.7 4.7"/>',
  link:    '<path d="M9.5 14.5l5-5"/><path d="M11.8 6.8 13.6 5a3.9 3.9 0 0 1 5.5 5.5l-1.8 1.8"/><path d="M12.2 17.2 10.4 19a3.9 3.9 0 0 1-5.5-5.5l1.8-1.8"/>',
  preview: '<rect x="3" y="4.5" width="18" height="15" rx="2.5"/><path d="M3 8.8h18"/><path d="M6.2 6.6h.01M8.7 6.6h.01" stroke-width="2.4"/>',
  audio:   '<path d="M5 9.2v5.6h3.6L13.6 19V5L8.6 9.2z"/><path d="M16.6 9.4a4.2 4.2 0 0 1 0 5.2M19 7a7.4 7.4 0 0 1 0 10"/>',
  mic:     '<rect x="9.3" y="3" width="5.4" height="10.6" rx="2.7"/><path d="M5.8 11.5a6.2 6.2 0 0 0 12.4 0"/><path d="M12 17.7v3.3M8.8 21h6.4"/>',
  chat:    '<path d="M4 6.5A2.5 2.5 0 0 1 6.5 4h11A2.5 2.5 0 0 1 20 6.5V14a2.5 2.5 0 0 1-2.5 2.5H10l-6 4z"/>',
  hand:    '<path d="M9 11.5V6a1.5 1.5 0 0 1 3 0v5m0-4.2a1.5 1.5 0 0 1 3 0v4.2m0-2.4a1.5 1.5 0 0 1 3 0V15c0 3.9-2.7 6.6-6.5 6.6S4.2 18.9 3.7 15.3l-.4-2.6a1.4 1.4 0 0 1 2.8-.7l.6 1.6"/>',

  // —— 数据与诊断 ——
  target:  '<circle cx="12" cy="12" r="8.6"/><circle cx="12" cy="12" r="4.6"/><circle cx="12" cy="12" r=".9" fill="currentColor" stroke="none"/>',
  trend:   '<path d="M3.5 17.5l6-6 4 4 7-7.5"/><path d="M15.5 8h5.5v5.5"/>',
  chart:   '<rect x="4" y="4" width="16" height="16" rx="2.5"/><path d="M8.5 16.5v-4.2M12 16.5V8.8M15.5 16.5v-5.6"/>',
  star:    '<path d="M12 3.8l2.5 5.1 5.6.8-4 4 .9 5.6-5-2.7-5 2.7.9-5.6-4-4 5.6-.8z"/>',
  pin:     '<path d="M9.2 3.5h5.6l-.9 7.2 3.3 3.6H6.8l3.3-3.6z"/><path d="M12 14.3v6.7"/>',
  bulb:    '<path d="M12 3.2a6 6 0 0 0-3.4 10.9c.8.6 1.4 1.6 1.4 2.6v.8h4v-.8c0-1 .6-2 1.4-2.6A6 6 0 0 0 12 3.2z"/><path d="M9.8 20.5h4.4"/>',
  flask:   '<path d="M9.5 3h5M10.8 3v6L5.2 18.6a1.9 1.9 0 0 0 1.7 2.9h10.2a1.9 1.9 0 0 0 1.7-2.9L13.2 9V3"/><path d="M7.8 15h8.4"/>',
  thumb:   '<path d="M4.5 11h3.6v9H4.5a1.5 1.5 0 0 1-1.5-1.5v-6A1.5 1.5 0 0 1 4.5 11z"/><path d="M8.1 11 12.6 3.2c1.6-.3 2.9.7 3 2.3l-.4 3.7h4.2a2.1 2.1 0 0 1 2 2.6l-1.3 5.7a2.1 2.1 0 0 1-2 1.8H8.1z"/>',
  smile:   '<circle cx="12" cy="12" r="8.6"/><path d="M8.4 14.2c1 1.5 2.3 2.2 3.6 2.2s2.6-.7 3.6-2.2"/><circle cx="9" cy="9.8" r=".8" fill="currentColor" stroke="none"/><circle cx="15" cy="9.8" r=".8" fill="currentColor" stroke="none"/>',
  frown:   '<circle cx="12" cy="12" r="8.6"/><path d="M8.4 15.8c1-1.5 2.3-2.2 3.6-2.2s2.6.7 3.6 2.2"/><circle cx="9" cy="9.8" r=".8" fill="currentColor" stroke="none"/><circle cx="15" cy="9.8" r=".8" fill="currentColor" stroke="none"/>',
  party:   '<path d="M4 20.2 8.8 8.6l6.6 6.6z"/><path d="M16.5 3.5 17.3 6l2.5.8-2.5.8-.8 2.5-.8-2.5-2.5-.8 2.5-.8z" fill="currentColor" stroke="none" opacity=".9"/>',

  // —— 平台管理 ——
  users2:  '<circle cx="12" cy="7.5" r="3"/><path d="M5 20c1-4 3.6-6 7-6s6 2 7 6"/>',
  palette: '<path d="M12 3.2c-4.9 0-8.8 3.9-8.8 8.8s3.9 8.8 8.8 8.8c1.6 0 2.4-1 2.1-2.3-.3-1.4.6-2.7 2.1-2.7h2c2 0 3.6-1.6 3.6-3.7 0-4.9-3.9-8.9-9.8-8.9z"/><circle cx="7.8" cy="10.5" r=".9" fill="currentColor" stroke="none"/><circle cx="11" cy="7.5" r=".9" fill="currentColor" stroke="none"/><circle cx="15" cy="8.5" r=".9" fill="currentColor" stroke="none"/>',
  box:     '<path d="M12 3.2l8.2 4.2v9.2L12 20.8l-8.2-4.2V7.4z"/><path d="M3.8 7.4 12 11.7l8.2-4.3M12 11.7v9.1"/>',
  gear:    '<circle cx="12" cy="12" r="3.2"/><path d="M12 3v2.6M12 18.4V21M3 12h2.6M18.4 12H21M5.6 5.6l1.9 1.9M16.5 16.5l1.9 1.9M18.4 5.6l-1.9 1.9M7.5 16.5l-1.9 1.9"/>',
  layers:  '<path d="M12 3.5l8.5 4.4-8.5 4.4-8.5-4.4z"/><path d="M4.4 12.6 12 16.5l7.6-3.9"/><path d="M4.4 16.6 12 20.5l7.6-3.9" stroke-opacity=".7"/>',
  magnet:  '<path d="M5.5 4v8.8a6.5 6.5 0 0 0 13 0V4h-4v8.8a2.5 2.5 0 0 1-5 0V4z"/><path d="M5.5 8.6h4M14.5 8.6h4"/>',
  robot:   '<rect x="4.5" y="8" width="15" height="11" rx="2.8"/><path d="M12 3.2v4.8"/><circle cx="12" cy="2.8" r="1"/><circle cx="9" cy="12.8" r="1.15" fill="currentColor" stroke="none"/><circle cx="15" cy="12.8" r="1.15" fill="currentColor" stroke="none"/><path d="M9.2 16h5.6M2.2 12v3M21.8 12v3"/>',
  rocket:  '<path d="M12 2.8s4.8 2.9 4.8 8.7c0 2.4-.9 4.4-1.9 5.9H9.1c-1-1.5-1.9-3.5-1.9-5.9C7.2 5.7 12 2.8 12 2.8z"/><circle cx="12" cy="10" r="2"/><path d="M9 17.4 6.8 21.2l3.4-1.4M15 17.4l2.2 3.8-3.4-1.4"/>',
  wrench:  '<path d="M14.6 3.5a5.6 5.6 0 0 0-4.9 8.3L4 17.5a2 2 0 0 0 2.8 2.8l5.7-5.7a5.6 5.6 0 0 0 8.3-4.9l-3.3 3.3-3.2-.7-.7-3.2z"/>',

  // —— 补充 ——
  wait:    '<path d="M6.5 3h11M6.5 21h11"/><path d="M8 3v3.4c0 1.7 1.8 3.1 4 5.6 2.2-2.5 4-3.9 4-5.6V3"/><path d="M8 21v-3.4c0-1.7 1.8-3.1 4-5.6 2.2 2.5 4 3.9 4 5.6V21"/>',
  chatb:   '<path d="M4.5 5.5A2 2 0 0 1 6.5 3.5h11a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H10l-5.5 3.8z"/><path d="M8 8h8M8 11h5"/>',
  mic2:    '<rect x="9.3" y="2.6" width="5.4" height="10" rx="2.7"/><path d="M5.8 10.8a6.2 6.2 0 0 0 12.4 0"/><path d="M12 17v3.6M8.8 20.6h6.4"/>',
  openout: '<path d="M14 4.5h5.5V10"/><path d="M19.5 4.5 11 13"/><path d="M18 14.5v4a1.5 1.5 0 0 1-1.5 1.5H6a1.5 1.5 0 0 1-1.5-1.5V8A1.5 1.5 0 0 1 6 6.5h4"/>'
}
const paths = ICONS[props.name] || ICONS.star
</script>
