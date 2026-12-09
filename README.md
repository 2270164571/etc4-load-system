# 英语四六级 PDF 提取流程

新增“数据管理”页面：原卷对照校对、六类板块结构化编辑、PDF 上传与按套提取、识别候选比较、草稿发布、修改历史和归档恢复。入口为 `http://127.0.0.1:8765/#/admin`；详见 [管理端使用说明](管理端使用说明.md)。管理端保留原有提取文件，现有预览及导出读取已发布版本。

管理端“试卷校对”保留六个模块导航，使用 Markdown 编辑器和侧边行号、段号校对正文，通过底部三个圆点切换正文、文字检查结果和结构检查结果。Markdown 成功解析后同步到原有结构数据；草稿预览位于右侧，可与原始 PDF 切换。顶部“全文检查”和模块“文字检查”经确认后发起文字与语义检查，“结构检查”重新检查整卷结构，“重新提取”弹窗提供模式选择、进度和按模块比较候选 Markdown。现有发布和 TXT/Word/PDF 导出继续使用结构数据。

本地试卷管理页面已实现，使用 Python/FastAPI 后端和 Vue 3/TypeScript 前端。双击项目根目录的 `启动试卷工作台.cmd`，自动打开 http://127.0.0.1:8765 。页面分为“选择试卷”和“配置与导出”，列表、设置和 PDF 预览独立滚动；支持四级/六级切换、年份与试卷多选、按板块导出 TXT/Word/PDF、自定义排版、原始 PDF 查看及任务面板下载。完整说明见 [工作台使用说明](工作台使用说明.md)。

页面接入四级和六级各 58 套数据；六级合订文件末尾混入的四级页面已排除。正式 JSON 和 Word 保存在 `output/cet4/`、`output/cet6/`，网页按所选内容导出的结果保存在 `output/exports/`。六级 57 套通过结构检查，2019 年 12 月第 2 套来源未找到作文，保留待复核标记；详见 [六级提取报告](output/cet6/六级提取报告.md)。结构检查不代表逐字准确率。

代码位于项目根目录，原始 PDF、答案、音频和既有整理资料保留在 `四级真题/`、`六级真题/`。四级和六级共用结构解析、字段恢复和 Word 生成器；六级另有合订文件索引与共用页裁切。

统一入口：`python -B -m cet4_pdf2word_v3`。最新准确性修改见 [准确性优化报告](output/evaluation/accuracy-optimization-20261009/准确性优化报告.md)，修改前的 43 份扩展评估见 [泛化验证报告](output/evaluation/generalization-20261009/泛化验证报告.md)。

## 流程和文件职责

```mermaid
flowchart TD
    CLI[统一 CLI] --> Loader[Marker JSON / PDF 文本]
    Loader --> IR[真实坐标 DocumentIR]
    IR --> Normalize[统一标题、条目边界及套卷分组]
    Normalize --> Parser[正文、段落及题目解析]
    Parser --> Recovery[缺失字段的证据校验与兜底]
    Recovery --> Output[逐套 JSON 与完整性校验]
    Output --> Word[Word 生成]
```

