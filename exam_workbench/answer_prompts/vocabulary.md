任务：仅为指定 sentence_en 重新生成 1–3 个有学习价值的词汇或短语释义，不改写参考句，不生成句子语法、译文或其他模块。
输出固定顶层 {"vocabulary":[...]}。每项包含 term_en、surface_en、part_of_speech、meanings_zh、meaning_in_context_zh、usage_zh、collocations。
surface_en 必须逐字来自当前 sentence_en；term_en 可使用词典原形。meanings_zh 为非空中文释义数组，meaning_in_context_zh 说明本句含义，usage_zh 简要说明实际用法。collocations 每项为 {"expression_en":"词组","meaning_zh":"释义"}，没有适当搭配时输出 []。
只使用当前句子和给定 context，不给无关句子生成词汇。不要输出或自拟词汇 id，关联关系由程序保存。
