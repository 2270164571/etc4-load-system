import type { Level, Part, PreviewOption } from './types'
export type AnswerPart=Exclude<Part,'listening'>
export interface MaterialParagraph {index:number;label:string;text:string}
export interface MaterialQuestion {id:string;number:number;text:string;options:PreviewOption[];sentence_en?:string}
export interface AnswerMaterial {
  id:string;part:AnswerPart;title:string;available:boolean;unavailable_reason:string;source_hash:string
  source:{directions?:string;title?:string;label?:string;passage_title?:string;word_bank?:PreviewOption[];figures?:{url:string;description:string}[]}
  paragraphs:MaterialParagraph[];questions:MaterialQuestion[]
  source_sentences?:{id:string;paragraph_index:number;text:string}[]
  word_limit?:{min:number|null;max:number|null;required_title_en:string|null;required_opening_en:string|null}
}
export interface Evidence {paragraph_index:number;quote:string;translation_zh:string}
export interface MeaningNote {expression_en?:string;text?:string;meaning_zh?:string;usage_zh?:string;point_zh?:string;explanation_zh?:string;source_expression_zh?:string;translation_en?:string;note_zh?:string}
export interface WordNote {
  id?:string;label?:string;word?:string;term_en?:string;surface_en?:string;form?:string;part_of_speech?:string
  meanings_zh?:string[];meaning_in_context_zh?:string;usage_zh?:string
  definitions?:{part_of_speech:string;meanings_zh:string[]}[];collocations?:MeaningNote[]
}
export interface QuestionAnswer {
  number:number;option_label?:string|null;paragraph_label?:string|null;word?:string;meaning_in_context_zh?:string
  review_status?:string;question_type?:string;question_translation_zh?:string;statement_translation_zh?:string
  grammar?:{required_part_of_speech:string;required_form:string;reason_zh:string}
  context_reason_zh?:string;explanation_zh?:string;evidence?:Evidence[]
  paraphrase_matches?:{statement_phrase:string;paragraph_phrase:string;meaning_zh:string}[]
  distractors?:{option_label?:string;word?:string;paragraph_label?:string;reason_zh:string}[]
  options_analysis?:{label:string;translation_zh:string;key_phrases?:{text:string;meaning_zh:string}[];reason_zh:string;error_type:string|null}[]
}
export interface ParagraphAnalysis {paragraph_index:number;label:string;translation_zh:string;summary_zh:string}
export interface SentenceAnalysis {
  sentence_id:string;unit_id?:string;paragraph_id?:string;paragraph_index?:number;source_sentence_ids?:string[]
  sentence_en:string;translation_en?:string;translation_zh:string;main_clause_en?:string;writing_function_zh?:string
  grammar_notes?:MeaningNote[];translation_notes?:MeaningNote[];expression_notes?:MeaningNote[];alternative_expressions?:MeaningNote[];vocabulary_ids?:string[]
}
export interface AnswerContent {
  answers?:QuestionAnswer[];passage_summary_zh?:string;summary_zh?:string;passage_label?:string
  paragraph_analysis?:ParagraphAnalysis[];word_bank_analysis?:WordNote[]
  sentence_analysis?:SentenceAnalysis[];vocabulary?:WordNote[]
  reference_translation?:{paragraph_index:number;text_en:string}[]
  task_analysis?:{genre?:string;prompt_translation_zh?:string;required_points_zh?:string[];word_limit?:{min:number|null;max:number|null};required_title_en?:string|null;required_opening_en?:string|null}
  writing_plan?:{central_view_zh:string;paragraph_outline:{paragraph_id:string;purpose_zh:string;key_points_zh:string[]}[]}
  sample_essay?:{title_en:string|null;word_count:number;paragraphs:{paragraph_id:string;text_en:string;translation_zh:string}[]}
}
export interface AnswerResult extends AnswerContent {schema_version:string;exam_id:string;part:AnswerPart;answer_source:string;review_status:string;passages?:AnswerContent[]}
export interface AnswerDocument {exam_id:string;unit_id:string;source_hash:string;model:string;created_at:string;updated_at?:string;prompt_version:string;result:AnswerResult;stale:boolean;answer_layer?:'local'|'official'}
export type AnswerGenerationScope='unit'|'question'|'module'|'sentence'
export type AnswerGenerationModule='answers'|'options'|'material'|'word_bank'|'sentences'|'vocabulary'|'guide'
export interface AnswerGenerationItem {id:string;modules:('answers'|'options'|'sentences'|'vocabulary')[]}
export interface AnswerGenerationSelection {unit_id:string;full:boolean;modules:('material'|'word_bank'|'guide')[];items:AnswerGenerationItem[]}
export interface AnswerRunTask {unit_id:string;title:string;part:AnswerPart;status:'queued'|'running'|'completed'|'failed'|'cancelled';stage:string;completed:number;total:number;error?:string|null;started_at?:string|null;finished_at?:string|null}
export interface AnswerRun {id:string;exam_id:string;unit_id:string;scope:AnswerGenerationScope|'batch'|'choices';question_id:string|null;module?:AnswerGenerationModule|null;selections?:AnswerGenerationSelection[];parallel_workers?:number;tasks?:AnswerRunTask[];status:'queued'|'running'|'completed'|'partial'|'failed'|'cancelled';stage:string;completed:number;total:number;created_at:string;finished_at:string|null;error:string|null;model:string;cancel_requested:boolean}
export interface AnswerWorkspace {exam:{id:string;title:string;level:Level;year:number;month:number;set_number:number};units:AnswerMaterial[];documents:Record<string,AnswerDocument|null>;runs:AnswerRun[]}
export interface AnswerModelSettings {provider:'ollama'|'compatible';base_url:string;model:string;timeout:number;has_key:boolean}
