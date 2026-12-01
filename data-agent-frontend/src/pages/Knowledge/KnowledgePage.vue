<script setup lang="ts">
import { computed, h, onMounted, ref } from 'vue'
import { message as antMessage } from 'ant-design-vue'
import { UploadOutlined, DeleteOutlined, EyeOutlined, SyncOutlined, FileTextOutlined } from '@ant-design/icons-vue'
import {
  getKnowledgeDocuments,
  uploadKnowledgeDocument,
  getKnowledgeDocumentDetail,
  deleteKnowledgeDocument,
  syncDocumentVectors,
} from '../../services/api'

const docs = ref<any[]>([])
const loading = ref(false)
const uploading = ref(false)
const syncing = ref(false)
const uploadModalOpen = ref(false)
const detailOpen = ref(false)
const detail = ref<any>(null)
const detailLoading = ref(false)
const filterCategory = ref('')
const uploadFile = ref<File | null>(null)
const uploadForm = ref({
  title: '',
  category: '',
  chunk_size: 512,
  chunk_overlap: 64,
})

const load = async () => {
  loading.value = true
  try {
    const res = await getKnowledgeDocuments(filterCategory.value || undefined)
    docs.value = res.data || []
  } catch {
    antMessage.error('加载文档列表失败')
  } finally {
    loading.value = false
  }
}

onMounted(load)

const categories = computed(() =>
  Array.from(new Set(docs.value.map((item) => item.category).filter(Boolean))),
)

const handleUpload = async () => {
  if (!uploadFile.value) {
    antMessage.warning('请先选择文件')
    return
  }

  try {
    uploading.value = true
    const res = await uploadKnowledgeDocument(
      uploadFile.value,
      uploadForm.value.title || '',
      uploadForm.value.category || '',
      uploadForm.value.chunk_size,
      uploadForm.value.chunk_overlap,
    )
    const data = res.data
    antMessage.success(`上传成功：${data.filename}，已切分 ${data.chunk_count} 个片段`)
    uploadModalOpen.value = false
    uploadFile.value = null
    uploadForm.value = { title: '', category: '', chunk_size: 512, chunk_overlap: 64 }
    load()
  } catch (error: any) {
    antMessage.error(`上传失败: ${error.response?.data?.detail || error.message}`)
  } finally {
    uploading.value = false
  }
}

const handleDelete = async (docId: number) => {
  try {
    await deleteKnowledgeDocument(docId)
    antMessage.success('删除成功')
    load()
  } catch {
    antMessage.error('删除失败')
  }
}

const showDetail = async (docId: number) => {
  detailLoading.value = true
  detailOpen.value = true
  try {
    const res = await getKnowledgeDocumentDetail(docId)
    detail.value = res.data
  } catch {
    antMessage.error('加载文档详情失败')
  } finally {
    detailLoading.value = false
  }
}

const handleSyncDocuments = async () => {
  try {
    syncing.value = true
    await syncDocumentVectors()
    antMessage.success('文档向量同步完成')
  } catch (error: any) {
    antMessage.error(`同步失败: ${error.response?.data?.detail || error.message}`)
  } finally {
    syncing.value = false
  }
}

const columns = [
  {
    title: '文档标题',
    dataIndex: 'title',
    customRender: ({ text, record }: any) => text || record.filename,
  },
  { title: '文件名', dataIndex: 'filename', ellipsis: true },
  {
    title: '类型',
    dataIndex: 'file_type',
    width: 80,
    customRender: ({ text }: any) => text,
  },
  {
    title: '分类',
    dataIndex: 'category',
    width: 120,
  },
  { title: '切片数', dataIndex: 'chunk_count', width: 80, align: 'center' },
  {
    title: '字符数',
    dataIndex: 'char_count',
    width: 100,
    customRender: ({ text }: any) => text?.toLocaleString?.() || text,
  },
  {
    title: '上传时间',
    dataIndex: 'created_at',
    width: 170,
    customRender: ({ text }: any) => (text ? new Date(text).toLocaleString('zh-CN') : '-'),
  },
  {
    title: '操作',
    dataIndex: 'actions',
    width: 150,
  },
]
</script>

