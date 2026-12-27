"""Locate candidate figure evidence in an explicitly provided local paper."""
import argparse
from collections import deque
from io import BytesIO
from pathlib import Path
import re
import sys
import xml.etree.ElementTree as ET
from zipfile import ZipFile, BadZipFile


TAGS = ('图题', '引用', '方法', '结果')
FIG = re.compile(r'(?:图|圖|\bfig(?:ure)?s?\.?)\s*[:：]?\s*'
                 r'(?:[A-Z]?\d+(?:[-.–]\d+)*|[一二三四五六七八九十]+)', re.I)
REF = re.compile(r'\\(?:auto|c|C|page)?ref\{(?:fig|figure)[^}]*\}', re.I)
CAPTION = re.compile(r'\\(?:caption\*?(?:\[.*?\])?\s*\{|label\{fig|includegraphics)'
                     r'|!\[[^]]*\]\(', re.I)
VERB = re.compile(r'^[a-z]?(?:\([a-z]\))?\s*(?:所示|中|为|给出|展示|显示|描述|说明|表明|可见|'
                  r'对比|呈现|是|和|与|及|(?:shows?|illustrates?|presents?|depicts?|compares?|is|and)\b)', re.I)
METHOD = re.compile(r'方法|流程|步骤|模型架构|实验设计|实验设置|数据处理|技术路线|样本来源|'
                    r'采用|构建|分为|采集|预处理|\b(?:methods?|materials|methodology|approach|'
                    r'protocol|workflow|architecture|procedure|experimental (?:design|setup)|we used)\b', re.I)
RESULT = re.compile(r'结果|发现|显著|提高|增加|改善|提升|降低|下降|比较|对比|准确率|'
                    r'\b(?:results?|findings?|increased?|decreased?|improved?|accuracy|outcomes?)\b|'
                    r'\d\s*[%％]|[pP]\s*[<=>≤≥]\s*0\.', re.I)
HEADING = re.compile(r'^(?:#{1,6}\s*|\\(?:sub)*section\*?\{|第[一二三四五六七八九十\d]+[章节]'
                     r'|\d+(?:\.\d+)*[.、]?\s+|[一二三四五六七八九十]+[、.])')
PLAIN_HEADING = re.compile(r'^(?:methods?|materials and methods|methodology|results?(?: and discussion)?|'
                           r'abstract|discussion|introduction|references|conclusions?|'
                           r'摘要|引言|材料与方法|方法|研究方法|结果|实验结果|结果与讨论|讨论|结论|参考文献)[:：]?$', re.I)


def candidates(records):
    section = None
    for location, raw in records:
        s = ' '.join(raw.split())
        if not s or s.startswith('%'):
            continue
        plain = s.strip('*_ ')
        if (len(s) <= 80 and HEADING.match(plain)) or PLAIN_HEADING.match(plain):
            section = '方法' if METHOD.search(s) else '结果' if RESULT.search(s) else None
        fig = FIG.search(plain)
        caption = CAPTION.search(s)
        ref = REF.search(s)
        if caption:
            yield '图题', location, s, caption.start()
        elif fig and fig.start() == 0 and not VERB.match(plain[fig.end():]):
            yield '图题', location, s, 0
        elif fig or ref:
            yield '引用', location, s, (fig or ref).start()
        else:
            method, result = METHOD.search(s), RESULT.search(s)
            if result or method:
                yield '结果' if result else '方法', location, s, (result or method).start()
            elif section:
                yield section, location, s, 0


