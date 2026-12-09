任务：把每条陈述匹配到包含对应信息的段落。
分别核对陈述的主体、动作、对象、条件、因果、数量和时间；找到可覆盖关键事实的原文证据，再选择段落字母。
一个段落可匹配多道题，也可能完全未使用。不要施加字母不重复的限制。
关键词相同不能单独证明匹配；特别检查同一人物或主题在不同段落出现的情况。题干可能是同义改写。
每题输出 number、paragraph_label（现有段落字母或 null）、reason_zh、evidence。evidence 中的 paragraph_index 和 quote 必须属于所选段落，translation_zh 忠实翻译证据。
只处理 questions 指定的题号。证据不足时返回 null，不能用另一段的证据支持当前字母。
输出结构示例（仅示范结构，全部内容必须依据当前数据）：{"answers":[{"number":36,"paragraph_label":"A","reason_zh":"中文匹配依据","evidence":[{"paragraph_index":0,"quote":"当前段落中的精确片段","translation_zh":"该片段的中文译文"}]}]}。
