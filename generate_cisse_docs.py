"""Zero-dependency OOXML (.docx) generator for CISSE v1.1.0 documentation.

Produces two publication-grade .docx deliverables with native editable
DrawingML grouped shapes (<wpg:wgp>) and VML fallbacks (<v:group>):
1. CISSE_v1_0_0_Python_Rust_OpenAPI_Architecture.docx
2. Rust_Learner_Book_CISSE_OpenAPI_From_Scratch.docx
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Sequence, Tuple
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape
import zipfile


EMU_PER_PX = 9525


@dataclass(frozen=True)
class ShapeBox:
    x: int
    y: int
    w: int
    h: int
    title: str
    subtitle: str = ""
    fill: str = "1E3A8A"
    border: str = "0F172A"
    text_color: str = "FFFFFF"
    geom: str = "roundRect"  # roundRect, rect, rightArrow, leftArrow, downArrow
    title_sz: int = 18       # half-points (18 = 9pt)
    subtitle_sz: int = 15    # half-points (15 = 7.5pt)
    valign: str = "ctr"      # ctr | t
    dashed: bool = False
    shadow: bool = True
    line_pt: float = 1.0


@dataclass(frozen=True)
class DiagramSpec:
    caption: str
    width_px: int
    height_px: int
    boxes: Tuple[ShapeBox, ...]


def _vml_arrow_path(geom: str) -> Optional[str]:
    if geom == "rightArrow":
        return "m0,300 l600,300 600,0 1000,500 600,1000 600,700 0,700 xe"
    if geom == "leftArrow":
        return "m1000,300 l400,300 400,0 0,500 400,1000 400,700 1000,700 xe"
    if geom == "downArrow":
        return "m300,0 l300,600 0,600 500,1000 1000,600 700,600 700,0 xe"
    return None


class DocxBuilder:
    """Zero-dependency OOXML WordprocessingML builder with editable schemas."""

    def __init__(self, title: str, author: str = "CISSE Engineering") -> None:
        self.title = title
        self.author = author
        self.body_parts: List[str] = []
        self._shape_id = 100

    def _next_id(self) -> int:
        self._shape_id += 1
        return self._shape_id

    def add_heading(self, text: str, level: int = 1) -> None:
        style = f"Heading{max(1, min(3, level))}"
        self.body_parts.append(
            f'<w:p><w:pPr><w:pStyle w:val="{style}"/></w:pPr>'
            f'<w:r><w:t xml:space="preserve">{escape(text)}</w:t></w:r></w:p>'
        )

    def add_title_page(self, badge: str, title: str, subtitle: str, meta: Sequence[Tuple[str, str]]) -> None:
        self.body_parts.append(
            '<w:p><w:pPr><w:spacing w:before="900" w:after="180"/></w:pPr>'
            '<w:r><w:rPr><w:b/><w:sz w:val="20"/><w:color w:val="1D4ED8"/></w:rPr>'
            f'<w:t xml:space="preserve">{escape(badge.upper())}</w:t></w:r></w:p>'
        )
        self.body_parts.append(
            '<w:p><w:pPr>'
            '<w:pBdr><w:bottom w:val="single" w:sz="18" w:space="12" w:color="1E3A8A"/></w:pBdr>'
            '<w:spacing w:after="280"/>'
            '</w:pPr>'
            '<w:r><w:rPr><w:b/><w:sz w:val="52"/><w:color w:val="0F172A"/></w:rPr>'
            f'<w:t xml:space="preserve">{escape(title)}</w:t></w:r></w:p>'
        )
        self.body_parts.append(
            '<w:p><w:pPr><w:spacing w:after="540" w:line="300" w:lineRule="auto"/></w:pPr>'
            '<w:r><w:rPr><w:sz w:val="26"/><w:color w:val="475569"/></w:rPr>'
            f'<w:t xml:space="preserve">{escape(subtitle)}</w:t></w:r></w:p>'
        )
        self.add_table(["Specification Metadata", "Value"], meta)
        self.add_page_break()

    def add_page_break(self) -> None:
        self.body_parts.append('<w:p><w:r><w:br w:type="page"/></w:r></w:p>')

    def add_paragraph(self, text: str, bold_prefix: Optional[str] = None) -> None:
        prefix_xml = ""
        if bold_prefix:
            prefix_xml = (
                '<w:r><w:rPr><w:b/><w:color w:val="0F172A"/></w:rPr>'
                f'<w:t xml:space="preserve">{escape(bold_prefix)}</w:t></w:r>'
            )
        self.body_parts.append(
            '<w:p><w:pPr><w:spacing w:after="140" w:line="276" w:lineRule="auto"/></w:pPr>'
            f'{prefix_xml}<w:r><w:t xml:space="preserve">{escape(text)}</w:t></w:r></w:p>'
        )

    def add_bullet(self, lead: str, text: str) -> None:
        self.body_parts.append(
            '<w:p><w:pPr><w:ind w:left="420" w:hanging="220"/><w:spacing w:after="100" w:line="264" w:lineRule="auto"/></w:pPr>'
            '<w:r><w:rPr><w:b/><w:color w:val="1E3A8A"/></w:rPr>'
            f'<w:t xml:space="preserve">• {escape(lead)}: </w:t></w:r>'
            f'<w:r><w:t xml:space="preserve">{escape(text)}</w:t></w:r></w:p>'
        )

    def add_callout(self, title: str, body: str, fill: str = "EFF6FF", border: str = "1E3A8A") -> None:
        self.body_parts.append(
            '<w:p><w:pPr>'
            f'<w:pBdr><w:left w:val="single" w:sz="24" w:space="14" w:color="{border}"/>'
            f'<w:top w:val="single" w:sz="4" w:space="8" w:color="CBD5E1"/>'
            f'<w:bottom w:val="single" w:sz="4" w:space="8" w:color="CBD5E1"/>'
            f'<w:right w:val="single" w:sz="4" w:space="12" w:color="CBD5E1"/></w:pBdr>'
            f'<w:shd w:val="clear" w:color="auto" w:fill="{fill}"/>'
            '<w:ind w:left="200" w:right="200"/>'
            '<w:spacing w:before="140" w:after="180" w:line="264" w:lineRule="auto"/>'
            '</w:pPr>'
            f'<w:r><w:rPr><w:b/><w:color w:val="{border}"/></w:rPr>'
            f'<w:t xml:space="preserve">{escape(title)}: </w:t></w:r>'
            f'<w:r><w:t xml:space="preserve">{escape(body)}</w:t></w:r></w:p>'
        )

    def add_code_block(self, code: str) -> None:
        lines = code.strip("\n").splitlines()
        runs = []
        for idx, line in enumerate(lines):
            if idx > 0:
                runs.append("<w:br/>")
            runs.append(f'<w:t xml:space="preserve">{escape(line)}</w:t>')
        self.body_parts.append(
            '<w:p><w:pPr>'
            '<w:shd w:val="clear" w:color="auto" w:fill="F8FAFC"/>'
            '<w:pBdr>'
            '<w:top w:val="single" w:sz="4" w:space="8" w:color="CBD5E1"/>'
            '<w:bottom w:val="single" w:sz="4" w:space="8" w:color="CBD5E1"/>'
            '<w:right w:val="single" w:sz="4" w:space="10" w:color="CBD5E1"/>'
            '<w:left w:val="single" w:sz="18" w:space="12" w:color="334155"/>'
            '</w:pBdr>'
            '<w:ind w:left="140" w:right="140"/>'
            '<w:spacing w:before="120" w:after="160" w:line="240" w:lineRule="auto"/>'
            '</w:pPr>'
            '<w:r><w:rPr><w:rFonts w:ascii="DejaVu Sans Mono" w:hAnsi="DejaVu Sans Mono" w:cs="DejaVu Sans Mono"/>'
            '<w:sz w:val="18"/><w:color w:val="0F172A"/></w:rPr>'
            + "".join(runs)
            + "</w:r></w:p>"
        )

    def add_table(self, headers: Sequence[str], rows: Sequence[Sequence[str]]) -> None:
        cols = len(headers)
        col_w = 10080 // max(1, cols)
        grid = "".join(f'<w:gridCol w:w="{col_w}"/>' for _ in range(cols))

        def make_row(cells: Sequence[str], row_idx: int, is_header: bool) -> str:
            tcs = []
            bg = "0F172A" if is_header else ("F8FAFC" if row_idx % 2 == 1 else "FFFFFF")
            for cell in cells:
                rpr = (
                    '<w:rPr><w:b/><w:color w:val="FFFFFF"/><w:sz w:val="19"/></w:rPr>'
                    if is_header
                    else '<w:rPr><w:sz w:val="19"/><w:color w:val="1E293B"/></w:rPr>'
                )
                tcs.append(
                    f'<w:tc><w:tcPr><w:tcW w:w="{col_w}" w:type="dxa"/>'
                    f'<w:shd w:val="clear" w:color="auto" w:fill="{bg}"/>'
                    '<w:tcMar><w:top w:w="80" w:type="dxa"/><w:bottom w:w="80" w:type="dxa"/>'
                    '<w:left w:w="120" w:type="dxa"/><w:right w:w="120" w:type="dxa"/></w:tcMar>'
                    '</w:tcPr>'
                    f'<w:p><w:pPr><w:spacing w:before="20" w:after="20"/></w:pPr>'
                    f'<w:r>{rpr}<w:t xml:space="preserve">{escape(cell)}</w:t></w:r></w:p></w:tc>'
                )
            hdr_prop = "<w:trPr><w:tblHeader/><w:cantSplit/></w:trPr>" if is_header else "<w:trPr><w:cantSplit/></w:trPr>"
            return f"<w:tr>{hdr_prop}{''.join(tcs)}</w:tr>"

        header_xml = make_row(headers, 0, True)
        body_xml = "".join(make_row(r, idx, False) for idx, r in enumerate(rows))
        self.body_parts.append(
            '<w:tbl><w:tblPr>'
            '<w:tblW w:w="10080" w:type="dxa"/>'
            '<w:tblBorders>'
            '<w:top w:val="single" w:sz="8" w:space="0" w:color="0F172A"/>'
            '<w:bottom w:val="single" w:sz="8" w:space="0" w:color="CBD5E1"/>'
            '<w:left w:val="single" w:sz="4" w:space="0" w:color="E2E8F0"/>'
            '<w:right w:val="single" w:sz="4" w:space="0" w:color="E2E8F0"/>'
            '<w:insideH w:val="single" w:sz="4" w:space="0" w:color="E2E8F0"/>'
            '<w:insideV w:val="single" w:sz="4" w:space="0" w:color="E2E8F0"/>'
            '</w:tblBorders></w:tblPr>'
            f'<w:tblGrid>{grid}</w:tblGrid>{header_xml}{body_xml}</w:tbl>'
        )
        self.body_parts.append('<w:p><w:pPr><w:spacing w:after="120"/></w:pPr></w:p>')

    def add_editable_diagram(self, spec: DiagramSpec, header_title: str) -> None:
        """Emit a framed, editable DrawingML grouped diagram (<wpg:wgp>) with VML fallback."""
        grp_id = self._next_id()
        header_h = 34
        total_h = spec.height_px + header_h + 12
        cx = spec.width_px * EMU_PER_PX
        cy = total_h * EMU_PER_PX

        all_boxes: List[ShapeBox] = [
            # Outer editable canvas card
            ShapeBox(
                0, 0, spec.width_px, total_h, "", "",
                fill="F8FAFC", border="CBD5E1", text_color="0F172A",
                geom="roundRect", shadow=False, line_pt=1.0,
            ),
            # Editable header bar
            ShapeBox(
                0, 0, spec.width_px, header_h, header_title, "",
                fill="0F172A", border="0F172A", text_color="F8FAFC",
                geom="rect", title_sz=19, shadow=False, line_pt=1.0,
            ),
        ]
        for b in spec.boxes:
            all_boxes.append(
                ShapeBox(
                    b.x, b.y + header_h, b.w, b.h,
                    b.title, b.subtitle, b.fill, b.border, b.text_color,
                    b.geom, b.title_sz, b.subtitle_sz, b.valign, b.dashed, b.shadow, b.line_pt,
                )
            )

        wsp_items: List[str] = []
        vml_items: List[str] = []

        for box in all_boxes:
            sid = self._next_id()
            bx = box.x * EMU_PER_PX
            by = box.y * EMU_PER_PX
            bw = box.w * EMU_PER_PX
            bh = box.h * EMU_PER_PX
            ln_emu = int(box.line_pt * 12700)

            dash_xml = '<a:prstDash val="dash"/>' if box.dashed else ""
            shadow_xml = (
                '<a:effectLst><a:outerShdw blurRad="38100" dist="19050" dir="5400000" algn="ctr">'
                '<a:srgbClr val="0F172A"><a:alpha val="15000"/></a:srgbClr>'
                '</a:outerShdw></a:effectLst>'
                if box.shadow and box.geom in ("roundRect", "rect")
                else ""
            )

            text_body = ""
            if box.title or box.subtitle:
                sub_p = ""
                if box.subtitle:
                    sub_p = (
                        '<w:p><w:pPr><w:jc w:val="center"/><w:spacing w:before="28" w:after="0"/></w:pPr>'
                        f'<w:r><w:rPr><w:sz w:val="{box.subtitle_sz}"/><w:color w:val="{box.text_color}"/></w:rPr>'
                        f'<w:t xml:space="preserve">{escape(box.subtitle)}</w:t></w:r></w:p>'
                    )
                text_body = (
                    '<wps:txbx><w:txbxContent>'
                    '<w:p><w:pPr><w:jc w:val="center"/><w:spacing w:before="0" w:after="0"/></w:pPr>'
                    f'<w:r><w:rPr><w:b/><w:sz w:val="{box.title_sz}"/><w:color w:val="{box.text_color}"/></w:rPr>'
                    f'<w:t xml:space="preserve">{escape(box.title)}</w:t></w:r></w:p>'
                    f'{sub_p}'
                    '</w:txbxContent></wps:txbx>'
                )

            wsp_items.append(
                f'<wps:wsp>'
                f'<wps:cNvPr id="{sid}" name="Shape_{sid}"/>'
                f'<wps:cNvSpPr/>'
                f'<wps:spPr>'
                f'<a:xfrm><a:off x="{bx}" y="{by}"/><a:ext cx="{bw}" cy="{bh}"/></a:xfrm>'
                f'<a:prstGeom prst="{box.geom}"><a:avLst/></a:prstGeom>'
                f'<a:solidFill><a:srgbClr val="{box.fill}"/></a:solidFill>'
                f'<a:ln w="{ln_emu}"><a:solidFill><a:srgbClr val="{box.border}"/></a:solidFill>{dash_xml}</a:ln>'
                f'{shadow_xml}'
                f'</wps:spPr>'
                f'{text_body}'
                f'<wps:bodyPr rot="0" vert="horz" wrap="square" lIns="54000" tIns="36000" rIns="54000" bIns="36000" anchor="{box.valign}"/>'
                f'</wps:wsp>'
            )

            arrow_path = _vml_arrow_path(box.geom)
            if arrow_path is not None:
                vml_items.append(
                    f'<v:shape id="vshape_{sid}" coordsize="1000,1000" path="{arrow_path}" '
                    f'style="position:absolute;left:{box.x};top:{box.y};width:{box.w};height:{box.h}" '
                    f'fillcolor="#{box.fill}" strokecolor="#{box.border}" strokeweight="{box.line_pt}pt"/>'
                )
            else:
                v_tag = "v:roundrect" if box.geom == "roundRect" else "v:rect"
                v_arc = ' arcsize="8000f"' if box.geom == "roundRect" else ""
                v_stroke = '<v:stroke dashstyle="dash"/>' if box.dashed else ""
                v_txt = ""
                if box.title:
                    sub_html = f"<br/>{escape(box.subtitle)}" if box.subtitle else ""
                    v_txt = (
                        '<v:textbox style="mso-fit-shape-to-text:false"><w:txbxContent>'
                        '<w:p><w:pPr><w:jc w:val="center"/></w:pPr>'
                        f'<w:r><w:rPr><w:b/><w:sz w:val="{box.title_sz}"/><w:color w:val="{box.text_color}"/></w:rPr>'
                        f'<w:t>{escape(box.title)}{sub_html}</w:t></w:r></w:p>'
                        '</w:txbxContent></v:textbox>'
                    )
                vml_items.append(
                    f'<{v_tag} id="vshape_{sid}"{v_arc} '
                    f'style="position:absolute;left:{box.x};top:{box.y};width:{box.w};height:{box.h}" '
                    f'fillcolor="#{box.fill}" strokecolor="#{box.border}" strokeweight="{box.line_pt}pt">'
                    f'{v_stroke}{v_txt}</{v_tag}>'
                )

        drawing_xml = (
            '<w:p><w:pPr><w:keepNext/><w:jc w:val="center"/><w:spacing w:before="140" w:after="60"/></w:pPr><w:r>'
            '<mc:AlternateContent>'
            '<mc:Choice Requires="wpg">'
            '<w:drawing>'
            '<wp:inline distT="0" distB="0" distL="0" distR="0">'
            f'<wp:extent cx="{cx}" cy="{cy}"/>'
            '<wp:effectExtent l="0" t="0" r="0" b="0"/>'
            f'<wp:docPr id="{grp_id}" name="Schema_{grp_id}"/>'
            '<wp:cNvGraphicFramePr><a:graphicFrameLocks xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" noChangeAspect="1"/></wp:cNvGraphicFramePr>'
            '<a:graphic><a:graphicData uri="http://schemas.microsoft.com/office/word/2010/wordprocessingGroup">'
            '<wpg:wgp>'
            '<wpg:cNvGrpSpPr/>'
            '<wpg:grpSpPr><a:xfrm>'
            '<a:off x="0" y="0"/>'
            f'<a:ext cx="{cx}" cy="{cy}"/>'
            '<a:chOff x="0" y="0"/>'
            f'<a:chExt cx="{cx}" cy="{cy}"/>'
            '</a:xfrm></wpg:grpSpPr>'
            + "".join(wsp_items)
            + '</wpg:wgp></a:graphicData></a:graphic></wp:inline></w:drawing>'
            '</mc:Choice>'
            '<mc:Fallback><w:pict>'
            f'<v:group id="vgrp_{grp_id}" style="width:{spec.width_px * 0.75:.1f}pt;height:{total_h * 0.75:.1f}pt" '
            f'coordorigin="0,0" coordsize="{spec.width_px},{total_h}">'
            + "".join(vml_items)
            + '</v:group></w:pict></mc:Fallback>'
            '</mc:AlternateContent></w:r></w:p>'
        )
        self.body_parts.append(drawing_xml)
        self.body_parts.append(
            '<w:p><w:pPr><w:jc w:val="center"/><w:spacing w:after="200"/></w:pPr>'
            '<w:r><w:rPr><w:i/><w:sz w:val="18"/><w:color w:val="475569"/></w:rPr>'
            f'<w:t xml:space="preserve">{escape(spec.caption)}</w:t></w:r></w:p>'
        )

    def _build_header_xml(self) -> str:
        return (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<w:hdr xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            '<w:p><w:pPr>'
            '<w:pBdr><w:bottom w:val="single" w:sz="4" w:space="4" w:color="CBD5E1"/></w:pBdr>'
            '<w:jc w:val="right"/></w:pPr>'
            '<w:r><w:rPr><w:sz w:val="17"/><w:color w:val="64748B"/></w:rPr>'
            f'<w:t xml:space="preserve">{escape(self.title)}</w:t></w:r></w:p>'
            '</w:hdr>'
        )

    def _build_footer_xml(self) -> str:
        return (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<w:ftr xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            '<w:p><w:pPr>'
            '<w:pBdr><w:top w:val="single" w:sz="4" w:space="4" w:color="CBD5E1"/></w:pBdr>'
            '<w:jc w:val="center"/></w:pPr>'
            '<w:r><w:rPr><w:sz w:val="17"/><w:color w:val="64748B"/></w:rPr>'
            '<w:t xml:space="preserve">CISSE Specification &amp; Engineering Reference  •  Page </w:t></w:r>'
            '<w:r><w:fldChar w:fldCharType="begin"/></w:r>'
            '<w:r><w:instrText xml:space="preserve"> PAGE </w:instrText></w:r>'
            '<w:r><w:fldChar w:fldCharType="separate"/></w:r>'
            '<w:r><w:rPr><w:sz w:val="17"/><w:color w:val="64748B"/></w:rPr><w:t>1</w:t></w:r>'
            '<w:r><w:fldChar w:fldCharType="end"/></w:r>'
            '</w:p></w:ftr>'
        )

    def _build_document_xml(self) -> str:
        ns = (
            'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
            'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" '
            'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
            'xmlns:wpg="http://schemas.microsoft.com/office/word/2010/wordprocessingGroup" '
            'xmlns:wps="http://schemas.microsoft.com/office/word/2010/wordprocessingShape" '
            'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" '
            'xmlns:v="urn:schemas-microsoft-com:vml" '
            'xmlns:o="urn:schemas-microsoft-com:office:office" '
            'mc:Ignorable="wpg wps"'
        )
        sect = (
            '<w:sectPr>'
            '<w:headerReference w:type="default" r:id="rId2"/>'
            '<w:footerReference w:type="default" r:id="rId3"/>'
            '<w:titlePg/>'
            '<w:pgSz w:w="12240" w:h="15840"/>'
            '<w:pgMar w:top="1080" w:right="1080" w:bottom="1080" w:left="1080" w:header="640" w:footer="640" w:gutter="0"/>'
            '</w:sectPr>'
        )
        return (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            f'<w:document {ns}><w:body>{"".join(self.body_parts)}{sect}</w:body></w:document>'
        )

    def _build_styles_xml(self) -> str:
        return """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:docDefaults>
    <w:rPrDefault><w:rPr>
      <w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:cs="Calibri"/>
      <w:sz w:val="22"/><w:color w:val="1E293B"/>
    </w:rPr></w:rPrDefault>
  </w:docDefaults>
  <w:style w:type="paragraph" w:default="1" w:styleId="Normal">
    <w:name w:val="Normal"/>
  </w:style>
  <w:style w:type="paragraph" w:styleId="Heading1">
    <w:name w:val="heading 1"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/>
    <w:pPr><w:keepNext/><w:spacing w:before="320" w:after="140"/>
      <w:pBdr><w:bottom w:val="single" w:sz="12" w:space="6" w:color="1E3A8A"/></w:pBdr>
    </w:pPr>
    <w:rPr><w:b/><w:sz w:val="32"/><w:color w:val="0F172A"/></w:rPr>
  </w:style>
  <w:style w:type="paragraph" w:styleId="Heading2">
    <w:name w:val="heading 2"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/>
    <w:pPr><w:keepNext/><w:spacing w:before="240" w:after="90"/></w:pPr>
    <w:rPr><w:b/><w:sz w:val="26"/><w:color w:val="1E3A8A"/></w:rPr>
  </w:style>
  <w:style w:type="paragraph" w:styleId="Heading3">
    <w:name w:val="heading 3"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/>
    <w:pPr><w:keepNext/><w:spacing w:before="180" w:after="60"/></w:pPr>
    <w:rPr><w:b/><w:sz w:val="22"/><w:color w:val="1E40AF"/></w:rPr>
  </w:style>
