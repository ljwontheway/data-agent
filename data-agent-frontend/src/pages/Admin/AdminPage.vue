<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { message as antMessage } from 'ant-design-vue'
import {
  getDataSources,
  createDataSource,
  deleteDataSource,
  getTables,
  getTableDetail,
  createTable,
  importTableDDL,
  updateRelatedTables,
  updateDimensionMappings,
  deleteTable,
  getMetrics,
  createMetric,
  updateMetric,
  deleteMetric,
  getGlossary,
  createGlossary,
  deleteGlossary,
  getSqlExamples,
  createSqlExample,
  deleteSqlExample,
  batchImportSqlExamples,
  batchImportSqlExamplesCsv,
  syncTableVectors,
  syncMetricVectors,
  syncGlossaryVectors,
  syncSqlExampleVectors,
  getDimensions,
  createDimension,
  updateDimension,
  deleteDimension,
  getSqlTemplates,
  createSqlTemplate,
  updateSqlTemplate,
  deleteSqlTemplate,
  getSkills,
  toggleSkill,
  reloadSkills,
  getActiveQueries,
  cancelActiveQuery,
  testDataSource,
  syncDataSource,
  getSemanticModels,
  createSemanticModel,
  deleteSemanticModel,
  getDataSourceCatalog,
  generateSemanticDraft,
} from '../../services/api'

const route = useRoute()
const sectionTitles: Record<string, string> = {
  datasources: '数据源',
  tables: '表元数据',
  'semantic-models': '语义模型',
  metrics: '指标定义',
  glossary: '业务词典',
  examples: 'SQL 示例',
  dimensions: '维度定义',
  skills: 'Skills',
  queries: '活跃连接管理',
}
const activeTab = computed(() => String(route.params.section || 'datasources'))
const pageTitle = computed(() => sectionTitles[activeTab.value] || '后台管理')

const dsData = ref<any[]>([])
const dsLoading = ref(false)
const dsModalOpen = ref(false)
const dsForm = ref<any>({
  name: '',
  source_type: 'mysql',
  connection_url: '',
  host: '',
  port: undefined,
  database: '',
  username: '',
  password: '',
})

const tableData = ref<any[]>([])
const tableDataSources = ref<any[]>([])
const tableLoading = ref(false)
const tableKeyword = ref('')
const tableModalOpen = ref(false)
const ddlModalOpen = ref(false)
const ddlImporting = ref(false)
const tableDetailOpen = ref(false)
const tableDetail = ref<any>(null)
const editingRelated = ref(false)
const relatedIds = ref<number[]>([])
const editingDimMappings = ref(false)
const dimMappingRows = ref<{ dim_name: string; fact_column: string }[]>([])
const tableForm = ref<any>({
  data_source_id: undefined,
  schema_name: '',
  table_name: '',
  table_name_cn: '',
  description: '',
  business_domain: '',
  related_tables: [],
})
const ddlForm = ref<any>({
  data_source_id: undefined,
  business_domain: '',
  table_name_cn: '',
  description: '',
  related_table_names: [],
  ddl_sql: '',
})

const metricsData = ref<any[]>([])
const metricsLoading = ref(false)
const metricsKeyword = ref('')
const metricsModalOpen = ref(false)
const metricsEditingId = ref<number | null>(null)
const metricsForm = ref<any>({
  name: '',
  name_cn: '',
  description: '',
  sql_expression: '',
  business_domain: '',
  metric_type: 'SIMPLE',
  aggregation: '',
  field_expression: '',
  filter_condition: '',
  formula: '',
  join_clause: '',
  variables: '',
  source_tables: '',
  time_column: '',
  model_id: undefined,
  aliases: '',
  available_dimensions: [] as string[],
  time_dimension: '',
  depends_on: '',
})

const metricTypeOptions = [
  { value: 'SIMPLE', label: '原子指标' },
  { value: 'FILTER', label: '筛选指标' },
  { value: 'DERIVED', label: '衍生指标' },
]

const emptyMetricForm = () => ({
  name: '', name_cn: '', description: '', sql_expression: '', business_domain: '',
  metric_type: 'SIMPLE', aggregation: '', field_expression: '', filter_condition: '',
  formula: '', join_clause: '', variables: '', source_tables: '', time_column: '',
  model_id: undefined, aliases: '', available_dimensions: [] as string[], time_dimension: '', depends_on: '',
})

const resetMetricsForm = () => {
  metricsEditingId.value = null
  metricsForm.value = emptyMetricForm()
}

const semanticModels = ref<any[]>([])
const semanticModelsLoading = ref(false)
const semanticModelModalOpen = ref(false)
const semanticModelForm = ref<any>({
  name: '',
  label: '',
  description: '',
  data_source_id: undefined,
  primary_table: undefined,
  joins: [] as any[],
})
const catalogTables = ref<any[]>([])
const metricCatalogTables = ref<any[]>([])
const modelPrompt = ref('')
const metricPrompt = ref('')
const generatingModel = ref(false)
const generatingMetric = ref(false)

const glossaryData = ref<any[]>([])
const glossaryLoading = ref(false)
const glossaryKeyword = ref('')
const glossaryModalOpen = ref(false)
const glossaryForm = ref<any>({ term: '', mapped_field: '', description: '' })

const examplesData = ref<any[]>([])
const examplesLoading = ref(false)
const examplesKeyword = ref('')
const examplesModalOpen = ref(false)
const batchModalOpen = ref(false)
const batchJson = ref('')
const examplesImporting = ref(false)
const examplesSyncing = ref(false)
const tablesSyncing = ref(false)
const metricsSyncing = ref(false)
const glossarySyncing = ref(false)
const examplesForm = ref<any>({
  question: '',
  sql: '',
  data_source_type: 'clickhouse',
  is_verified: false,
})

const dimensionsData = ref<any[]>([])
const dimensionsLoading = ref(false)
const dimensionsKeyword = ref('')
const dimensionsModalOpen = ref(false)
const dimensionsEditingId = ref<number | null>(null)
const dimensionsForm = ref<any>({
  name: '', name_cn: '', dim_table: '', dim_key: '', dim_label: '', description: '',
})

const resetDimensionsForm = () => {
  dimensionsEditingId.value = null
  dimensionsForm.value = { name: '', name_cn: '', dim_table: '', dim_key: '', dim_label: '', description: '' }
}

const templatesData = ref<any[]>([])
const templatesLoading = ref(false)
const templatesKeyword = ref('')
const templatesModalOpen = ref(false)
const templatesEditingId = ref<number | null>(null)
const templatesForm = ref<any>({
  name: '', name_cn: '', description: '', example_questions: '', output_metrics: '',
  template_sql: '', variables_schema: '', business_domain: '', data_source_type: 'clickhouse',
})

const resetTemplatesForm = () => {
  templatesEditingId.value = null
  templatesForm.value = {
    name: '', name_cn: '', description: '', example_questions: '', output_metrics: '',
    template_sql: '', variables_schema: '', business_domain: '', data_source_type: 'clickhouse',
  }
}

const skillsData = ref<any[]>([])
const skillsLoading = ref(false)
const skillsKeyword = ref('')
const skillsReloading = ref(false)
const skillDetailOpen = ref(false)
const skillDetail = ref<any>(null)

const queriesData = ref<any[]>([])
const queriesLoading = ref(false)
const queryCancellingId = ref('')

const categoryColors: Record<string, string> = {
  analysis: 'blue',
  monitoring: 'orange',
  export: 'green',
  etl: 'purple',
  tool: 'cyan',
  custom: 'default',
}

const normalizeKeyword = (keyword: string) => {
  const normalized = keyword.trim()
  return normalized || undefined
}

const handleTableKeywordChange = (value: string) => {
  if (!value) loadTables('')
}

const handleMetricsKeywordChange = (value: string) => {
  if (!value) loadMetrics('')
}

const handleGlossaryKeywordChange = (value: string) => {
  if (!value) loadGlossary('')
}

const handleExamplesKeywordChange = (value: string) => {
  if (!value) loadExamples('')
}

const handleDimensionsKeywordChange = (value: string) => {
  if (!value) loadDimensions('')
}

const handleTemplatesKeywordChange = (value: string) => {
  if (!value) loadTemplates('')
}

const handleSkillsKeywordChange = (value: string) => {
  if (!value) loadSkillsData('')
}

const loadDataSources = async () => {
  dsLoading.value = true
  try {
    const res = await getDataSources()
    dsData.value = res.data || []
    tableDataSources.value = res.data || []
  } catch {
    antMessage.error('加载失败')
  } finally {
    dsLoading.value = false
  }
}

const createDataSourceSubmit = async () => {
  if (!dsForm.value.name || !dsForm.value.source_type) {
    antMessage.warning('请填写数据源名称和类型')
    return
  }
  try {
    await createDataSource(dsForm.value)
    antMessage.success('创建成功')
    dsModalOpen.value = false
    dsForm.value = { name: '', source_type: 'clickhouse', host: '', port: undefined, database: '', username: '', password: '' }
    loadDataSources()
  } catch {
    antMessage.error('创建失败')
  }
}

const testDataSourceSubmit = async (id: number) => {
  try {
    await testDataSource(id)
    antMessage.success('连通性测试通过，已从数据库读取表结构')
    loadDataSources()
    loadTables()
  } catch (err: any) {
    antMessage.error(err?.response?.data?.detail || '连通性测试失败')
  }
}

const syncDataSourceSubmit = async (id: number) => {
  try {
    const res = await syncDataSource(id)
    antMessage.success(`已同步 ${res.data.tables} 张表`)
    loadTables()
  } catch (err: any) {
    antMessage.error(err?.response?.data?.detail || '同步失败')
  }
}

