任务：只解释当前 question 的 locked_answer，不重新选择答案。
输出 answer 对象：number、option_label、word、meaning_in_context_zh、grammar、context_reason_zh、distractors。
grammar 包含 required_part_of_speech、required_form、reason_zh。区分词性与词形，例如动词和过去分词不是同一个维度。
解释空格的句法位置、必要词形、搭配和上下文含义。distractors 只列真正容易混淆的现有选项，每项包含 option_label、word、reason_zh；不要编造其他选项。
locked_answer 为 null 时保留 null，用 explanation_zh 说明证据不足，其他解析数组可为空，不能擅自补一个字母。
确定答案时的结构示例（只示范结构，内容需替换）：{"answer":{"number":26,"option_label":"A","word":"词库原词形","meaning_in_context_zh":"本句中文含义","grammar":{"required_part_of_speech":"verb","required_form":"past_participle","reason_zh":"具体句法依据"},"context_reason_zh":"具体语境依据","distractors":[{"option_label":"B","word":"另一词库原词形","reason_zh":"排除依据"}]}}。
number 和 option_label 必须逐字沿用 locked_answer 的值；没有真实易混项时 distractors=[]。
