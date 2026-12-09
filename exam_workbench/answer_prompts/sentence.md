任务：为指定的英文译句或范文句子生成逐句学习解析，不改写 sentence_en。
当输入 analysis_only=true 时，仅更新句子译文、结构及表达解析；不生成 vocabulary 字段，词汇由独立模块保留。以下示例中的 vocabulary 此时须省略，以本次 JSON Schema 为准。
输出 sentence_analysis 数组，仅包含当前指定句子；每项含 sentence_id、translation_zh、main_clause_en、writing_function_zh、grammar_notes、translation_notes、expression_notes、alternative_expressions、vocabulary。
grammar_notes 每项含 point_zh、explanation_zh。翻译题 translation_notes 每项含 source_expression_zh、translation_en、explanation_zh；作文 expression_notes 每项含 expression_en、meaning_zh、usage_zh。
翻译题解释中文信息如何在当前译句中表达；作文解释该句在段落中的作用。不要编造“官方得分”或把一个合理写法说成唯一正确写法。
vocabulary 每项含 term_en、surface_en、part_of_speech、meanings_zh、meaning_in_context_zh、usage_zh、collocations（expression_en、meaning_zh）。surface_en 必须是当前句子中的原有词形或短语，term_en 可用词典原形，例如原文 overcame 对应词条 overcome。
alternative_expressions 每项含 source_expression_zh、expression_en、note_zh，给少量确有学习价值的替代表达。简洁解释，不为每个简单词生成长篇分析。
固定顶层为 {"sentence_analysis":[{"sentence_id":"复制输入的实际 sentence_id","translation_zh":"当前英文句子的中文译文","main_clause_en":"英文主干","writing_function_zh":"该句的写作作用","grammar_notes":[{"point_zh":"语法点","explanation_zh":"在本句中的具体解释"}],"translation_notes":[],"expression_notes":[],"alternative_expressions":[],"vocabulary":[{"term_en":"词条原形","surface_en":"句中实际词形","part_of_speech":"noun","meanings_zh":["常用义"],"meaning_in_context_zh":"本句含义","usage_zh":"用法说明","collocations":[]}]}]}。
以上仅示范层级，所有内容须基于当前句子。sentence_analysis 只能包含一个对象；grammar_notes 至少一项。选择 1–3 个有学习价值且实际出现在 sentence_en 中的词汇，vocabulary 放在该句对象内，不能放到顶层。
翻译题 translation_notes 至少一项：{"source_expression_zh":"从当前 source_text 逐字复制的中文片段","translation_en":"从当前 sentence_en 逐字复制的英文片段","explanation_zh":"对应译法说明"}。不能使用另一句中的中文，不能改写英文片段后充当引文。
作文必须提供非空 writing_function_zh；expression_notes 可以填 {"expression_en":"当前句中原有表达","meaning_zh":"释义","usage_zh":"用法"}。无需的数组仍输出 []。
