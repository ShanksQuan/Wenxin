<template>
  <div class="card this-week-card">
    <div class="card-header">
      <h3>本周任务</h3>
    </div>

    <div class="card-body">
      <div class="task-list">
        <div
          v-for="(tid, idx) in priority"
          :key="tid"
          class="task-item"
        >
          <div class="task-left">
            <div class="task-title">{{ getTaskTitle(tid) }}</div>
            <div class="task-meta">进度 {{ getPercent(tid) }}%</div>
          </div>

          <!-- 进度条容器：整个条为任务条，前面 pct% 区域涂成浅紫，中间剩余为白 -->
          <div class="task-progress-outer">
            <div class="task-progress-inner" :style="progressStyle(tid)"></div>
          </div>
        </div>

        <div v-if="priority.length === 0" class="empty">本周暂无任务</div>
      </div>
    </div>
  </div>
</template>

<script setup>
// 本周任务卡片：统一浅紫色，进度显示为“整个任务条被涂色”的视觉效果
// 右侧同时显示 "进度 XX%"

import { computed } from 'vue'
import { useWeeklyStore } from '@/stores/weekly'

const store = useWeeklyStore()
const priority = computed(() => store.priority || [])
const taskStats = computed(() => store.taskStats || {})
const tasks = computed(() => store.tasks || [])

// 获取任务标题
const getTaskTitle = (id) => store.tasks.find(t => t.id === id)?.title ?? id
// 单一浅紫色（统一）
const basePurpleLight = '#F3EEFF' // 浅紫背景
const basePurple = '#8b5cf6' // 主紫色（更醒目）
const getPercent = (id) => Math.round((taskStats.value[id]?.percent) || 0)

// 进度样式：前景宽度 = pct%，使用纯色填充（不是细线）
const progressStyle = (id) => {
  const pct = getPercent(id)
  return {
    width: pct + '%',
    background: basePurple,
    transition: 'width 0.6s ease'
  }
}
</script>

<style scoped>
.card { background:#fff; border-radius:12px; padding:12px; border:1px solid #f0eef7; box-shadow: 0 10px 30px rgba(99,102,241,0.03); height:100% }
.card-header h3 { margin:0; font-size:18px; font-weight:800; color:#3b2a80; }
.card-body { margin-top:10px; overflow:auto; padding-right:6px; }

/* 任务列表 */
.task-list { display:flex; flex-direction:column; gap:12px; }
.task-item {
  display:flex;
  flex-direction:column;
  gap:6px;
  padding:8px;
  border-radius:10px;
  background: #fff;
  box-shadow: 0 2px 8px rgba(14,12,34,0.04);
  border: 1px solid rgba(0,0,0,0.03);
}

/* 标题行：任务名 + 进度文本 */
.task-left { display:flex; justify-content:space-between; align-items:center; gap:12px; }
.task-title { font-weight:700; color:#3b2a80; font-size:14px; }
.task-meta { font-weight:700; color:#4b5563; font-size:13px; }

/* 进度条整体容器（白底）——高度较高以便填充视觉 */
.task-progress-outer {
  width:100%;
  height:28px; /* 整个任务条高度 */
  background: #ffffff;
  border-radius:8px;
  overflow:hidden;
  position:relative;
  border: 1px solid rgba(0,0,0,0.04);
}

/* 进度前景：宽度由 pct 控制，填充为统一浅紫（basePurple） */
.task-progress-inner {
  height:100%;
  border-radius:8px 0 0 8px;
  transition: width 0.6s ease;
}

/* 空状态 */
.empty { color:#999; padding:10px; text-align:center; }
</style>

