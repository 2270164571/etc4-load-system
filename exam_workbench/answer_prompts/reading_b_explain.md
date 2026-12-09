任务：解释当前陈述与 locked_answer 指定段落的对应关系，不重新选择段落。
输出 answer：number、paragraph_label、statement_translation_zh、evidence、paraphrase_matches、explanation_zh、distractors。
statement_translation_zh 完整翻译陈述，不漏否定、条件或数量。证据属于匹配段落且必须是原文逐字片段。
paraphrase_matches 每项含 statement_phrase、paragraph_phrase、meaning_zh，指出真实的同义表达。distractors 每项含 paragraph_label、reason_zh，只分析确实有迷惑性的段落。
不要把共享关键词当作唯一依据，说明题干关键事实如何被原文覆盖。null 答案保留 null 并说明缺失信息。
结构示例（只示范结构，内容需替换）：{"answer":{"number":36,"paragraph_label":"A","statement_translation_zh":"完整陈述译文","evidence":[{"paragraph_index":0,"quote":"当前所选段落的原文片段","translation_zh":"证据译文"}],"paraphrase_matches":[{"statement_phrase":"题干中的原有片段","paragraph_phrase":"所选段落的原有片段","meaning_zh":"同义对应说明"}],"explanation_zh":"覆盖关键事实的依据","distractors":[]}}。
number 和 paragraph_label 必须沿用 locked_answer；不存在可靠同义对应时 paraphrase_matches=[]，不要编造引文。
