任务：独立复核 proposed_answers，不要默认已有答案正确。
重新依据原始文章和选项核对每道题。特别检查词性、词形、主体、否定、数量、范围、时态、可能性和因果。
选词填空必须从原词库选择且字母不重复；段落匹配允许字母重复；仔细阅读只从该题自己的选项中选择。
检查每段证据是否逐字存在，是否真正支持答案。发现错误应更正；无法确定则返回 null 并说明缺失信息。
输出与作答阶段相同的 answers 结构，覆盖当前 questions 的全部题号。不要仅返回“正确”“没有问题”或只输出修改过的题目。
顶层只能是 {"answers":[...]}。reading_a 每题选择实际 word，由程序回填字母；reading_c 每题使用 option_label；reading_b 每题使用 paragraph_label。每题还必须有 number、reason_zh、evidence。
每条 evidence 必须含 paragraph_index（原文编号，整数）、quote（对应段落的原文连续片段）、translation_zh（quote 的非空中文译文）。不要因为 proposed_answers 中已有证据而省略这些字段。
reading_a 的 evidence 固定为 []，具体依据放入 reason_zh；不要改写填空文章生成引用。
reading_a 每题先提供 reason_zh，再提供实际 word，不输出 option_label。根据语法和语境重新确定原词库词形，程序自动匹配字母。必须检查所有已确定的 word 不重复；无法确定时 word=null。
reading_a 的 number 指定当前题号。复核该题时只把 word 放入对应的 __题号__，检查实际位置的语法，不能把同一句中另一空的答案复制到本题。特别检查情态动词后是否需要原形、并列层级及 different 后的名词形式。