</w:styles>"""

    def write(self, path: Path) -> None:
        content_types = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
  <Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>
  <Override PartName="/word/header1.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.header+xml"/>
  <Override PartName="/word/footer1.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footer+xml"/>
  <Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>
</Types>"""
        root_rels = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
  <Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>
</Relationships>"""
        doc_rels = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>
  <Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/header" Target="header1.xml"/>
  <Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/footer" Target="footer1.xml"/>
</Relationships>"""
        core_xml = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties"
  xmlns:dc="http://purl.org/dc/elements/1.1/">
  <dc:title>{escape(self.title)}</dc:title>
  <dc:creator>{escape(self.author)}</dc:creator>
</cp:coreProperties>"""

        doc_xml = self._build_document_xml()
        styles_xml = self._build_styles_xml()
        header_xml = self._build_header_xml()
        footer_xml = self._build_footer_xml()

        for name, xml_str in (
            ("[Content_Types].xml", content_types),
            ("_rels/.rels", root_rels),
            ("word/_rels/document.xml.rels", doc_rels),
            ("word/styles.xml", styles_xml),
            ("word/header1.xml", header_xml),
            ("word/footer1.xml", footer_xml),
            ("word/document.xml", doc_xml),
            ("docProps/core.xml", core_xml),
        ):
            try:
                ET.fromstring(xml_str.encode("utf-8"))
            except ET.ParseError as err:
                raise RuntimeError(f"Invalid XML generated for {name}: {err}") from err

        with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("[Content_Types].xml", content_types)
            zf.writestr("_rels/.rels", root_rels)
            zf.writestr("word/_rels/document.xml.rels", doc_rels)
            zf.writestr("word/styles.xml", styles_xml)
            zf.writestr("word/header1.xml", header_xml)
            zf.writestr("word/footer1.xml", footer_xml)
            zf.writestr("word/document.xml", doc_xml)
            zf.writestr("docProps/core.xml", core_xml)


def build_architecture_docx(out_path: Path) -> None:
    doc = DocxBuilder("CISSE v1.1.0: Python, Rust & OpenAPI v3 Architecture Manual")
    doc.add_title_page(
        "CISSE Technical Specification & Architecture Manual",
        "CISSE Architecture & Reference Manual",
        "Python Reference Implementation, Modular Rust Engine & OpenAPI v3.0.3 Service",
        [
            ("Format Specification", "CISSE v1.1.0 (Comprehensive Intuitive Simple Structured Exchange)"),
            ("Python Reference", "cisse_python_ref_implementation_v1_0_0.py (Python 3.12+, Zero External Deps)"),
            ("Rust Engine & API", "cisse_rs (Rust 2021, Zero External Deps, #![forbid(unsafe_code)])"),
            ("OpenAPI Contract", "OpenAPI v3.0.3 (rust/openapi_v3.yaml)"),
            ("Conformance Vectors", "conformance_vectors.json (Cross-Language Valid & Adversarial Suite)"),
            ("Diagram Format", "Native Editable OOXML DrawingML Grouped Shapes + VML Fallback"),
        ],
    )

    doc.add_heading("1. Executive Overview & Canonical Type System", level=1)
    doc.add_paragraph(
        "CISSE is a deterministic, zero-dependency structured data interchange format engineered for "
        "high syntactic compression, native temporal and numeric types, acyclic template reuse (#@id), "
        "explicit null handling (NUL), and strict resource-bounded parsing."
    )
    doc.add_table(
        ["#", "Tag", "Type", "Inference Mode", "Domain & Canonical Representation", "Example"],
        [
            ["1", "DGT", "Digit", "Explicit (:DGT:)", "Single ASCII decimal digit (0-9)", "DGT: 7"],
            ["2", "CHR", "Character", "Explicit (:CHR:)", "Single Unicode scalar value", "CHR: A"],
            ["3", "BLN", "Boolean", "Inferred", "Exact lowercase true or false", "BLN: true"],
            ["4", "INT", "Integer", "Inferred", "Signed 64-bit integer [-2^63, 2^63-1]", "INT: -42"],
            ["5", "RL", "Real", "Inferred", "Finite IEEE-754 double precision float", "RL: 3.14"],
            ["6", "DT", "Date", "Inferred", "Valid Gregorian calendar date YYYYMMDD", "DT: 20261227"],
            ["7", "TST", "Timestamp", "Inferred", "ISO-8601 date-time with explicit offset", "TST: 2026-12-27T17:15:00Z"],
            ["8", "WD", "Word", "Explicit (:WD:)", "Contiguous token [a-zA-Z0-9_-]+", "WD: prod_eu"],
            ["9", "STR", "String", "Inferred (Quoted/Fallback)", "Arbitrary UTF-8 character sequence", 'STR: "Hello"'],
            ["10", "NUL", "Null", "Inferred (unquoted null)", "Exact lowercase null literal", "NUL: null"],
        ],
    )

    doc.add_heading("2. End-to-End Parsing, Reference Resolution & Security Pipeline", level=1)
    doc.add_paragraph(
        "Both Python and Rust enforce a deterministic seven-stage pipeline. Every stage enforces explicit "
        "security bounds before passing data downstream."
    )
    doc.add_editable_diagram(
        DiagramSpec(
            caption="Figure 1 (Editable): CISSE End-to-End Parsing, Cycle-Free Reference Resolution & Security Pipeline",
            width_px=640,
            height_px=252,
            boxes=(
                ShapeBox(16, 18, 134, 82, "1. Byte Gate", "len <= max_bytes | UTF-8", "0F172A", "020617"),
                ShapeBox(156, 48, 22, 22, "", "", "64748B", "475569", "rightArrow"),
                ShapeBox(184, 18, 136, 82, "2. Scanner", "TST, Escapes, StrCap", "1E3A8A", "172554"),
                ShapeBox(326, 48, 22, 22, "", "", "64748B", "475569", "rightArrow"),
                ShapeBox(354, 18, 136, 82, "3. Parser", "max_depth, max_items", "1D4ED8", "1E3A8A"),
                ShapeBox(496, 48, 22, 22, "", "", "64748B", "475569", "rightArrow"),
                ShapeBox(524, 18, 100, 82, "4. AST", "Entity / Array", "0369A1", "0C4A6E"),
                ShapeBox(562, 108, 24, 24, "", "", "64748B", "475569", "downArrow"),
                ShapeBox(434, 140, 190, 86, "5. Ref Resolver", "Cycle Check & #@id Reuse", "0F766E", "134E4A"),
                ShapeBox(402, 171, 24, 24, "", "", "64748B", "475569", "leftArrow"),
                ShapeBox(206, 140, 188, 86, "6. Materialization Gate", "Blocks Billion Laughs & Depth", "B45309", "78350F"),
                ShapeBox(174, 171, 24, 24, "", "", "64748B", "475569", "leftArrow"),
                ShapeBox(16, 140, 150, 86, "7. Output", "JSON / Safe dumps()", "15803D", "14532D"),
            ),
        ),
        header_title="SCHEMA 1 — END-TO-END CISSE PARSING & SECURITY PIPELINE",
    )

    doc.add_heading("3. Python Reference Implementation & Security Hardening", level=1)
    doc.add_bullet("loads_bytes()", "Validates raw payload byte length <= maxBytes before strict UTF-8 decoding.")
    doc.add_bullet("CisseScanner", "Recognizes unquoted ISO-8601 TST tokens cleanly and rejects unpaired UTF-16 surrogates and illegal escapes.")
    doc.add_bullet("_ProjectionBudget", "Tracks materialized node count and post-expansion depth during projectNode() to prevent reference amplification DoS.")
    doc.add_bullet("dumps()", "Zero-dependency serializer with container cycle detection, 64-bit int bounds, finite float checks, and null serialization.")
    doc.add_bullet("to_hocon() & to_json()", "Zero-dependency export helpers projecting parsed CISSE data structures directly to Lightbend HOCON (.conf) and RFC 8259 JSON.")
    doc.add_bullet("Local Host Example", "local_host_example.py captures live local host telemetry (including nullable fields) and compares CISSE, JSON, and HOCON sizes.")

    doc.add_heading("4. Rust Modular Architecture (cisse_rs)", level=1)
    doc.add_paragraph(
        "The Rust crate cisse_rs separates HTTP transport, application services, domain AST, and security policy "
        "into cohesive, single-purpose modules with zero external crate dependencies."
    )
    doc.add_editable_diagram(
        DiagramSpec(
            caption="Figure 2 (Editable): Layered Module Architecture of cisse_rs (Zero External Dependencies)",
            width_px=640,
            height_px=340,
            boxes=(
                ShapeBox(20, 16, 600, 56, "Transport Layer — http_server.rs (TcpListener HTTP/1.1)", "Routes /health, /openapi.yaml, /v1/cisse/*  |  Rejects Content-Length > max_bytes (HTTP 413)", "0F172A", "020617"),
                ShapeBox(308, 76, 24, 20, "", "", "64748B", "475569", "downArrow"),
                ShapeBox(20, 100, 600, 56, "Application Service Layer — service.rs", "CisseManagementApi trait  +  CisseManagementService  +  Embedded openapi_v3.yaml", "1E3A8A", "172554"),
                ShapeBox(82, 160, 20, 20, "", "", "64748B", "475569", "downArrow"),
                ShapeBox(234, 160, 20, 20, "", "", "64748B", "475569", "downArrow"),
                ShapeBox(386, 160, 20, 20, "", "", "64748B", "475569", "downArrow"),
                ShapeBox(538, 160, 20, 20, "", "", "64748B", "475569", "downArrow"),
                ShapeBox(20, 184, 142, 82, "scanner.rs", "UTF-8 & Token Lexer", "1D4ED8", "1E3A8A"),
                ShapeBox(172, 184, 144, 82, "parser.rs", "Recursive AST Builder", "1D4ED8", "1E3A8A"),
                ShapeBox(326, 184, 144, 82, "resolver.rs", "Refs & Projection", "0F766E", "134E4A"),
                ShapeBox(480, 184, 140, 82, "serializer.rs", "Safe Formatting", "0369A1", "0C4A6E"),
                ShapeBox(20, 280, 600, 46, "Cross-Cutting Foundation — security.rs  |  types.rs  |  model.rs  |  error.rs", "SecurityPolicy, ProjectionBudget, TypeValidator, CisseNode AST, CisseError", "334155", "0F172A"),
            ),
        ),
        header_title="SCHEMA 2 — RUST CRATE LAYERED ARCHITECTURE (cisse_rs)",
    )

    doc.add_table(
        ["Layer / Module", "Responsibility", "Architectural Benefit"],
        [
            ["Core Pipeline", "scanner / parser / resolver / serializer / types", "Each module handles a single isolated stage."],
            ["Type Validation", "TypeValidator trait in types.rs", "New primitive validators plug in cleanly without changing parser."],
            ["Service Interface", "CisseManagementApi trait in service.rs", "HTTP transport stays decoupled from parsing and formatting logic."],
            ["Service Implementation", "CisseManagementService", "Coordinates validation, JSON and HOCON projection, and formatting."],
            ["Security Foundation", "SecurityPolicy & ProjectionBudget", "Centralizes all resource limits and anti-amplification guards."],
        ],
    )

    doc.add_heading("5. OpenAPI v3.0.3 Format Management API", level=1)
    doc.add_paragraph(
        "The OpenAPI v3.0.3 contract is defined in rust/openapi_v3.yaml and served live at GET /openapi.yaml. "
        "The service exposes validation, parsing, formatting, and projection to JSON and HOCON."
    )
    doc.add_editable_diagram(
        DiagramSpec(
            caption="Figure 3 (Editable): OpenAPI v3.0.3 Request Lifecycle & Security Gate",
            width_px=640,
            height_px=212,
            boxes=(
                ShapeBox(16, 20, 122, 76, "HTTP Client", "POST /v1/cisse/*", "334155", "0F172A"),
                ShapeBox(144, 47, 22, 22, "", "", "64748B", "475569", "rightArrow"),
                ShapeBox(172, 20, 140, 76, "Size Gate", "413 if > max_bytes", "B91C1C", "7F1D1D"),
                ShapeBox(318, 47, 22, 22, "", "", "64748B", "475569", "rightArrow"),
                ShapeBox(346, 20, 140, 76, "Parser & Ref Gate", "400 on Fault / Cycle", "1E3A8A", "172554"),
                ShapeBox(492, 47, 22, 22, "", "", "64748B", "475569", "rightArrow"),
                ShapeBox(520, 20, 104, 76, "200 OK", "JSON/HOCON/CISSE", "15803D", "14532D"),
                ShapeBox(16, 120, 300, 70, "GET /openapi.yaml", "Returns OpenAPI v3.0.3 YAML (v1.1.0)", "0F766E", "134E4A"),
                ShapeBox(330, 120, 294, 70, "GET /health", "{\"status\":\"ok\",\"version\":\"1.1.0\"}", "0369A1", "0C4A6E"),
            ),
        ),
        header_title="SCHEMA 3 — OPENAPI v3.0.3 HTTP LIFECYCLE & SECURITY GATES",
    )

    doc.add_heading("6. Type-Inference Cascade & Reusable Block Model", level=1)
    doc.add_paragraph(
        "When a scalar lacks an explicit :TYPE: tag (and is not inside a typed TYPE{...} array), "
        "both Python and Rust execute the 8-step specificity-first cascade Infer(w) below. "
        "DGT, CHR, and WD remain explicit-only because their syntax overlaps with INT and STR."
    )
    doc.add_editable_diagram(
        DiagramSpec(
            caption="Figure 4 (Editable): Two-Row Specificity-First Type-Inference Cascade Infer(w)",
            width_px=640,
            height_px=278,
            boxes=(
                ShapeBox(16, 16, 134, 66, "1. Quoted \"...\"", "Always -> STR", "334155", "0F172A"),
                ShapeBox(156, 38, 22, 22, "", "", "64748B", "475569", "rightArrow"),
                ShapeBox(184, 16, 134, 66, "2. BLN", "true | false", "1E3A8A", "172554"),
                ShapeBox(324, 38, 22, 22, "", "", "64748B", "475569", "rightArrow"),
                ShapeBox(352, 16, 134, 66, "3. NUL", "unquoted null", "4338CA", "312E81"),
                ShapeBox(492, 38, 22, 22, "", "", "64748B", "475569", "rightArrow"),
                ShapeBox(520, 16, 104, 66, "4. TST", "ISO-8601", "1D4ED8", "1E3A8A"),
                ShapeBox(560, 88, 24, 22, "", "", "64748B", "475569", "downArrow"),
                ShapeBox(486, 116, 138, 66, "5. DT", "Valid YYYYMMDD", "0369A1", "0C4A6E"),
                ShapeBox(458, 138, 22, 22, "", "", "64748B", "475569", "leftArrow"),
                ShapeBox(322, 116, 130, 66, "6. RL", "-?[0-9]+.[0-9]+", "0F766E", "134E4A"),
                ShapeBox(294, 138, 22, 22, "", "", "64748B", "475569", "leftArrow"),
                ShapeBox(166, 116, 122, 66, "7. INT", "Signed 64-bit", "047857", "064E3B"),
                ShapeBox(138, 138, 22, 22, "", "", "64748B", "475569", "leftArrow"),
                ShapeBox(16, 116, 116, 66, "8. STR", "Unquoted Fallback", "15803D", "14532D"),
                ShapeBox(16, 200, 608, 60, "Explicit-Only Types (Canonical Taxonomy: 1.DGT  2.CHR  3.BLN  4.INT  5.RL  6.DT  7.TST  8.WD  9.STR  10.NUL)", "DGT (0-9), CHR (1 code point), and WD ([a-zA-Z0-9_-]+) require :TYPE: or TYPE{...}", "B45309", "78350F"),
            ),
        ),
        header_title="SCHEMA 4 — SPECIFICITY-FIRST TYPE-INFERENCE CASCADE",
    )

    doc.add_editable_diagram(
        DiagramSpec(
            caption="Figure 5 (Editable): Cycle-Free Reusable Blocks (#@id) & Bounded Materialization Model",
            width_px=640,
            height_px=212,
            boxes=(
                ShapeBox(16, 18, 184, 78, "#@ports  INT{80, 443}", "Reusable Definition Entry", "1E3A8A", "172554"),
                ShapeBox(208, 46, 24, 22, "", "", "64748B", "475569", "rightArrow"),
                ShapeBox(240, 18, 174, 78, "AST Reference Nodes", "node-01 & node-02 -> #@ports", "0369A1", "0C4A6E"),
                ShapeBox(422, 46, 24, 22, "", "", "64748B", "475569", "rightArrow"),
                ShapeBox(454, 18, 170, 78, "Cycle Check", "visiting set rejects loops", "0F766E", "134E4A"),
                ShapeBox(16, 120, 608, 70, "Materialization Budget Guard (ProjectionBudget / _ProjectionBudget)", "Counts every expanded node & depth during JSON projection -> blocks exponential Billion Laughs bombs", "B91C1C", "7F1D1D"),
            ),
        ),
        header_title="SCHEMA 5 — CYCLE-FREE REFERENCE RESOLUTION & MATERIALIZATION GUARD",
    )

    doc.add_heading("7. Comparative Analysis Across 6 Data Formats", level=1)
    doc.add_paragraph(
        "CISSE is systematically compared against JSON (RFC 8259), YAML 1.2, TOML v1.0.0, "
        "XML 1.0 (W3C), and HOCON v1.4.0 (Lightbend) across structural, syntactic, security, "
        "and computational dimensions."
    )
    doc.add_table(
        ["Dimension", "CISSE v1.1.0", "JSON (RFC 8259)", "YAML 1.2", "TOML v1.0.0", "XML 1.0", "HOCON v1.4.0"],
        [
            ["Formal Grammar", "LL(1) Deterministic", "LL(1) Deterministic", "Context-sensitive", "LL(1) Grammar", "Context-free (W3C)", "Multi-pass AST"],
            ["Comments", "Native (# and //)", "None (RFC prohibited)", "Native (#)", "Native (#)", "Native (<!-- -->)", "Native (# and //)"],
            ["Temporal Types", "Native DT & TST", "None (strings only)", "Implicit regex / string", "Native OffsetDateTime", "None (W3C Schema)", "None (strings only)"],
            ["Explicit Null", "NUL (unquoted null)", "null", "null / ~", "None (prohibited)", "xsi:nil attribute", "null"],
            ["Zero Dependencies", "std only (Py & Rs)", "Standard in languages", "Heavy parser crates", "Moderate parser crates", "Heavy parser crates", "Complex resolution engines"],
            ["Substitution Engine", "Cycle-checked #@id", "None", "Anchors & aliases (*)", "None", "DTD external entities", "Path substitutions ${path}"],
            ["Security Bounds", "max_bytes/depth/nodes", "Unbounded by RFC", "Arbitrary Code Exec risk", "Unbounded tables", "XXE & Billion Laughs", "Cyclic lookup recursion"],
            ["Syntactic Overhead", "Minimal (unquoted/pipe)", "High (quotes, colons)", "Low to Moderate", "High in deep trees", "Severe (closing tags)", "Low to Moderate"],
            ["LLM Token Efficiency", "Superior (dense/compact)", "Moderate (punctuated)", "Good (fragile spacing)", "Moderate (repeated keys)", "Poor (bracket inflation)", "Good (unquoted keys)"],
        ],
    )

    doc.add_heading("8. Structured LLM Tooling: GBNF Grammar & Incremental Frame Streaming", level=1)
    doc.add_paragraph(
        "Through cisse_ai.py, CISSE provides a tested GBNF/EBNF grammar for syntax-constrained decoding, "
        "an incremental frame reader (StreamingCisseParser / loads_stream), and compact schema signature "
        "helpers for tool-calling pipelines (e.g., Model Context Protocol)."
    )
    doc.add_bullet("GBNF & EBNF Grammar Generation", "Exports concrete-syntax grammars for llama.cpp, Ollama, and Outlines/vLLM. Grammar masking enforces syntax only; #@id reference existence, acyclicity, factual truth, and tool authorization remain validated by the parser and host application.")
    doc.add_bullet("StreamingCisseParser & loads_stream()", "Incremental push parser emitting completed top-level entities while holding frame buffer memory in O(B_max + B_defs) independent of stream entity count K.")
    doc.add_bullet("Prompt Schema Helper", "Converts JSON Schema definitions into compact CISSE signatures (e.g. [Tool: q: STR | limit: INT]).")
    doc.add_bullet("Static Offline BPE Token Analysis", "Measured via tiktoken (cl100k_base/o200k_base): cuts static tokens by ~40% vs. minified JSON when #@id factors shared blocks (D1), and remains near parity (-2.1% to +4.1%) on unfactored flat records (D2-D4).")

    doc.add_editable_diagram(
        DiagramSpec(
            caption="Figure 6 (Editable): Real-Time Constrained Decoding & Streaming Agent Tool Execution Pipeline",
            width_px=640,
            height_px=212,
            boxes=(
                ShapeBox(16, 18, 134, 78, "1. LLM Generation", "Autoregressive SSE Tokens", "0F172A", "020617"),
                ShapeBox(156, 46, 20, 22, "", "", "64748B", "475569", "rightArrow"),
                ShapeBox(182, 18, 140, 78, "2. GBNF Gate", "Masks Invalid Next Tokens", "1E3A8A", "172554"),
                ShapeBox(328, 46, 20, 22, "", "", "64748B", "475569", "rightArrow"),
                ShapeBox(354, 18, 144, 78, "3. Streaming Parser", "loads_stream() Emits Entity", "0F766E", "134E4A"),
                ShapeBox(504, 46, 20, 22, "", "", "64748B", "475569", "rightArrow"),
                ShapeBox(530, 18, 94, 78, "4. Tool Run", "Sub-Turn Action", "15803D", "14532D"),
                ShapeBox(16, 118, 608, 72, "Key AI Advantage: Overlapping Generation & Tool Execution", "Tools execute immediately as each [Entity: ...] closes, eliminating serial waiting time for long tool batches.", "B45309", "78350F"),
            ),
        ),
        header_title="SCHEMA 6 — CISSE AI CONSTRAINED STREAMING & AGENT EXECUTION PIPELINE",
    )

    doc.write(out_path)


def build_rust_learner_book_docx(out_path: Path) -> None:
    doc = DocxBuilder("Rust Learner's Book: Implementing CISSE OpenAPI v3 From Scratch")
    doc.add_title_page(
        "Hands-On Systems & API Engineering in Rust",
        "Implementing the CISSE OpenAPI v3 Server in Rust From Scratch",
        "A Step-by-Step Learner's Book Using Zero External Dependencies",
        [
            ("Language & Edition", "Rust 2021 Edition (std only, #![forbid(unsafe_code)])"),
            ("Target Project", "cisse_rs (rust/Cargo.toml, rust/openapi_v3.yaml)"),
            ("Audience", "Rust learners building parsers, security gates, and HTTP/OpenAPI services"),
            ("Diagram Format", "Native Editable OOXML DrawingML Grouped Shapes + VML Fallback"),
        ],
    )

    doc.add_heading("Chapter 1: Project Setup & Zero-Dependency Philosophy", level=1)
    doc.add_paragraph(
        "Most web tutorials pull in dozens of crates before writing a single line of domain logic. "
        "In this book, you will build a production-grade, security-hardened OpenAPI v3.0.3 service "
        "using only the Rust standard library (std). You will learn ownership, lifetimes, traits, "
        "clean modular boundaries, error handling, and TCP networking from first principles."
    )
    doc.add_editable_diagram(
        DiagramSpec(
            caption="Figure 1 (Editable): 9-Chapter Rust Learner Roadmap — From Security Policy to Live OpenAPI Server",
            width_px=640,
            height_px=212,
            boxes=(
                ShapeBox(16, 18, 134, 78, "Ch 1–2: Policy", "CisseError & Budgets", "0F172A", "020617"),
                ShapeBox(156, 46, 20, 22, "", "", "64748B", "475569", "rightArrow"),
                ShapeBox(182, 18, 134, 78, "Ch 3–4: Types", "AST & TypeValidator", "1E3A8A", "172554"),
                ShapeBox(322, 46, 20, 22, "", "", "64748B", "475569", "rightArrow"),
                ShapeBox(348, 18, 134, 78, "Ch 5–6: Engine", "Scanner, Parser, Refs", "0F766E", "134E4A"),
                ShapeBox(488, 46, 20, 22, "", "", "64748B", "475569", "rightArrow"),
                ShapeBox(514, 18, 110, 78, "Ch 7–9: API", "OpenAPI Server", "15803D", "14532D"),
                ShapeBox(16, 118, 608, 72, "Core Safety Invariant: #![forbid(unsafe_code)]  |  Zero Third-Party Crates", "Every input boundary enforces max_bytes, strict UTF-8, max_depth, max_items, and max_expanded_nodes.", "B45309", "78350F"),
            ),
        ),
        header_title="LEARNING SCHEMA 1 — ZERO-DEPENDENCY RUST IMPLEMENTATION ROADMAP",
    )
    doc.add_code_block(
        """[package]
