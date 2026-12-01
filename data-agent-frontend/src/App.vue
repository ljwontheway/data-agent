<script setup lang="ts">
import { computed, h, onMounted, provide, ref, watch, type Component } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ConfigProvider, Modal, Spin } from 'ant-design-vue'
import zhCN from 'ant-design-vue/es/locale/zh_CN'
import {
  MessageOutlined,
  DashboardOutlined,
  DatabaseOutlined,
  BookOutlined,
  ExportOutlined,
  SettingOutlined,
  PlusOutlined,
} from '@ant-design/icons-vue'
import { getUserMenus, getSessions } from './services/api'

const router = useRouter()
const route = useRoute()
const collapsed = ref(false)
const menuItems = ref<any[]>([])
const loading = ref(true)
const hasAccess = ref(true)

const selectedKeys = computed(() => [route.path])
const openKeys = ref<string[]>([])
const isChatPage = computed(() =>
  route.path === '/dataAgentManage/chat'
  || route.path === '/dataAgentManage/knowledge-search'
  || route.path === '/'
)

const ICON_MAP: Record<string, Component> = {
  MessageOutlined,
  DashboardOutlined,
  DatabaseOutlined,
  BookOutlined,
  ExportOutlined,
  SettingOutlined,
}

const resolveIcon = (iconName: string) => {
  if (!iconName || !ICON_MAP[iconName]) return MessageOutlined
  return ICON_MAP[iconName]
}

// ---- Chat history (shared with ChatPage) ----
interface SessionItem {
  session_id: string
  title: string
  created_at: string
}
const sessions = ref<SessionItem[]>([])
const activeSessionId = ref<string>()

const loadSessions = async () => {
  try {
    const res = await getSessions()
    sessions.value = res.data || []
  } catch (e) {
    console.error('Failed to load sessions', e)
  }
}

const handleNewChat = () => {
  activeSessionId.value = undefined
  // ChatPage will react to this via provide/inject
  newChatTrigger.value++
}

const handleSelectSession = (sid: string) => {
  activeSessionId.value = sid
  selectSessionTrigger.value = sid
  if (!isChatPage.value) {
    router.push('/dataAgentManage/chat')
  }
}

// Triggers for ChatPage to react
const newChatTrigger = ref(0)
const selectSessionTrigger = ref<string>('')

provide('sessions', sessions)
provide('activeSessionId', activeSessionId)
provide('loadSessions', loadSessions)
provide('newChatTrigger', newChatTrigger)
provide('selectSessionTrigger', selectSessionTrigger)

const checkPermissions = async () => {
  try {
    const res = await getUserMenus()
    const menus = res.data?.data ?? []

    const rootMenu = menus.find((m: any) => m.name === '智能数据分析')
    if (!rootMenu) {
      hasAccess.value = false
      Modal.warning({
        title: '提示',
        content: '您无权限访问！',
        okText: '确定',
      })
      return
    }

    const toMenuItem = (item: any): any => {
      const menuItem: any = {
        key: item.url || item.name,
        label: item.name,
        icon: item.icon ? () => h(resolveIcon(item.icon)) : undefined,
      }
      if (item.children?.length) {
        menuItem.children = item.children.map(toMenuItem)
      }
      return menuItem
    }
    const children = rootMenu.children ?? []
    menuItems.value = children.map(toMenuItem)
  } catch {
    hasAccess.value = false
    Modal.warning({
      title: '提示',
      content: '您无权限访问！',
      okText: '确定',
    })
  } finally {
    loading.value = false
  }
}

onMounted(() => {
  checkPermissions()
  loadSessions()
})

watch(
  () => route.path,
  (path) => {
    if (path.startsWith('/dataAgentManage/admin') && !openKeys.value.includes('/dataAgentManage/admin')) {
      openKeys.value = [...openKeys.value, '/dataAgentManage/admin']
    }
  },
  { immediate: true },
)

const onMenuClick = ({ key }: { key: string }) => {
  const parent = menuItems.value.find((item) => item.key === key && item.children?.length)
  if (parent) return
  router.push(key)
}
</script>

<template>
  <Spin :spinning="loading" :delay="200" style="min-height: 100vh">
    <ConfigProvider
      :locale="zhCN"
      :theme="{
        token: {
          colorPrimary: '#1677ff',
          borderRadius: 8,
        },
      }"
    >
      <a-layout class="app-layout">
        <a-layout-sider
          v-model:collapsed="collapsed"
          collapsible
          theme="light"
          :width="240"
          style="border-right: 1px solid #f0f0f0"
        >
          <div class="brand-wrap">
            <a-typography-title :level="4" :style="{ margin: 0, color: '#1677ff' }">
              {{ collapsed ? 'DA' : 'Data Agent' }}
            </a-typography-title>
          </div>
          <a-menu
            v-if="hasAccess"
            v-model:open-keys="openKeys"
            mode="inline"
            :selected-keys="selectedKeys"
            :items="menuItems"
            class="side-menu"
            @click="onMenuClick"
          />

          <!-- Chat History Section (only on chat page, only when not collapsed) -->
          <div v-if="isChatPage && !collapsed" class="chat-history-section">
            <div class="history-header">
              <a-typography-text type="secondary" style="font-size: 12px; font-weight: 500">历史对话</a-typography-text>
              <a-button size="small" :icon="h(PlusOutlined)" @click="handleNewChat">新对话</a-button>
            </div>
            <div class="session-list">
              <div
                v-for="s in sessions"
                :key="s.session_id"
                class="session-item"
                :class="{ active: activeSessionId === s.session_id }"
                @click="handleSelectSession(s.session_id)"
              >
                {{ s.title || '新对话' }}
              </div>
              <a-empty v-if="sessions.length === 0" :image="null" description="暂无历史对话" style="padding: 16px; color: #bbb; font-size: 12px" />
            </div>
          </div>
        </a-layout-sider>

        <a-layout>
          <a-layout-header class="app-header">
            <a-typography-text strong style="font-size: 16px">智能数据分析平台</a-typography-text>
            <SettingOutlined style="font-size: 18px; cursor: pointer" />
          </a-layout-header>
          <a-layout-content class="app-content">
            <router-view v-if="hasAccess" :key="route.path" />
          </a-layout-content>
        </a-layout>
      </a-layout>
    </ConfigProvider>
  </Spin>
</template>

<style scoped>
.app-layout {
  height: 100vh;
}

.brand-wrap {
  height: 64px;
  display: flex;
  align-items: center;
  justify-content: center;
  border-bottom: 1px solid #f0f0f0;
}

.side-menu {
  border-right: none;
  max-height: calc(100vh - 112px);
  overflow: auto;
}

.app-header {
  background: #fff;
  padding: 0 24px;
  border-bottom: 1px solid #f0f0f0;
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.app-content {
  overflow: auto;
  background: #f5f5f5;
}

/* Chat History */
.chat-history-section {
  flex: 1;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  border-top: 1px solid #f0f0f0;
  margin-top: 4px;
}

.history-header {
  padding: 10px 16px 6px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-shrink: 0;
}

.session-list {
  flex: 1;
  overflow-y: auto;
  padding: 0 8px 8px;
}

.session-item {
  padding: 8px 12px;
  border-radius: 8px;
  cursor: pointer;
  font-size: 13px;
  color: #666;
  margin-bottom: 2px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  transition: background 0.15s;
}

.session-item:hover {
  background: #f5f5f5;
  color: #333;
}

.session-item.active {
  background: #e6f4ff;
  color: #1677ff;
  font-weight: 500;
}
</style>
