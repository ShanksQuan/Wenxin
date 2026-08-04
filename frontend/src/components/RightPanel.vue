<template> 
  <div class="right-panel-wrapper">

    <!-- 上方面板：功能（占比40%）-->
    <section class="panel history-panel top-panel">
      <div class="panel-head">
        <h3>功能</h3>
      </div>

      <!-- 功能气泡区：最多两列 -->
      <div class="func-grid">
        <button class="func-btn" @click="goToRoute('/weekly')">
          <span class="icon" aria-hidden="true">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" xmlns="http://www.w3.org/2000/svg">
              <rect x="3" y="4" width="18" height="18" rx="2"></rect>
              <path d="M16 2v4M8 2v4"/>
              <path d="M3 10h18"/>
              <path d="M7 14h2M11 14h2M15 14h2M7 18h2M11 18h2M15 18h2"/>
            </svg>
          </span>
          <span class="label">周表</span>
        </button>
        <button class="func-btn P&L-btn" @click="goToRoute('/calendar')">
          <span class="icon" aria-hidden="true">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" xmlns="http://www.w3.org/2000/svg">
              <rect x="3" y="4" width="18" height="18" rx="2"></rect>
              <path d="M16 2v4M8 2v4"/>
              <path d="M3 10h18"/>
              <path d="M12 17c1.657 0 3-1.343 3-3s-1.343-3-3-3-3 1.343-3 3"/>
              <path d="M10.5 15h3"/>
            </svg>
          </span>
          <span class="label">盈亏日历</span>
        </button>
        <button class="func-btn trend-btn" @click="goToRoute('/trend')">
          <span class="icon" aria-hidden="true">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" xmlns="http://www.w3.org/2000/svg">
              <path d="M3 3v18h18"/>
              <path d="M6 14l4-4 3 3 5-7"/>
              <circle cx="6" cy="14" r="1.6" fill="currentColor" stroke-width="0"></circle>
              <circle cx="10" cy="10" r="1.6" fill="currentColor" stroke-width="0"></circle>
              <circle cx="13" cy="13" r="1.6" fill="currentColor" stroke-width="0"></circle>
              <circle cx="18" cy="6" r="1.6" fill="currentColor" stroke-width="0"></circle>
            </svg>
          </span>
          <span class="label">收支趋势分析</span>
        </button>
      </div>

      <!-- 嵌套小卡片：信息管理 -->
      <div class="nested-info-card">
        <div class="nested-head">
          <h4>信息管理</h4>
        </div>
        <div class="nested-content">
          <div class="nested-tag-buttons">
            <button class="func-btn nested-btn" @click="$router.push('/meeting')">
              <span class="icon" aria-hidden="true">
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" xmlns="http://www.w3.org/2000/svg">
                  <path d="M17 21v-2a4 4 0 0 0-4-4H11a4 4 0 0 0-4 4v2"/>
                  <circle cx="12" cy="7" r="4"/>
                </svg>
              </span>
              <span class="label">会议</span>
            </button>
            <button class="func-btn nested-btn" @click="$router.push('/life')">
              <span class="icon" aria-hidden="true">
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" xmlns="http://www.w3.org/2000/svg">
                  <path d="M3 11.5L12 4l9 7.5"/>
                  <path d="M9 22V12h6v10"/>
                </svg>
              </span>
              <span class="label">生活</span>
            </button>
            <button class="func-btn nested-btn" @click="$router.push('/finance')">
              <span class="icon" aria-hidden="true">
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" xmlns="http://www.w3.org/2000/svg">
                  <ellipse cx="12" cy="6" rx="7" ry="3"/>
                  <path d="M5 6v6c0 1.7 3.1 3 7 3s7-1.3 7-3V6"/>
                  <path d="M5 12v6c0 1.7 3.1 3 7 3s7-1.3 7-3v-6"/>
                </svg>
              </span>
              <span class="label">财务</span>
            </button>
          </div>
          <TagPreview
            v-if="selectedTag"
            :selectedTag="selectedTag"
            :previewItems="previewItems"
            @removeItem="$emit('removeRecord', selectedTag, $event)"
          />
        </div>
      </div>
    </section>

    <!-- 下方面板：今日事件（占比60%）-->
    <section class="panel history-panel bottom-panel">
      <div class="panel-head panel-head-with-add">
        <h3>今日事件</h3>
        <button type="button" class="add-event-fab" title="添加事项" @click="openAddEventDialog">
          <span class="add-event-fab-icon">+</span>
        </button>
      </div>

      <div class="events-list">
        <div 
          class="event-item" 
          v-for="(item, idx) in todoItems" 
          :key="idx" 
          @click="handleTodoClick(item, idx)"
          :class="{ 'done': item.done }"
        >
          <input type="checkbox" class="event-checkbox" :checked="item.done">
          <span>{{ item.text }}</span>
        </div>
      </div>
      <el-dialog v-model="addEventDialogVisible" title="添加今日事件" width="400px" :close-on-click-modal="true">
        <el-input
          v-model="newEventText"
          type="textarea"
          :rows="3"
          placeholder="请输入事项内容"
          maxlength="200"
          show-word-limit
        />
        <template #footer>
          <el-button @click="addEventDialogVisible = false">取消</el-button>
          <el-button type="primary" class="add-event-confirm-btn" @click="submitAddEvent">确定</el-button>
        </template>
      </el-dialog>
    </section>

  </div>
