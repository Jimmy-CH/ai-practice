import { defineStore } from 'pinia'
import { api } from '../api'
import type { RunDetail, RunSummary } from '../types'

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
      this.selectedId = id
      this.detail = null
      await this.refresh()
    },
    async refresh() {
      if (!this.selectedId) return
      this.detail = await api<RunDetail>(`/runs/${this.selectedId}`)
      this.syncSummary(this.detail)
    },
    syncSummary(detail: RunDetail) {
      const item = this.items.find((entry) => entry.id === detail.id)
      if (item) {
        item.status = detail.status
        item.error_code = detail.error_code
      }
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
        this.selectedId = null
        this.detail = null
      }
      await this.load()
    }
  }
})
