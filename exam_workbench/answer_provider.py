"""Bounded structured generation, with no credentials in public errors."""
import json
from functools import lru_cache
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from .llm_provider import ModelOutputTruncated, validate_settings


@lru_cache(maxsize=16)
def supports_thinking(base_url, model, api_key):
    headers = {'Content-Type': 'application/json'}
    if api_key:
        headers['Authorization'] = 'Bearer ' + api_key
    try:
        request = Request(base_url + '/api/show', data=json.dumps({'model': model}).encode(), headers=headers)
        with urlopen(request, timeout=10) as response:
            details = json.loads(response.read(1024 * 1024))
        controls = (details.get('thinking') or {}).get('values')
        return True in controls if isinstance(controls, list) else 'thinking' in details.get('capabilities', [])
    except (OSError, ValueError, TypeError):
        return False


def request_json(settings, messages, images=None, schema=None, reasoning=False):
    settings = validate_settings(settings)
    messages = [dict(message) for message in messages]
    if images:
        if settings['provider'] == 'ollama':
            messages[-1]['images'] = images
        else:
            messages[-1]['content'] = [{'type': 'text', 'text': messages[-1]['content']}] + [
                {'type': 'image_url', 'image_url': {'url': 'data:image/png;base64,' + item}} for item in images]
    if settings['provider'] == 'ollama':
        think = reasoning and supports_thinking(settings['base_url'], settings['model'], settings.get('api_key', ''))
        sampling = ({'temperature': 0.6, 'top_p': 0.95, 'top_k': 20, 'min_p': 0}
                    if think and 'qwen3' in settings['model'].lower() else {'temperature': 0})
        url = settings['base_url'] + '/api/chat'
        payload = {'model': settings['model'], 'messages': messages, 'stream': False, 'format': schema or 'json',
                   'think': bool(think), 'options': {**sampling, 'num_predict': -1,
                                                   'num_ctx': 24576 if think else 16384}}
    else:
        url = settings['base_url'] + '/chat/completions'
        payload = {'model': settings['model'], 'messages': messages, 'stream': False, 'temperature': 0,
                   'response_format': {'type': 'json_object'}}
    headers = {'Content-Type': 'application/json'}
    if settings.get('api_key'):
        headers['Authorization'] = 'Bearer ' + settings['api_key']
    try:
        with urlopen(Request(url, data=json.dumps(payload).encode(), headers=headers, method='POST'),
                     timeout=settings['timeout']) as response:
            raw = response.read(2 * 1024 * 1024 + 1)
        if len(raw) > 2 * 1024 * 1024:
            raise ValueError('模型响应过长，请使用更小的生成范围')
        body = json.loads(raw)
        if settings['provider'] == 'ollama':
            if body.get('done_reason') == 'length':
                raise ModelOutputTruncated('模型输出被截断')
            content = body['message']['content']
        else:
            choice = body['choices'][0]
            if choice.get('finish_reason') == 'length':
                raise ModelOutputTruncated('模型输出被截断')
            content = choice['message']['content']
        if not isinstance(content, str):
            raise ValueError('模型没有返回有效文本')
        content = content.strip()
        if content.startswith('```'):
            content = content.split('\n', 1)[-1].rsplit('```', 1)[0].strip()
        result = json.loads(content)
        if not isinstance(result, dict):
            raise ValueError('模型须返回 JSON 对象')
        return result
    except HTTPError as exc:
        raise ValueError(f'模型接口返回 HTTP {exc.code}，请检查地址、模型和密钥'+
                         ('；图表作文需要支持图片的模型' if images else '')) from None
    except (URLError, TimeoutError, OSError):
        raise ValueError('无法连接模型或请求超时，请在模型设置中检查服务地址与超时') from None
    except (KeyError, IndexError, TypeError, json.JSONDecodeError):
        raise ValueError('模型响应格式错误，需要完整的 JSON 对象') from None
