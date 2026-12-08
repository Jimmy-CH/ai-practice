export const ACTIVE_STATUSES = ['planning', 'researching', 'analyzing', 'writing', 'reviewing'] as const

const STATUS_LABELS: Record<string, string> = {
  pending: '排队中',
  planning: '拆解中',
  awaiting_outline: '待确认大纲',
  researching: '检索中',
  analyzing: '分析中',
  writing: '撰写中',
  reviewing: '核查中',
  done: '已完成',
  failed: '失败',
  cancelled: '已取消',
  running: '执行中',
  succeeded: '成功',
  skipped: '已跳过'
}

export type TagType = 'primary' | 'success' | 'warning' | 'danger' | 'info'

export function statusLabel(status: string): string {
  return STATUS_LABELS[status] ?? status
}

export function statusTagType(status: string): TagType {
  if (status === 'awaiting_outline') return 'warning'
  if (status === 'done' || status === 'succeeded') return 'success'
  if (status === 'failed') return 'danger'
  if (status === 'cancelled' || status === 'skipped') return 'info'
  return 'primary'
}

export function isActive(status: string): boolean {
  return (ACTIVE_STATUSES as readonly string[]).includes(status)
}

export function formatTime(value: string | null): string {
  if (!value) return '—'
  return new Date(value).toLocaleString('zh-CN', { hour12: false })
}

export function formatDuration(start: string, end: string | null): string {
  const from = new Date(start).getTime()
  const to = end ? new Date(end).getTime() : Date.now()
  const seconds = Math.max(0, Math.round((to - from) / 1000))
  if (seconds < 60) return `${seconds}s`
  return `${Math.floor(seconds / 60)}m${seconds % 60}s`
}
