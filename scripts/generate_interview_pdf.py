from __future__ import annotations

import argparse
import re
from collections.abc import Sequence
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

import reportlab
from pypdf import PdfReader
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Paragraph

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'docs' / 'learning' / '09-interview-defence.md'
TITLE = 'KITE Interview Defence Guide'
SECTIONS = (
    ('Fundamental', 'F', 30, 'Core concepts and product boundaries'),
    ('Intermediate', 'I', 30, 'Integration, evaluation and contracts'),
    ('Advanced', 'V', 30, 'Uncertainty, reproducibility and trade-offs'),
    ('Architecture', 'A', 20, 'System boundaries and design decisions'),
    ('Debugging', 'D', 20, 'Symptoms, hypotheses and discriminating checks'),
)
FIELDS = ('Answer', 'Reasoning', 'KITE tie-in', 'Follow-up', 'Common wrong answer')
WIDTH, HEIGHT = A4
LEFT = 48
RIGHT = WIDTH - LEFT
INK = colors.HexColor('#14263B')
MUTED = colors.HexColor('#41566C')
TEAL = colors.HexColor('#00685F')
GOLD = colors.HexColor('#9B591C')
PALE = colors.HexColor('#E8F4F1')
LINE = colors.HexColor('#CFDEE6')
PAPER = colors.HexColor('#F8FAFC')
WHITE = colors.white
PER_PAGE = 3


@dataclass(frozen=True)
class Question:
    code: str
    title: str
    fields: tuple[str, ...]

    @property
    def label(self) -> str:
        return f'{self.code}. {self.title}'


