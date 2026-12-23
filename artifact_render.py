"""Render approved artifact specifications into editable Office files, entirely locally."""
import json,sys,zipfile
from pathlib import Path
from pptx import Presentation
from pptx.util import Inches,Pt
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN,MSO_ANCHOR
from pptx.dml.color import RGBColor
from docx import Document
from docx.shared import Pt as DocPt,RGBColor as DocColor, Inches as DocInches
from PIL import Image,ImageDraw,ImageFont
BG="0A1824";PANEL="132B3A";ACCENT="73DDEB";WHITE="EFF7FB";MUTED="AFC8D5";AMBER="F0CB82"
def rgb(v):return RGBColor.from_string(v)
def box(slide,x,y,w,h,fill=PANEL,stroke=None):
    sh=slide.shapes.add_shape(MSO_SHAPE.RECTANGLE if h>2 else MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h));sh.fill.solid();sh.fill.fore_color.rgb=rgb(fill)
    if stroke:sh.line.color.rgb=rgb(stroke)
    else:sh.line.fill.background()
    return sh
def text(slide,x,y,w,h,value,size=20,color=WHITE,bold=False,align=None):
    tf=slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h)).text_frame
    tf.word_wrap=True;tf.margin_left=Pt(4);tf.margin_right=Pt(4);tf.margin_top=Pt(2);tf.margin_bottom=Pt(2)
    for i,line in enumerate(str(value).splitlines() or [""]):
        p=tf.paragraphs[0] if i==0 else tf.add_paragraph();p.text=line;p.font.name="Arial";p.font.size=Pt(size);p.font.bold=bold;p.font.color.rgb=rgb(color)
        p.space_after=Pt(8)
        if align is not None:p.alignment=align
    return tf
