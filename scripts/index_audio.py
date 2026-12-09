"""Copy original recordings into the library, deduplicate, and retain source evidence."""
import hashlib
import re
import shutil
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from exam_workbench.audio import AUDIO, MEDIA_TYPES
from exam_workbench.config import ROOT, write_json


def identity(path, level):
    relative = path.relative_to(ROOT)
    match = re.search(r'(20\d{2})[.年](\d{1,2})[.月]', str(relative))
    if not match:
        return None
    year, month = map(int, match.groups())
    prepared = re.search(r'20\d{2}\.\d{2}\.([123])', str(relative))
    numbered = re.search(r'(?:第|卷)([123一二三])(?:套)?', path.stem)
    single = re.search(r'全[1一]套', path.stem)
    value = prepared[1] if prepared else numbered[1] if numbered else '1' if single or '202007' in path.stem or '202009' in path.stem else None
    if not value:
        return None
    number = {'一': 1, '二': 2, '三': 3}.get(value, int(value) if value.isdigit() else 1)
    return f'{level}-{year}-{month:02d}-{number}'


def title(key):
    level, year, month, number = key.split('-')
    return f'{year}.{month} {"四级" if level == "cet4" else "六级"} · 第 {number} 套'


def main():
    groups = defaultdict(list)
    for level, folder in (('cet4', '四级真题'), ('cet6', '六级真题')):
        for path in sorted((ROOT / folder).rglob('*')):
            if path.suffix.lower() not in MEDIA_TYPES or not path.is_file():
                continue
            key = identity(path, level)
            if key:
                with path.open('rb') as source:
                    digest = hashlib.file_digest(source, 'sha256').hexdigest()
                groups[digest].append((key, path))
    bindings = {}
    for digest, sources in groups.items():
        for key, _ in sources:
            if key in bindings and bindings[key] != digest:
                raise ValueError(f'同一试卷发现不同音频，请核对：{key}')
            bindings[key] = digest
    exams, recordings = {}, []
    for digest, sources in sorted(groups.items()):
        # Prefer a named original recording over copies in the existing etc4 folders.
        original = sorted(sources, key=lambda item: ('etc4' in item[1].parts, item[0], str(item[1])))[0]
        canonical, source = original
        target = AUDIO / canonical.split('-')[0] / (canonical + source.suffix.lower())
        target.parent.mkdir(parents=True, exist_ok=True)
        existing_digest = None
        if target.is_file():
            with target.open('rb') as existing:
                existing_digest = hashlib.file_digest(existing, 'sha256').hexdigest()
        if existing_digest != digest:
            temporary = target.with_suffix(target.suffix + '.tmp')
            shutil.copyfile(source, temporary)
            temporary.replace(target)
        keys = sorted({key for key, _ in sources})
        record = {'file': target.relative_to(AUDIO).as_posix(), 'sha256': digest,
                  'source': source.relative_to(ROOT).as_posix(), 'size': target.stat().st_size}
        for key in keys:
            exams[key] = {**record, 'shared_with': [title(other) for other in keys if other != key]}
        recordings.append({**record, 'exam_ids': keys,
                           'sources': [path.relative_to(ROOT).as_posix() for _, path in sources]})
    write_json(AUDIO / 'index.json', {'version': 1, 'exams': exams, 'recordings': recordings})
    print(f'Indexed {len(exams)} papers, {len(recordings)} recordings; {sum(r["size"] for r in recordings):,} bytes')


if __name__ == '__main__':
    main()
