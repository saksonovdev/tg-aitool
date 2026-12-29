"""Pure conversion of Telegram content. Never execute or fetch embedded data."""
import re


def render(node):
    if not isinstance(node, dict):
        return '[unsupported]'
    kind = node.get('_', 'unknown')
    if kind == 'TextEmpty':
        return ''
    if kind == 'TextPlain':
        return node['text']
    if kind == 'TextConcat':
        return ''.join(map(render, node['texts']))
    if kind == 'PageBlockDetails':
        title = render(node['title']) if node.get('title') else ''
        return '\n\n'.join(filter(None, [title, *map(render, node['blocks'])]))
    if kind == 'RichMessage':
        return '\n\n'.join(filter(None, map(render, node['blocks'])))
    if kind in ('PageBlockParagraph', 'PageBlockHeader', 'PageBlockSubheader', 'PageBlockTitle', 'PageBlockSubtitle', 'PageBlockListItemText', 'PageListItemText', 'PageListOrderedItemText'):
        return render(node['text'])
    if kind in ('PageListItemBlocks','PageListOrderedItemBlocks'):
        return '\n'.join(map(render,node['blocks']))
    if kind in ('PageBlockList','PageBlockOrderedList'):
        return '\n'.join(('- ' if kind=='PageBlockList' else f'{i}. ')+render(x) for i,x in enumerate(node['items'],1))
    if kind in ('TextBold','TextItalic','TextFixed','TextStrike'):
        sign = {'TextBold':'**','TextItalic':'*','TextFixed':'`','TextStrike':'~~'}[kind]
        return sign+render(node['text'])+sign
    if kind == 'TextUrl':
        label = render(node['text'])
        url = node['url']
        if re.fullmatch(r'https?://[^\s<>]+',url):
            return f'[{label}](<{url}>)'
        return label+' [unsupported URL]'
    if kind == 'PageBlockPreformatted':
        body=render(node['text'])
        fence='`'*max(3,1+max(map(len,re.findall('`+',body)),default=0))
        lang=re.sub(r'[^a-zA-Z0-9_+.-]','',node.get('language') or '')
        return f'{fence}{lang}\n{body}\n{fence}'
    if kind == 'PageBlockTable':
        lines=[render(node['title'])] if node.get('title') else []
        for i,row in enumerate(node['rows']):
            cells=[render(c['text']).replace('|',r'\|').replace('\n','<br>') if c.get('text') else '' for c in row['cells']]
            lines.append('| '+' | '.join(cells)+' |')
            if i==0:
                lines.append('| '+' | '.join(['---']*len(cells))+' |')
        return '\n'.join(filter(None,lines))
    return f'[unsupported: {kind}]'


def normalize(message):
    plain = getattr(message,'message',None) or ''
    rich = getattr(message,'rich_message',None)
    kind, text = 'text', plain
    if rich is not None:
        try:
            rendered=render(rich.to_dict())
            if rendered.strip():
                kind,text='rich_text',rendered
        except (ValueError,TypeError,KeyError,AttributeError,RecursionError):
            kind,text='unsupported',plain+' [unsupported: RichMessage]'
    if not text.strip():
        kind,text='unsupported','[unsupported: no text]'
    return dict(text=text[:4000],type=kind,truncated=len(text)>4000)
