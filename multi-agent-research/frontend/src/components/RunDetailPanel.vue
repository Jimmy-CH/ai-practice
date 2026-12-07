<template>
  <section class="column column--detail">
    <el-empty v-if="!store.selectedId" description="在中间栏选择或新建一个调研" />
    <el-skeleton v-else-if="!detail" :rows="8" animated style="padding: 20px" />
    <template v-else>
      <header class="detail__header">
        <div class="detail__titles">
          <h2>{{ detail.topic }}</h2>
          <p class="detail__meta">
            <el-tag size="small" :type="statusTagType(detail.status)">{{ statusLabel(detail.status) }}</el-tag>
            <span>创建于 {{ formatTime(detail.created_at) }}</span>
          </p>
        </div>
        <div class="detail__actions">
          <el-button v-if="isActive(detail.status)" type="danger" plain @click="cancel">取消</el-button>
          <el-button v-if="detail.status === 'failed'" @click="retry">以同主题新建</el-button>
          <el-popconfirm
            v-if="!isActive(detail.status)"
            title="删除后该调研的步骤、证据与报告都会丢失"
            confirm-button-text="删除"
            cancel-button-text="取消"
            @confirm="removeRun"
          >
            <template #reference>
              <el-button type="danger" link>删除</el-button>
            </template>
          </el-popconfirm>
          <a v-if="detail.status === 'done'" :href="reportUrl" download>
            <el-button type="primary">下载 .md</el-button>
          </a>
        </div>
      </header>

      <el-alert
        v-if="detail.status === 'failed'"
        class="detail__alert"
        type="error"
        :closable="false"
        show-icon
        :title="`${detail.error_code ?? 'failed'}：${detail.error_message ?? '执行失败'}`"
      />

      <el-scrollbar class="detail__scroll">
        <div class="detail__body">
          <section v-if="detail.status === 'awaiting_outline'" class="detail__block">
            <h3>子问题大纲（{{ outline.length }} / 8）</h3>
            <ul class="outline">
              <li v-for="(_, index) in outline" :key="index" class="outline__row">
                <span class="outline__index">{{ index + 1 }}</span>
                <el-input v-model="outline[index]" maxlength="200" />
                <el-button link :disabled="index === 0" @click="move(index, -1)">上移</el-button>
                <el-button link :disabled="index === outline.length - 1" @click="move(index, 1)">下移</el-button>
                <el-button link type="danger" @click="removeRow(index)">删除</el-button>
              </li>
            </ul>
            <div class="outline__actions">
              <el-button :disabled="outline.length >= 8" @click="addRow">添加子问题</el-button>
              <el-button type="primary" :loading="saving" :disabled="!canSubmit" @click="save">保存大纲</el-button>
              <el-button type="success" :loading="resuming" :disabled="!canSubmit" @click="saveAndResume">
                保存并继续执行
              </el-button>
            </div>
          </section>

          <section class="detail__block">
            <h3>执行轨迹</h3>
            <el-timeline v-if="detail.steps.length">
              <el-timeline-item
                v-for="step in detail.steps"
                :key="step.id"
                :timestamp="formatTime(step.started_at)"
                :type="statusTagType(step.status)"
                :hollow="step.status === 'running'"
              >
                <div class="step">
                  <strong>{{ AGENT_LABELS[step.agent] ?? step.agent }}</strong>
                  <el-tag size="small" :type="statusTagType(step.status)">{{ statusLabel(step.status) }}</el-tag>
                  <span class="step__time">{{ formatDuration(step.started_at, step.finished_at) }}</span>
                </div>
                <p v-if="step.detail" class="step__detail">{{ step.detail }}</p>
                <p v-if="step.error" class="step__error">{{ step.error }}</p>
              </el-timeline-item>
            </el-timeline>
            <el-empty v-else description="还没有执行记录" :image-size="60" />
          </section>

          <section v-if="detail.report_markdown" class="detail__block">
            <h3>调研报告</h3>
            <div class="report" v-html="reportHtml" />
          </section>

          <section v-if="detail.evidence.length" class="detail__block">
            <h3>证据（{{ detail.evidence.length }} 条）</h3>
            <el-table :data="detail.evidence" size="small" border>
              <el-table-column prop="rank" label="#" width="56" />
              <el-table-column prop="filename" label="文档" min-width="160" show-overflow-tooltip />
              <el-table-column label="页码" width="72">
                <template #default="{ row }">{{ row.page ?? '—' }}</template>
              </el-table-column>
              <el-table-column label="分数" width="88">
                <template #default="{ row }">{{ row.score.toFixed(3) }}</template>
              </el-table-column>
              <el-table-column prop="snippet" label="摘要" min-width="240" show-overflow-tooltip />
            </el-table>
          </section>

          <section v-if="detail.status === 'done'" class="detail__block">
            <h3>审阅问题（{{ (detail.review_issues ?? []).length }}）</h3>
            <template v-if="(detail.review_issues ?? []).length">
              <el-alert
                v-for="(issue, index) in detail.review_issues ?? []"
                :key="index"
                class="review"
                :type="severityType(issue.severity)"
                :closable="false"
                :title="issue.claim"
                :description="`${issue.problem}｜建议：${issue.suggestion}`"
              />
            </template>
            <p v-else class="review__empty">未发现问题</p>
          </section>
        </div>
      </el-scrollbar>
    </template>
  </section>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import DOMPurify from 'dompurify'