const deleteDataSourceSubmit = async (id: number) => {
  try {
    await deleteDataSource(id)
    antMessage.success('删除成功')
    loadDataSources()
  } catch {
    antMessage.error('删除失败')
  }
}

const loadTables = async (keyword = tableKeyword.value) => {
  tableLoading.value = true
  try {
    const res = await getTables(undefined, normalizeKeyword(keyword))
    tableData.value = res.data || []
  } catch {
    antMessage.error('加载失败')
  } finally {
    tableLoading.value = false
  }
}

const createTableSubmit = async () => {
  if (!tableForm.value.data_source_id || !tableForm.value.table_name) {
    antMessage.warning('请填写必填项')
    return
  }
  try {
    await createTable(tableForm.value)
    antMessage.success('创建成功')
    tableModalOpen.value = false
    tableForm.value = {
      data_source_id: undefined,
      schema_name: '',
      table_name: '',
      table_name_cn: '',
      description: '',
      business_domain: '',
      related_tables: [],
    }
    loadTables()
  } catch {
    antMessage.error('创建失败')
  }
}

const importDDLSubmit = async () => {
  if (!ddlForm.value.data_source_id || !ddlForm.value.ddl_sql || !ddlForm.value.table_name_cn || !ddlForm.value.description) {
    antMessage.warning('请填写数据源、中文名、描述和 DDL SQL')
    return
  }
  try {
    ddlImporting.value = true
    const res = await importTableDDL({
      ddl_sql: ddlForm.value.ddl_sql,
      data_source_id: Number(ddlForm.value.data_source_id),
      business_domain: ddlForm.value.business_domain || '',
      table_name_cn: ddlForm.value.table_name_cn,
      description: ddlForm.value.description,
      related_table_names: ddlForm.value.related_table_names || [],
    })
    const { created, skipped } = res.data
    if (created > 0) {
      antMessage.success(`成功导入 ${created} 张表${skipped > 0 ? `，跳过 ${skipped} 张已存在的表` : ''}`)
    } else if (skipped > 0) {
      antMessage.warning(`全部 ${skipped} 张表已存在，无新增`)
    }
    ddlModalOpen.value = false
    ddlForm.value = {
      data_source_id: undefined,
      business_domain: '',
      table_name_cn: '',
      description: '',
      related_table_names: [],
      ddl_sql: '',
    }
    loadTables()
  } catch (error: any) {
    antMessage.error(`DDL 导入失败: ${error.response?.data?.detail || error.message || '请检查 SQL 格式'}`)
  } finally {
    ddlImporting.value = false
  }
}

const showTableDetail = async (tableId: number) => {
  try {
    const res = await getTableDetail(tableId)
    tableDetail.value = res.data
    editingRelated.value = false
    editingDimMappings.value = false
    relatedIds.value = (res.data.related_tables || []).map((rt: any) => rt.id)
    const dm = res.data.dimension_mappings || {}
    dimMappingRows.value = Object.entries(dm).map(([dim_name, v]: [string, any]) => ({
      dim_name,
      fact_column: v?.fact_column || '',
    }))
    tableDetailOpen.value = true
  } catch {
    antMessage.error('加载详情失败')
  }
}

const saveDimMappings = async () => {
  if (!tableDetail.value) return
  try {
    const mappings: Record<string, { fact_column: string }> = {}
    for (const row of dimMappingRows.value) {
      if (row.dim_name && row.fact_column) {
        mappings[row.dim_name] = { fact_column: row.fact_column }
      }
    }
    await updateDimensionMappings(tableDetail.value.id, mappings)
    antMessage.success('维度映射更新成功')
    editingDimMappings.value = false
    await showTableDetail(tableDetail.value.id)
  } catch {
    antMessage.error('更新失败')
  }
}

const saveRelatedTables = async () => {
  if (!tableDetail.value) return
  try {
    await updateRelatedTables(tableDetail.value.id, relatedIds.value)
    antMessage.success('关联维表更新成功')
    editingRelated.value = false
    await showTableDetail(tableDetail.value.id)
    loadTables()
  } catch {
    antMessage.error('更新失败')
  }
}

const deleteTableSubmit = async (tableId: number) => {
  try {
    await deleteTable(tableId)
    antMessage.success('删除成功')
    loadTables()
  } catch {
    antMessage.error('删除失败')
  }
}

const loadMetrics = async (keyword = metricsKeyword.value) => {
  metricsLoading.value = true
  try {
    const res = await getMetrics(normalizeKeyword(keyword))
    metricsData.value = res.data || []
  } catch {
    antMessage.error('加载失败')
  } finally {
    metricsLoading.value = false
  }
}

const openMetricEdit = (record: any) => {
  metricsEditingId.value = record.id
  let available: string[] = []
  try {
    const parsed = JSON.parse(record.available_dimensions || '[]')
    available = Array.isArray(parsed) ? parsed : []
  } catch {
    available = []
  }
  metricsForm.value = {
    name: record.name || '',
    name_cn: record.name_cn || '',
    description: record.description || '',
    sql_expression: record.expr || record.sql_expression || '',
    business_domain: record.business_domain || '',
    metric_type: record.metric_type || 'SIMPLE',
    aggregation: record.aggregation || '',
    field_expression: record.field_expression || '',
    filter_condition: record.metric_filter || record.filter_condition || '',
    formula: record.formula || '',
    join_clause: record.join_clause || '',
    variables: record.variables || '',
    source_tables: record.source_tables || '',
    time_column: record.time_column || '',
    model_id: record.model_id,
    aliases: record.aliases || '',
    available_dimensions: available,
    time_dimension: record.time_dimension || '',
    depends_on: record.depends_on || '',
  }
  metricsModalOpen.value = true
}

const metricPayload = () => {
  const form = metricsForm.value
  const model = semanticModels.value.find((item) => item.id === form.model_id)
  const aliases = Array.isArray(form.aliases)
    ? form.aliases
    : String(form.aliases || '').split(/[,，]/).map((item: string) => item.trim()).filter(Boolean)
  const sourceTables = form.source_tables || (model ? JSON.stringify([model.primary_table]) : '')
  return {
    ...form,
    expr: form.sql_expression,
    aliases: JSON.stringify(aliases),
    available_dimensions: JSON.stringify(form.available_dimensions || []),
    metric_filter: form.filter_condition,
    source_tables: sourceTables,
    data_source_id: model?.data_source_id,
  }
}

const createMetricSubmit = async () => {
  if (!metricsForm.value.name) {
    antMessage.warning('请填写指标名')
    return
  }
  if (!metricsForm.value.model_id) {
    antMessage.warning('请选择语义模型')
    return
  }
  try {
    const payload = metricPayload()
    if (metricsEditingId.value) {
      const { name, ...updateData } = payload
      await updateMetric(metricsEditingId.value, updateData)
      antMessage.success('更新成功')
    } else {
      await createMetric(payload)
      antMessage.success('创建成功')
    }
    metricsModalOpen.value = false
    resetMetricsForm()
    loadMetrics()
  } catch {
    antMessage.error(metricsEditingId.value ? '更新失败' : '创建失败')
  }
}

const loadSemanticModels = async () => {
  semanticModelsLoading.value = true
  try {
    const res = await getSemanticModels()
    semanticModels.value = res.data || []
  } catch {
    antMessage.error('加载语义模型失败')
  } finally {
    semanticModelsLoading.value = false
  }
}

const resetSemanticModelForm = () => {
  semanticModelForm.value = {
    name: '', label: '', description: '', data_source_id: undefined, primary_table: undefined, joins: [],
  }
  catalogTables.value = []
  modelPrompt.value = ''
}

const tableLabel = (table: any) => `${table.table_name_cn ? table.table_name_cn + ' / ' : ''}${table.full_name}`

const columnsOf = (fullName?: string) => catalogTables.value.find((item) => item.full_name === fullName)?.columns || []

const loadMetricCatalog = async (modelId?: number) => {
  metricCatalogTables.value = []
  const model = semanticModels.value.find((item) => item.id === modelId)
  if (!model?.data_source_id) return
  try {
    const res = await getDataSourceCatalog(model.data_source_id)
    metricCatalogTables.value = res.data || []
  } catch {
    antMessage.error('读取模型字段失败，请先测试数据源连接')
  }
}

watch(
  () => [metricsForm.value.model_id, semanticModels.value.length],
  () => { loadMetricCatalog(metricsForm.value.model_id) },
)

const metricDimensionOptions = computed(() => {
  const model = semanticModels.value.find((item) => item.id === metricsForm.value.model_id)
  const tableNames = new Set<string>()
  if (model?.primary_table) tableNames.add(model.primary_table)
  for (const join of model?.joins || []) {
    if (join?.table) tableNames.add(join.table)
  }
  const options: { value: string, label: string, type: string }[] = []
  const seen = new Set<string>()
  const tables = metricCatalogTables.value.filter((item) => tableNames.has(item.full_name) || tableNames.has(item.table_name))
  for (const table of tables) {
    for (const column of table.columns || []) {
      if (!column?.name || seen.has(column.name)) continue
      seen.add(column.name)
      options.push({
        value: column.name,
        label: column.name_cn ? `${column.name_cn}（${column.name}）` : column.name,
        type: column.type || '',
      })
    }
  }
  if (options.length === 0) {
    for (const dim of dimensionsData.value) {
      if (!dim?.name || seen.has(dim.name)) continue
      seen.add(dim.name)
      options.push({
        value: dim.name,
        label: dim.name_cn ? `${dim.name_cn}（${dim.name}）` : dim.name,
        type: '',
      })
    }
  }
  return options
})

const timeDimensionOptions = computed(() => {
  const timed = metricDimensionOptions.value.filter((item) => /date|time/i.test(item.type) || /日期|时间/.test(item.label))
  return timed.length ? timed : metricDimensionOptions.value
})

