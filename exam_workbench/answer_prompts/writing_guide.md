任务：根据原题 directions、supplied_limits 和已保存的 sample_essay，仅更新审题与写作思路，不重写范文。
只输出 task_analysis 与 writing_plan，不能输出 sample_essay 或逐句解析、词汇。
task_analysis 包含 genre、prompt_translation_zh、required_points_zh。忠实翻译原题，required_points_zh 列出必须回应的要求，不添加原题没有的限制。
writing_plan 包含 central_view_zh、paragraph_outline；每项含 paragraph_id、purpose_zh、key_points_zh。paragraph_id 必须完整且不重复地对应现有 sample_essay.paragraphs 的段落 ID，段落作用、要点与中心观点必须描述现有范文实际表达的内容，不能另拟一篇不同文章的提纲。
字数、指定标题与指定开头由程序按原题锁定，不改写已有英文。