def render(records, budget, warning=''):
    if budget < 256:
        raise ValueError('budget must be at least 256 characters')
    groups = {tag: deque() for tag in TAGS}
    for tag, loc, s, anchor in candidates(records):
        groups[tag].append((loc, s, anchor))
    count = sum(map(len, groups.values()))
    counts = ' '.join(f'{k}={len(v)}' for k,v in groups.items())
    note = '仅为候选线索，可能漏项。请查原文、原图及数据，勿据此补值。' + warning
    reserve = len(f'{counts} omitted={count} clipped={count}\n{note}\n')
    room = budget - reserve
    shown, clipped = [], 0
    while any(groups.values()) and room >= 25:
        for tag, group in groups.items():
            if not group:
                continue
            loc, s, anchor = group.popleft()
            prefix = f'[{tag}] {loc} '
            slots = 1 + sum(bool(groups[k]) for k in TAGS[TAGS.index(tag)+1:])
            size = min(360, room // slots - len(prefix) - 1)
            if size < 12:
                continue
            if len(s) > size:
                clipped += 1
                start = min(max(0, anchor - size//4), len(s) - size + 2)
                end = start + size - 2
                s = ('…' if start else '') + s[start:end] + ('…' if end < len(s) else '')
            shown.append(prefix + s)
            room -= len(shown[-1]) + 1
    header = f'{counts} omitted={count-len(shown)} clipped={clipped}'
    if not shown:
        shown.append('未展示任何候选，检查文本层、材料范围和预算。')
    return '\n'.join([header, note] + shown)


def numbered(text, prefix='L'):
    return ((f'{prefix}{n}', line) for n,line in enumerate(text.splitlines(), 1))


def evidence(text, budget=4000):
    return render(numbered(text), budget)


def docx(data):
    with ZipFile(BytesIO(data)) as z:
        info = z.getinfo('word/document.xml')
        if info.file_size > 64 * 1024 * 1024:
            raise ValueError('Word 正文 XML 超过 64 MiB，请提供相关章节。')
        xml = z.read(info)
    if b'<!DOCTYPE' in xml or b'<!ENTITY' in xml:
        raise ValueError('不支持含 DTD 的 Word 文档。')
    root = ET.fromstring(xml)
    ns = root.tag.rpartition('}')[0] + '}'
    for n,p in enumerate(root.iter(ns+'p'), 1):
        yield f'P{n}', ''.join(t.text or '' for t in p.iter(ns+'t'))


def figure_index(records, budget=4000, warning=''):
    """List literal figure numbers and TeX references, including possible comments."""
    if budget < 256:
        raise ValueError('budget must be at least 256 characters')
    note = '仅索引显式图号与 TeX 引用，含可能的注释。' + warning
    rows, count, left = [], 0, budget - len(note) - 70
    for loc, line in records:
        hits = [m.group() for rx in (FIG, REF) for m in rx.finditer(line)]
        if not hits:
            continue
        count += 1
        row = loc + ' ' + ' | '.join(dict.fromkeys(hits))
        if len(row) + 1 <= left:
            rows.append(row)
            left -= len(row) + 1
    return '\n'.join([f'locations={count} omitted={count-len(rows)}',note]+rows)


def parse(data, suffix, budget=4000, index=False):
    emit = figure_index if index else render
    if suffix == '.docx':
        return emit(docx(data), budget, '仅 Word 正文 XML。')
    if suffix == '.pdf':
        try:
            from pypdf import PdfReader
        except ImportError:
            raise ValueError('PDF 需要 pypdf，也可提供文本版。') from None
        pages, blank = [], 0
        try:
            for n, page in enumerate(PdfReader(BytesIO(data)).pages, 1):
                text = page.extract_text() or ''
                blank += not bool(text.strip())
                pages.extend(numbered(text, f'p{n} L'))
        except Exception as exc:
            raise ValueError('PDF 文本提取失败，请检查加密、损坏或提供文本版。') from exc
        return emit(pages, budget, f'仅 PDF 文本层，空白或无文本页={blank}。')
    if suffix in {'.txt', '.md', '.tex'}:
        return emit(numbered(data.decode('utf-8-sig')), budget)
    raise ValueError('支持 .docx、.pdf 和 UTF-8 的 .md、.txt、.tex。')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('paper', type=Path)
    parser.add_argument('--budget', type=int, default=4000)
    parser.add_argument('--index', action='store_true', help='仅列出显式图号与 TeX 引用的位置')
    args = parser.parse_args()
    path = args.paper
    try:
        if str(path).startswith(("\\\\", "//")) or not path.is_file():
            raise ValueError('必须提供一份已有的本地文件。')
        if path.suffix.lower() not in {'.txt','.md','.tex','.docx','.pdf'}:
            raise ValueError('不支持该文件类型。')
        result = parse(path.read_bytes(), path.suffix.lower(), args.budget, args.index)
    except (ValueError, OSError, BadZipFile, KeyError, ET.ParseError, RuntimeError) as exc:
        parser.error(str(exc))
    sys.stdout.buffer.write((result + '\n').encode('utf-8'))


if __name__ == '__main__':
    main()