const loadCatalog = async (dataSourceId?: number) => {
  catalogTables.value = []
  if (!dataSourceId) return
  try {
    const res = await getDataSourceCatalog(dataSourceId)
    catalogTables.value = res.data || []
  } catch {
    antMessage.error('读取数据目录失败，请先测试连接')
  }
}

const addModelJoin = () => {
  semanticModelForm.value.joins.push({ table: undefined, left_column: undefined, right_column: undefined, dedupe: false })
}

const createSemanticModelSubmit = async () => {
  if (!semanticModelForm.value.name || !semanticModelForm.value.data_source_id || !semanticModelForm.value.primary_table) {
    antMessage.warning('请填写模型名称、数据源和主表')
    return
  }
  const primary = semanticModelForm.value.primary_table
  const joins = semanticModelForm.value.joins
    .filter((item: any) => item.table && item.left_column && item.right_column)
    .map((item: any) => ({
      table: item.table,
      left: `${primary}.${item.left_column}`,
      right: `${item.table}.${item.right_column}`,
      dedupe_keys: item.dedupe ? [item.right_column] : [],
    }))
  try {
    await createSemanticModel({
      name: semanticModelForm.value.name,
      label: semanticModelForm.value.label,
      description: semanticModelForm.value.description,
      data_source_id: semanticModelForm.value.data_source_id,
      primary_table: primary,
      joins,
    })
    antMessage.success('语义模型已创建')
    semanticModelModalOpen.value = false
    resetSemanticModelForm()
    loadSemanticModels()
  } catch {
    antMessage.error('创建语义模型失败')
  }
}

const generateModelDraft = async () => {
  if (!semanticModelForm.value.data_source_id || !modelPrompt.value.trim()) {
    antMessage.warning('请先选择数据源，并描述要创建的模型')
    return
  }
  generatingModel.value = true
  try {
    const res = await generateSemanticDraft({
      data_source_id: semanticModelForm.value.data_source_id,
      kind: 'model',
      text: modelPrompt.value,
    })
    const draft = res.data.draft || {}
    semanticModelForm.value.name = draft.name || semanticModelForm.value.name
    semanticModelForm.value.label = draft.label || ''
    semanticModelForm.value.description = draft.description || ''
    semanticModelForm.value.primary_table = draft.primary_table
    semanticModelForm.value.joins = (draft.joins || []).map((item: any) => ({
      table: item.table,
      left_column: item.left_column,
      right_column: item.right_column,
      dedupe: !!item.dedupe,
    }))
    const warnings = res.data.warnings || []
    antMessage.success(warnings.length ? `已生成草稿，请核对：${warnings.join('；')}` : '已生成草稿，请核对后保存')
  } catch (err: any) {
    antMessage.error(err?.response?.data?.detail || '生成失败')
  } finally {
    generatingModel.value = false
  }
}

const generateMetricDraft = async () => {
  const model = semanticModels.value.find((item) => item.id === metricsForm.value.model_id)
  if (!model || !metricPrompt.value.trim()) {
    antMessage.warning('请先选择语义模型，并描述要创建的指标')
    return
  }
  generatingMetric.value = true
  try {
    const res = await generateSemanticDraft({
      data_source_id: model.data_source_id,
      kind: 'metric',
      text: metricPrompt.value,
    })
    const draft = res.data.draft || {}
    metricsForm.value.name = draft.name || metricsForm.value.name
    metricsForm.value.name_cn = draft.name_cn || ''
    metricsForm.value.description = draft.description || ''
    metricsForm.value.metric_type = draft.metric_type || 'SIMPLE'
    metricsForm.value.sql_expression = draft.expr || ''
    metricsForm.value.aliases = Array.isArray(draft.aliases) ? draft.aliases.join(', ') : (draft.aliases || '')
    metricsForm.value.available_dimensions = draft.available_dimensions || []
    metricsForm.value.time_dimension = draft.time_dimension || ''
    if (draft.model_id) metricsForm.value.model_id = draft.model_id
    antMessage.success('已生成指标草稿，请核对后保存')
  } catch (err: any) {
    antMessage.error(err?.response?.data?.detail || '生成失败')
  } finally {
    generatingMetric.value = false
  }
}

const deleteSemanticModelSubmit = async (id: number) => {
  try {
    await deleteSemanticModel(id)
    antMessage.success('已删除')
    loadSemanticModels()
  } catch {
    antMessage.error('删除失败')
  }
}

const modelName = (modelId: number) => semanticModels.value.find((item) => item.id === modelId)?.label
  || semanticModels.value.find((item) => item.id === modelId)?.name
  || '-'

const deleteMetricSubmit = async (id: number) => {
  try {
    await deleteMetric(id)
    antMessage.success('删除成功')
    loadMetrics()
  } catch {
    antMessage.error('删除失败')
  }
}

const loadGlossary = async (keyword = glossaryKeyword.value) => {
  glossaryLoading.value = true
  try {
    const res = await getGlossary(normalizeKeyword(keyword))
    glossaryData.value = res.data || []
  } catch {
    antMessage.error('加载失败')
  } finally {
    glossaryLoading.value = false
  }
}

const createGlossarySubmit = async () => {
  if (!glossaryForm.value.term) {
    antMessage.warning('请填写业务术语')
    return
  }
  try {
    await createGlossary(glossaryForm.value)
    antMessage.success('创建成功')
    glossaryModalOpen.value = false
    glossaryForm.value = { term: '', mapped_field: '', description: '' }
    loadGlossary()
  } catch {
    antMessage.error('创建失败')
  }
}

const deleteGlossarySubmit = async (id: number) => {
  try {
    await deleteGlossary(id)
    antMessage.success('删除成功')
    loadGlossary()
  } catch {
    antMessage.error('删除失败')
  }
}

const loadExamples = async (keyword = examplesKeyword.value) => {
  examplesLoading.value = true
  try {
    const res = await getSqlExamples(normalizeKeyword(keyword))
    examplesData.value = res.data || []
  } catch {
    antMessage.error('加载失败')
  } finally {
    examplesLoading.value = false
  }
}

const createExampleSubmit = async () => {
  if (!examplesForm.value.question || !examplesForm.value.sql) {
    antMessage.warning('请填写问题和 SQL')
    return
  }
  try {
    await createSqlExample(examplesForm.value)
    antMessage.success('创建成功')
    examplesModalOpen.value = false
    examplesForm.value = { question: '', sql: '', data_source_type: 'clickhouse', is_verified: false }
    loadExamples()
  } catch {
    antMessage.error('创建失败')
  }
}

const batchImportByJson = async () => {
  try {
    examplesImporting.value = true
    const items = JSON.parse(batchJson.value)
    if (!Array.isArray(items) || items.length === 0) {
      antMessage.error('请输入有效的 JSON 数组')
      return
    }
    const res = await batchImportSqlExamples(items)
    antMessage.success(`成功导入 ${res.data.imported} 条，向量化 ${res.data.vectorized} 条`)
    batchModalOpen.value = false
    batchJson.value = ''
    loadExamples()
  } catch (error: any) {
    antMessage.error(`导入失败: ${error.message || '请检查 JSON 格式'}`)
  } finally {
    examplesImporting.value = false
  }
}

const batchImportByCsv = async (file: File) => {
  try {
    examplesImporting.value = true
    const res = await batchImportSqlExamplesCsv(file)
    antMessage.success(`成功导入 ${res.data.imported} 条，向量化 ${res.data.vectorized} 条`)
    loadExamples()
  } catch (error: any) {
    antMessage.error(`CSV 导入失败: ${error.response?.data?.detail || error.message}`)
  } finally {
    examplesImporting.value = false
  }
  return false
}

const deleteExampleSubmit = async (id: number) => {
  try {
    await deleteSqlExample(id)
    antMessage.success('删除成功')
    loadExamples()
  } catch {
    antMessage.error('删除失败')
  }
}

const makeSyncHandler = (syncFn: () => Promise<any>, loadingRef: { value: boolean }, label: string) => {
  return async () => {
    try {
      loadingRef.value = true
      await syncFn()
      antMessage.success(`${label}向量同步完成`)
    } catch (error: any) {
      antMessage.error(`同步失败: ${error.response?.data?.detail || error.message}`)
    } finally {
      loadingRef.value = false
    }
  }
}

const handleSyncTables = makeSyncHandler(syncTableVectors, tablesSyncing, '表元数据')
const handleSyncMetrics = makeSyncHandler(syncMetricVectors, metricsSyncing, '指标定义')
const handleSyncGlossary = makeSyncHandler(syncGlossaryVectors, glossarySyncing, '业务词典')
const handleSyncExamples = makeSyncHandler(syncSqlExampleVectors, examplesSyncing, 'SQL 示例')

const loadDimensions = async (keyword = dimensionsKeyword.value) => {
  dimensionsLoading.value = true
  try {
    const res = await getDimensions(normalizeKeyword(keyword))
    dimensionsData.value = res.data || []
  } catch {
    antMessage.error('加载维度列表失败')
  } finally {
    dimensionsLoading.value = false
  }
}

const openDimensionEdit = (record: any) => {
  dimensionsEditingId.value = record.id
  dimensionsForm.value = {
    name: record.name || '',
    name_cn: record.name_cn || '',
    dim_table: record.dim_table || '',
    dim_key: record.dim_key || '',
    dim_label: record.dim_label || '',
    description: record.description || '',
  }
  dimensionsModalOpen.value = true
}

const createDimensionSubmit = async () => {
  if (!dimensionsForm.value.name) {
    antMessage.warning('请填写维度标识名')
    return
  }
  try {
    if (dimensionsEditingId.value) {
      const { name, ...updateData } = dimensionsForm.value
      await updateDimension(dimensionsEditingId.value, updateData)
      antMessage.success('更新成功')
    } else {
      await createDimension(dimensionsForm.value)
      antMessage.success('创建成功')
    }
    dimensionsModalOpen.value = false
    resetDimensionsForm()
    loadDimensions()
  } catch {
    antMessage.error(dimensionsEditingId.value ? '更新失败' : '创建失败')
  }
}

