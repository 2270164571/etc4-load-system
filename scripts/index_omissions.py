"""Rebuild bounded, manually reviewed omission evidence from original PDF pages."""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import fitz
from hashlib import sha256
from exam_workbench.catalogue import Catalogue
from exam_workbench.config import ROOT, LIBRARY, write_json


def main():
    catalogue = Catalogue()
    papers = {}
    hashes = {}

    def evidence(key, quote, sets, parts, page=None, state='omitted', method='pdf_text_review'):
        row = catalogue.get(key)
        source = ROOT / row['source_pdf']
        digest = hashes.setdefault(str(source), '')
        if not digest:
            digest = sha256(source.read_bytes()).hexdigest()
            hashes[str(source)] = digest
        papers[key] = {'parts': [dict(part=part, quote=quote, sets=sets,
                                    exact=part.startswith('reading_') and state == 'omitted',
                                    state=state, page=page or row['page_start'],
                                    source_sha256=digest, method=method) for part in parts]}

    for key in ['cet4-2018-06-3', 'cet4-2019-12-3', 'cet4-2020-09-3',
                'cet4-2022-06-3', 'cet6-2020-09-3', 'cet6-2022-06-3']:
        row = catalogue.get(key)
        with fitz.open(ROOT / row['source_pdf']) as doc:
            text = doc[row['page_start'] - 1].get_text()
        if key.endswith('2018-06-3'):
            start = text.index('说明：')
            quote = text[start:text.index('不再重复出现。', start) + len('不再重复出现。')]
            evidence(key, ' '.join(quote.split()), [1, 2], ['listening'])
        elif key.endswith('2019-12-3'):
            quote = '四级考试每次仅考两套听力；第三套听力试题同第一套或第二套试题一致'
            assert '第三套听力试题同第一套或第二套试题一致' in text
            evidence(key, quote, [1, 2], ['listening'])
        else:
            start = text.index('温馨提示：')
            end = text.index('重复', start) + len('重复')
            quote = ' '.join(text[start:end].split())
            evidence(key, quote, [2], ['listening', 'reading_a', 'reading_b', 'reading_c'])

    # These four scanned source pages visibly contain only Part I and Part IV.
    # No note proves that the remaining parts were shared. Candidates are practice only.
    for key in ['cet6-2022-09-2', 'cet6-2022-09-3', 'cet6-2023-03-2', 'cet6-2023-03-3']:
        evidence(key, '来源页仅列出 Part I Writing 和 Part IV Translation；未给出听力、阅读，且未说明与哪一套共用。',
                 [1], ['listening', 'reading_a', 'reading_b', 'reading_c'],
                 state='not_provided', method='source_page_visual_review')
    write_json(LIBRARY / 'omission-evidence.json', {'version': 1, 'papers': papers})
    catalogue.refresh()
    print(f'Reviewed evidence: {len(papers)} papers; catalogue: {len(catalogue.items)} papers')


if __name__ == '__main__':
    main()
