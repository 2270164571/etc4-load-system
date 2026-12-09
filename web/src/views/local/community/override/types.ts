import type { Part } from '../../../../api/types'

export type JsonValue = string | number | boolean | null | JsonValue[] | JsonObject
export interface JsonObject { [key: string]: JsonValue | undefined }

export interface ExamDocument extends JsonObject {
  writing?: JsonObject | null
  listening?: JsonObject | null
  reading?: JsonObject | null
  translation?: JsonObject | null
  extraction?: JsonObject
}

export interface FieldChange {
  path: string
  before: JsonValue
  after: JsonValue
}

export interface OverrideIssue {
  id: string
  part: Part
  path: string
  message: string
  severity: 'error' | 'warning'
  line?: number
  markdown?: boolean
}