</template>

<script setup>
import TagPreview from './TagPreview.vue'
import { ref } from 'vue'
import { useRouter } from 'vue-router'

const router = useRouter()
const goToRoute = (path) => {
  if (!path) return
  router.push(path)
}

const todoItems = ref([
  { text: '审核报销单据', done: false },
  { text: '整理月度财务报表', done: false },
  { text: '与银行对账', done: false },
  { text: '准备税务申报材料', done: false }
])

const handleTodoClick = (item, idx) => {
  item.done = !item.done;
  if (item.done) {
    const doneItem = todoItems.value.splice(idx, 1)[0];
    todoItems.value.push(doneItem);
  }
}

const addEventDialogVisible = ref(false)
const newEventText = ref('')
const openAddEventDialog = () => {
  newEventText.value = ''
  addEventDialogVisible.value = true
}
const submitAddEvent = () => {
  const text = (newEventText.value || '').trim()
  if (text) {
    todoItems.value.push({ text, done: false })
    addEventDialogVisible.value = false
  }
}

defineProps({
  selectedTag: String,
  previewItems: Array
})
defineEmits(['removeRecord'])
</script>

<style scoped>
.right-panel-wrapper {
  display: flex;
  flex-direction: column;
  gap: 16px;
  box-sizing: border-box;
  flex: 1;
  min-height: 0;
  overflow: hidden;
}

.top-panel {
  display: flex;
  flex-direction: column;
  gap: 8px;
  flex: 2 1 0%;
  min-height: 0;
  overflow: visible;
  padding-bottom: 0px;
  position: relative;
  z-index: 0;
}

.bottom-panel {
  display: flex;
  flex-direction: column;
  gap: 10px;
  flex: 3 1 0%;
  min-height: 0;
  overflow: auto;
}

.func-grid {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 8px;
  align-items: center;
  padding: 4px 0;
  grid-auto-rows: 40px;
  box-sizing: border-box;
}

.func-btn {
  border: 2px solid rgba(139, 92, 246, 0.16);
  background: linear-gradient(135deg, var(--card) 0%, var(--primary-lighter) 100%);
  color: var(--primary);
  padding: 6px 10px;
  border-radius: 10px;
  cursor: pointer;
  font-weight: 600;
  font-size: 13px;
  text-align: center;
  width: 100%;
  height: 40px;
  line-height: 20px;
  box-shadow: 0 4px 10px rgba(139, 92, 246, 0.05);
  transition: transform .16s ease, box-shadow .16s ease;
  box-sizing: border-box;
  position: relative;
  /* ✅ 修复二：正常状态给一个基础 z-index */
  z-index: 2;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}

.func-btn .icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  margin-right: 8px;
}
.func-btn .icon svg {
  width: 18px;
  height: 18px;
  display: block;
}
.func-btn .label {
  display: inline-block;
  vertical-align: middle;
}

.func-btn:hover {
  background: linear-gradient(135deg, var(--primary-light) 0%, rgba(139, 92, 246, 0.06) 100%);
  border-color: var(--primary);
  transform: translateY(-2px);
  /* ✅ 修复二：hover 时提升到足够高层，确保不被 panel-head 背景遮挡 */
  z-index: 100;
  box-shadow: 0 8px 20px rgba(139,92,246,0.12);
}

