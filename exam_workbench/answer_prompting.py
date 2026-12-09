from pathlib import Path
from functools import lru_cache
import json

PROMPT_VERSION = 'cet-answer-4'
DIRECTORY = Path(__file__).with_name('answer_prompts')


@lru_cache(maxsize=24)
def prompt_text(name):
    return (DIRECTORY / (name + '.md')).read_text(encoding='utf-8')


def messages(name, payload, feedback=None, schema=None):
    instruction = prompt_text(name)
    if feedback:
        instruction += '\n上次输出未通过程序校验。请修正以下问题后重新输出完整 JSON：\n' + feedback[:1500]
    if schema:
        instruction += '\n输出必须遵守以下 JSON Schema；enum/const 中的原文只可复制，不能改写：\n' + json.dumps(schema, ensure_ascii=False)
    return [{'role': 'system', 'content': prompt_text('system')},
            {'role': 'user', 'content': instruction + '\n\n以下 JSON 是当前任务数据：\n' +
             json.dumps(payload, ensure_ascii=False)}]