def draw_visual(slide,layout,body):
    labels=layout["labels"];kind=layout["kind"];n=len(labels)
    if kind=="none":return
    if kind=="flow":
        step=3.75/max(1,n);height=min(.78,step-.12)
        for i,label in enumerate(labels):
            y=2.33+i*step;box(slide,7.52,y,4.85,height,stroke=ACCENT);text(slide,7.65,y+.055,4.6,height-.06,label,16 if len(label)>36 else 18,WHITE,True,PP_ALIGN.CENTER)
            if i+1<n:
                arrow=slide.shapes.add_shape(MSO_SHAPE.DOWN_ARROW,Inches(9.79),Inches(y+height),Inches(.3),Inches(min(.22,step-height)));arrow.fill.solid();arrow.fill.fore_color.rgb=rgb(ACCENT);arrow.line.fill.background()
    else:
        cols=2 if n>1 else 1;rows=(n+cols-1)//cols
        width=5.02/cols-.12;height=min(1.16,3.62/rows-.12)
        for i,label in enumerate(labels):
            x=7.45+(i%cols)*(5.02/cols);y=2.33+(i//cols)*(3.62/rows)
            # Differentiate scope exclusions only when explicit in approved source text.
            parts=body.casefold().split("не вход",1);excluded=len(parts)==2 and label.casefold() in parts[1];included=len(parts)==2 and label.casefold() in parts[0]
            box(slide,x,y,width,height,stroke=AMBER if excluded else ACCENT)
            if excluded or included:text(slide,x+.08,y+.04,width-.16,.26,"НЕ ВХОДИТ" if excluded else "ВХОДИТ",10,AMBER if excluded else ACCENT,True,PP_ALIGN.CENTER)
            text(slide,x+.1,y+(.32 if excluded or included else .1),width-.2,height-(.37 if excluded or included else .15),label,15 if len(label)>32 else 18,WHITE,True,PP_ALIGN.CENTER)
def deck(spec,path):
    prs=Presentation();prs.slide_width=Inches(13.333);prs.slide_height=Inches(7.5)
    for i,sl in enumerate(spec["slides"]):
        layout=sl["layout"];slide=prs.slides.add_slide(prs.slide_layouts[6]);slide.background.fill.solid();slide.background.fill.fore_color.rgb=rgb(BG)
        box(slide,.45,.33,12.42,.42,fill=PANEL);text(slide,.62,.36,11.8,.3,"J.A.R.V.I.S.  /  "+spec["title"][:80],12,ACCENT,True)
        title=sl["title"];text(slide,.64,.94,12.05,1.03,title,30 if len(title)<90 else 23,WHITE,True)
        visual=layout["kind"]!="none";bw=6.3 if visual else 11.9
        body=sl["content"];size=24 if len(body)<=180 else 20 if len(body)<=360 else 16 if len(body)<=640 else 13
        if len(body)>(640 if visual else 900) or len(title)>160 or body.count("\n")>12:raise ValueError("Slide too dense: shorten approved content")
        box(slide,.55,2.07,bw+.2,4.54,fill=PANEL)
        text(slide,.76,2.28,bw-.21,4.03,body,size)
        if visual:
            box(slide,7.05,2.07,5.76,4.54,fill=PANEL);text(slide,7.28,2.15,5.1,.33,"ВИЗУАЛИЗАЦИЯ",11,ACCENT,True);draw_visual(slide,layout,body)
        refs=sl.get("sources",[])
        if refs:
            tf=text(slide,.72,6.86,10.7,.3,"",10,MUTED)
            para=tf.paragraphs[0]
            for j,url in enumerate(refs[:8]):
                run=para.add_run();run.text=f"Источник {j+1}   ";run.font.size=Pt(10);run.font.color.rgb=rgb(ACCENT);run.hyperlink.address=url
        text(slide,11.38,6.86,1.1,.3,f"{i+1:02d} / {len(spec['slides']):02d}",10,MUTED,False,PP_ALIGN.RIGHT)
    prs.save(path)
    check=Presentation(path)
    if len(check.slides)!=len(spec["slides"]):raise ValueError("Slide count mismatch")
def graph_image(graph,path):
    nodes=graph["nodes"];edges=graph["edges"];h=max(240,100*len(nodes)+60);im=Image.new("RGB",(950,h),"#0A1824");d=ImageDraw.Draw(im)
    try:font=ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial.ttf",26)
    except OSError:font=ImageFont.load_default()
    pos={n["id"]:(40,35+i*100) for i,n in enumerate(nodes)}
    for i,e in enumerate(edges):
        a=pos[e["from"]];b=pos[e["to"]];lane=755+(i%5)*30
        if b[1]==a[1]+100:d.line((380,a[1]+65,380,b[1]),fill="#73DDEB",width=5);d.polygon([(370,b[1]-12),(390,b[1]-12),(380,b[1])],fill="#73DDEB")
        else:d.line([(720,a[1]+32),(lane,a[1]+32),(lane,b[1]+32),(720,b[1]+32)],fill="#73DDEB",width=4);d.polygon([(735,b[1]+24),(735,b[1]+40),(720,b[1]+32)],fill="#73DDEB")
    for n in nodes:
        x,y=pos[n["id"]];d.rounded_rectangle((x,y,720,y+65),radius=14,fill="#132B3A",outline="#73DDEB",width=2);d.text((x+16,y+16),n["label"][:44],font=font,fill="#EFF7FB")
    im.save(path)
def document(spec,path):
    doc=Document();style=doc.styles["Normal"];style.font.name="Arial";style.font.size=DocPt(11);style.font.color.rgb=DocColor.from_string("142C3A")
    doc.add_heading(spec["title"],0);doc.add_paragraph("J.A.R.V.I.S. · Утверждённый локальный пакет · "+spec["revision"][:12])
    labels={"name":"Название","problem":"Как сейчас / проблема","goal":"Как надо / цель","owner":"Приёмка","scope_in":"Входит","scope_out":"Не входит","metric":"Метрика","deadline":"Срок","participants":"Участники"}
    doc.add_heading("Параметры проекта",1);tbl=doc.add_table(rows=1,cols=2);tbl.style="Light Shading Accent 1";tbl.rows[0].cells[0].text="Параметр";tbl.rows[0].cells[1].text="Значение"
    for k,v in spec["fields"].items():
        cells=tbl.add_row().cells;cells[0].text=labels.get(k,k);cells[1].text=v or "Не определено"
    for step in spec["steps"]:
        if not step.get("output"):continue
        out=step["output"];doc.add_heading(step["role"]+" · "+step["provider"],1);doc.add_paragraph(out["summary"])
        for label,vals in [("Результаты",out.get("deliverables",[])),("Открытые вопросы",out.get("questions",[])),("Замечания контроля",out.get("issues",[]))]:
            if vals:doc.add_heading(label,2)
            for v in vals:doc.add_paragraph(v,style="List Bullet")
        if out.get("qa_cases"):
            doc.add_heading("Сценарии QA · проект тестов (не выполненные тесты)",2)
            for case in out["qa_cases"]:
                doc.add_heading("Критерий приёмки" if case["kind"]=="acceptance" else "Негативный сценарий",3)
                doc.add_paragraph(case["scenario"])
                doc.add_paragraph("Ожидается: "+case["expected"])
                doc.add_paragraph("Основание: "+case["basis"])
        if out.get("graph"):
            g=out["graph"];doc.add_heading(g["title"],2);pic=Path(path).with_suffix(".graph.png");graph_image(g,pic);im=Image.open(pic);width=min(5.9,6.7*im.width/im.height);im.close();doc.add_picture(str(pic),width=DocInches(width));pic.unlink();
            for n in g["nodes"]:doc.add_paragraph(n["label"],style="List Bullet")
            for e in g["edges"]:
                names={n["id"]:n["label"] for n in g["nodes"]};doc.add_paragraph(names[e["from"]]+" → "+names[e["to"]]+(" · "+e["label"] if e["label"] else ""))
        if out.get("slides"):
            doc.add_heading("План презентации",2)
            for i,sl in enumerate(out["slides"],1):
                doc.add_heading(f"{i}. {sl['title']}",3);doc.add_paragraph(sl["content"]);doc.add_paragraph("Что нарисовать: "+sl["visual"])
        for u in out.get("sources",[]):doc.add_paragraph(u)
    if spec.get("sources"):doc.add_heading("Источники",1)
    for u in spec.get("sources",[]):doc.add_paragraph(u)
    doc.save(path);verify=Document(path)
    if not verify.paragraphs or not verify.tables:raise ValueError("Document readback failed")
def main():
    spec=json.loads(Path(sys.argv[1]).read_text());path=Path(sys.argv[2]);deck(spec,path) if spec["kind"]=="pptx" else document(spec,path)
    with zipfile.ZipFile(path) as z:
        if z.testzip():raise ValueError("Invalid ZIP")
if __name__=="__main__":main()
