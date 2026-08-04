<template>
    <div class="assistant-floating">
      <!-- 悬浮气泡：点击打开问心助手对话框 -->
      <div class="bubble" @click="openDialog">
        <img src="/favicon.png" class="logo" alt="logo" />
        <div class="text">
          <div class="hint-title">点击问心助手进行日程推荐与任务反馈哦~</div>
          <div class="hint-sub">询问安排策略或汇报任务执行情况</div>
        </div>
      </div>
  
      <!-- 弹窗：保留默认的关闭图标，去掉底部“关闭”按钮 -->
      <el-dialog v-model="visible" title="问心助手" width="560px" :close-on-click-modal="true" :destroy-on-close="false">
        <div class="chat-area">
          <div class="messages" ref="messagesWrap">
            <div v-for="(m, idx) in messages" :key="idx" :class="['msg', m.role]">
              <div class="msg-content">{{ m.text }}</div>
              <div class="msg-time">{{ formatTime(m.time) }}</div>
            </div>
          </div>
  
          <!-- 输入区：保留回车发送，发送按钮改为紫色 -->
          <div class="input-row">
            <el-input
              v-model="inputText"
              placeholder="向问心助手询问或反馈任务（例如：今天任务未完成，原因是...）"
              @keyup.enter="sendMessage"
              clearable
            />
            <!-- 发送按钮：紫色样式（按你要求修改） -->
            <el-button
              class="send-btn"
              @click="sendMessage"
              :disabled="!inputText.trim()"
            >发送</el-button>
          </div>
        </div>
  
      </el-dialog>
    </div>
  </template>
  
  <script setup>
  /*
    AssistantFloating.vue
    - 要求：点击悬浮条打开对话框，保留所有原有逻辑
    - 修改：去掉底部“关闭”按钮；将发送按钮颜色改为紫色
    - 其它功能（消息 mock、store.addNotification 等）不变
  */
  
  import { ref, nextTick } from 'vue'
  import { useWeeklyStore } from '@/stores/weekly'
  
  const visible = ref(false)
  const inputText = ref('')
  const messages = ref([
    { role: 'assistant', text: '你好，我是问心助手。需要我帮你做什么安排？', time: new Date().toISOString() }
  ])
  const store = useWeeklyStore()
  
  // 打开对话框
  const openDialog = () => {
    visible.value = true
    // 略微延迟滚动到底部以便看到最新消息
    nextTick(() => {
      const wrap = document.querySelector('.assistant-floating .messages')
      if (wrap) wrap.scrollTop = wrap.scrollHeight
    })
  }
  
  // 时间格式化（显示 月/日 时:分 ）
  const formatTime = (iso) => {
    const d = new Date(iso)
    return `${d.getMonth()+1}/${d.getDate()} ${d.getHours()}:${String(d.getMinutes()).padStart(2,'0')}`
  }
  
  // 发送消息（保持原有 mock 逻辑）
  const sendMessage = async () => {
    const txt = inputText.value && inputText.value.trim()
    if (!txt) return
    // 用户消息入池
    messages.value.push({ role: 'user', text: txt, time: new Date().toISOString() })
    inputText.value = ''
    // 助手正在分析提示
    messages.value.push({ role: 'assistant', text: '（正在分析）…', time: new Date().toISOString() })
  
    // 模拟异步回复
    setTimeout(() => {
      const respText = /未完成|没完成/.test(txt)
        ? '已记录你的反馈：建议推迟该任务并生成通知。'
        : '已记录问题，建议优先处理紧邻DDL的任务。'
      messages.value.push({ role: 'assistant', text: respText, time: new Date().toISOString() })
  
      // 若识别为“未完成”类反馈，则向 store 添加通知（保留原逻辑）
      if (/未完成|没完成/.test(txt)) {
        if (typeof store.addNotification === 'function') {
          store.addNotification({ title: '任务反馈：未完成', content: txt })
        } else {
          // 若 store 暂未实现该方法，可临时在 store 上挂载数组（兼容）
          if (!store.notifications) store.notifications = []
          store.notifications.push({ title: '任务反馈：未完成', content: txt, time: new Date().toISOString() })
        }
      }
  
      // 发送完毕后自动滚动到底部（若需要）
      nextTick(() => {
        const wrap = document.querySelector('.assistant-floating .messages')
        if (wrap) wrap.scrollTop = wrap.scrollHeight
      })
    }, 700)
  }
  </script>
  
  <style scoped>
  /* 容器：宽度由父容器控制 */
  .assistant-floating {
    width: 100%;
    display: flex;
    justify-content: center;
  }
  
  /* 气泡样式 */
  .bubble {
    width: 100%;
    max-width: 420px;
    box-sizing: border-box;
    display: flex;
    align-items: center;
    gap: 12px;
    background: linear-gradient(90deg,#faf5ff,#fff);
    border: 1px solid #efe6ff;
    padding: 10px 14px;
    border-radius: 14px;
    box-shadow: 0 6px 18px rgba(99,102,241,0.06);
    cursor: pointer;
  }
  
  /* logo */
  .logo {
    width: 44px;
    height: 44px;
    flex-shrink: 0;
  }
  
  /* 文本 */
  .hint-title { font-weight:700; color:#5133b8; font-size:14px }
  .hint-sub { font-size:12px; color:#666 }
  
  /* 聊天弹窗内容区 */
  .chat-area { display:flex; flex-direction:column; gap:10px; height:340px; }
  .messages { flex:1; overflow:auto; display:flex; flex-direction:column; gap:8px; padding:6px; }
  .msg { max-width:85%; padding:8px 10px; border-radius:8px; }
  .msg.assistant { align-self:flex-start; background:#f3f6ff; color:#1f2d7a }
  .msg.user { align-self:flex-end; background:#e6f7ff; color:#0b3a5b }
  .msg-time { font-size:11px; color:#888; margin-top:6px }
  
  /* 输入行：保持原先布局 */
  .input-row { display:flex; gap:8px; align-items:center; }
  
  /* 发送按钮：紫色风格（你要求的改动） */
  .send-btn {
    background: linear-gradient(90deg, #7c5cf3, #9b7bff);
    border: none;
    color: #fff;
    padding: 8px 14px;
    border-radius: 8px;
    box-shadow: 0 6px 12px rgba(139,92,246,0.12);
  }
  
  /* 禁用时样式（和 Element Plus 的禁用相配合） */
  .send-btn[disabled] {
    opacity: 0.6;
    cursor: not-allowed;
    box-shadow: none;
  }
  </style>
  
  