name = "cisse_rs"
version = "1.0.0"
edition = "2021"
"""
    )

    doc.add_heading("Chapter 2: Errors & Security Boundaries First", level=1)
    doc.add_paragraph(
        "Before parsing a single byte, define what can go wrong and how much work the server is allowed "
        "to do. In Rust, enums make every failure mode explicit and map cleanly to HTTP status codes."
    )
    doc.add_code_block(
        """pub enum CisseError {
    Syntax { message: String, offset: usize },
    Type { message: String, offset: usize },
    Security { message: String },
    BadRequest { message: String },
    PayloadTooLarge { message: String },
}"""
    )
    doc.add_callout(
        "Security Lesson",
        "Always check payload.len() <= policy.max_bytes BEFORE calling std::str::from_utf8(payload) so attackers cannot force large UTF-8 scans.",
    )

    doc.add_heading("Chapter 3: Domain Model & Zero-Dependency JSON and HOCON", level=1)
    doc.add_paragraph(
        "Use algebraic data types (enum + struct) to model CISSE's AST (CisseEntity, CisseArray, "
        "CisseScalar) and a compact JsonValue enum for OpenAPI JSON and HOCON responses without external crates. "
        "JsonValue provides both to_json_string() and to_hocon_string(indent) with zero third-party dependencies."
    )

    doc.add_heading("Chapter 4: Traits & Extensible Type Validation", level=1)
    doc.add_paragraph(
        "By defining a TypeValidator trait, each primitive type (DGT, CHR, BLN, INT, RL, DT, TST, WD, STR, NUL) "
        "lives in its own small struct. Adding a new validator requires zero changes to the parser."
    )
    doc.add_code_block(
        """pub trait TypeValidator {
    fn validate(&self, raw: &str) -> Option<ScalarValue>;
}"""
    )

    doc.add_heading("Chapter 5: Lifetimes & Safe UTF-8 Scanning", level=1)
    doc.add_paragraph(
        "CisseScanner<'a> borrows the input &str without copying it. Rust's borrow checker guarantees "
        "at compile time that the scanner never outlives the validated source buffer."
    )
    doc.add_editable_diagram(
        DiagramSpec(
            caption="Figure 2 (Editable): Zero-Copy Borrowing & Lifetime Flow in CisseScanner<'a>",
            width_px=640,
            height_px=154,
            boxes=(
                ShapeBox(18, 28, 178, 92, "Input Buffer (&'a str)", "Checked <= max_bytes", "0F172A", "020617"),
                ShapeBox(206, 62, 24, 24, "", "", "64748B", "475569", "rightArrow"),
                ShapeBox(240, 28, 184, 92, "CisseScanner<'a>", "pos: usize | peek_char()", "1E3A8A", "172554"),
                ShapeBox(434, 62, 24, 24, "", "", "64748B", "475569", "rightArrow"),
                ShapeBox(468, 28, 154, 92, "CisseParser", "Produces Owned AST", "0F766E", "134E4A"),
            ),
        ),
        header_title="LEARNING SCHEMA 2 — ZERO-COPY BORROWING & LIFETIME SAFETY",
    )

    doc.add_heading("Chapter 6: Reference Resolution & Blocking Billion Laughs", level=1)
    doc.add_paragraph(
        "Named templates (#@id) allow reuse, but malicious inputs can create circular references or exponential expansion bombs. "
        "Use a BTreeSet<String> for active recursion cycle detection AND a ProjectionBudget during "
        "materialization to count every expanded node."
    )

    doc.add_heading("Chapter 7: The Application Service & OpenAPI v3.0.3", level=1)
    doc.add_paragraph(
        "Embed openapi_v3.yaml at compile time with include_str!(\"../openapi_v3.yaml\") and expose "
        "business operations through the CisseManagementApi trait so the HTTP layer stays decoupled. "
        "Operations include validate_bytes, parse_bytes_to_json, parse_bytes_to_hocon, and format_bytes."
    )

    doc.add_heading("Chapter 8: Writing the HTTP/1.1 Server with TcpListener", level=1)
    doc.add_paragraph(
        "Using std::net::TcpListener and BufReader, read the request line and Content-Length header, "
        "reject oversized requests with 413 Payload Too Large before allocating the body vector, and "
        "dispatch to CisseManagementApi."
    )
    doc.add_editable_diagram(
        DiagramSpec(
            caption="Figure 3 (Editable): HTTP/1.1 Request Dispatch & Error Mapping in http_server.rs",
            width_px=640,
            height_px=212,
            boxes=(
                ShapeBox(16, 18, 128, 78, "TcpStream", "5s Read/Write Timeout", "334155", "0F172A"),
                ShapeBox(150, 46, 20, 22, "", "", "64748B", "475569", "rightArrow"),
                ShapeBox(176, 18, 144, 78, "Header Guard", "Content-Length > max?", "B91C1C", "7F1D1D"),
                ShapeBox(326, 46, 20, 22, "", "", "64748B", "475569", "rightArrow"),
                ShapeBox(352, 18, 148, 78, "dispatch_request", "CisseManagementApi", "1E3A8A", "172554"),
                ShapeBox(506, 46, 20, 22, "", "", "64748B", "475569", "rightArrow"),
                ShapeBox(532, 18, 92, 78, "HTTP", "200 / 400", "15803D", "14532D"),
                ShapeBox(16, 120, 608, 70, "Security Headers & Status Mapping", "X-Content-Type-Options: nosniff | 413 PayloadTooLarge | 400 Syntax/Type/Security | 404 Unknown Route", "0F766E", "134E4A"),
            ),
        ),
        header_title="LEARNING SCHEMA 3 — ZERO-DEPENDENCY HTTP/1.1 SERVER FLOW",
    )

    doc.add_heading("Chapter 9: Testing & Running on Local Host", level=1)
    doc.add_code_block(
        """cd /papi/cisse/rust
cargo test
cargo run -- --serve 127.0.0.1:8080

# In another terminal:
curl -s http://127.0.0.1:8080/health
curl -s http://127.0.0.1:8080/openapi.yaml
curl -s -X POST http://127.0.0.1:8080/v1/cisse/parse \\
  -H 'Content-Type: text/plain' \\
  -d '[LocalHost: host: pstldev02 | port: INT: 8080 | ok: BLN: true | proxy: null]'
curl -s -X POST http://127.0.0.1:8080/v1/cisse/to-hocon \\
  -H 'Content-Type: text/plain' \\
  -d '[LocalHost: host: pstldev02 | port: INT: 8080 | ok: BLN: true | proxy: null]'
"""
    )

    doc.write(out_path)


def main() -> None:
    root = Path(__file__).resolve().parent
    arch_doc = root / "CISSE_v1_0_0_Python_Rust_OpenAPI_Architecture.docx"
    book_doc = root / "Rust_Learner_Book_CISSE_OpenAPI_From_Scratch.docx"

    build_architecture_docx(arch_doc)
    build_rust_learner_book_docx(book_doc)
    print(f"Generated: {arch_doc}")
    print(f"Generated: {book_doc}")


if __name__ == "__main__":
    main()
