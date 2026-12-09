任务：结合当前文章（article）语境，解释本批次 word_bank 中全部词在该语境下的对应词义，输出 word_bank_analysis，不作答。
每项含 label、word、form、part_of_speech、meaning_in_context_zh（均不可为空）。
word 必须与原词库逐字相同，保留原有词形。part_of_speech 用 noun、verb、adjective、adverb 等；form 另列词形，如 base、past_participle、gerund、plural。
meaning_in_context_zh 必须结合当前文章语境给出贴合上下文的简明中文词义，不生成通用词典的多义项列表，不省略未被选中的干扰词。
结构示例（只示范结构，内容需替换）：{"word_bank_analysis":[{"label":"A","word":"当前词库原词形","form":"base","part_of_speech":"verb","meaning_in_context_zh":"在该语境下的中文词义"}]}。
完整覆盖当前 word_bank 的全部字母。
