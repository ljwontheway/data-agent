import axios from 'axios'
import { message } from 'ant-design-vue'

const getTokenFromCookie = (): string | null => {
  const match = document.cookie.match(/(?:^|;\s*)AUTHORIZATION_TOKEN=([^;]*)/)
  if (!match) return null
  const decoded = decodeURIComponent(match[1]).trim()
  if (decoded.startsWith('Bearer ')) return decoded
  return decoded ? `Bearer ${decoded}` : null
}

const tokenInterceptor = (config: any) => {
  const token = getTokenFromCookie()
  if (token) {
    config.headers.Authorization = token
    config.headers['Authorization'] = token
  } else {
    console.warn('[Auth] Token not found in cookie')
  }
  return config
}

const rbacApi = axios.create({
  baseURL: '/api/rbac-server',
  timeout: 10000,
  headers: { 'Content-Type': 'application/json' },
})

rbacApi.interceptors.request.use(tokenInterceptor)

const LOCAL_MENUS = [
  {
    name: '智能数据分析',
    children: [
      { name: '智能数据分析', url: '/dataAgentManage/chat', icon: 'MessageOutlined' },
      { name: '知识检索', url: '/dataAgentManage/knowledge-search', icon: 'BookOutlined' },
      { name: '仪表盘', url: '/dataAgentManage/dashboard', icon: 'DashboardOutlined' },
      {
        name: '后台管理',
        url: '/dataAgentManage/admin',
        icon: 'SettingOutlined',
        children: [
          { name: '数据源', url: '/dataAgentManage/admin/datasources' },
          { name: '表元数据', url: '/dataAgentManage/admin/tables' },
          { name: '语义模型', url: '/dataAgentManage/admin/semantic-models' },
          { name: '指标定义', url: '/dataAgentManage/admin/metrics' },
          { name: '业务词典', url: '/dataAgentManage/admin/glossary' },
          { name: 'SQL 示例', url: '/dataAgentManage/admin/examples' },
          { name: '维度定义', url: '/dataAgentManage/admin/dimensions' },
          { name: 'Skills', url: '/dataAgentManage/admin/skills' },
          { name: '活跃连接', url: '/dataAgentManage/admin/queries' },
          { name: '知识库管理', url: '/dataAgentManage/admin/knowledge' },
        ],
      },
    ],
  },
]

export const getUserMenus = () => {
  if (import.meta.env.VITE_USE_LOCAL_MENU === 'true') {
    return Promise.resolve({ data: { data: LOCAL_MENUS } })
  }
  return rbacApi.get('/v1/auth/user/menus')
}

const api = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL || '/api/data-agent/api/v1',
  timeout: 300000,
  headers: { 'Content-Type': 'application/json' },
})

api.interceptors.request.use(tokenInterceptor)
api.interceptors.request.use((config) => {
  ;(config as any)._startTime = Date.now()
  return config
})

const errorHandler = (err: any) => {
  const status = err.response?.status
  if (status === 403) {
    message.error('没有权限执行此操作')
  } else if (status && status >= 500) {
    message.error('服务器异常，请稍后重试')
  } else if (!err.response) {
    message.error('网络连接异常，请检查网络')
  }
  return Promise.reject(err)
}

rbacApi.interceptors.response.use((res) => res, errorHandler)

api.interceptors.response.use(
  (res) => {
    const start = (res.config as any)._startTime
    if (start) {
      const duration = Date.now() - start
      if (duration > 10000) {
        console.warn(`[Slow Request] ${res.config.method?.toUpperCase()} ${res.config.url} took ${duration}ms`)
      }
    }
    return res
  },
  errorHandler,
)

export const sendMessage = (
  message: string,
  sessionId?: string,
  dataSource = '',
  dataType?: string,
  data?: any[],
  chatMode = 'analysis',
  sourceMessageId?: number,
) => {
  const body: any = { message, session_id: sessionId, data_source: dataSource, chat_mode: chatMode }
  if (dataType) body.data_type = dataType
  if (data) body.data = data
  if (sourceMessageId) body.source_message_id = sourceMessageId
  return api.post('/chat2/send', body, { timeout: 600000 })
}
export const getSessions = () => api.get('/chat2/sessions')
export const getSessionMessages = (sessionId: string) => api.get(`/chat2/sessions/${sessionId}/messages`)

export const getDataSources = () => api.get('/metadata/datasources')
export const createDataSource = (data: any) => api.post('/metadata/datasources', data)
export const deleteDataSource = (dsId: number) => api.delete(`/metadata/datasources/${dsId}`)
export const testDataSource = (dsId: number) => api.post(`/semantic/datasources/${dsId}/test`)
export const syncDataSource = (dsId: number) => api.post(`/semantic/datasources/${dsId}/sync`)

export const getTables = (dataSourceId?: number, keyword?: string) =>
  api.get('/metadata/tables', { params: { data_source_id: dataSourceId, keyword } })
export const getTableDetail = (tableId: number) => api.get(`/metadata/tables/${tableId}`)
export const createTable = (data: any) => api.post('/metadata/tables', data)
export const importTableDDL = (data: {
  ddl_sql: string
  data_source_id: number
  business_domain?: string
  table_name_cn?: string
  description?: string
  related_table_names?: string[]
}) => api.post('/metadata/tables/import-ddl', data)
export const updateRelatedTables = (tableId: number, relatedTableIds: number[]) =>
  api.put(`/metadata/tables/${tableId}/related-tables`, { related_table_ids: relatedTableIds })
