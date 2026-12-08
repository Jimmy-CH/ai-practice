<template>
  <section class="column">
    <header class="column__header">
      <h2>资料库</h2>
      <span class="column__count">{{ store.items.length }} 份</span>
    </header>

    <el-upload
      :show-file-list="false"
      accept=".pdf,.txt,.md"
      :disabled="store.uploading"
      :http-request="handleUpload"
    >
      <el-button type="primary" :loading="store.uploading">上传 PDF / TXT / MD</el-button>
    </el-upload>

    <el-scrollbar class="column__scroll">
      <ul v-if="store.items.length" class="doc-list">
        <li v-for="doc in store.items" :key="doc.id" class="doc-list__item">
          <div class="doc-list__main">
            <span class="doc-list__name" :title="doc.filename">{{ doc.filename }}</span>
            <span class="doc-list__meta">{{ doc.ext.toUpperCase() }} · {{ doc.chunk_count }} 片段</span>
          </div>
          <el-popconfirm
            title="删除后该文档的片段与检索结果都会失效"
            confirm-button-text="删除"
            cancel-button-text="取消"
            @confirm="remove(doc.id)"
          >
            <template #reference>
              <el-button link type="danger">删除</el-button>
            </template>
          </el-popconfirm>
        </li>
      </ul>
      <el-empty v-else description="还没有资料，先上传 PDF / TXT / MD" :image-size="60" />
    </el-scrollbar>
  </section>
</template>

<script setup lang="ts">
import { onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import type { UploadRequestOptions } from 'element-plus'
import { errorMessage } from '../api'
import { useDocumentsStore } from '../stores/documents'

const store = useDocumentsStore()

onMounted(() => {
  void store.load()
})

async function handleUpload(options: UploadRequestOptions) {
  try {
    await store.upload(options.file)
    ElMessage.success('上传成功')
  } catch (error) {
    ElMessage.error(errorMessage(error))
  }
}

async function remove(id: string) {
  try {
    await store.remove(id)
    ElMessage.success('已删除')
  } catch (error) {
    ElMessage.error(errorMessage(error))
  }
}
</script>
