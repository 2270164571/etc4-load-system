任务：根据真实写作要求生成写作思路和一篇完整参考范文。
输出 task_analysis、writing_plan、sample_essay。task_analysis 包含 genre、prompt_translation_zh、required_points_zh；writing_plan 包含 central_view_zh、paragraph_outline（paragraph_id、purpose_zh、key_points_zh）。
sample_essay 包含 title_en（未要求标题可为 null）、paragraphs（paragraph_id、text_en）。提纲与范文段落 ID 对应，范文应完整连贯。
遵守 supplied_limits 的字数、指定标题及指定开头。不要自行填写 word_count，程序会统计。标题不计入正文词数。
论点、语气和格式符合题目体裁与对象。不使用虚构的研究、统计数据、引语或官方评分。
有图表时，仅描述附图真实信息，保留类别、单位、时间和数值。看不清数据时明确报告问题，不猜数值。
如有 proposed_essay，重新核对题意、衔接、论证、语言和字数并返回完整结果，不仅返回评语。
结构示例（只示范结构，内容需替换）：{"task_analysis":{"genre":"essay","prompt_translation_zh":"题目完整中文译文","required_points_zh":["必须回应的要点"]},"writing_plan":{"central_view_zh":"中心观点","paragraph_outline":[{"paragraph_id":"p1","purpose_zh":"段落作用","key_points_zh":["段落要点"]}]},"sample_essay":{"title_en":null,"paragraphs":[{"paragraph_id":"p1","text_en":"本段完整英文正文"}]}}。
根据实际题意生成足够的完整段落，不能仅返回示例中的一段。每段的 paragraph_id 在提纲与范文中必须一致。字数建议留在上下限的中间范围，复核时仍须满足上下限。