| 文件 | 职责 |
| --- | --- |
| `cli.py` / `batch.py` | 参数、PDF 发现、产物复用、逐套命名、批次报告 |
| `loaders/__init__.py` | 检查与批处理共用的提取策略；文本不合格时切换 Marker |
| `loaders/marker.py` | Marker JSON、进程内模型复用；每份 PDF 使用独立 converter |
| `loaders/pymupdf.py` / `text_quality.py` | PDF 物理行、真实坐标、印刷页码与文本质量判断 |
| `loaders/ocr.py` | Marker 丢失正文时，直接按页面文字行识别所需页 |
| `loaders/windows_ocr.py` / `.ps1` | 本机离线中文 OCR，仅恢复明确的听力省略说明，不使用其英文识别覆盖正文 |
| `marker_adapter.py` | HTML 实体和列表/表格条目转为 IR，保留填空编号 |
| `ir.py` / `paragraphs.py` | 中间数据、序列化及按实际左边界合并自然段 |
| `normalizer.py` | 块内边界、断开的标题、行序、可靠印刷页码顺序和套卷分组 |
| `parser.py` / `models.py` / `templates.py` | 四级板块、题目、选项及语义数据模型 |
| `recovery.py` | 按字段选择可靠 PDF 文本、保留完整题目，并对缺失字段统一补做一次按行 OCR |
| `pipeline.py` | 组合解析、按套输出及明示共享板块的同步 |
| `choice_repair.py` | 保留旧调用接口；从同一份解析结果导出选择题，无第二套覆盖逻辑 |
| `validators.py` / `storage.py` | 统一结构校验和 UTF-8 JSON 读写 |
| `word_generator.py` | 单份或目录 Word 生成 |
| `tests/` | 真实问题对应的回归测试和 CLI/产物集成测试 |
| `scripts/process_cet6.py` / `verify_cet6_artifacts.py` / `report_cet6.py` | 六级逐套正式处理、Word 实际渲染核对、最终报告 |

旧的区域 Markdown 兜底、近似坐标、按最近块中心覆盖选项的分支已移除。`inspect` 和 `batch` 现在使用同一提取器和真实坐标。

## 环境与模型

本机已有 `paper-reader` Conda 环境：

```powershell
conda activate paper-reader
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:MODEL_CACHE_DIR = 'E:\英语语法解析数据集\英语四六级\output\evaluation\marker-audit-20261009\model-cache'
python -B -m cet4_pdf2word_v3 deps
python -B -m unittest discover -s tests -v
```

其他环境先安装 `requirements.txt`。已验证的环境为 marker-pdf 1.10.2、surya-ocr 0.17.1、PyMuPDF 1.27.2.3 和支持 CUDA 的 PyTorch 2.12.0。

五组模型已经下载并用于真实 PDF，权重约 3.44 GB。存放位置就是上面的 `MODEL_CACHE_DIR`，清理评估产物时保留该目录。下载脚本、具体模型版本和复用说明见 [模型下载说明](output/evaluation/marker-audit-20261009/模型下载说明.md)。

## 提取和校验

```powershell
# 默认 Marker；处理前 5 份原始四级 PDF
python -B -m cet4_pdf2word_v3 batch

# 处理指定原始年月目录，0 表示全部
python -B -m cet4_pdf2word_v3 batch --input "四级真题/【2025年12月】大学生英语四级真题+答案解析+听力音频" --limit 0 --stage all

# 可选：先检查 PDF 文本质量及试卷完整性；不合格则使用 Marker
python -B -m cet4_pdf2word_v3 batch --input "实际试卷.pdf" --strategy auto

# 使用相同 input/output 检查产物
python -B -m cet4_pdf2word_v3 batch --stage check-ir
python -B -m cet4_pdf2word_v3 batch --stage validate-exam
```

`--output` 默认是 `output/cet4/`。扫描跳过 `etc4`、输出、临时和工具目录，排除答案/解析 PDF；显式指定 `etc4` 时可扫描其中的 PDF。

| 阶段 | 产物或行为 |
| --- | --- |
| `marker` | 提取或复用 `*.marker.json`；该阶段始终使用 Marker |
| `ir` | 生成 `*.ir.json` |
| `exam` / `all` | 生成逐套 `*.exam.json` 并执行完整性校验 |
| `check-ir` | 检查中间数据，生成 `ir.check_report.txt` |
| `validate-exam` | 检查每套 JSON，生成 `exam.validate_report.txt` |

提取还生成 `exam.batch_report.txt`。任一输出不合格，批处理返回非零退出状态；不完整的 JSON 保留供检查。`all` 的终点为 JSON，Word 单独生成。

`marker` 为默认策略。`auto` 只在 PDF 文本质量及结构检查均通过时直接使用文本；`pymupdf` 只读取 PDF 文本，不运行备用 OCR。数值质量评分本身不能证明文字正确。

已有 Marker JSON 可以复用；IR 和试卷 JSON 按当前代码重新生成。要从头重新 OCR，指定新的输出目录。