const deleteDimensionSubmit = async (id: number) => {
  try {
    await deleteDimension(id)
    antMessage.success('删除成功')
    loadDimensions()
  } catch {
    antMessage.error('删除失败')
  }
}

const loadTemplates = async (keyword = templatesKeyword.value) => {
  templatesLoading.value = true
  try {
    const res = await getSqlTemplates(normalizeKeyword(keyword))
    templatesData.value = res.data || []
  } catch {
    antMessage.error('加载模板列表失败')
  } finally {
    templatesLoading.value = false
  }
}

const displayExampleQuestions = (raw: string): string => {
  if (!raw || !raw.trim()) return ''
  try {
    const parsed = JSON.parse(raw)
    if (Array.isArray(parsed)) return parsed.join(', ')
  } catch { /* not JSON, return as-is */ }
  return raw
}

const openTemplateEdit = (record: any) => {
  templatesEditingId.value = record.id
  templatesForm.value = {
    name: record.name || '',
    name_cn: record.name_cn || '',
    description: record.description || '',
    example_questions: displayExampleQuestions(record.example_questions || ''),
    output_metrics: record.output_metrics || '',
    template_sql: record.template_sql || '',
    variables_schema: record.variables_schema || '',
    business_domain: record.business_domain || '',
    data_source_type: record.data_source_type || 'clickhouse',
  }
  templatesModalOpen.value = true
}

const normalizeExampleQuestions = (raw: string): string => {
  if (!raw || !raw.trim()) return '[]'
  try {
    const parsed = JSON.parse(raw)
    if (Array.isArray(parsed)) return raw
  } catch { /* not valid JSON, convert below */ }
  const arr = raw.split(/[,，\n]/).map(s => s.trim()).filter(Boolean)
  return JSON.stringify(arr)
}

const createTemplateSubmit = async () => {
  if (!templatesForm.value.name) {
    antMessage.warning('请填写模板标识名')
    return
  }
  const payload = {
    ...templatesForm.value,
    example_questions: normalizeExampleQuestions(templatesForm.value.example_questions),
  }
  try {
    if (templatesEditingId.value) {
      const { name, ...updateData } = payload
      await updateSqlTemplate(templatesEditingId.value, updateData)
      antMessage.success('更新成功')
    } else {
      await createSqlTemplate(payload)
      antMessage.success('创建成功')
    }
    templatesModalOpen.value = false
    resetTemplatesForm()
    loadTemplates()
  } catch {
    antMessage.error(templatesEditingId.value ? '更新失败' : '创建失败')
  }
}

const toggleTemplateActive = async (record: any) => {
  try {
    await updateSqlTemplate(record.id, { is_active: !record.is_active })
    antMessage.success(`模板已${!record.is_active ? '启用' : '禁用'}`)
    loadTemplates()
  } catch {
    antMessage.error('操作失败')
  }
}

const deleteTemplateSubmit = async (id: number) => {
  try {
    await deleteSqlTemplate(id)
    antMessage.success('删除成功')
    loadTemplates()
  } catch {
    antMessage.error('删除失败')
  }
}

const loadSkillsData = async (keyword = skillsKeyword.value) => {
  skillsLoading.value = true
  try {
    const res = await getSkills(normalizeKeyword(keyword))
    skillsData.value = res.data || []
  } catch {
    antMessage.error('加载 Skills 列表失败')
  } finally {
    skillsLoading.value = false
  }
}

const toggleSkillStatus = async (name: string, enabled: boolean) => {
  try {
    await toggleSkill(name, enabled)
    antMessage.success(`${name} 已${enabled ? '启用' : '禁用'}`)
    loadSkillsData()
  } catch {
    antMessage.error('操作失败')
  }
}

const reloadSkillsData = async () => {
  try {
    skillsReloading.value = true
    const res = await reloadSkills()
    antMessage.success(`Skills 重新加载完成，共 ${res.data.skill_count} 个`)
    loadSkillsData()
  } catch {
    antMessage.error('重新加载失败')
  } finally {
    skillsReloading.value = false
  }
}

const loadActiveQueries = async () => {
  queriesLoading.value = true
  try {
    const res = await getActiveQueries()
    queriesData.value = res.data || []
  } catch {
    antMessage.error('加载活跃查询失败')
  } finally {
    queriesLoading.value = false
  }
}

const cancelQuerySubmit = async (queryId: string) => {
  try {
    queryCancellingId.value = queryId
    await cancelActiveQuery(queryId)
    antMessage.success('已提交 Kill 请求')
    loadActiveQueries()
  } catch (error: any) {
    antMessage.error(`取消失败: ${error.response?.data?.detail || error.message || '请稍后重试'}`)
  } finally {
    queryCancellingId.value = ''
  }
}

const formatMemoryBytes = (bytes?: number) => {
  if (!bytes) return '-'
  const units = ['B', 'KB', 'MB', 'GB', 'TB']
  let value = bytes
  let unitIndex = 0
  while (value >= 1024 && unitIndex < units.length - 1) {
    value /= 1024
    unitIndex += 1
  }
  return `${value >= 10 || unitIndex === 0 ? value.toFixed(0) : value.toFixed(1)} ${units[unitIndex]}`
}

watch(activeTab, (tab) => {
  if (tab === 'queries') {
    loadActiveQueries()
  }
}, { immediate: true })

onMounted(() => {
  loadDataSources()
  loadTables()
  loadMetrics()
  loadSemanticModels()
  loadGlossary()
  loadExamples()
  loadDimensions()
  loadTemplates()
  loadSkillsData()
})
</script>

