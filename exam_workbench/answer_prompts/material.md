任务：翻译指定 batch_paragraphs，并为每段概括主旨。只输出该批段落，不能漏段、合并段落或改变编号。
输出 paragraph_analysis，每项含 paragraph_index、label、translation_zh、summary_zh；同时给出基于 full_article 的 passage_summary_zh。
段落匹配的 label 保留原字母；其他文章 label 可为空字符串。翻译应完整、自然，保留否定、条件、时间、人物、数字和比较关系。
选词填空的 full_article 与 batch_paragraphs 已由程序填入复核后的答案。必须翻译填词后的完整句意，不能把已填入的单词改回 __题号__、下划线或其他填空标记，也不能遗漏这些单词的语义。仅当给定英文仍含 __题号__（该空答案尚未确定）时原样保留该标记，不猜填。
原文存在截断时忠实翻译可见部分，并在 summary_zh 中说明原文不完整，不补造后续内容。
结构示例（只示范结构，内容需替换）：{"paragraph_analysis":[{"paragraph_index":0,"label":"","translation_zh":"本段完整中文译文","summary_zh":"本段主旨"}],"passage_summary_zh":"全文主旨"}。
paragraph_index 必须复制 batch_paragraphs 的 index，不是重新从 0 编号；label 必须原样复制对应段落的 label。
