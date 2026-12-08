export interface DocumentItem {
  id: string
  filename: string
  ext: string
  size_bytes: number
  char_count: number
  chunk_count: number
  created_at: string
}

export interface RunSummary {
  id: string
  topic: string
  status: string
  error_code: string | null
  created_at: string
}

export interface SubQuestion {
  id: string
  position: number
  text: string
  origin: string
}

export interface StepItem {
  id: string
  agent: string
  position: number
  status: string
  detail: string | null
  error: string | null
  started_at: string
  finished_at: string | null
}

export interface EvidenceItem {
  id: string
  rank: number
  filename: string
  page: number | null
  score: number
  snippet: string
  sub_question_id: string
}

export interface ReviewIssue {
  severity: 'high' | 'medium' | 'low'
  claim: string
  problem: string
  suggestion: string
}

export interface RunDetail extends RunSummary {
  error_message: string | null
  report_markdown: string | null
  review_issues: ReviewIssue[] | null
  sub_questions: SubQuestion[]
  steps: StepItem[]
  evidence: EvidenceItem[]
}
