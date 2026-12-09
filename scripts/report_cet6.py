"""Write a reviewable report only after every current CET6 artifact passes QA."""
from pathlib import Path
import sys
from collections import Counter
import re
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from exam_workbench.config import ROOT,LIBRARY,read_json


def main():
    output=ROOT/'output/cet6'
    batch=read_json(output/'batch-report.json')
    qa=read_json(ROOT/'output/workbench-qa/cet6-word/verification.json')
    browser=read_json(ROOT/'output/workbench-qa/cet6-browser-verification.json')
    tests=(ROOT/'output/workbench-qa/cet6-batch-tests.log').read_text(encoding='utf-8-sig')
    test_count=re.search(r'Ran (\d+) tests',tests)
    if not test_count or not re.search(r'^OK\s*$',tests,re.M):
        raise ValueError('项目回归测试尚未通过')
    if batch['status']!='completed' or len(batch['papers'])!=batch['total']:
        raise ValueError('批处理尚未完成')
    if not qa['passed'] or qa['processed']!=batch['total'] or not browser['passed']:
        raise ValueError('验证尚未通过')
    verified={row['id']:row for row in qa['papers']}
    data={}
    for row in batch['papers']:
        if verified[row['id']]['modified']!=(output/row['word']).stat().st_mtime_ns:
            raise ValueError('Word 已更改，需重新验证：'+row['id'])
        data[row['id']]=read_json(output/row['json'])
        if data[row['id']]!=read_json(LIBRARY/'cet6'/f"{row['id']}.exam.json"):
            raise ValueError('正式结果与网页数据不一致：'+row['id'])
    partial=[pid for pid,exam in data.items() if exam['extraction'].get('profile')=='writing_translation']
    omitted=[pid for pid,exam in data.items() if (exam.get('listening') or {}).get('omitted_note')]
    recoveries=Counter(recovery['source'] for exam in data.values() for recovery in exam['extraction'].get('recoveries',[]))
    lines=[
        '# 六级试卷正式提取报告', '',
        f"已处理全部 {batch['total']} 套：{batch['counts']['ready']} 套通过结构检查，{batch['counts']['review']} 套待复核，{batch['counts']['failed']} 套处理失败。",'',
        '范围为 2017 年 6 月至 2025 年 6 月，覆盖合订文件的 512 个六级来源页。第 513–522 页实际属于四级，未计入六级。',
        '原始文件内容未修改。两套试卷共用的第 229 页按页内标题分界分别裁切，保留各自作文。','',
        '## 输出', '',
        '- 本目录：58 份 `*.exam.json` 和 58 份同名 `*.docx`，按年月和套号命名。',
        '- `assets/`：2021 年 6 月三套图表作文的原始图表；图像已嵌入相应 Word，也能在网页内容预览中查看。',
        '- `batch-report.json`：逐套状态、来源页码、校验结果及恢复来源。',
        '- `exam.validate_report.txt`：逐套完整性检查。',
        '- 网页数据同步到项目的 `output/library/cet6/`；网页按所选板块导出 TXT、Word、PDF，导出任务仍保存到 `output/exports/`。','',
        '## 实际范围与待复核项','',
        f'- {len(partial)} 套来源只提供作文、翻译，按这一范围生成；不会推定其他题目。',
        f'- {len(omitted)} 套来源含明确的听力省略说明；保留说明，不借用选项顺序可能不同的其他套听力题。',
        '- 2021 年 12 月第 3 套阅读 A 原文明确与第 2 套完全相同，使用同一考试、同一来源文件的第 2 套对应板块，并记录原文说明及来源 ID。',
        '- 2019 年 12 月第 2 套来源页未找到作文。其听力、阅读、翻译已输出，作文缺失仍标记待复核；没有补写作文题。','',
        '## 修正与验证','',
        '- 修复旧文件的标题缺失、作文位于末页、重复文字层干扰和共用页串卷。',
        '- 恢复缺失词库列、段落标签和有原始下划线证据的填空编号；完整字段继续保留。',
        '- 修复 `a.m.` 被当成词库选项、姓名 `D. B. Dowd` 被当成选择题选项、听力题号缺少点号的识别。',
        '- 图表作文保留原图，删除图表数字误识别形成的重复文字及答题卡信息。',
        '- Word 保留听力两列表格、三列词库；题目行作为整体分页，并修正表格 XML 顺序。',
        f"- 全部 {qa['processed']} 份 Word 通过 ZIP、OOXML schema、内容和实际分页检查，实际渲染 {qa['rendered_pages']} 页；原图逐字节核对，检查题目完整及页面边界。",
        f"- 六级浏览器检查 {len(browser['checks'])} 项通过；项目回归测试 {test_count[1]} 项通过，Vue/TypeScript 构建通过。",
        '- 结构通过表示题号、选项、板块范围和文件排版检查通过，不等于逐字识别准确率。未对全部 512 页进行逐字人工对照。','',
        '恢复记录按来源计数：'+', '.join(f'{key} {count}' for key,count in sorted(recoveries.items()))+'。','',
        '## 逐套清单','',
        '| 试卷 | 来源页 | 状态 | 范围或说明 |','| --- | --- | --- | --- |'
    ]
    for row in batch['papers']:
        exam=data[row['id']]
        scope=[]
        if row['id'] in partial:scope.append('仅作文、翻译')
        if row['id'] in omitted:scope.append('原文省略听力')
        if (exam.get('writing') or {}).get('figures'):scope.append('含原始作文图表')
        if exam['extraction'].get('shared_reading_sections'):scope.append('阅读 A 共用第 2 套')
        if row['status']=='review':scope.append('作文缺失')
        status='结构通过' if row['status']=='ready' else '待复核'
        lines.append(f"| {row['title']} | {row['page_start']}–{row['page_end']} | {status} | {'；'.join(scope) or '完整套卷'} |")
    lines.extend(['','## 复用命令','',
        '```powershell','python -B scripts/process_cet6.py',
        'python -B scripts/process_cet6.py --ids cet6-2021-06-2',
        'python -B scripts/process_cet6.py --render-only',
        'python -X utf8 -B scripts/verify_cet6_artifacts.py',
        'node scripts/browser_cet6_smoke.mjs','python -B scripts/report_cet6.py','```','',
        '模型目录继续复用；临时 OCR 与切片文件不属于正式交付。JSON 中的图像路径相对项目根目录，复制数据时同时保留 `assets/`；Word 中的图像已经嵌入，可以单独复制。',''])
    (output/'六级提取报告.md').write_text('\n'.join(lines),encoding='utf-8')
    print('CET6 report written:',batch['counts'])


if __name__=='__main__':main()
