import { defineStore } from 'pinia'
import { ElMessage } from 'element-plus'
import { api } from '../api'
import { isActive } from '../status'
import type { RunDetail, RunSummary, StepItem, SubQuestion } from '../types'

let source: EventSource | null = null

function closeSource() {
  source?.close()
  source = null
}

interface StatusEvent {
  status: string
  error_code: string | null
}

export const useRunsStore = defineStore('runs', {
  state: () => ({
    items: [] as RunSummary[],
    detail: null as RunDetail | null,
    selectedId: null as string | null,
    loading: false
  }),
  getters: {
    selected(state): RunDetail | null {
      return state.detail && state.detail.id === state.selectedId ? state.detail : null
    }
  },
  actions: {
    async load() {
      this.loading = true
      try {
        this.items = await api<RunSummary[]>('/runs')
      } finally {
        this.loading = false
      }
    },
    async create(topic: string) {
      const run = await api<RunSummary>('/runs', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ topic })
      })
      await this.load()
      await this.select(run.id)
    },
    async select(id: string) {
      if (this.selectedId === id) {
        await this.refresh()
        return
      }
      this.selectedId = id
      this.detail = null
      closeSource()
      await this.refresh()
      this.connect()
    },
    async refresh() {
      if (!this.selectedId) return
      const detail = await api<RunDetail>(`/runs/${this.selectedId}`)
      this.detail = detail
      this.syncSummary(detail)
    },
    syncSummary(detail: RunDetail) {
      const item = this.items.find((entry) => entry.id === detail.id)
      if (item) {
        item.status = detail.status
        item.error_code = detail.error_code
      }
    },
    applyStatus(status: string, errorCode: string | null | undefined) {
      const item = this.items.find((entry) => entry.id === this.selectedId)
      if (item) {
        item.status = status
        item.error_code = errorCode ?? null
      }
      if (this.detail && this.detail.id === this.selectedId) {
        this.detail.status = status
        this.detail.error_code = errorCode ?? this.detail.error_code
      }
    },
    connect() {
      closeSource()
      const runId = this.selectedId
      if (!runId) return
      const events = new EventSource(`/api/runs/${runId}/events`)
      source = events

      events.addEventListener('snapshot', (event) => {
        if (this.selectedId !== runId) return
        const payload = JSON.parse((event as MessageEvent).data) as RunDetail
        this.detail = payload
        this.syncSummary(payload)
        if (!isActive(payload.status)) events.close()
      })

      events.addEventListener('run', (event) => {
        if (this.selectedId !== runId) return
        const payload = JSON.parse((event as MessageEvent).data) as StatusEvent
        this.applyStatus(payload.status, payload.error_code)
        if (!isActive(payload.status)) void this.refresh()
      })

      events.addEventListener('step', (event) => {
        if (this.selectedId !== runId || !this.detail) return
        const step = JSON.parse((event as MessageEvent).data) as StepItem
        const index = this.detail.steps.findIndex((entry) => entry.id === step.id)
        if (index >= 0) this.detail.steps[index] = step
        else this.detail.steps.push(step)
      })

      // 名为 error 的业务事件与 EventSource 原生连接错误共用同一个事件名：
      // 原生错误没有 data，直接返回，交给浏览器自动重连。
      events.addEventListener('error', (event) => {
        const data = (event as MessageEvent).data
        if (!data) return
        const payload = JSON.parse(data) as { code: string; message: string }
        ElMessage.error(`${payload.code}：${payload.message}`)
      })

      events.addEventListener('done', (event) => {
        const payload = JSON.parse((event as MessageEvent).data) as StatusEvent
        this.applyStatus(payload.status, payload.error_code)
        events.close()
        if (this.selectedId === runId) void this.refresh()
      })
    },
    disconnect() {
      closeSource()
    },
    async saveOutline(texts: string[]) {
      if (!this.selectedId) return
      await api<SubQuestion[]>(`/runs/${this.selectedId}/outline`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ sub_questions: texts })
      })
      await this.refresh()
    },
    async resume() {
      if (!this.selectedId) return
      await api(`/runs/${this.selectedId}/resume`, { method: 'POST' })
      await this.refresh()
      this.connect()
    },
    async cancel() {
      if (!this.selectedId) return
      await api(`/runs/${this.selectedId}/cancel`, { method: 'POST' })
      await this.refresh()
      await this.load()
    },
    async remove(id: string) {
      await api<void>(`/runs/${id}`, { method: 'DELETE' })
      if (this.selectedId === id) {
        closeSource()
        this.selectedId = null
        this.detail = null
      }
      await this.load()
    }
  }
})