<template>
  <div style="padding: 24px">
    <a-typography-title :level="4" style="margin-bottom: 16px">{{ pageTitle }}</a-typography-title>
    <a-card>
      <a-tabs :activeKey="activeTab" :tab-bar-style="{ display: 'none' }">
        <a-tab-pane key="datasources" tab="数据源">
          <a-space style="margin-bottom: 16px">
            <a-button type="primary" @click="dsModalOpen = true">添加数据源</a-button>
          </a-space>
          <a-table :data-source="dsData" :loading="dsLoading" row-key="id" size="small">
            <a-table-column title="名称" data-index="name" />
            <a-table-column title="类型" data-index="source_type">
              <template #default="{ text }">
                <a-tag :color="text === 'clickhouse' ? 'blue' : 'green'">{{ text }}</a-tag>
              </template>
            </a-table-column>
            <a-table-column title="地址" data-index="host" />
            <a-table-column title="端口" data-index="port" />
            <a-table-column title="数据库" data-index="database" />
            <a-table-column title="状态" data-index="is_active">
              <template #default="{ text }">
                <a-tag :color="text ? 'green' : 'red'">{{ text ? '启用' : '禁用' }}</a-tag>
              </template>
            </a-table-column>
            <a-table-column title="操作">
              <template #default="{ record }">
                <a-button size="small" @click="testDataSourceSubmit(record.id)">测试</a-button>
                <a-button size="small" @click="syncDataSourceSubmit(record.id)">同步表结构</a-button>
                <a-popconfirm title="确认删除该数据源？关联的表也会一并删除。" ok-text="删除" cancel-text="取消" @confirm="deleteDataSourceSubmit(record.id)">
                  <a-button size="small" danger>删除</a-button>
                </a-popconfirm>
              </template>
            </a-table-column>
          </a-table>
        </a-tab-pane>

        <a-tab-pane key="tables" tab="表元数据">
          <a-space style="margin-bottom: 16px">
            <a-button type="primary" @click="tableModalOpen = true">添加表</a-button>
            <a-button @click="ddlModalOpen = true">DDL 导入</a-button>
            <a-button :loading="tablesSyncing" @click="handleSyncTables">向量同步</a-button>
            <a-input-search
              v-model:value="tableKeyword"
              allow-clear
              placeholder="按名称/关键词查询"
              style="width: 240px"
              @search="loadTables(tableKeyword)"
              @update:value="handleTableKeywordChange"
            />
          </a-space>
          <a-table :data-source="tableData" :loading="tableLoading" row-key="id" size="small">
            <a-table-column title="Schema" data-index="schema_name" />
            <a-table-column title="表名" data-index="table_name" />
            <a-table-column title="中文名" data-index="table_name_cn" />
            <a-table-column title="业务域" data-index="business_domain" />
            <a-table-column title="字段数" data-index="column_count" />
            <a-table-column title="关联维表" data-index="related_tables">
              <template #default="{ text }">
                <a-tag v-if="text?.length > 0" color="blue">{{ text.length }} 张</a-tag>
                <span v-else>-</span>
              </template>
            </a-table-column>
            <a-table-column title="操作">
              <template #default="{ record }">
                <a-space size="small">
                  <a-button size="small" @click="showTableDetail(record.id)">详情</a-button>
                  <a-popconfirm title="确认删除该表及其所有字段？" ok-text="删除" cancel-text="取消" @confirm="deleteTableSubmit(record.id)">
                    <a-button size="small" danger>删除</a-button>
                  </a-popconfirm>
                </a-space>
              </template>
            </a-table-column>
          </a-table>
        </a-tab-pane>

        <a-tab-pane key="semantic-models" tab="语义模型">
          <a-space style="margin-bottom: 16px">
            <a-button type="primary" @click="resetSemanticModelForm(); semanticModelModalOpen = true">添加语义模型</a-button>
          </a-space>
          <a-typography-paragraph type="secondary">
            语义模型描述一个分析主题用哪些表、按什么键关联。指标必须挂在某个语义模型上。
          </a-typography-paragraph>
          <a-table :data-source="semanticModels" :loading="semanticModelsLoading" row-key="id" size="small">
            <a-table-column title="名称" data-index="name" />
            <a-table-column title="中文名" data-index="label" />
            <a-table-column title="数据源" data-index="data_source_id">
              <template #default="{ text }">
                {{ dsData.find((item) => item.id === text)?.name || text }}
              </template>
            </a-table-column>
            <a-table-column title="主表" data-index="primary_table" />
            <a-table-column title="说明" data-index="description" ellipsis />
            <a-table-column title="操作" width="100">
              <template #default="{ record }">
                <a-popconfirm title="确认删除该语义模型？" ok-text="删除" cancel-text="取消" @confirm="deleteSemanticModelSubmit(record.id)">
                  <a-button size="small" danger>删除</a-button>
                </a-popconfirm>
              </template>
            </a-table-column>
          </a-table>
        </a-tab-pane>

        <a-tab-pane key="metrics" tab="指标定义">
          <a-space style="margin-bottom: 16px">
            <a-button type="primary" @click="resetMetricsForm(); metricsModalOpen = true">添加指标</a-button>
            <a-button :loading="metricsSyncing" @click="handleSyncMetrics">向量同步</a-button>
            <a-input-search
              v-model:value="metricsKeyword"
              allow-clear
              placeholder="按名称/关键词查询"
              style="width: 240px"
              @search="loadMetrics(metricsKeyword)"
              @update:value="handleMetricsKeywordChange"
            />
          </a-space>
          <a-table :data-source="metricsData" :loading="metricsLoading" row-key="id" size="small">
            <a-table-column title="指标名" data-index="name" />
            <a-table-column title="中文名" data-index="name_cn" />
            <a-table-column title="语义模型" data-index="model_id">
              <template #default="{ text }">{{ modelName(text) }}</template>
            </a-table-column>
            <a-table-column title="类型" data-index="metric_type" width="90">
              <template #default="{ text }">
                <a-tag :color="text === 'SIMPLE' || text === 'atomic' ? 'blue' : text === 'DERIVED' || text === 'derived' ? 'orange' : 'purple'">
                  {{ text === 'SIMPLE' || text === 'atomic' ? '原子' : text === 'FILTER' ? '筛选' : text === 'DERIVED' || text === 'derived' ? '衍生' : text || '-' }}
                </a-tag>
              </template>
            </a-table-column>
            <a-table-column title="描述" data-index="description" ellipsis />
            <a-table-column title="SQL表达式" data-index="sql_expression" ellipsis />
            <a-table-column title="来源表" data-index="source_tables" ellipsis />
            <a-table-column title="业务域" data-index="business_domain" />
            <a-table-column title="操作" width="130">
              <template #default="{ record }">
                <a-space size="small">
                  <a-button size="small" @click="openMetricEdit(record)">编辑</a-button>
                  <a-popconfirm title="确认删除该指标？" ok-text="删除" cancel-text="取消" @confirm="deleteMetricSubmit(record.id)">
                    <a-button size="small" danger>删除</a-button>
                  </a-popconfirm>
                </a-space>
              </template>
            </a-table-column>
          </a-table>
        </a-tab-pane>

        <a-tab-pane key="glossary" tab="业务词典">
          <a-space style="margin-bottom: 16px">
            <a-button type="primary" @click="glossaryModalOpen = true">添加术语</a-button>
            <a-button :loading="glossarySyncing" @click="handleSyncGlossary">向量同步</a-button>
            <a-input-search
              v-model:value="glossaryKeyword"
              allow-clear
              placeholder="按名称/关键词查询"
              style="width: 240px"
              @search="loadGlossary(glossaryKeyword)"
              @update:value="handleGlossaryKeywordChange"
            />
          </a-space>
          <a-table :data-source="glossaryData" :loading="glossaryLoading" row-key="id" size="small">
            <a-table-column title="业务术语" data-index="term" />
            <a-table-column title="映射字段" data-index="mapped_field" />
            <a-table-column title="描述" data-index="description" />
            <a-table-column title="操作">
              <template #default="{ record }">
                <a-popconfirm title="确认删除该术语？" ok-text="删除" cancel-text="取消" @confirm="deleteGlossarySubmit(record.id)">
                  <a-button size="small" danger>删除</a-button>
                </a-popconfirm>
              </template>
            </a-table-column>
          </a-table>
        </a-tab-pane>

        <a-tab-pane key="examples" tab="SQL 示例">
          <a-space style="margin-bottom: 16px">
            <a-button type="primary" @click="examplesModalOpen = true">添加示例</a-button>
            <a-button @click="batchModalOpen = true">批量导入</a-button>
            <a-upload accept=".csv" :show-upload-list="false" :before-upload="batchImportByCsv">
              <a-button :loading="examplesImporting">上传 CSV</a-button>
            </a-upload>
            <a-button :loading="examplesSyncing" @click="handleSyncExamples">向量同步</a-button>
            <a-input-search
              v-model:value="examplesKeyword"
              allow-clear
              placeholder="按名称/关键词查询"
              style="width: 240px"
              @search="loadExamples(examplesKeyword)"
              @update:value="handleExamplesKeywordChange"
            />
          </a-space>
          <a-table :data-source="examplesData" :loading="examplesLoading" row-key="id" size="small">
            <a-table-column title="问题" data-index="question" ellipsis />
            <a-table-column title="SQL" data-index="sql" ellipsis />
            <a-table-column title="数据源" data-index="data_source_type" />
            <a-table-column title="已验证" data-index="is_verified">
              <template #default="{ text }">
                <a-tag :color="text ? 'green' : undefined">{{ text ? '是' : '否' }}</a-tag>
              </template>
            </a-table-column>
            <a-table-column title="评分" data-index="score" />
            <a-table-column title="操作">
              <template #default="{ record }">
                <a-popconfirm title="确认删除该 SQL 示例？" ok-text="删除" cancel-text="取消" @confirm="deleteExampleSubmit(record.id)">
                  <a-button size="small" danger>删除</a-button>
                </a-popconfirm>
              </template>
            </a-table-column>
          </a-table>
        </a-tab-pane>

        <a-tab-pane key="dimensions" tab="维度定义">
          <a-space style="margin-bottom: 16px">
            <a-button type="primary" @click="resetDimensionsForm(); dimensionsModalOpen = true">添加维度</a-button>
            <a-input-search
              v-model:value="dimensionsKeyword"
              allow-clear
              placeholder="按名称/关键词查询"
              style="width: 240px"
              @search="loadDimensions(dimensionsKeyword)"
              @update:value="handleDimensionsKeywordChange"
            />
          </a-space>
          <a-table :data-source="dimensionsData" :loading="dimensionsLoading" row-key="id" size="small">
            <a-table-column title="标识名" data-index="name" />
            <a-table-column title="中文名" data-index="name_cn" />
            <a-table-column title="维度表" data-index="dim_table" />
            <a-table-column title="主键列" data-index="dim_key" />
            <a-table-column title="展示列" data-index="dim_label" />
            <a-table-column title="描述" data-index="description" ellipsis />
            <a-table-column title="操作" width="130">
              <template #default="{ record }">
                <a-space size="small">
                  <a-button size="small" @click="openDimensionEdit(record)">编辑</a-button>
                  <a-popconfirm title="确认删除该维度？" ok-text="删除" cancel-text="取消" @confirm="deleteDimensionSubmit(record.id)">
                    <a-button size="small" danger>删除</a-button>
                  </a-popconfirm>
                </a-space>
              </template>
            </a-table-column>
          </a-table>
        </a-tab-pane>

        <a-tab-pane v-if="false" key="templates" tab="SQL模板">
          <a-space style="margin-bottom: 16px">
            <a-button type="primary" @click="resetTemplatesForm(); templatesModalOpen = true">添加模板</a-button>
            <a-typography-text type="secondary">
              共 {{ templatesData.length }} 个模板，{{ templatesData.filter((t: any) => t.is_active).length }} 个已启用
            </a-typography-text>
            <a-input-search
              v-model:value="templatesKeyword"
              allow-clear
              placeholder="按名称/关键词查询"
              style="width: 240px"
              @search="loadTemplates(templatesKeyword)"
              @update:value="handleTemplatesKeywordChange"
            />
          </a-space>
          <a-table :data-source="templatesData" :loading="templatesLoading" row-key="id" size="small">
            <a-table-column title="标识名" data-index="name" />
            <a-table-column title="中文名" data-index="name_cn" />
            <a-table-column title="描述" data-index="description" ellipsis />
            <a-table-column title="示例问题" data-index="example_questions" ellipsis />
            <a-table-column title="输出指标" data-index="output_metrics" ellipsis />
            <a-table-column title="业务域" data-index="business_domain" />
            <a-table-column title="数据源" data-index="data_source_type" width="130">
              <template #default="{ record }">
                <a-tag :color="record.data_source_type === 'dli' ? 'purple' : 'blue'">
                  {{ record.data_source_type === 'dli' ? 'DLI (SparkSQL)' : 'ClickHouse' }}
                </a-tag>
              </template>
            </a-table-column>
            <a-table-column title="状态" data-index="is_active" width="80">
              <template #default="{ record }">
                <a-switch
                  :checked="record.is_active"
                  checked-children="启用"
                  un-checked-children="禁用"
                  size="small"
                  @change="() => toggleTemplateActive(record)"
                />
              </template>
            </a-table-column>
            <a-table-column title="操作" width="130">
              <template #default="{ record }">
                <a-space size="small">
                  <a-button size="small" @click="openTemplateEdit(record)">编辑</a-button>
                  <a-popconfirm title="确认删除该模板？" ok-text="删除" cancel-text="取消" @confirm="deleteTemplateSubmit(record.id)">
                    <a-button size="small" danger>删除</a-button>
                  </a-popconfirm>
                </a-space>
              </template>
            </a-table-column>
          </a-table>
        </a-tab-pane>


        <a-tab-pane key="skills" tab="Skills">
          <a-space style="margin-bottom: 16px">
            <a-button :loading="skillsReloading" @click="reloadSkillsData">重新加载 Skills</a-button>
            <a-typography-text type="secondary">
              共 {{ skillsData.length }} 个 Skill，{{ skillsData.filter((item) => item.enabled).length }} 个已启用
            </a-typography-text>
            <a-input-search
              v-model:value="skillsKeyword"
              allow-clear
              placeholder="按名称/关键词查询"
              style="width: 240px"
              @search="loadSkillsData(skillsKeyword)"
              @update:value="handleSkillsKeywordChange"
            />
          </a-space>
          <div v-if="skillsLoading" style="text-align: center; padding: 48px">加载中...</div>
          <a-card v-else-if="skillsData.length === 0">
            <div style="text-align: center; padding: 32px">
              <a-typography-text type="secondary">
                暂无已注册的 Skill。请在 data-agent-backend/skills/ 目录下创建 Skill 包并重新加载。
              </a-typography-text>
            </div>
          </a-card>
          <div v-else class="skills-grid">
            <a-card
              v-for="skill in skillsData"
              :key="skill.name"
              size="small"
              :title="skill.display_name || skill.name"
              :style="{ opacity: skill.enabled ? 1 : 0.6 }"
            >
              <template #extra>
                <a-switch
                  :checked="skill.enabled"
                  checked-children="启用"
                  un-checked-children="禁用"
                  @change="(checked: boolean) => toggleSkillStatus(skill.name, checked)"
                />
              </template>
              <a-tag :color="categoryColors[skill.category] || 'default'">{{ skill.category }}</a-tag>
              <p style="margin: 8px 0; color: #666; font-size: 13px">{{ skill.description || '暂无描述' }}</p>
              <a-space :size="[0, 4]" wrap>
                <a-tag>v{{ skill.version }}</a-tag>
                <a-tag v-for="kw in (skill.intent?.keywords || []).slice(0, 3)" :key="kw" color="geekblue">{{ kw }}</a-tag>
              </a-space>
              <div style="margin-top: 8px">
                <a-button size="small" type="link" style="padding: 0" @click="skillDetail = skill; skillDetailOpen = true">查看详情</a-button>
              </div>
            </a-card>
          </div>
        </a-tab-pane>

        <a-tab-pane key="queries" tab="活跃连接管理">
          <a-space style="margin-bottom: 16px">
            <a-button type="primary" :loading="queriesLoading" @click="loadActiveQueries">刷新活跃连接</a-button>
            <a-typography-text type="secondary">
              当前共 {{ queriesData.length }} 条活跃查询
            </a-typography-text>
          </a-space>
          <a-alert
            type="info"
            show-icon
            style="margin-bottom: 16px"
            message="这里展示的是运行时守卫追踪到的 ClickHouse 活跃查询，可用于定位异常 SQL 并执行 Kill。"
          />
          <a-table :data-source="queriesData" :loading="queriesLoading" row-key="query_id" size="small">
            <a-table-column title="Query ID" data-index="query_id" width="260" ellipsis />
            <a-table-column title="运行时长" data-index="running_seconds" width="120">
              <template #default="{ text }">
                {{ `${Number(text || 0).toFixed(1)} s` }}
              </template>
            </a-table-column>
            <a-table-column title="内存预算" data-index="memory_budget_bytes" width="140">
              <template #default="{ text }">
                {{ formatMemoryBytes(text) }}
              </template>
            </a-table-column>
            <a-table-column title="SQL 预览" data-index="sql_preview" ellipsis />
            <a-table-column title="操作" width="120">
              <template #default="{ record }">
                <a-popconfirm
                  title="确认 Kill 这条活跃查询？"
                  ok-text="Kill"
                  cancel-text="取消"
                  @confirm="cancelQuerySubmit(record.query_id)"
                >
                  <a-button
                    size="small"
                    danger
                    :loading="queryCancellingId === record.query_id"
                  >
                    Kill
                  </a-button>
                </a-popconfirm>
              </template>
            </a-table-column>
          </a-table>
        </a-tab-pane>
      </a-tabs>
    </a-card>

    <a-modal v-model:open="dsModalOpen" title="添加数据源" @ok="createDataSourceSubmit">
      <a-form layout="vertical">
        <a-form-item label="名称" required><a-input v-model:value="dsForm.name" /></a-form-item>
        <a-form-item label="类型" required>
          <a-select v-model:value="dsForm.source_type" :options="[{ value: 'mysql', label: 'MySQL' }, { value: 'clickhouse', label: 'ClickHouse' }]" />
        </a-form-item>
        <a-form-item label="连接串"><a-input v-model:value="dsForm.connection_url" placeholder="mysql+pymysql://user:pass@host:3306/db 或 clickhouse://host:8123/db" /></a-form-item>
        <a-form-item label="地址"><a-input v-model:value="dsForm.host" /></a-form-item>
        <a-form-item label="端口"><a-input v-model:value="dsForm.port" type="number" /></a-form-item>
        <a-form-item label="数据库"><a-input v-model:value="dsForm.database" /></a-form-item>
        <a-form-item label="用户名"><a-input v-model:value="dsForm.username" /></a-form-item>
        <a-form-item label="密码"><a-input-password v-model:value="dsForm.password" /></a-form-item>
      </a-form>
    </a-modal>

    <a-modal v-model:open="tableModalOpen" title="添加表" @ok="createTableSubmit">
      <a-form layout="vertical">
        <a-form-item label="目标数据源" required>
          <a-select
            v-model:value="tableForm.data_source_id"
            show-search
            placeholder="请选择已存在的数据源"
            option-filter-prop="label"
            :options="tableDataSources.map((ds) => ({ value: ds.id, label: `${ds.name} (ID: ${ds.id}, ${ds.source_type})` }))"
          />
        </a-form-item>
        <a-form-item label="Schema/库名"><a-input v-model:value="tableForm.schema_name" /></a-form-item>
        <a-form-item label="表名" required><a-input v-model:value="tableForm.table_name" /></a-form-item>
        <a-form-item label="中文名"><a-input v-model:value="tableForm.table_name_cn" /></a-form-item>
        <a-form-item label="描述"><a-textarea v-model:value="tableForm.description" :rows="2" /></a-form-item>
        <a-form-item label="业务域"><a-input v-model:value="tableForm.business_domain" /></a-form-item>
        <a-form-item label="关联维表">
          <a-select
            v-model:value="tableForm.related_tables"
            mode="multiple"
            show-search
            option-filter-prop="label"
            :options="tableData.map((t) => ({ value: t.id, label: `${t.schema_name}.${t.table_name} (${t.table_name_cn})` }))"
          />
        </a-form-item>
      </a-form>
    </a-modal>

    <a-modal
      v-model:open="ddlModalOpen"
      title="通过建表 SQL 导入"
      :confirm-loading="ddlImporting"
      :width="750"
      ok-text="导入"
      @ok="importDDLSubmit"
    >
      <a-typography-paragraph type="secondary">
        粘贴 CREATE TABLE 语句，支持 MySQL / ClickHouse 语法，可同时导入多张表。字段名、类型、COMMENT 会自动解析。
      </a-typography-paragraph>
      <a-form layout="vertical">
        <a-form-item label="目标数据源" required>
          <a-select
            v-model:value="ddlForm.data_source_id"
            show-search
            placeholder="请选择已存在的数据源"
            option-filter-prop="label"
            :options="tableDataSources.map((ds) => ({ value: ds.id, label: `${ds.name} (ID: ${ds.id}, ${ds.source_type})` }))"
          />
        </a-form-item>
        <a-form-item label="业务域（可选）"><a-input v-model:value="ddlForm.business_domain" /></a-form-item>
        <a-form-item label="中文名" required><a-input v-model:value="ddlForm.table_name_cn" /></a-form-item>
        <a-form-item label="描述" required><a-textarea v-model:value="ddlForm.description" :rows="2" /></a-form-item>
        <a-form-item label="关联维表">
          <a-select
            v-model:value="ddlForm.related_table_names"
            mode="multiple"
            show-search
            option-filter-prop="label"
            :options="tableData.map((t) => ({ value: `${t.schema_name}.${t.table_name}`, label: `${t.schema_name}.${t.table_name} (${t.table_name_cn})` }))"
          />
        </a-form-item>
        <a-form-item label="建表 SQL" required>
          <a-textarea v-model:value="ddlForm.ddl_sql" :rows="14" style="font-family: monospace; font-size: 13px" />
        </a-form-item>
      </a-form>
    </a-modal>

    <a-modal
      v-model:open="tableDetailOpen"
      title="表详情"
      :footer="null"
      :width="700"
      @cancel="editingRelated = false; editingDimMappings = false"
    >
      <template v-if="tableDetail">
        <p><strong>{{ tableDetail.schema_name }}.{{ tableDetail.table_name }}</strong> ({{ tableDetail.table_name_cn }})</p>
        <p>{{ tableDetail.description }}</p>
        <div style="margin-bottom: 16px">
          <strong>关联维表：</strong>
          <div v-if="editingRelated" style="margin-top: 8px">
            <a-select
              v-model:value="relatedIds"
              mode="multiple"
              style="width: 100%"
              show-search
              option-filter-prop="label"
              :options="tableData.filter((t) => t.id !== tableDetail.id).map((t) => ({ value: t.id, label: `${t.schema_name}.${t.table_name} (${t.table_name_cn})` }))"
            />
            <a-space style="margin-top: 8px">
              <a-button size="small" type="primary" @click="saveRelatedTables">保存</a-button>
              <a-button
                size="small"
                @click="
                  editingRelated = false;
                  relatedIds = (tableDetail.related_tables || []).map((rt: any) => rt.id)
                "
              >
                取消
              </a-button>
            </a-space>
          </div>
          <span v-else>
            <template v-if="tableDetail.related_tables?.length > 0">
              <a-tag v-for="rt in tableDetail.related_tables" :key="rt.id" color="blue">{{ rt.table_name }} ({{ rt.table_name_cn }})</a-tag>
            </template>
            <a-typography-text v-else type="secondary">未设置</a-typography-text>
            <a-button size="small" type="link" style="margin-left: 8px" @click="editingRelated = true">编辑</a-button>
          </span>
        </div>
        <div style="margin-bottom: 16px">
          <strong>维度映射：</strong>
          <div v-if="editingDimMappings" style="margin-top: 8px">
            <div
              v-for="(row, idx) in dimMappingRows"
              :key="idx"
              style="display: flex; gap: 8px; margin-bottom: 8px; align-items: center"
            >
              <a-select
                v-model:value="row.dim_name"
                style="width: 160px"
                show-search
                option-filter-prop="label"
                placeholder="维度名"
                :options="dimensionsData.map((d: any) => ({ value: d.name, label: `${d.name}（${d.name_cn}）` }))"
              />
              <a-input
                v-model:value="row.fact_column"
                style="width: 160px"
                placeholder="事实表外键列名"
              />
              <a-button size="small" danger @click="dimMappingRows.splice(idx, 1)">删除</a-button>
            </div>
            <a-button
              size="small"
              style="margin-bottom: 8px"
              @click="dimMappingRows.push({ dim_name: '', fact_column: '' })"
            >+ 添加行</a-button>
            <br />
            <a-space>
              <a-button size="small" type="primary" @click="saveDimMappings">保存</a-button>
              <a-button
                size="small"
                @click="
                  editingDimMappings = false;
                  const dm = tableDetail.dimension_mappings || {};
                  dimMappingRows = Object.entries(dm).map(([k, v]: [string, any]) => ({ dim_name: k, fact_column: v?.fact_column || '' }))
                "
              >取消</a-button>
            </a-space>
          </div>
          <span v-else>
            <template v-if="Object.keys(tableDetail.dimension_mappings || {}).length > 0">
              <a-tag
                v-for="(val, dim) in tableDetail.dimension_mappings"
                :key="dim"
                color="purple"
              >{{ dim }} → {{ val.fact_column }}</a-tag>
            </template>
            <a-typography-text v-else type="secondary">未设置</a-typography-text>
            <a-button size="small" type="link" style="margin-left: 8px" @click="editingDimMappings = true">编辑</a-button>
          </span>
        </div>
        <a-table :data-source="tableDetail.columns" row-key="id" size="small" :pagination="false">
          <a-table-column title="字段名" data-index="column_name" />
          <a-table-column title="类型" data-index="column_type" />
          <a-table-column title="中文名" data-index="column_name_cn" />
          <a-table-column title="描述" data-index="description" />
          <a-table-column title="敏感" data-index="is_sensitive">
            <template #default="{ text }">
              <a-tag v-if="text" color="red">是</a-tag>
              <span v-else>否</span>
            </template>
          </a-table-column>
        </a-table>
      </template>
    </a-modal>

    <a-modal
      v-model:open="metricsModalOpen"
      :title="metricsEditingId ? '编辑指标' : '添加指标'"
      :width="680"
      @ok="createMetricSubmit"
      @cancel="resetMetricsForm()"
    >
      <a-form layout="vertical">
        <a-form-item label="用自然语言生成">
          <a-space direction="vertical" style="width: 100%">
            <a-textarea v-model:value="metricPrompt" :rows="2" placeholder="例如：按充值表金额求和，别名叫 GMV，可以按注册日期过滤" />
            <a-button :loading="generatingMetric" @click="generateMetricDraft">生成草稿</a-button>
          </a-space>
        </a-form-item>
        <a-row :gutter="16">
          <a-col :span="12">
            <a-form-item label="指标名" required><a-input v-model:value="metricsForm.name" :disabled="!!metricsEditingId" /></a-form-item>
          </a-col>
          <a-col :span="12">
            <a-form-item label="中文名"><a-input v-model:value="metricsForm.name_cn" /></a-form-item>
          </a-col>
        </a-row>
        <a-form-item label="语义模型" required>
          <a-select
            v-model:value="metricsForm.model_id"
            show-search
            option-filter-prop="label"
            placeholder="选择这个指标所属的语义模型"
            :options="semanticModels.map((item) => ({ value: item.id, label: `${item.label || item.name}（${item.primary_table}）` }))"
          />
        </a-form-item>
        <a-row :gutter="16">
          <a-col :span="8">
            <a-form-item label="指标类型">
              <a-select v-model:value="metricsForm.metric_type" :options="metricTypeOptions" />
            </a-form-item>
          </a-col>
          <a-col :span="8">
            <a-form-item label="业务域"><a-input v-model:value="metricsForm.business_domain" /></a-form-item>
          </a-col>
          <a-col :span="8">
            <a-form-item label="聚合函数"><a-input v-model:value="metricsForm.aggregation" placeholder="如 SUM, COUNT, AVG" /></a-form-item>
          </a-col>
        </a-row>
        <a-form-item label="口径说明"><a-textarea v-model:value="metricsForm.description" :rows="2" /></a-form-item>
        <a-form-item label="计算表达式" required>
          <a-textarea v-model:value="metricsForm.sql_expression" :rows="2" style="font-family: monospace" placeholder="原子指标写 SUM(amount)；衍生指标写 pay_amount / register_users" />
        </a-form-item>
        <a-form-item label="别名">
          <a-input v-model:value="metricsForm.aliases" placeholder="多个别名用逗号分隔，如 GMV, 订单总金额" />
        </a-form-item>
        <a-form-item label="可用维度">
          <a-select
            v-model:value="metricsForm.available_dimensions"
            mode="multiple"
            show-search
            option-filter-prop="label"
            :disabled="!metricsForm.model_id"
            :placeholder="metricsForm.model_id ? '选择这个指标允许分组或过滤的字段' : '请先选择语义模型'"
            :options="metricDimensionOptions"
          />
        </a-form-item>
        <a-form-item label="时间维度">
          <a-select
            v-model:value="metricsForm.time_dimension"
            allow-clear
            show-search
            option-filter-prop="label"
            :disabled="!metricsForm.model_id"
            :placeholder="metricsForm.model_id ? '选择日期字段，提问里的日期会按它过滤' : '请先选择语义模型'"
            :options="timeDimensionOptions"
          />
        </a-form-item>
        <a-row :gutter="16">
          <a-col :span="12">
            <a-form-item label="字段表达式"><a-input v-model:value="metricsForm.field_expression" placeholder="如 order_amount" /></a-form-item>
          </a-col>
          <a-col :span="12">
            <a-form-item label="过滤条件"><a-input v-model:value="metricsForm.filter_condition" placeholder="如 status='paid'" /></a-form-item>
          </a-col>
        </a-row>
        <a-form-item label="公式（复合指标）">
          <a-input v-model:value="metricsForm.formula" placeholder="如 paid_amount / total_amount" />
        </a-form-item>
        <a-form-item label="关联 JOIN 子句"><a-textarea v-model:value="metricsForm.join_clause" :rows="2" style="font-family: monospace" /></a-form-item>
        <a-row :gutter="16">
          <a-col :span="12">
            <a-form-item label="来源表"><a-input v-model:value="metricsForm.source_tables" placeholder="逗号分隔，如 orders,order_items" /></a-form-item>
          </a-col>
          <a-col :span="12">
            <a-form-item label="时间列"><a-input v-model:value="metricsForm.time_column" placeholder="如 created_at" /></a-form-item>
          </a-col>
        </a-row>
        <a-form-item label="变量定义 (JSON)"><a-textarea v-model:value="metricsForm.variables" :rows="2" style="font-family: monospace" placeholder='如 {"period": "day"}' /></a-form-item>
      </a-form>
    </a-modal>

    <a-modal v-model:open="semanticModelModalOpen" title="添加语义模型" :width="760" @ok="createSemanticModelSubmit">
      <a-form layout="vertical">
        <a-form-item label="用自然语言生成">
          <a-space direction="vertical" style="width: 100%">
            <a-textarea v-model:value="modelPrompt" :rows="2" placeholder="例如：用充值表做主表，按 uid 关联注册表" />
            <a-button :loading="generatingModel" @click="generateModelDraft">生成草稿</a-button>
          </a-space>
        </a-form-item>
        <a-form-item label="英文名" required><a-input v-model:value="semanticModelForm.name" placeholder="如 user_pay" /></a-form-item>
        <a-form-item label="中文名"><a-input v-model:value="semanticModelForm.label" placeholder="如 用户充值分析" /></a-form-item>
        <a-form-item label="数据源" required>
          <a-select
            v-model:value="semanticModelForm.data_source_id"
            placeholder="选择已接入的数据源"
            :options="dsData.map((item) => ({ value: item.id, label: `${item.name}（${item.source_type}）` }))"
            @change="(value: number) => loadCatalog(value)"
          />
        </a-form-item>
        <a-form-item label="主表" required>
          <a-select
            v-model:value="semanticModelForm.primary_table"
            show-search
            option-filter-prop="label"
            placeholder="从已同步的数据目录中选择"
            :options="catalogTables.map((item) => ({ value: item.full_name, label: tableLabel(item) }))"
          />
        </a-form-item>
        <a-form-item label="说明"><a-textarea v-model:value="semanticModelForm.description" :rows="2" /></a-form-item>
        <a-form-item label="关联表">
          <a-space direction="vertical" style="width: 100%">
            <div v-for="(join, index) in semanticModelForm.joins" :key="index" style="display: flex; gap: 8px; flex-wrap: wrap">
              <a-select v-model:value="join.table" show-search option-filter-prop="label" placeholder="关联表" style="width: 220px" :options="catalogTables.map((item) => ({ value: item.full_name, label: tableLabel(item) }))" />
              <a-select v-model:value="join.left_column" show-search placeholder="主表字段" style="width: 140px" :options="columnsOf(semanticModelForm.primary_table).map((item: any) => ({ value: item.name, label: item.name_cn ? `${item.name_cn} / ${item.name}` : item.name }))" />
              <a-select v-model:value="join.right_column" show-search placeholder="关联字段" style="width: 140px" :options="columnsOf(join.table).map((item: any) => ({ value: item.name, label: item.name_cn ? `${item.name_cn} / ${item.name}` : item.name }))" />
              <a-checkbox v-model:checked="join.dedupe">按该字段去重</a-checkbox>
              <a-button size="small" @click="semanticModelForm.joins.splice(index, 1)">删除</a-button>
            </div>
            <a-button @click="addModelJoin">添加关联</a-button>
          </a-space>
        </a-form-item>
      </a-form>
    </a-modal>

    <a-modal v-model:open="glossaryModalOpen" title="添加术语" @ok="createGlossarySubmit">
      <a-form layout="vertical">
        <a-form-item label="业务术语" required><a-input v-model:value="glossaryForm.term" /></a-form-item>
        <a-form-item label="映射字段 (表.列)"><a-input v-model:value="glossaryForm.mapped_field" placeholder="例: sales.amount" /></a-form-item>
        <a-form-item label="描述"><a-textarea v-model:value="glossaryForm.description" :rows="2" /></a-form-item>
      </a-form>
    </a-modal>

    <a-modal v-model:open="examplesModalOpen" title="添加SQL示例" :width="600" @ok="createExampleSubmit">
      <a-form layout="vertical">
        <a-form-item label="自然语言问题" required><a-textarea v-model:value="examplesForm.question" :rows="2" /></a-form-item>
        <a-form-item label="对应SQL" required><a-textarea v-model:value="examplesForm.sql" :rows="4" /></a-form-item>
        <a-form-item label="数据源类型">
          <a-select
            v-model:value="examplesForm.data_source_type"
            :options="[{ value: 'clickhouse', label: 'ClickHouse' }, { value: 'dli', label: 'DLI SparkSQL' }]"
          />
        </a-form-item>
        <a-form-item label="已验证"><a-switch v-model:checked="examplesForm.is_verified" /></a-form-item>
      </a-form>
    </a-modal>

    <a-modal
      v-model:open="batchModalOpen"
      title="批量导入 SQL 示例"
      :confirm-loading="examplesImporting"
      :width="700"
      @ok="batchImportByJson"
    >
      <a-typography-paragraph type="secondary">
        请粘贴 JSON 数组，每个元素包含 question 和 sql 字段，可选 data_source_type 和 is_verified。
      </a-typography-paragraph>
      <a-textarea v-model:value="batchJson" :rows="12" />
    </a-modal>

    <a-modal
      v-model:open="dimensionsModalOpen"
      :title="dimensionsEditingId ? '编辑维度' : '添加维度'"
      @ok="createDimensionSubmit"
      @cancel="resetDimensionsForm()"
    >
      <a-form layout="vertical">
        <a-form-item label="维度标识名" required><a-input v-model:value="dimensionsForm.name" :disabled="!!dimensionsEditingId" placeholder="如 channel" /></a-form-item>
        <a-form-item label="中文名"><a-input v-model:value="dimensionsForm.name_cn" placeholder="如 渠道" /></a-form-item>
        <a-form-item label="维度表"><a-input v-model:value="dimensionsForm.dim_table" placeholder="如 dim_channel" /></a-form-item>
        <a-row :gutter="16">
          <a-col :span="12">
            <a-form-item label="主键列"><a-input v-model:value="dimensionsForm.dim_key" placeholder="如 channel_id" /></a-form-item>
          </a-col>
          <a-col :span="12">
            <a-form-item label="展示列"><a-input v-model:value="dimensionsForm.dim_label" placeholder="如 channel_name" /></a-form-item>
          </a-col>
        </a-row>
        <a-form-item label="描述"><a-textarea v-model:value="dimensionsForm.description" :rows="2" /></a-form-item>
      </a-form>
    </a-modal>

    <a-modal
      v-model:open="templatesModalOpen"
      :title="templatesEditingId ? '编辑 SQL 模板' : '添加 SQL 模板'"
      :width="750"
      @ok="createTemplateSubmit"
      @cancel="resetTemplatesForm()"
    >
      <a-form layout="vertical">
        <a-row :gutter="16">
          <a-col :span="12">
            <a-form-item label="模板标识名" required><a-input v-model:value="templatesForm.name" :disabled="!!templatesEditingId" /></a-form-item>
          </a-col>
          <a-col :span="12">
            <a-form-item label="中文名"><a-input v-model:value="templatesForm.name_cn" /></a-form-item>
          </a-col>
        </a-row>
        <a-form-item label="描述"><a-textarea v-model:value="templatesForm.description" :rows="2" /></a-form-item>
        <a-form-item label="示例问题">
          <a-textarea v-model:value="templatesForm.example_questions" :rows="2" placeholder="逗号或换行分隔多个示例问题" />
        </a-form-item>
        <a-form-item label="输入参数 variables_schema (JSON)">
          <a-textarea v-model:value="templatesForm.variables_schema" :rows="4" style="font-family: monospace; font-size: 13px" placeholder='定义模板的输入参数，如 {"start_date": {"type": "date", "required": true}, "end_date": {"type": "date", "required": true}, "division": {"type": "string", "required": false}}' />
        </a-form-item>
        <a-form-item label="动态输出配置 output_metrics (JSON)">
          <a-textarea v-model:value="templatesForm.output_metrics" :rows="4" style="font-family: monospace; font-size: 13px" placeholder='可选，如 {"type": "int_list", "param_name": "retention_days", "description": "留存天数", "default": [2,3,7,30]} 或 {"type": "metric_list", "metrics": [...]}' />
        </a-form-item>
        <a-form-item label="Jinja2 模板 SQL">
          <a-textarea v-model:value="templatesForm.template_sql" :rows="10" style="font-family: monospace; font-size: 13px" placeholder="SELECT ... WHERE dt BETWEEN '{{ start_date }}' AND '{{ end_date }}'" />
        </a-form-item>
        <a-row :gutter="16">
          <a-col :span="12">
            <a-form-item label="业务域"><a-input v-model:value="templatesForm.business_domain" /></a-form-item>
          </a-col>
          <a-col :span="12">
            <a-form-item label="执行数据源" required>
              <a-select
                v-model:value="templatesForm.data_source_type"
                :options="[
                  { value: 'clickhouse', label: 'ClickHouse' },
                  { value: 'dli', label: 'DLI (SparkSQL)' },
                ]"
              />
            </a-form-item>
          </a-col>
        </a-row>
      </a-form>
    </a-modal>


    <a-modal
      v-model:open="skillDetailOpen"
      :title="skillDetail ? `${skillDetail.display_name || skillDetail.name} 详情` : 'Skill 详情'"
      :footer="null"
      :width="600"
    >
      <template v-if="skillDetail">
        <p><strong>标识名:</strong> {{ skillDetail.name }}</p>
        <p><strong>版本:</strong> {{ skillDetail.version }}</p>
        <p><strong>分类:</strong> <a-tag :color="categoryColors[skillDetail.category] || 'default'">{{ skillDetail.category }}</a-tag></p>
        <p><strong>描述:</strong> {{ skillDetail.description }}</p>
        <p v-if="skillDetail.author"><strong>作者:</strong> {{ skillDetail.author }}</p>
        <p><strong>数据源:</strong> {{ (skillDetail.data_sources || []).join(', ') || '-' }}</p>
        <p><strong>响应类型:</strong> {{ skillDetail.response_type }}</p>
        <template v-if="skillDetail.intent">
          <a-typography-title :level="5" style="margin-top: 16px">意图匹配</a-typography-title>
          <p>
            <strong>关键词:</strong>
            <a-tag v-for="kw in skillDetail.intent.keywords || []" :key="kw" color="geekblue">{{ kw }}</a-tag>
          </p>
          <p><strong>描述:</strong> {{ skillDetail.intent.description }}</p>
          <div v-if="skillDetail.intent.examples?.length > 0">
            <strong>示例问题:</strong>
            <ul style="padding-left: 20px; margin-top: 4px">
              <li v-for="(ex, i) in skillDetail.intent.examples" :key="i">{{ ex }}</li>
            </ul>
          </div>
        </template>
        <template v-if="skillDetail.parameters?.length > 0">
          <a-typography-title :level="5" style="margin-top: 16px">参数定义</a-typography-title>
          <a-table :data-source="skillDetail.parameters" row-key="name" size="small" :pagination="false">
            <a-table-column title="参数名" data-index="name" />
            <a-table-column title="类型" data-index="type" />
            <a-table-column title="必填" data-index="required">
              <template #default="{ text }">
                <a-tag v-if="text" color="red">是</a-tag>
                <span v-else>否</span>
              </template>
            </a-table-column>
            <a-table-column title="描述" data-index="description" />
            <a-table-column title="默认值" data-index="default">
              <template #default="{ text }">{{ text != null ? String(text) : '-' }}</template>
            </a-table-column>
          </a-table>
        </template>
      </template>
    </a-modal>
  </div>
</template>

<style scoped>
.skills-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(340px, 1fr));
  gap: 16px;
}
</style>
