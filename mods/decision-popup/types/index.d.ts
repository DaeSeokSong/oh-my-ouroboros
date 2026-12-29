export type DecisionOption = {
  label: string
  detail?: string
  pros?: string
  cons?: string
  example: string
}

export type DecisionExperiment = {
  name: string
  what: string
  how: string
  why: string
}

export type DecisionItem = {
  id: string
  title: string
  // WHY: 입력에서는 필수지만 mod 가 만드는 정리 질문과 이 칸이 생기기 전에 열린 요청에는 없다(intent/2026-12-08-decision-popup-tabs-form-screen.md 개정 4)
  prior?: string
  problem?: string
  scenario: string
  terms?: Array<{ term: string; meaning: string }>
  experiments?: DecisionExperiment[]
  options: DecisionOption[]
}

export type DecisionRequest = {
  title: string
  items: DecisionItem[]
}

// REF: 양식 화면 입력을 정리한 꼴, intent/2026-12-08-decision-popup-tabs-form-screen.md 성공 기준 5 ~ 7
export type FormShowWhen = { field: string; includes?: string; equals?: string }

export type FormDetail = { who: string; when: string; where: string; what: string; how: string; why: string; example: string }

export type FormColumn =
  | { id: string; label: string; type: 'choice'; options: string[] }
  | { id: string; label: string; type: 'number'; min?: number; max?: number; step: number }

export type FormCell = string | number | null

export type FormFieldBase = { id: string; label: string; showWhen?: FormShowWhen }

export type FormField = FormFieldBase & (
  | { type: 'choice'; options: string[]; value: string | null }
  | { type: 'multi'; options: string[]; value: string[]; details?: Record<string, FormDetail> }
  | { type: 'number'; value: number; min?: number; max?: number; step: number }
  | { type: 'text'; value: string; placeholder?: string }
  | { type: 'preview'; value: string }
  | { type: 'rows'; columns: FormColumn[]; rows: Array<{ id: string; label: string; value: Record<string, FormCell> }> }
)

// REF: 참고 문서 한 건, intent/2026-12-08-decision-popup-tabs-form-screen.md 개정 3
export type FormRef = { path: string; what: string; how: string; why: string }

export type FormRequest = {
  title: string
  note?: string
  prior?: string
  plan: boolean
  fields: FormField[]
  buttons: string[]
  refs?: FormRef[]
}

export type FormValue = string | null | string[] | number | Record<string, Record<string, FormCell>>

// REF: 월간 피드백 검토 물음 창(intent/2026-12-08-monthly-feedback-review.md). 값은 scripts/feedback_review.py status 를 정화한 것이다.
export type ReviewPending = { correction: number; pattern: number; agent: number; other: number; aggRows: number; aggTotal: number; total: number }

// REF: 계열 건수(개정 1 개-6, scripts/feedback_family.py summary). 등록부가 없으면 null. unattached 는 원인을 안 붙인 새 실패의 수다.
export type ReviewFamilies = { targets: number; processed: number; unassigned: number; unattached: number }

export type ReviewStatus = { due: boolean; dueLocal: string; askLocal: string; lastLocal: string; timezone: string; owner: string | null; ownerExpired: boolean; phase: 'asking' | 'running' | null; retrySeconds: number; pending: ReviewPending | null; families: ReviewFamilies | null }

export type ReviewSession = { sid: string; name: string; status: string }

export type ReviewUnit = 'minute' | 'hour' | 'day' | 'month'

export type ReviewView = { status: ReviewStatus; sessions: ReviewSession[]; mode: 'main' | 'other' | 'defer'; amount: number; unit: ReviewUnit }

declare module 'claude-code' {
  interface PluginState {
    'decision-popup': {
      request: DecisionRequest | null
      answers: Record<string, number>
      texts: Record<string, string>
      page: number
      tab: string
      termsSeen: number[]
      cursor: string
      userSaidHidden: boolean
      unplaced: boolean
      t41Logged: number
      answeredSinceHuman: boolean
      langAnsweredSinceHuman: boolean
      mobileMode: boolean
      formRequest: FormRequest | null
      formValues: Record<string, FormValue>
      formFocus: Record<string, number>
      formTab: string
      cleanup: Record<string, string>
      review: ReviewView | null
    }
  }
}
