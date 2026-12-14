/* 主题联动：从 [data-role] 根节点读取当前角色主题色，供 ECharts 等脚本侧可视化使用，
   保证图表配色与全站三角色主题（教师靛蓝 / 学生青碧 / 管理员琥珀）始终一致。 */
export function themeVars() {
  const root = document.querySelector('[data-role]') || document.documentElement
  const cs = getComputedStyle(root)
  const pick = (name, fallback) => (cs.getPropertyValue(name) || '').trim() || fallback
  return {
    primary: pick('--zg-primary', '#4f46e5'),
    primary2: pick('--zg-primary-2', '#6366f1'),
    soft: pick('--zg-primary-soft', '#eef0ff'),
    chart1: pick('--zg-chart-1', '#6366f1'),
    chart2: pick('--zg-chart-2', '#22d3ee'),
    chartSoft: pick('--zg-chart-soft', '#e0e7ff'),
    text: pick('--zg-text', '#0f172a'),
    textSub: pick('--zg-text-sub', '#64748b'),
    border: pick('--zg-border', '#eceef4')
  }
}
