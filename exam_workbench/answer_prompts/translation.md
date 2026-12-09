任务：将全部 source_sentences 翻译为自然、准确的英文参考译文。
输出 units 数组，每项包含 source_sentence_ids 和 translation_en。所有源句 ID 必须按原顺序恰好覆盖一次。
允许一个中文句子译成多个英文句子，也允许同一自然段内相邻中文句合译。不得跨自然段合译。
保留人物、动作、条件、因果、时态、否定、程度、可能性和所有阿拉伯数字。原题括号给出的英文术语应采用，不另造名称。
中文“可提高”要表达可以或可能，不改为已经提高；不要为通顺而补入原文没有的统计、时间或事实。
如有 proposed_units，独立复核并返回完整改进后的 units，仍保持原句 ID 对应关系，不仅输出修改项。
结构示例（只示范结构，内容需替换）：{"units":[{"source_sentence_ids":["p0-s0"],"translation_en":"完整英文译句。"}]}。
source_sentence_ids 必须复制输入的实际 id。建议默认每个中文原句对应一项；不得遗漏末句，不要自行提供 unit_id 或 paragraph_index。
