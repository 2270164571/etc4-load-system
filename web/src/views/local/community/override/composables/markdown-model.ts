import type { JsonValue, JsonObject } from '../types'

export interface MarkdownSpan { path: string; start: number; end: number; line: number; value: string }
export interface MarkdownParagraph { line: number; label: string; section: string }
export interface MarkdownProblem { line: number; path: string; message: string }
export interface MarkdownResult { value: JsonValue | null; spans: MarkdownSpan[]; paragraphs: MarkdownParagraph[]; errors: MarkdownProblem[] }
export interface MarkdownSection { title: string; line: number; start: number; end: number }

export function object(value: JsonValue | undefined): JsonObject {
  return value && typeof value === 'object' && !Array.isArray(value) ? value : {}
}
export function array(value: JsonValue | undefined): JsonValue[] {
  return Array.isArray(value) ? value : []
}
export function string(value: JsonValue | undefined): string {
  return typeof value === 'string' ? value : value === undefined || value === null ? '' : String(value)
}
export function copy(value: JsonValue | undefined): JsonObject {
  return JSON.parse(JSON.stringify(object(value))) as JsonObject
}
export function setText(target: JsonObject, key: string, value: string) {
  if (key in target || value) target[key] = value
}
export function setArray(target: JsonObject, key: string, value: JsonValue[]) {
  if (key in target || value.length) target[key] = value
}
