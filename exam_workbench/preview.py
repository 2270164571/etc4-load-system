"""Keep question/table structure in the browser without changing plain-text exports."""


def _text(kind,text,**properties):
    return {'kind':kind,'text':text or '',**properties}


def _question(item):
    return {'kind':'question','number':item['number'],'text':item.get('text') or '',
            'options':[{'label':option['label'],'content':option['content']}
                       for option in item.get('options',[])]}


def layout_blocks(data,exam_id=None):
    blocks=[]
    for key,prefix,title in [('writing','Part I','Writing'),('listening','Part II','Listening Comprehension'),
                             ('reading','Part III','Reading Comprehension'),('translation','Part IV','Translation')]:
        part=data.get(key)
        if not part:
            continue
        blocks.append({'kind':'part_header','prefix':part.get('part_prefix') or prefix,
                       'title':part.get('part_title') or title,'time':part.get('time_info') or ''})
        if part.get('availability_notice'):
            blocks.append({'kind':'notice',**part['availability_notice']})
        if key in ('writing','translation'):
            blocks.append(_text('paragraph',part.get('directions')))
            if key=='translation':
                blocks.extend(_text('paragraph',text) for text in part.get('content',[]))
            elif exam_id:
                blocks.extend({'kind':'image','src':f'/api/exams/{exam_id}/figures/{index}',
                               'alt':figure.get('description','作文图表')}
                              for index,figure in enumerate(part.get('figures',[])))
        elif key=='listening':
            blocks.append(_text('paragraph',part.get('omitted_note')))
            for name in ('section_a','section_b','section_c'):
                section=part.get(name) or {}
                if not section:
                    continue
                blocks.append(_text('subheading',section.get('title')))
                blocks.append(_text('paragraph',section.get('directions')))
                for group in section.get('questions',[]):
                    blocks.append(_text('paragraph',group.get('intro'),bold=True))
                    blocks.extend(_question(item) for item in group.get('items',[]))
        else:
            for suffix,label in (('a','选词填空'),('b','段落匹配'),('c','仔细阅读')):
                section=part.get(f'section_{suffix}') or {}
                if not section:
                    continue
                blocks.append(_text('subheading',section.get('title') or f'Section {suffix.upper()} · {label}'))
                if section.get('availability_notice'):
                    blocks.append({'kind':'notice',**section['availability_notice']})
                blocks.append(_text('paragraph',section.get('directions')))
                if suffix=='a':
                    blocks.extend(_text('paragraph',text,indent=True,fill=True) for text in section.get('paragraphs',[]))
                    if section.get('word_bank'):
                        blocks.append({'kind':'word_bank','columns':3,'items':section['word_bank']})
                elif suffix=='b':
                    blocks.append(_text('subheading',section.get('passage_title')))
                    for paragraph in section.get('paragraphs',[]):
                        text=f"[{paragraph.get('label','')}] {paragraph.get('content','')}" if isinstance(paragraph,dict) else paragraph
                        blocks.append(_text('paragraph',text))
                    if section.get('statements'):
                        blocks.append({'kind':'statements','items':section['statements']})
                else:
                    for passage in section.get('passages',[]):
                        blocks.append(_text('subheading',passage.get('label')))
                        blocks.append(_text('paragraph',passage.get('intro'),bold=True))
                        blocks.append(_text('subheading',passage.get('title')))
                        blocks.extend(_text('paragraph',text,indent=True) for text in passage.get('paragraphs',[]))
                        blocks.extend(_question(item) for item in passage.get('questions',[]))
    return [block for block in blocks if block['kind'] not in ('paragraph','subheading') or block['text'].strip()]
