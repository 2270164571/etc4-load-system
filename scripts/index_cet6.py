"""Index original titles, including raster headers, and parse each paper once."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from exam_workbench.config import ROOT,LIBRARY,write_json,read_json
import re
import unicodedata
import fitz
from PIL import Image


def identity(text):
    text = re.sub(r'\s+','',unicodedata.normalize('NFKC',text))
    match = re.search(r'(20\d{2})[年.](\d{1,2})月?',text)
    if not match or '六级' not in text:
        return None
    number = re.search(r'第([123一二三])(?:、[123一二三])?套|[（(]第?([123一二三])[）)]|全([1一])套',text)
    if not number:
        return None
    value = next(x for x in number.groups() if x)
    return int(match[1]),int(match[2]),{'一':1,'二':2,'三':3}.get(value,int(value) if value.isdigit() else 1)


def annotate_shared_pages(records,document,ocr_evidence=None):
    """A new paper title can start below the previous paper's Writing on one page."""
    changes=[]
    for previous,record in zip(records,records[1:]):
        page=document[record['page_start']-1]
        lines=[]
        for block in page.get_text('dict')['blocks']:
            for line in block.get('lines',[]):
                lines.append((''.join(span['text'] for span in line['spans']),line['bbox']))
        evidence=(ocr_evidence or {}).get(record['id'],{})
        if evidence.get('page')==record['page_start']:
            lines.extend((line['text'],line['bbox']) for line in evidence['lines'])
        expected=(record['year'],record['month'],record['set_number'])
        candidates=[box[1] for text,box in lines if identity(text)==expected and box[1]<page.rect.height*.5]
        if not candidates:continue
        boundary=max(0,min(candidates)-3)
        leading='\n'.join(text for text,box in lines if box[3]<boundary)
        if not re.search(r'\bWriting\b',leading,re.I) or not re.search(r'\bwrite\b.*\bessay\b',leading,re.I):continue
        if re.search(r'\b(?:Listening|Reading)\s+Comprehension\b',leading,re.I):continue
        previous['page_end']=record['page_start']
        previous['last_page_clip']=[0,0,page.rect.width,boundary]
        record['first_page_clip']=[0,boundary,page.rect.width,page.rect.height]
        changes.append((previous['id'],record['id']))
    return changes


def main():
    source = next((ROOT/'六级真题').glob('*.pdf'))
    evidence_path = LIBRARY/'cet6-header-evidence.json'
    evidence = read_json(evidence_path) if evidence_path.exists() else {}
    with fitz.open(source) as document:
        texts = [page.get_text() for page in document]
        needed = []
        for i,text in enumerate(texts):
            candidates = [line for line in text.splitlines() if identity(line)
                          and not re.search(r'第.{1,5}页|第[\d\s]+[／/]',line)]
            if candidates:
                continue
            if len(text.strip()) < 200 or re.search(r'^\s*Part\s+I\s+Writing',text,re.I):
                if str(i+1) not in evidence:
                    needed.append(i)
        if needed:
            from cet4_pdf2word_v3.loaders.ocr import _predictors
            detector,recognizer = _predictors()
            images,highres = [],[]
            for i in needed:
                page = document[i]
                crop = fitz.Rect(0,0,page.rect.width,min(115,page.rect.height*.22))
                for dpi,collection in ((144,images),(300,highres)):
                    pix = page.get_pixmap(dpi=dpi,clip=crop,colorspace=fitz.csRGB)
                    collection.append(Image.frombytes('RGB',(pix.width,pix.height),pix.samples))
            print('HEADER_OCR',len(needed),'pages',flush=True)
            results = recognizer(images,det_predictor=detector,highres_images=highres,
                                 recognition_batch_size=32,math_mode=False)
            for i,result in zip(needed,results):
                evidence[str(i+1)] = '\n'.join(line.text for line in result.text_lines)
            write_json(evidence_path,evidence)
        anchors=[]
        excluded=[]
        for i,text in enumerate(texts):
            if re.search(r'20\d{2}[^\n]{0,50}四级',text[:400]):
                if not excluded: excluded.append(i+1)
                continue
            candidates = [line for line in text.splitlines() if identity(line)
                          and not re.search(r'第.{1,5}页|第[\d\s]+[／/]',line)]
            header = '\n'.join(candidates) or evidence.get(str(i+1),'')
            key = identity(header)
            if key and (not anchors or key != anchors[-1]['key']):
                anchors.append({'key':key,'page':i+1,'title_evidence':header})
        end = min(excluded)-1 if excluded else len(document)
        records=[]
        for n,anchor in enumerate(anchors):
            year,month,number=anchor['key']
            stop=anchors[n+1]['page']-1 if n+1<len(anchors) else end
            records.append({'id':f'cet6-{year}-{month:02d}-{number}', 'level':'cet6',
                            'year':year,'month':month,'set_number':number,
                            'title':f'{year}.{month:02d} 六级 · 第 {number} 套',
                            'source_pdf':str(source.relative_to(ROOT)),
                            'page_start':anchor['page'],'page_end':stop,
                            'title_evidence':anchor['title_evidence']})
        boundary_evidence=LIBRARY/'cet6-boundary-evidence.json'
        extra=read_json(boundary_evidence) if boundary_evidence.exists() else {}
        if extra:
            from hashlib import sha256
            if extra.get('source_sha256')!=sha256(source.read_bytes()).hexdigest():extra={}
        print('SHARED_PAGE_BOUNDARIES',annotate_shared_pages(records,document,extra.get('papers')),flush=True)
        write_json(LIBRARY/'cet6-index-candidates.json',records)
        assert len({r['id'] for r in records}) == len(records), 'Duplicate title boundaries require review'
        write_json(LIBRARY/'cet6-index.json', {'source_pdf':str(source.relative_to(ROOT)),
                   'source_pages':len(document),'papers':records,'excluded_non_cet6_from_page':excluded})
    print('INDEXED',len(records),'papers; excluded other-level pages:',excluded,flush=True)
    from exam_workbench.extraction import extract_text_collection
    extract_text_collection(records)


if __name__ == '__main__':
    main()
