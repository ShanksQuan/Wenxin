<template>
    <div class="card notify-card">
      <div class="card-header">
        <h3>通知中心</h3>
      </div>
      <div class="card-body">
        <div class="notif-list">
          <div
            v-for="n in sortedNotifications"
            :key="n.id"
            class="notif-item"
            :class="{ unread: n.unread, pinned: n.pinned }"
          >
            <div class="notif-left" @click="openNotification(n)">
              <span v-if="n.unread" class="dot"></span>
              <div class="notif-title">{{ n.title }}</div>
              <div class="notif-time">{{ formatTime(n.time) }}</div>
            </div>
            <div class="notif-actions">
              <el-button type="text" size="small" @click.stop="togglePin(n)">{{ n.pinned ? '置顶' : '置顶' }}</el-button>
              <el-button type="text" size="small" @click.stop="markRead(n)">{{ n.unread ? '标为已读' : '标为未读' }}</el-button>
            </div>
          </div>
  
          <div v-if="sortedNotifications.length === 0" class="empty">暂无通知</div>
        </div>
      </div>
  
      <!-- 详情弹窗 -->
      <el-dialog v-model="detailVisible" title="通知详情" width="520px">
        <div v-if="activeNotif">
          <h4>{{ activeNotif.title }}</h4>
          <p style="white-space:pre-wrap">{{ activeNotif.content }}</p>
          <div style="color:#999; margin-top:8px">{{ formatTime(activeNotif.time) }}</div>
        </div>
        <template #footer>
          <el-button @click="detailVisible = false">关闭</el-button>
        </template>
      </el-dialog>
    </div>
  </template>
  
  <script setup>
  import { computed, ref } from 'vue'
  import { useWeeklyStore } from '@/stores/weekly'
  
  const store = useWeeklyStore()
  const notifications = computed(() => store.notifications || [])
  
  // 首先按置顶，然后按时间排序
  const sortedNotifications = computed(() => {
    return [...notifications.value].sort((a,b) => {
      if (a.pinned && !b.pinned) return -1
      if (!a.pinned && b.pinned) return 1
      return new Date(b.time) - new Date(a.time)
    })
  })
  
  const detailVisible = ref(false)
  const activeNotif = ref(null)
  
  const openNotification = (n) => {
    activeNotif.value = n
    detailVisible.value = true
    store.markNotificationRead(n.id, true)
  }
  
  const formatTime = (iso) => {
    const d = new Date(iso)
    return `${d.getMonth()+1}/${d.getDate()} ${d.getHours()}:${String(d.getMinutes()).padStart(2,'0')}`
  }
  
  const togglePin = (n) => store.togglePinNotification(n.id)
  const markRead = (n) => store.markNotificationRead(n.id, n.unread ? true : false)
  </script>
  
  <style scoped>
  .card { background:#fff; border-radius:12px; padding:12px; border:1px solid #f0eef7; box-shadow: 0 10px 30px rgba(99,102,241,0.03); height:100% }
  .card-header h3 { margin:0; font-size:18px; font-weight:800; color:#3b2a80; }
  .card-body { margin-top:10px; overflow:auto; padding-right:6px; }
  
  /* 通知列表 */
  .notif-list { display:flex; flex-direction:column; gap:8px; margin-top:8px; max-height:260px; overflow:auto; }
  .notif-item { display:flex; justify-content:space-between; align-items:center; padding:8px; border-radius:8px; cursor:pointer; }
  .notif-item.unread { background: linear-gradient(90deg,#fbf8ff,#fff) }
  .notif-left { display:flex; align-items:center; gap:10px; flex:1; }
  .dot { width:10px; height:10px; border-radius:50%; background:#7c3aed; display:inline-block; }
  .notif-title { font-weight:700; color:#3b2a80; }
  .notif-time { font-size:12px; color:#999 }
  .notif-actions { display:flex; gap:6px; align-items:center; }
  .empty { color:#999; padding:12px; text-align:center }
  </style>
  
  