export const updateDimensionMappings = (
  tableId: number,
  mappings: Record<string, { fact_column: string }>
) => api.put(`/metadata/tables/${tableId}/dimension-mappings`, { mappings })
export const deleteTable = (tableId: number) => api.delete(`/metadata/tables/${tableId}`)

export const getMetrics = (keyword?: string) => api.get('/metadata/metrics', { params: { keyword } })
export const createMetric = (data: any) => api.post('/metadata/metrics', data)
export const updateMetric = (metricId: number, data: any) => api.put(`/metadata/metrics/${metricId}`, data)
export const deleteMetric = (metricId: number) => api.delete(`/metadata/metrics/${metricId}`)

export const getGlossary = (keyword?: string) => api.get('/metadata/glossary', { params: { keyword } })
export const createGlossary = (data: any) => api.post('/metadata/glossary', data)
export const deleteGlossary = (glossaryId: number) => api.delete(`/metadata/glossary/${glossaryId}`)

export const getSqlExamples = (keyword?: string) => api.get('/metadata/sql-examples', { params: { keyword } })
export const createSqlExample = (data: any) => api.post('/metadata/sql-examples', data)
export const deleteSqlExample = (exampleId: number) => api.delete(`/metadata/sql-examples/${exampleId}`)
export const batchImportSqlExamples = (items: any[]) => api.post('/metadata/sql-examples/batch', items)
export const batchImportSqlExamplesCsv = (file: File) => {
  const formData = new FormData()
  formData.append('file', file)
  return api.post('/metadata/sql-examples/batch-csv', formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
  })
}
export const syncVectors = () => api.post('/metadata/sync-vectors')
export const syncTableVectors = () => api.post('/metadata/sync-vectors/tables')
export const syncMetricVectors = () => api.post('/metadata/sync-vectors/metrics')
export const getSemanticModels = () => api.get('/semantic/models')
export const createSemanticModel = (data: any) => api.post('/semantic/models', data)
export const deleteSemanticModel = (id: number) => api.delete(`/semantic/models/${id}`)
export const getDataSourceCatalog = (dsId: number) => api.get(`/semantic/datasources/${dsId}/catalog`)
export const generateSemanticDraft = (data: { data_source_id: number, kind: 'model' | 'metric', text: string }) =>
  api.post('/semantic/generate', data)
export const syncGlossaryVectors = () => api.post('/metadata/sync-vectors/glossary')
export const syncSqlExampleVectors = () => api.post('/metadata/sync-vectors/sql-examples')
export const syncDocumentVectors = () => api.post('/knowledge/sync-vectors')

export const getDimensions = (keyword?: string) => api.get('/metadata/dimensions', { params: { keyword } })
export const createDimension = (data: any) => api.post('/metadata/dimensions', data)
export const updateDimension = (dimId: number, data: any) => api.put(`/metadata/dimensions/${dimId}`, data)
export const deleteDimension = (dimId: number) => api.delete(`/metadata/dimensions/${dimId}`)

export const getSqlTemplates = (keyword?: string) => api.get('/metadata/sql-templates', { params: { keyword } })
export const createSqlTemplate = (data: any) => api.post('/metadata/sql-templates', data)
export const updateSqlTemplate = (templateId: number, data: any) => api.put(`/metadata/sql-templates/${templateId}`, data)
export const deleteSqlTemplate = (templateId: number) => api.delete(`/metadata/sql-templates/${templateId}`)

export const uploadKnowledgeDocument = (file: File, title?: string, category?: string, chunkSize?: number, chunkOverlap?: number) => {
  const formData = new FormData()
  formData.append('file', file)
  if (title) formData.append('title', title)
  if (category) formData.append('category', category)
  if (chunkSize) formData.append('chunk_size', String(chunkSize))
  if (chunkOverlap) formData.append('chunk_overlap', String(chunkOverlap))
  return api.post('/knowledge/documents/upload', formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
    timeout: 600000,
  })
}
export const getKnowledgeDocuments = (category?: string) =>
  api.get('/knowledge/documents', { params: category ? { category } : {} })
export const getKnowledgeDocumentDetail = (docId: number) => api.get(`/knowledge/documents/${docId}`)
export const deleteKnowledgeDocument = (docId: number) => api.delete(`/knowledge/documents/${docId}`)

export const getPanels = () => api.get('/dashboard/panels')
export const createPanel = (data: any) => api.post('/dashboard/panels', data)
export const deletePanel = (panelId: number) => api.delete(`/dashboard/panels/${panelId}`)
export const refreshPanel = (panelId: number) => api.post(`/dashboard/panels/${panelId}/refresh`)

export const getSkills = (keyword?: string) => api.get('/skills', { params: { keyword } })
export const toggleSkill = (name: string, enabled: boolean) => api.put(`/skills/${name}/toggle`, { enabled })
export const reloadSkills = () => api.post('/skills/reload')
export const getActiveQueries = () => api.get('/queries/active')
export const cancelActiveQuery = (queryId: string) => api.post(`/queries/${queryId}/cancel`)

export const exportData = (question: string, format = 'csv') =>
  api.post('/export/query', { question, export_format: format }, { responseType: 'blob' })

export const requestAnalysis = (sessionId: string, sourceMessageId: number, prompt: string) =>
  sendMessage(prompt, sessionId, 'clickhouse', 'analysis_request', undefined, 'analysis', sourceMessageId)

export const submitExportTask = (messageId: number) =>
  api.post('/export/messages', { message_id: messageId, format: 'xlsx' })

export const getExportTaskStatus = (taskId: string) =>
  api.get(`/export/tasks/${taskId}`)

export default api