## 合订卷与缺失字段

本地工作台支持显示原卷省略范围，并在导出时逐套、逐板块选择关联来源。默认保留省略说明；题序或共用关系未确认的来源标为“练习补充”，由用户手动选择。TXT、Word、PDF 同步标明来源，补全不会改写正式提取 JSON。使用方法见 [工作台使用说明](工作台使用说明.md)，本次验证见 [省略补全功能验证](output/workbench-qa/omissions/省略补全功能验证.md)。

合订卷按各套写作板块分组，分别保留对应作文和翻译。例如 `2022.09四级真题第1套.exam.json` 到 `第3套.exam.json`，另有原 PDF 对应的 `*.exams.json` 列出所有输出。独立 `validate-exam` 会检查清单内的每一套。

若后两套原文只提供作文和翻译，JSON 的 `extraction.profile` 记录其范围。只有原文明确写出共用听力、阅读时才复用板块，并记录 `extraction.shared_parts`。例如 2023 年 3 月合订卷有明确编者说明；2022 年 9 月样本未据此推定共享内容。

恢复先比较同一份 PDF 的可靠物理文本，分别处理作文、翻译、听力和阅读各节，不整页覆盖已经完整的字段。词库可以独立恢复；选择题保留已有完整题目，只补回缺失部分。仍有结构缺失时，将相关页面合并为一次按行 OCR 请求。恢复来源记录在 `extraction.recoveries`，尝试范围记录在 `extraction.ocr_attempts`；`*.ir.json` 保留主提取器的原始坐标与文本，恢复使用的物理 PDF 行可按来源和页号追溯。

填空编号要求唯一递增的 26–35 路径，普通年龄和百分比不会作为编号。若 OCR 只识别出下划线，只有十个可见位置且至少五个可读编号与位置一致时才恢复编号。印刷页码只有在全部页码唯一、连续时用于恢复阅读顺序，题目的物理页号仍然保留。

校验检查空作文、翻译、HTML 残留、缺失选项、听力尾题、填空正文和编号、词库、阅读 B 连续段落标签及 36–45 陈述、阅读 C 正文、题干及 46–55 题。原 PDF 中的重复选项标签或缺页仍报告异常。

## 检查 PDF 和生成 Word

```powershell
python -B -m cet4_pdf2word_v3 inspect "实际试卷.pdf" --strategy marker --page 1 --preview 30
python -B -m cet4_pdf2word_v3 inspect "实际试卷.pdf" --strategy auto --preview 30
python -B -m cet4_pdf2word_v3 word "output/cet4/2017.12四级真题第1套.exam.json"
python -B -m cet4_pdf2word_v3 word "output/cet4" --limit 5
```

Word 目录模式接受 `*.exam.json`、`*.exam.fix.json`，同一份试卷优先使用校对文件。检查报告中的异常需先核对；Word 排版不能证明识别正确。

58 份既有校对 JSON 位于 `四级真题/etc4/exam-json/`，正式 Word 保留在 `四级真题/etc4/年月.套号/`。原始资料和历史校对文件未随此次准确率修改而重写。Git 元数据仍在 `四级真题/.git/`。

## 验证范围

58 项回归测试通过。原有 11 份开发样本之外，新增 43 份原始 PDF、340 页完成固定代码的全新 Marker OCR；本次改进随后回放全部 54 份 PDF，并对结构缺失的页面补做按行 OCR。54 份中 52 份通过严格结构检查，两份仍有异常：一份原文重复选项标签，另一份的填空和词库仍未完整恢复。具体证据见最新报告。

人工参考在本轮修改前固定：14 份 PDF、42 个文本字段、50 道题的 200 个选项及 28 个阅读题干，全部逐项对照原 PDF 页面。最新 [评分结果](output/evaluation/accuracy-optimization-20261009/ocr-replay/scores.json) 中，选项 200/200 完全一致，文本字段 CER 约 0.051%，阅读题干 CER 约 0.064%。这些是指定字段的样本结果；改进已经使用这批样本定位问题，修改后的回放属于回归验证，不能作为新的独立泛化估计。
