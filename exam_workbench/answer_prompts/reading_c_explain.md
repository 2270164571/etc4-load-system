任务：只为当前 question 和 locked_answer 生成解析。不得重新选择答案。
输出 answer：number、option_label、question_type、question_translation_zh、evidence、explanation_zh、options_analysis。
question_type 为 detail、inference、main_idea、attitude、vocabulary 或 purpose。
options_analysis 必须包含当前题全部选项，每项含 label、translation_zh、key_phrases、reason_zh、error_type。key_phrases 每项含 text、meaning_zh。
忠实翻译所有选项，即使选项错误，也不能把译文改成原文正确观点。保留否定、程度、范围、条件和可能性。
正确选项 error_type=null；错误选项可用 not_supported、contradicted、overgeneralization、wrong_viewpoint、scope_mismatch、causal_reversal 或 paraphrase_distortion。
所有证据 quote 都是原文，不能新增研究、事实或观点。null 答案保留 null，说明材料不足，同时仍翻译全部选项；不要宣称某个选项正确。
顶层结构是 {"answer":{"number":46,"option_label":"A","question_type":"detail","question_translation_zh":"完整题干译文","evidence":[{"paragraph_index":0,"quote":"当前文章的原文片段","translation_zh":"证据译文"}],"explanation_zh":"选择依据","options_analysis":[{"label":"A","translation_zh":"选项完整译文","key_phrases":[{"text":"该选项原有词组","meaning_zh":"词组释义"}],"reason_zh":"选择或排除的具体依据","error_type":null}]}}。
此示例只说明结构。number 和 option_label 必须沿用 locked_answer；options_analysis 必须覆盖实际全部选项，不能只生成示例中的一个。没有重点词组时 key_phrases=[]；确定答案时每个错误选项都必须填写允许的 error_type。