<template>
  <div style="padding: 24px">
    <a-typography-title :level="4" style="margin-bottom: 16px">知识库管理</a-typography-title>
    <a-card>
      <a-space style="margin-bottom: 16px" wrap>
        <a-button type="primary" :icon="h(UploadOutlined)" @click="uploadModalOpen = true">上传文档</a-button>
        <a-button :icon="h(SyncOutlined)" :loading="syncing" @click="handleSyncDocuments">向量同步</a-button>
        <a-select
          :value="filterCategory || undefined"
          allow-clear
          placeholder="按分类筛选"
          style="width: 180px"
          :options="categories.map((c) => ({ value: c, label: c }))"
          @change="
            (val: string | undefined) => {
              filterCategory = val || ''
              load()
            }
          "
        />
      </a-space>

      <a-table
        :data-source="docs"
        :loading="loading"
        :columns="columns"
        row-key="id"
        size="small"
        :pagination="{ pageSize: 15, showTotal: (total: number) => `共 ${total} 份文档` }"
      >
        <template #bodyCell="{ column, record }">
          <template v-if="column.dataIndex === 'file_type'">
            <a-tag>{{ record.file_type }}</a-tag>
          </template>
          <template v-else-if="column.dataIndex === 'category'">
            <a-tag v-if="record.category" color="blue">{{ record.category }}</a-tag>
            <span v-else>-</span>
          </template>
          <template v-else-if="column.title === '操作'">
            <a-space size="small">
              <a-button size="small" :icon="h(EyeOutlined)" @click="showDetail(record.id)">详情</a-button>
              <a-popconfirm
                title="确认删除该文档？向量数据也会一并清除。"
                ok-text="删除"
                cancel-text="取消"
                @confirm="handleDelete(record.id)"
              >
                <a-button size="small" danger :icon="h(DeleteOutlined)">删除</a-button>
              </a-popconfirm>
            </a-space>
          </template>
        </template>
      </a-table>
    </a-card>

    <a-modal
      v-model:open="uploadModalOpen"
      title="上传知识文档"
      :confirm-loading="uploading"
      ok-text="上传并解析"
      :width="520"
      @ok="handleUpload"
      @cancel="
        () => {
          uploadFile = null
          uploadForm = { title: '', category: '', chunk_size: 512, chunk_overlap: 64 }
        }
      "
    >
      <a-typography-paragraph type="secondary" style="margin-bottom: 16px">
        支持 .md 和 .txt 格式。文档上传后将自动切分并向量化，可在智能对话中被检索引用。
      </a-typography-paragraph>
      <a-form layout="vertical">
        <a-form-item label="选择文件" required>
          <a-upload
            accept=".md,.markdown,.txt"
            :max-count="1"
            :before-upload="
              (file: File) => {
                uploadFile = file
                return false
              }
            "
            :file-list="uploadFile ? [uploadFile] : []"
            @remove="() => (uploadFile = null)"
          >
            <a-button :icon="h(UploadOutlined)">选择文件</a-button>
          </a-upload>
        </a-form-item>
        <a-form-item label="文档标题（可选）">
          <a-input v-model:value="uploadForm.title" placeholder="留空则自动从文件内容提取" />
        </a-form-item>
        <a-form-item label="分类标签（可选）">
          <a-input v-model:value="uploadForm.category" placeholder="例: 数据规范、业务指标、操作手册" />
        </a-form-item>
        <a-form-item label="切片大小">
          <a-input-number v-model:value="uploadForm.chunk_size" :min="128" :max="2048" :step="64" style="width: 100%" />
        </a-form-item>
        <a-form-item label="重叠长度">
          <a-input-number v-model:value="uploadForm.chunk_overlap" :min="0" :max="512" :step="16" style="width: 100%" />
        </a-form-item>
      </a-form>
    </a-modal>

    <a-drawer
      :open="detailOpen"
      :title="detail ? detail.title || detail.filename : '文档详情'"
      :width="640"
      @close="
        () => {
          detailOpen = false
          detail = null
        }
      "
    >
      <div v-if="detailLoading" style="text-align: center; padding: 40px">加载中...</div>
      <template v-else-if="detail">
        <a-space direction="vertical" style="width: 100%; margin-bottom: 24px">
          <div><a-typography-text strong>文件名：</a-typography-text><a-typography-text>{{ detail.filename }}</a-typography-text></div>
          <div>
            <a-typography-text strong>类型：</a-typography-text><a-tag>{{ detail.file_type }}</a-tag>
            <template v-if="detail.category">
              <a-typography-text strong style="margin-left: 16px">分类：</a-typography-text><a-tag color="blue">{{ detail.category }}</a-tag>
            </template>
          </div>
          <div>
            <a-typography-text strong>总字符数：</a-typography-text><a-typography-text>{{ detail.char_count?.toLocaleString() }}</a-typography-text>
            <a-typography-text strong style="margin-left: 16px">切片数：</a-typography-text><a-typography-text>{{ detail.chunk_count }}</a-typography-text>
          </div>
          <div>
            <a-typography-text strong>上传时间：</a-typography-text>
            <a-typography-text>{{ detail.created_at ? new Date(detail.created_at).toLocaleString('zh-CN') : '-' }}</a-typography-text>
          </div>
        </a-space>

        <a-typography-title :level="5" style="margin-bottom: 12px">
          <FileTextOutlined style="margin-right: 8px" />
          文档切片 ({{ detail.chunks?.length || 0 }})
        </a-typography-title>
        <a-list :data-source="detail.chunks || []">
          <template #renderItem="{ item: chunk }">
            <a-list-item style="align-items: flex-start">
              <a-list-item-meta>
                <template #avatar><a-tag color="geekblue" style="margin-top: 4px">#{{ chunk.chunk_index }}</a-tag></template>
                <template #title><a-typography-text type="secondary" style="font-size: 12px">{{ chunk.char_count }} 字符</a-typography-text></template>
                <template #description>
                  <a-typography-paragraph class="chunk-content">{{ chunk.content }}</a-typography-paragraph>
                </template>
              </a-list-item-meta>
            </a-list-item>
          </template>
        </a-list>
      </template>
    </a-drawer>
  </div>
</template>

<style scoped>
.chunk-content {
  white-space: pre-wrap;
  font-size: 13px;
  line-height: 1.6;
  background: #fafafa;
  padding: 8px 12px;
  border-radius: 6px;
  max-height: 200px;
  overflow: auto;
}
</style>