@dataclass(frozen=True)
class Chapter:
    title: str
    description: str
    questions: tuple[Question, ...]

    @property
    def anchor(self) -> str:
        return self.title.lower()

    def groups(self) -> tuple[tuple[Question, ...], ...]:
        count = len(self.questions)
        sizes = [PER_PAGE] * (count // PER_PAGE)
        if remainder := count % PER_PAGE:
            sizes.append(remainder)
        start = 0
        groups = []
        for size in sizes:
            groups.append(self.questions[start : start + size])
            start += size
        return tuple(groups)


def parse(source: Path) -> tuple[list[str], list[Chapter]]:
    raw = source.read_text(encoding='utf-8').strip()
    preface, *blocks = re.split(r'^## ', raw, flags=re.MULTILINE)
    intro = preface.strip().split('\n\n')
    if intro[0] != f'# {TITLE}' or len(intro) < 4 or len(blocks) != len(SECTIONS):
        raise ValueError('Expected a title, preface and exactly five chapters')
    chapters = []
    for block, (name, prefix, count, description) in zip(blocks, SECTIONS, strict=True):
        chapter_title, *entries = re.split(r'^### ', block.strip(), flags=re.MULTILINE)
        if chapter_title.strip() != name or len(entries) != count:
            raise ValueError(f'Expected {count} questions in {name}')
        questions = []
        for index, entry in enumerate(entries, 1):
            title, *lines = entry.strip().splitlines()
            code = f'{prefix}{index:02}'
            if not title.startswith(f'{code}. ') or not title.endswith('?'):
                raise ValueError(f'Invalid question heading: {title}')
            if len(lines) != len(FIELDS):
                raise ValueError(f'{code}: expected exactly five answer fields')
            values = []
            for field, line in zip(FIELDS, lines, strict=True):
                marker = f'- **{field}:** '
                if not line.startswith(marker) or not line[len(marker):].strip():
                    raise ValueError(f'{code}: missing {field}')
                values.append(line[len(marker):])
            questions.append(Question(code, title[len(code) + 2:], tuple(values)))
        chapters.append(Chapter(name, description, tuple(questions)))
    return intro[2:], chapters


def markup(text: str) -> str:
    result = escape(text)
    result = re.sub(r'\*\*(.+?)\*\*', r'<b>\1</b>', result)
    return re.sub(r'`([^`]+)`', r'<font face="Courier">\1</font>', result)


def para(text: str, size: float, leading: float, color: colors.Color = INK,
         bold: bool = False) -> Paragraph:
    return Paragraph(text, ParagraphStyle(
        'kite', fontName='KiteBold' if bold else 'Kite', fontSize=size,
        leading=leading, textColor=color,
    ))


def draw_paragraph(pdf: Canvas, item: Paragraph, x: float, top: float, width: float) -> float:
    _, height = item.wrap(width, HEIGHT)
    item.drawOn(pdf, x, top - height)
    return top - height


def line_text(pdf: Canvas, text: str, x: float, y: float, size: float = 10,
              color: colors.Color = INK, bold: bool = False, right: bool = False) -> None:
    pdf.setFillColor(color)
    pdf.setFont('KiteBold' if bold else 'Kite', size)
    if right:
        pdf.drawRightString(x, y, text)
    else:
        pdf.drawString(x, y, text)


def tag(pdf: Canvas, text: str, x: float, y: float, color: colors.Color = TEAL) -> None:
    line_text(pdf, text, x, y, 9, color, bold=True)


def footer(pdf: Canvas, page: int, total: int, dark: bool = False) -> None:
    color = WHITE if dark else TEAL
    pdf.setStrokeColor(colors.HexColor('#416178') if dark else LINE)
    pdf.line(LEFT, 47, RIGHT, 47)
    if page != 2:
        line_text(pdf, 'Contents  /  Go to page 02', LEFT, 29, 9, color, bold=True)
        pdf.linkRect('', 'contents', (LEFT, 24, LEFT + 160, 42), relative=0, thickness=0)
    else:
        line_text(pdf, 'KITE  /  PORT HARCOURT', LEFT, 29, 9, MUTED, bold=True)
    line_text(pdf, f'{page:02} / {total:02}', RIGHT, 29, 9, color, right=True)


def cover(pdf: Canvas, total: int) -> None:
    pdf.bookmarkPage('cover')
    pdf.setFillColor(INK)
    pdf.rect(0, 0, WIDTH, HEIGHT, fill=1, stroke=0)
    pdf.setStrokeColor(colors.HexColor('#25465A'))
    for radius in (72, 104, 136, 168, 200):
        pdf.circle(WIDTH - 28, HEIGHT - 99, radius, stroke=1, fill=0)
    pdf.setFillColor(colors.HexColor('#71DDC0'))
    pdf.roundRect(LEFT, HEIGHT - 113, 51, 5, 2, fill=1, stroke=0)
    tag(pdf, 'PORT HARCOURT  /  TECHNICAL INTERVIEW', LEFT, HEIGHT - 138,
        colors.HexColor('#8EE6CD'))
    for text, y in [('KITE', 604), ('Interview', 531), ('Defence Guide', 458)]:
        line_text(pdf, text, LEFT, y, 56, WHITE, bold=True)
    draw_paragraph(pdf, para('Defend the architecture, explain the evidence, and show what you would verify.',
                            15, 22, colors.HexColor('#C6D9E8')), LEFT, 410, 378)
    stats = [('130', 'Interview questions'), ('05', 'Practice chapters'), ('07', 'Evidence tools')]
    for index, (number, label) in enumerate(stats):
        x = LEFT + index * 164
        line_text(pdf, number, x, 250, 33, WHITE, bold=True)
        line_text(pdf, label, x, 226, 9, colors.HexColor('#C6D9E8'))
    pdf.setFillColor(colors.HexColor('#8EE6CD'))
    pdf.roundRect(LEFT, 135, 175, 41, 7, fill=1, stroke=0)
    line_text(pdf, 'Explore the contents  >', LEFT + 13, 151, 11, INK, bold=True)
    pdf.linkRect('', 'contents', (LEFT, 135, LEFT + 175, 176), relative=0, thickness=0)
    footer(pdf, 1, total, dark=True)
    pdf.showPage()


def contents(pdf: Canvas, intro: Sequence[str], chapters: Sequence[Chapter],
             starts: Sequence[int], total: int) -> None:
    pdf.bookmarkPage('contents')
    pdf.addOutlineEntry('Contents', 'contents', level=0)
    tag(pdf, 'NAVIGATION  /  SELECT ANY CHAPTER', LEFT, 793)
    line_text(pdf, 'Contents', LEFT, 750, 38, bold=True)
    top = 712.0
    for index, (chapter, start) in enumerate(zip(chapters, starts, strict=True), 1):
        pdf.setFillColor(PALE if index % 2 else PAPER)
        pdf.roundRect(LEFT, top - 54, RIGHT - LEFT, 54, 7, fill=1, stroke=0)
        tag(pdf, f'{index:02}', LEFT + 13, top - 23)
        line_text(pdf, chapter.title, LEFT + 47, top - 21, 14, bold=True)
        line_text(pdf, f'{chapter.description}  /  {len(chapter.questions)} questions',
                  LEFT + 47, top - 39, 9, MUTED)
        line_text(pdf, f'{start:02}  >', RIGHT - 14, top - 29, 11, TEAL, bold=True, right=True)
        pdf.linkRect('', chapter.anchor, (LEFT, top - 54, RIGHT, top), relative=0, thickness=0)
        top -= 61
    top -= 12
    for text in intro:
        top = draw_paragraph(pdf, para(markup(text), 9.75, 14, MUTED), LEFT, top, RIGHT - LEFT) - 11
    if top < 62:
        raise ValueError('Contents preface does not fit')
    footer(pdf, 2, total)
    pdf.showPage()


TITLE_WIDTH = RIGHT - LEFT - 71
BODY_WIDTH = RIGHT - LEFT - 26


def measure_card(question: Question) -> tuple[Paragraph, list[Paragraph], float]:
    title = para(escape(question.title), 14.4, 17.4, bold=True)
    body = [
        para(f'<b>{escape(field)}:</b> {markup(value)}', 10.25, 13.2,
             GOLD if field == 'Common wrong answer' else INK if field == 'Answer' else MUTED)
        for field, value in zip(FIELDS, question.fields, strict=True)
    ]
    title_height = title.wrap(TITLE_WIDTH, HEIGHT)[1]
    body_height = sum(p.wrap(BODY_WIDTH, HEIGHT)[1] + 3.5 for p in body)
    return title, body, 28 + title_height + body_height


def card(pdf: Canvas, question: Question, top: float,
         layout: tuple[Paragraph, list[Paragraph], float]) -> None:
    title, body, height = layout
    pdf.bookmarkHorizontalAbsolute(question.code, top + 5)
    pdf.addOutlineEntry(question.label, question.code, level=1)
    pdf.setFillColor(PAPER)
    pdf.roundRect(LEFT, top - height, RIGHT - LEFT, height, 8, fill=1, stroke=0)
    pdf.setFillColor(PALE)
    pdf.roundRect(LEFT + 12, top - 32, 40, 19, 4, fill=1, stroke=0)
    tag(pdf, question.code, LEFT + 18, top - 26)
    y = draw_paragraph(pdf, title, LEFT + 62, top - 12, TITLE_WIDTH) - 6
    for item in body:
        y = draw_paragraph(pdf, item, LEFT + 13, y, BODY_WIDTH) - 3.5


def build(intro: Sequence[str], chapters: Sequence[Chapter]) -> tuple[bytes, list[int], int]:
    fonts = Path(reportlab.__file__).resolve().parent / 'fonts'
    pdfmetrics.registerFont(TTFont('Kite', str(fonts / 'Vera.ttf')))
    pdfmetrics.registerFont(TTFont('KiteBold', str(fonts / 'VeraBd.ttf')))
    pdfmetrics.registerFontFamily('Kite', normal='Kite', bold='KiteBold')
    starts = []
    next_page = 3
    for chapter in chapters:
        starts.append(next_page)
        next_page += len(chapter.groups())
    total = next_page - 1
    buffer = BytesIO()
    pdf = Canvas(buffer, pagesize=A4, invariant=1, pageCompression=1)
    pdf.setTitle(TITLE)
    pdf.setAuthor('KITE')
    pdf.setSubject('Port Harcourt technical interview practice and evidence standards')
    pdf.showOutline()
    cover(pdf, total)
    contents(pdf, intro, chapters, starts, total)
    for index, (chapter, start) in enumerate(zip(chapters, starts, strict=True), 1):
        for offset, questions in enumerate(chapter.groups()):
            if offset == 0:
                pdf.bookmarkPage(chapter.anchor)
                pdf.addOutlineEntry(chapter.title, chapter.anchor, level=0, closed=True)
            tag(pdf, f'CHAPTER {index:02} / 05', LEFT, 796)
            line_text(pdf, 'KITE INTERVIEW DEFENCE', RIGHT, 796, 8, MUTED, bold=True, right=True)
            line_text(pdf, chapter.title, LEFT, 758, 31, bold=True)
            line_text(pdf, f'{chapter.description}  /  {questions[0].code}–{questions[-1].code}',
                      LEFT, 734, 10, MUTED)
            pdf.setStrokeColor(LINE)
            pdf.line(LEFT, 721, RIGHT, 721)
            top = 706.0
            layouts = [measure_card(question) for question in questions]
            remaining = top - 62 - sum(layout[2] for layout in layouts)
            gap = min(25, remaining / max(1, len(questions) - 1))
            if gap < 9:
                raise ValueError(f'Page {start + offset} has insufficient space for its questions')
            for question, layout in zip(questions, layouts, strict=True):
                card(pdf, question, top, layout)
                top -= layout[2] + gap
            footer(pdf, start + offset, total)
            pdf.showPage()
    pdf.save()
    return buffer.getvalue(), starts, total


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def verify(data: bytes, chapters: Sequence[Chapter], starts: Sequence[int], total: int) -> tuple[int, int]:
    reader = PdfReader(BytesIO(data), strict=True)
    require(len(reader.pages) == total, 'PDF page count mismatch')
    bookmarks = []

    def gather(items: list, level: int = 0) -> None:
        for item in items:
            if isinstance(item, list):
                gather(item, level + 1)
            else:
                bookmarks.append((level, item.title, reader.get_destination_page_number(item)))

    gather(reader.outline)
    expected = [(0, 'Contents', 1)]
    for chapter, start in zip(chapters, starts, strict=True):
        expected.append((0, chapter.title, start - 1))
        for offset, questions in enumerate(chapter.groups()):
            target = start - 1 + offset
            text = reader.pages[target].extract_text()
            for question in questions:
                require(question.code in text, f'Missing extracted question {question.code}')
                expected.append((1, question.label, target))
            for field in FIELDS:
                require(text.count(f'{field}:') == len(questions), f'Missing {field} on page {target + 1}')
    require(bookmarks == expected, 'PDF bookmark titles, levels or destinations differ')
    links = 0
    for index, page in enumerate(reader.pages):
        targets = []
        for reference in page.get('/Annots', []):
            annotation = reference.get_object()
            require(annotation['/Subtype'] == '/Link', 'Unexpected annotation type')
            target_page = reader.get_page_number(annotation['/Dest'][0].get_object())
            targets.append(target_page)
        expected_targets = [start - 1 for start in starts] if index == 1 else [1, 1] if index == 0 else [1]
        require(targets == expected_targets, f'Incorrect link destinations on page {index + 1}')
        links += len(targets)
    return len(bookmarks), links


def main() -> None:
    parser = argparse.ArgumentParser(description='Build and verify the interactive KITE interview PDF.')
    parser.add_argument('--source', type=Path, default=SOURCE)
    parser.add_argument('--output', type=Path, default=Path.home() / 'Desktop' / f'{TITLE}.pdf')
    args = parser.parse_args()
    output = args.output.resolve()
    if output.suffix.lower() != '.pdf' or not output.parent.is_dir():
        parser.error('--output must be a .pdf file in an existing directory')
    if output == args.source.resolve():
        parser.error('--output must not overwrite --source')
    intro, chapters = parse(args.source)
    data, starts, total = build(intro, chapters)
    bookmarks, links = verify(data, chapters, starts, total)
    output.write_bytes(data)
    if output.read_bytes() != data:
        raise OSError(f'Written PDF does not match the verified bytes: {output}')
    print(f'{output}\n{total} pages | {bookmarks} bookmarks | {links} internal links | '
          f'{sum(len(chapter.questions) for chapter in chapters)} questions\nSHA-256: {sha256(data).hexdigest()}')


if __name__ == '__main__':
    main()