import { marked } from 'marked'
import { errorMessage } from '../api'
import { formatDuration, formatTime, isActive, statusLabel, statusTagType } from '../status'
import { useRunsStore } from '../stores/runs'
import type { ReviewIssue } from '../types'

const AGENT_LABELS: Record<string, string> = {
  planner: 'Planner · 拆解',
  researcher: 'Researcher · 检索',
  analyst: 'Analyst · 分析',
  writer: 'Writer · 撰写',
  reviewer: 'Reviewer · 核查'
}

const store = useRunsStore()
const detail = computed(() => store.selected)
const outline = ref<string[]>([])
const saving = ref(false)
const resuming = ref(false)

const canSubmit = computed(
  () => outline.value.length > 0 && outline.value.every((item) => item.trim().length > 0)
)
const reportUrl = computed(() => `/api/runs/${store.selectedId ?? ''}/report.md`)
const reportHtml = computed(() =>
  DOMPurify.sanitize(marked.parse(detail.value?.report_markdown ?? '') as string)
)

watch(
  () => [store.selectedId, detail.value?.status] as const,
  () => {
    outline.value =
      detail.value?.status === 'awaiting_outline'
        ? detail.value.sub_questions.map((item) => item.text)
        : []
  },
  { immediate: true }
)

function addRow() {
  if (outline.value.length >= 8) return
  outline.value.push('')
}

function removeRow(index: number) {
  outline.value.splice(index, 1)
}

function move(index: number, delta: number) {
  const target = index + delta
  if (target < 0 || target >= outline.value.length) return
  const [item] = outline.value.splice(index, 1)
  outline.value.splice(target, 0, item)
}

async function save() {
  saving.value = true
  try {
    await store.saveOutline(outline.value.map((item) => item.trim()))
    ElMessage.success('大纲已保存')
  } catch (error) {
    ElMessage.error(errorMessage(error))
  } finally {
    saving.value = false
  }
}

async function saveAndResume() {
  resuming.value = true
  try {
    await store.saveOutline(outline.value.map((item) => item.trim()))
    await store.resume()
    ElMessage.success('已开始执行')
  } catch (error) {
    ElMessage.error(errorMessage(error))
  } finally {
    resuming.value = false
  }
}

async function cancel() {
  try {
    await store.cancel()
  } catch (error) {
    ElMessage.error(errorMessage(error))
  }
}

async function retry() {
  if (!detail.value) return
  try {
    await store.create(detail.value.topic)
  } catch (error) {
    ElMessage.error(errorMessage(error))
  }
}

async function removeRun() {
  if (!detail.value) return
  try {
    await store.remove(detail.value.id)
  } catch (error) {
    ElMessage.error(errorMessage(error))
  }
}

function severityType(severity: ReviewIssue['severity']): 'error' | 'warning' | 'info' {
  if (severity === 'high') return 'error'
  if (severity === 'medium') return 'warning'
  return 'info'
}
</script>
