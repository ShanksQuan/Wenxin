<template>
    <div class="weekly-page">
      <!-- 返回首页按钮 -->
      <div class="back-button-area">
        <button class="back-to-home-btn" @click="$router.push('/')">
          <svg class="back-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <path d="M19 12H5M12 19l-7-7 7-7"/>
          </svg>
          <span>返回首页</span>
        </button>
        <div class="edit-hint" aria-label="编辑提示">
          <span class="dot"></span>
          双击白色事务栏即可对其进行编辑
        </div>
      </div>

      <div class="layout">
        <!-- 左侧 70% -->
        <div class="left-col">
          <!-- 上：周表 -->
          <div class="left-top">
            <WeeklySchedule />
          </div>
          <!-- 下：周表下方留空 -->
          <div class="left-bottom"></div>
        </div>
  
        <!-- 右侧 30% -->
        <div class="right-col">
          <!-- 右上：本周任务（加高） -->
          <div class="right-top">
            <ThisWeekTasks />
          </div>
  
          <!-- 助手浮标放在通知中心上方（更醒目） -->
          <div class="assistant-area">
            <AssistantFloating />
          </div>
  
          <!-- 右下：通知中心 -->
          <div class="right-bottom">
            <NotificationCenter />
          </div>
        </div>
      </div>
    </div>
  </template>
  
  <script setup>
  import { onMounted } from 'vue'
  import WeeklySchedule from '@/components/weekly/WeeklySchedule.vue'
  import AssistantFloating from '@/components/weekly/AssistantFloating.vue'
  import ThisWeekTasks from '@/components/weekly/ThisWeekTasks.vue'
  import NotificationCenter from '@/components/weekly/NotificationCenter.vue'
  import { useWeeklyStore } from '@/stores/weekly'
  
  const store = useWeeklyStore()
  
  // 组件加载时获取周表数据
  onMounted(async () => {
    await store.fetchRecords()
  })
  </script>
  
  <style scoped>
  .weekly-page { padding: 18px; background: linear-gradient(135deg,#fbf9ff,#fff); min-height: calc(100vh - 80px); }
  
  /* 返回按钮区域 */
  .back-button-area {
    margin-bottom: 20px;
    display: flex;
    align-items: center;
    gap: 22px;
  }
  
  .back-to-home-btn {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    padding: 10px 20px;
    background: linear-gradient(135deg, #f6f0ff, #fff);
    border: 1.5px solid #8b5cf6;
    border-radius: 12px;
    color: #8b5cf6;
    font-size: 15px;
    font-weight: 600;
    cursor: pointer;
    transition: all 0.3s ease;
    box-shadow: 0 2px 8px rgba(139, 92, 246, 0.1);
  }
  
  .back-to-home-btn:hover {
    background: linear-gradient(135deg, rgba(139, 92, 246, 0.15), rgba(139, 92, 246, 0.05));
    border-color: #7c3aed;
    color: #7c3aed;
    transform: translateY(-2px);
    box-shadow: 0 4px 12px rgba(139, 92, 246, 0.2);
  }
  
  .back-to-home-btn:active {
    transform: translateY(0);
  }
  
  .back-icon {
    width: 20px;
    height: 20px;
    stroke: currentColor;
  }

  /* 提示条 */
  .edit-hint {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    margin-left: 10px;
    padding: 7px 12px;
    background: #f3f0ff;
    color: #6b7280;
    border: 1px solid #e0e7ff;
    border-radius: 8px;
    font-size: 13px;
  }
  .edit-hint .dot {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: #8b5cf6;
    box-shadow: 0 0 0 3px rgba(139, 92, 246, 0.15);
  }
  
  .layout { display:flex; gap:18px; align-items:flex-start; }
  
  /* 左 70% 右 30% */
  .left-col { flex: 7; display:flex; flex-direction:column; gap:12px; min-width:0 }
  .right-col { flex: 3; display:flex; flex-direction:column; gap:12px; }
  
  /* left top 表格占比大 */
  .left-top { flex: 9; min-height: 560px; }
  .left-bottom { flex: 1; }
  
  /* 右侧区域 */
  .right-top { flex: 6; min-height: 320px; }
  .assistant-area { display:block; width:100%; }
  .right-bottom { flex: 4; min-height: 220px; }
  
  /* 调整右侧卡片标题更醒目 */
  .right-top .card-header h3,
  .right-bottom .card-header h3 {
    font-size: 18px;
    font-weight: 800;
  }
  </style>
  
  