/* ✅ 修复一：panel-head 明确设置背景色并限制其 z-index，不让它压住按钮 */
.panel-head {
  position: relative;
  z-index: 1;
  background: var(--card, #fff);
}

.nested-info-card {
  margin: 12px 0 0;
  border-radius: 8px;
  padding: 10px 16px;
  background: var(--card);
  border: 1px solid var(--border);
  box-shadow: 0 6px 18px rgba(139, 92, 246, 0.04);
  display: flex;
  flex-direction: column;
  gap: 8px;
  box-sizing: border-box;
  overflow: visible;
  position: relative;
  z-index: 2;
}

.nested-content {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.nested-head {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 0;
  padding-bottom: 5px;
  position: relative;
  z-index: 1;
  background: var(--card, #fff);
}

.nested-head h4 {
  margin: 0;
  font-size: 14px;
  color: var(--text);
  font-weight: 600;
}

.nested-tag-buttons {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 6px;
  width: 100%;
  box-sizing: border-box;
  overflow: visible;
}

.nested-tag-buttons .func-btn {
  flex: 1 1 0;
  min-width: 0;
  height: 38px;
  font-size: 13px;
  padding: 6px 8px;
  box-shadow: 0 4px 10px rgba(139, 92, 246, 0.05);
  position: relative;
  z-index: 2;
}
.nested-tag-buttons .func-btn .icon svg {
  width: 16px;
  height: 16px;
}

:deep(.events-list) {
  overflow-y: visible !important;
  max-height: none !important;
}

.panel-head-with-add {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  position: relative;
  z-index: 1;
  background: var(--card, #fff);
}
.panel-head-with-add h3 {
  margin: 0;
}

.add-event-fab {
  width: 36px;
  height: 36px;
  border-radius: 50%;
  border: none;
  background: linear-gradient(135deg, #f97316 0%, #ea580c 100%);
  color: #fff;
  cursor: pointer;
  display: flex;
  align-items: center;
  justify-content: center;
  box-shadow: 0 4px 12px rgba(249, 115, 22, 0.4);
  transition: transform 0.2s ease, box-shadow 0.2s ease;
  flex-shrink: 0;
}
.add-event-fab:hover {
  transform: scale(1.08);
  box-shadow: 0 6px 16px rgba(249, 115, 22, 0.5);
}
.add-event-fab:active {
  transform: scale(0.98);
}
.add-event-fab-icon {
  font-size: 22px;
  font-weight: 300;
  line-height: 1;
}

.events-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
  overflow: auto;
  flex: 1;
  min-height: 0;
}

.event-item {
  display: flex;
  align-items: center;
  padding: 7px 10px;
  border-radius: 8px;
  background-color: #faf8ff;
  cursor: pointer;
  transition: all 0.2s ease;
  color: #1e1b4b;
  text-decoration: none;
  border: 1px solid transparent;
  flex-shrink: 0;
}

.event-item:hover {
  background-color: #f3f0ff;
  border-color: rgba(139, 92, 246, 0.2);
}

.event-item.done {
  background-color: #f8fafc;
  color: #6b7280;
  text-decoration: line-through;
  opacity: 0.8;
}

.event-checkbox {
  -webkit-appearance: none;
  -moz-appearance: none;
  appearance: none;
  width: 16px;
  height: 16px;
  border: 1px solid #8b5cf6;
  border-radius: 3px;
  margin-right: 10px;
  cursor: pointer;
  background-color: #fff;
  display: flex;
  align-items: center;
  justify-content: center;
  transition: all 0.2s ease;
}

.event-checkbox:checked {
  background-color: #8b5cf6;
  border-color: #8b5cf6;
}

.event-checkbox:checked::after {
  content: "✓";
  color: #fff;
  font-size: 12px;
  font-weight: bold;
}

.event-item span {
  font-size: 14px;
  line-height: 1.4;
}

:deep(.add-event-confirm-btn) {
  background: linear-gradient(135deg, var(--primary) 0%, #7c3aed 100%) !important;
  border-color: var(--primary) !important;
}
:deep(.add-event-confirm-btn:hover) {
  background: linear-gradient(135deg, #7c3aed 0%, var(--primary) 100%) !important;
  border-color: #7c3aed !important;
}
</style>