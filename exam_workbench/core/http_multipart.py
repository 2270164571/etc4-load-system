"""Shared stdlib HTTP multipart/form-data parser and builder (zero third-party python-multipart dependency)."""
from __future__ import annotations

from email.parser import BytesParser
from email.policy import default as email_default
import json
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs
from uuid import uuid4

from fastapi import Request


async def parse_multipart_or_raw(request: Request) -> tuple[dict[str, str], dict[str, tuple[str, bytes]]]:
    """Parse multipart/form-data (supporting single & multi-file fields), urlencoded, JSON, or raw upload."""
    ctype = (request.headers.get('content-type') or '').lower()
    body = await request.body()
    fields: dict[str, str] = {k: v for k, v in request.query_params.items()}
    files: dict[str, tuple[str, bytes]] = {}
    multi_files: list[tuple[str, bytes]] = []

    if ctype.startswith('multipart/form-data'):
        raw_msg = f'Content-Type: {request.headers.get("content-type")}\r\nMIME-Version: 1.0\r\n\r\n'.encode('utf-8') + body
        msg = BytesParser(policy=email_default).parsebytes(raw_msg)
        for part in msg.iter_parts():
            name = part.get_param('name', header='content-disposition')
            if not name:
                continue
            filename = part.get_filename()
            payload = part.get_payload(decode=True) or b''
            if filename is not None:
                files[name] = (filename, payload)
                multi_files.append((filename, payload))
            else:
                fields[name] = payload.decode('utf-8', errors='replace')
    elif ctype.startswith('application/x-www-form-urlencoded'):
        parsed = parse_qs(body.decode('utf-8', errors='replace'), keep_blank_values=True)
        for k, vals in parsed.items():
            if vals:
                fields[k] = vals[0]
    elif ctype.startswith('application/json') and body:
        parsed = json.loads(body.decode('utf-8'))
        if isinstance(parsed, dict):
            for k, v in parsed.items():
                if v is not None:
                    fields[k] = json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else str(v)
    elif body:
        fname = fields.get('filename') or 'upload.bin'
        files['file'] = (fname, body)
        multi_files.append((fname, body))

    # Attach ordered list of uploaded files under reserved key `_all_files` when needed
    request.state.multipart_all_files = multi_files
    return fields, files


def build_multipart_body(
    fields: dict[str, Any],
    files: list[tuple[str, str, bytes, str]] | None = None,
) -> tuple[bytes, str]:
    """Build a multipart/form-data payload from text fields and `(field_name, filename, content, mime_type)` tuples."""
    boundary = f'----ExamWorkbenchBoundary{uuid4().hex}'
    chunks: list[bytes] = []
    for key, value in fields.items():
        if value is None:
            continue
        text_val = json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list)) else str(value)
        chunks.append(
            (
                f'--{boundary}\r\n'
                f'Content-Disposition: form-data; name="{key}"\r\n\r\n'
                f'{text_val}\r\n'
            ).encode('utf-8')
        )
    for field_name, filename, content, mime_type in files or []:
        safe_name = Path(filename or 'upload.bin').name
        chunks.append(
            (
                f'--{boundary}\r\n'
                f'Content-Disposition: form-data; name="{field_name}"; filename="{safe_name}"\r\n'
                f'Content-Type: {mime_type}\r\n\r\n'
            ).encode('utf-8')
            + content
            + b'\r\n'
        )
    chunks.append(f'--{boundary}--\r\n'.encode('utf-8'))
    return b''.join(chunks), f'multipart/form-data; boundary={boundary}'
