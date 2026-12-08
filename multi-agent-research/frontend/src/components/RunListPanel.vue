<template>
  <section class="column">
    <header class="column__header">
      <h2>调研任务</h2>
      <span class="column__count">{{ store.items.length }} 个</span>
    </header>

    <div class="run-create">
      <el-input
        v-model="topic"
        placeholder="输入调研主题，例如「检索增强生成的最新进展」"
        @keyup.enter="create"
      />
      <el-button
        type="primary"
        :disabled="!topic.trim()"
        :loading="creating"
        @click="create"
      >
        新建调研
      </el-button>
      <p v-if="documents.items.length === 0" class="run-create__hint">资料库为空，先上传文档再新建调研</p>
    </div>

    <el-scrollbar class="column__scroll">
      <ul v-if="store.items.length" class="run-list">
        <li
          v-for="run in store.items"
          :key="run.id"
          :class="['run-list__item', { 'run-list__item--active': run.id === store.selectedId }]"
          @click="select(run.id)"
        >
          <div class="run-list__topic">{{ run.topic }}</div>
          <div class="run-list__meta">
            <el-tag size="small" :type="statusTagType(run.status)">{{ statusLabel(run.status) }}</el-tag>
            <span>{{ formatTime(run.created_at) }}</span>
          </div>
        </li>
      </ul>
      <el-empty v-else description="还没有调研任务" :image-size="60" />
    </el-scrollbar>
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { errorMessage } from '../api'
import { formatTime, statusLabel, statusTagType } from '../status'
import { useDocumentsStore } from '../stores/documents'
import { useRunsStore } from '../stores/runs'

const documents = useDocumentsStore()
const store = useRunsStore()
const topic = ref('')
const creating = ref(false)

onMounted(() => {
  void store.load()
})

async function create() {
  const value = topic.value.trim()
  if (!value) return
  creating.value = true
  try {
    await store.create(value)
    topic.value = ''
    ElMessage.success('已创建调研')
  } catch (error) {
    ElMessage.error(errorMessage(error))
  } finally {
    creating.value = false
  }
}

async function select(id: string) {
  try {
    await store.select(id)
  } catch (error) {
    ElMessage.error(errorMessage(error))
  }
}
</script>
