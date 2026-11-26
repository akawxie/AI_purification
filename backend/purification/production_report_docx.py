"""Editable Word export of the canonical report's semantic content.

Only the app's generated HTML is converted. No browser, external resources,
office installation or network calls are needed to download a Word report.
"""
from dataclasses import dataclass, field
from html.parser import HTMLParser
from io import BytesIO
import re
from urllib.parse import urljoin

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.shared import Mm, Pt, RGBColor


@dataclass
class Element:
    tag: str
    attrs: dict = field(default_factory=dict)
    children: list = field(default_factory=list)


class ReportHTML(HTMLParser):
    def __init__(self, html):
        super().__init__(convert_charrefs=True)
        self.root=Element('root');self.stack=[self.root]
        self.feed(html);self.close()

    def handle_starttag(self,tag,attrs):
        node=Element(tag,dict(attrs));self.stack[-1].children.append(node)
        if tag not in ['br','meta','link','hr','img','input']:self.stack.append(node)

    def handle_endtag(self,tag):
        for index in range(len(self.stack)-1,0,-1):
            if self.stack[index].tag==tag:
                del self.stack[index:];break

    def handle_data(self,data):self.stack[-1].children.append(data)


def elements(node,tag):
    for child in node.children:
        if isinstance(child,Element):
            if child.tag==tag:yield child
            else:yield from elements(child,tag)


def plain(node):
    if isinstance(node,str):return node
    if node.tag=='br':return '\n'
    return ''.join(plain(c) for c in node.children)


def xml_text(value):
    return re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f]','',value)


def anchor(value):return 'r_'+re.sub(r'[^A-Za-z0-9_]','_',value)


def shade(element,fill):
    shading=OxmlElement('w:shd');shading.set(qn('w:fill'),fill);element.append(shading)


def word_field(paragraph,instruction):
    field=OxmlElement('w:fldSimple');field.set(qn('w:instr'),instruction)
    run=OxmlElement('w:r');content=OxmlElement('w:t');content.text='1';run.append(content);field.append(run)
    paragraph._p.append(field)


