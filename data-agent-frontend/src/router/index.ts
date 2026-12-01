import { createRouter, createWebHistory } from 'vue-router'
import ChatPage from '../pages/Chat/ChatPage.vue'
import DashboardPage from '../pages/Dashboard/DashboardPage.vue'
import AdminPage from '../pages/Admin/AdminPage.vue'
import KnowledgePage from '../pages/Knowledge/KnowledgePage.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', redirect: '/dataAgentManage/chat' },
    { path: '/dataAgentManage', redirect: '/dataAgentManage/chat' },
    { path: '/dataAgentManage/chat', component: ChatPage, meta: { chatMode: 'analysis' } },
    { path: '/dataAgentManage/knowledge-search', component: ChatPage, meta: { chatMode: 'knowledge' } },
    { path: '/dataAgentManage/dashboard', component: DashboardPage },
    { path: '/dataAgentManage/admin', redirect: '/dataAgentManage/admin/datasources' },
    { path: '/dataAgentManage/admin/knowledge', component: KnowledgePage },
    { path: '/dataAgentManage/admin/:section', component: AdminPage },
    { path: '/dataAgentManage/knowledge', redirect: '/dataAgentManage/admin/knowledge' },
  ],
})

export default router
