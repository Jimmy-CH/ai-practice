import { defineStore } from 'pinia'
import { api } from '../api'
import type { DocumentItem } from '../types'

export const useDocumentsStore = defineStore('documents', {
  state: () => ({
    items: [] as DocumentItem[],
    loading: false,
    uploading: false
  }),
  actions: {
    async load() {
      this.loading = true
      try {
        this.items = await api<DocumentItem[]>('/documents')
      } finally {
        this.loading = false
      }
    },
    async upload(file: File) {
      this.uploading = true
      try {
        const form = new FormData()
        form.append('file', file)
        await api<DocumentItem>('/documents', { method: 'POST', body: form })
        await this.load()
      } finally {
        this.uploading = false
      }
    },
    async remove(id: string) {
      await api<void>(`/documents/${id}`, { method: 'DELETE' })
      await this.load()
    }
  }
})