class WordReport:
    def __init__(self,sample_id,base_url):
        self.document=Document();self.base_url=base_url;self.bookmark_id=0
        section=self.document.sections[0]
        section.page_width=Mm(210);section.page_height=Mm(297)
        section.top_margin=section.bottom_margin=Mm(18)
        section.left_margin=section.right_margin=Mm(17)
        section.footer_distance=Mm(8)
        self.width=176
        styles=self.document.styles
        for name in ['Normal','Title','Subtitle','Heading 1','Heading 2','Heading 3']:
            style=styles[name];style.font.name='Calibri'
            style.element.get_or_add_rPr().get_or_add_rFonts().set(qn('w:eastAsia'),'Microsoft YaHei')
            style.font.color.rgb=RGBColor.from_string('202B36')
            borders=style.element.get_or_add_pPr().find(qn('w:pBdr'))
            if borders is not None:style.element.get_or_add_pPr().remove(borders)
        normal=styles['Normal'];normal.font.size=Pt(10.5)
        normal.paragraph_format.space_after=Pt(7);normal.paragraph_format.line_spacing=1.16
        normal.paragraph_format.widow_control=True
        normal.paragraph_format.keep_together=False
        title=styles['Title'];title.font.size=Pt(25);title.font.bold=True
        title.font.color.rgb=RGBColor(0,0,0)
        title.paragraph_format.space_before=Pt(10);title.paragraph_format.space_after=Pt(12)
        for level,size in [(1,16),(2,12),(3,10.5)]:
            style=styles[f'Heading {level}'];style.font.size=Pt(size);style.font.bold=True
            style.paragraph_format.keep_with_next=True
            style.paragraph_format.space_before=Pt(16 if level==1 else 11)
            style.paragraph_format.space_after=Pt(6)
            borders=style.element.get_or_add_pPr().find(qn('w:pBdr'))
            if borders is not None:style.element.get_or_add_pPr().remove(borders)
        styles['Footer'].font.size=Pt(8)
        styles['Footer'].paragraph_format.tab_stops.clear_all()
        footer=section.footer.paragraphs[0]
        footer.paragraph_format.tab_stops.add_tab_stop(Mm(self.width),WD_TAB_ALIGNMENT.RIGHT)
        footer.add_run(f'{sample_id}\tPage ');word_field(footer,'PAGE')
        footer.add_run(' of ');word_field(footer,'NUMPAGES')
        for run in footer.runs:run.font.size=Pt(8);run.font.color.rgb=RGBColor.from_string('617180')
        self.document.core_properties.title='Purification development and delivery report'
        self.document.core_properties.subject=f'Experiment record {sample_id}'
        self.document.core_properties.author='Purification Decision System'
        self.document.core_properties.keywords='purification, methods, analytical, preparative, purity, delivery'

    def bookmark(self,paragraph,name):
        self.bookmark_id+=1;number=str(self.bookmark_id)
        start=OxmlElement('w:bookmarkStart');start.set(qn('w:id'),number);start.set(qn('w:name'),anchor(name))
        end=OxmlElement('w:bookmarkEnd');end.set(qn('w:id'),number)
        paragraph._p.insert(0,start);paragraph._p.append(end)

    def inline(self,paragraph,node,bold=False,italic=False):
        if isinstance(node,str):
            run=paragraph.add_run(xml_text(node));run.bold=bold;run.italic=italic
            return
        if node.tag=='br':paragraph.add_run().add_break();return
        if node.tag=='a':
            href=node.attrs.get('href','');label=xml_text(plain(node))
            hyperlink=OxmlElement('w:hyperlink')
            if href.startswith('#'):hyperlink.set(qn('w:anchor'),anchor(href[1:]))
            elif href.startswith('/') and self.base_url:
                url=urljoin(self.base_url,href)
                hyperlink.set(qn('r:id'),self.document.part.relate_to(url,RT.HYPERLINK,is_external=True))
            else:
                paragraph.add_run(label);return
            run=OxmlElement('w:r');properties=OxmlElement('w:rPr')
            color=OxmlElement('w:color');color.set(qn('w:val'),'245B85');properties.append(color)
            run.append(properties);content=OxmlElement('w:t');content.text=label;run.append(content)
            hyperlink.append(run);paragraph._p.append(hyperlink);return
        for child in node.children:self.inline(paragraph,child,bold or node.tag=='strong',italic or node.tag=='em')

    def paragraph(self,node,style=None,bookmark=None):
        paragraph=self.document.add_paragraph(style=style)
        if node.tag.startswith('h') and node.tag[1:].isdigit():
            # Retain labels and chemical names while simplifying heading separators.
            paragraph.add_run(xml_text(plain(node).replace(' · ','  ').replace(',','')))
        else:
            for child in node.children:self.inline(paragraph,child)
        if bookmark:self.bookmark(paragraph,bookmark)
        css=node.attrs.get('class','')
        if css in ['masthead','metadata','footer']:
            for run in paragraph.runs:
                run.font.size=Pt(9);run.font.color.rgb=RGBColor.from_string('526372')
        if css=='notice':
            shade(paragraph._p.get_or_add_pPr(),'F0F4F7')
            paragraph.paragraph_format.keep_together=True
            for run in paragraph.runs:run.font.size=Pt(9)
        return paragraph

    def table(self,node):
        rows=list(elements(node,'tr'))
        if not rows:return
        cells=[[c for c in row.children if isinstance(c,Element) and c.tag in ['th','td']] for row in rows]
        count=max(map(len,cells));table=self.document.add_table(rows=0,cols=count)
        table.autofit=False;table.alignment=WD_TABLE_ALIGNMENT.CENTER
        headers=[plain(c) for c in cells[0]]
        weights=[1.0]*count
        if count>=3 and ('tube' in headers[0].lower() or headers[0]=='B run'):weights[0]=1.65
        if headers==['Tube','Attempt verdict','Reason']:weights=[1.65,1,3]
        widths=[Mm(self.width*w/sum(weights)) for w in weights]
        for column,width in zip(table.columns,widths):column.width=width
        properties=table._tbl.tblPr
        borders=OxmlElement('w:tblBorders')
        for side in ['top','left','bottom','right','insideH','insideV']:
            border=OxmlElement(f'w:{side}');border.set(qn('w:val'),'single')
            border.set(qn('w:sz'),'4');border.set(qn('w:color'),'CBD5DD');borders.append(border)
        properties.append(borders)
        for row_index,row_cells in enumerate(cells):
            row=table.add_row();row._tr.get_or_add_trPr().append(OxmlElement('w:cantSplit'))
            is_header=any(c.tag=='th' for c in row_cells)
            if is_header:row._tr.get_or_add_trPr().append(OxmlElement('w:tblHeader'))
            for index,cell in enumerate(row.cells):
                cell.width=widths[index];cell.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.TOP
                props=cell._tc.get_or_add_tcPr();margins=OxmlElement('w:tcMar')
                for side,value in [('top','65'),('bottom','65'),('left','75'),('right','75')]:
                    item=OxmlElement(f'w:{side}');item.set(qn('w:w'),value);item.set(qn('w:type'),'dxa');margins.append(item)
                props.append(margins)
                if is_header:shade(props,'EAF0F5')
                paragraph=cell.paragraphs[0]
                paragraph.paragraph_format.space_after=Pt(0);paragraph.paragraph_format.line_spacing=1.08
                paragraph.paragraph_format.keep_with_next=is_header
                if index<len(row_cells):
                    for child in row_cells[index].children:self.inline(paragraph,child,bold=is_header)
                for run in paragraph.runs:run.font.size=Pt(8.5)
        spacer=self.document.add_paragraph();spacer.paragraph_format.space_after=Pt(0)
        spacer.paragraph_format.space_before=Pt(0);spacer.paragraph_format.line_spacing=Pt(3)
        spacer.add_run().font.size=Pt(3)

    def blocks(self,node,bookmark=None):
        for child in node.children:
            if not isinstance(child,Element):continue
            if child.tag in ['h1','h2','h3','h4','p']:
                style={'h1':'Title','h2':'Heading 1','h3':'Heading 2','h4':'Heading 3'}.get(child.tag)
                self.paragraph(child,style,child.attrs.get('id') or bookmark)
                bookmark=None
            elif child.tag=='table':self.table(child)
            elif child.tag=='nav':
                self.document.add_heading('Contents',level=1)
                for link in elements(child,'a'):
                    paragraph=self.document.add_paragraph();paragraph.paragraph_format.space_after=Pt(3)
                    self.inline(paragraph,link)
            elif child.tag not in ['script','style']:
                self.blocks(child,child.attrs.get('id'))


def render_docx(html,sample_id,base_url=''):
    parsed=ReportHTML(html)
    main=next(elements(parsed.root,'main'),None)
    if main is None:raise ValueError('The canonical report has no document body.')
    report=WordReport(sample_id,base_url);report.blocks(main)
    output=BytesIO();report.document.save(output)
    return output.getvalue()
