"""
build_submission.py -- Assemble team_11_module2/ folder, generate Team_11_Module2_Report.pdf, and create team_11_module2.zip
"""
import os
import re
import shutil
import zipfile

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import cm
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image, PageBreak, HRFlowable
)

OUT_DIR = "team_11_module2"
PDF_PATH = os.path.join(OUT_DIR, "Team_11_Module2_Report.pdf")

TOOLS_TXT = """Arduino IDE 2.3.10 + esp32 by Espressif Systems (v3.3.12)
-------------------------------------------------------------------
Board:              ESP32S3 Dev Module
USB CDC On Boot:    Enabled
CPU Frequency:      240MHz (WiFi)
Flash Mode:         QIO 80MHz
Flash Size:         16MB (128Mb)
PSRAM:              OPI PSRAM
Partition Scheme:   Custom  (uses doorbell_board_starter/partitions.csv: 2MB App + 13.87MB LittleFS)
Upload Mode:        UART0 / Hardware CDC
Upload Speed:       921600
USB Mode:           Hardware CDC and JTAG
Ports verified:     COM3 (CH343 UART bridge), COM10 (Native USB CDC)
"""


def md_inline_to_rl(text: str) -> str:
    """Convert basic markdown bold/code/math/escapes to ReportLab XML markup."""
    # Clean inline LaTeX math $...$ into readable text before XML escaping
    def clean_math(m):
        s = m.group(1)
        s = s.replace(r"\mathbf{", "").replace(r"\text{", "").replace("}", "")
        s = s.replace(r"\times", "×").replace(r"\approx", "≈").replace(r"\log_{10}", "log10")
        s = s.replace(r"\log_2", "log2").replace(r"\cdot", "·").replace(r"\le", "<=")
        return s
    text = re.sub(r"\$([^$]+)\$", clean_math, text)
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    # Inline code `...`
    text = re.sub(r"`([^`]+)`", r'<font name="Courier" size="8.5">\1</font>', text)
    # Bold **...**
    text = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", text)
    # Italic *...*
    text = re.sub(r"\*([^*]+)\*", r"<i>\1</i>", text)
    return text


def parse_md_to_flowables(md_path: str, styles, max_img_w: float) -> list:
    with open(md_path, "r", encoding="utf-8") as f:
        lines = f.read().splitlines()

    flows = []
    i = 0
    while i < len(lines):
        line = lines[i].rstrip()
        if not line.strip():
            i += 1
            continue
        if line.strip() == "---":
            flows.append(HRFlowable(width="100%", thickness=0.6, color=colors.HexColor("#cccccc"), spaceBefore=4, spaceAfter=4))
            i += 1
            continue
        if line.startswith("# "):
            flows.append(Paragraph(md_inline_to_rl(line[2:].strip()), styles["H1"]))
            i += 1
            continue
        if line.startswith("## "):
            flows.append(Paragraph(md_inline_to_rl(line[3:].strip()), styles["H2"]))
            i += 1
            continue
        if line.startswith("### "):
            flows.append(Paragraph(md_inline_to_rl(line[4:].strip()), styles["H3"]))
            i += 1
            continue

        # Markdown table
        if line.lstrip().startswith("|"):
            tbl_lines = []
            while i < len(lines) and lines[i].lstrip().startswith("|"):
                tbl_lines.append(lines[i].strip())
                i += 1
            rows = []
            for r_idx, tl in enumerate(tbl_lines):
                cells = [c.strip() for c in tl.strip("|").split("|")]
                if r_idx == 1 and all(set(c) <= set("-: ") for c in cells):
                    continue
                rows.append([Paragraph(md_inline_to_rl(c), styles["TblCell"] if rows else styles["TblHdr"]) for c in cells])
            if rows:
                ncols = len(rows[0])
                col_w = max_img_w / ncols
                t = Table(rows, colWidths=[col_w] * ncols, repeatRows=1)
                t.setStyle(TableStyle([
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1f3a5f")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#bbbbbb")),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f5f7fa")]),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 4),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                    ("TOPPADDING", (0, 0), (-1, -1), 3),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ]))
                flows.append(Spacer(1, 3))
                flows.append(t)
                flows.append(Spacer(1, 5))
            continue

        # Bullet list
        if line.lstrip().startswith("- ") or line.lstrip().startswith("* "):
            indent = len(line) - len(line.lstrip())
            txt = line.lstrip()[2:].strip()
            st = styles["BulletSub"] if indent >= 2 else styles["Bullet"]
            flows.append(Paragraph("• " + md_inline_to_rl(txt), st))
            i += 1
            continue

        # Numbered list
        m = re.match(r"^(\d+)\.\s+(.*)$", line.lstrip())
        if m:
            indent = len(line) - len(line.lstrip())
            st = styles["BulletSub"] if indent >= 2 else styles["Bullet"]
            flows.append(Paragraph(f"<b>{m.group(1)}.</b> " + md_inline_to_rl(m.group(2)), st))
            i += 1
            continue

        flows.append(Paragraph(md_inline_to_rl(line), styles["Body"]))
        i += 1

    return flows


def add_image(flows: list, img_path: str, caption: str, styles, max_w: float, max_h: float = 8.2 * cm):
    if not os.path.exists(img_path):
        return
    im = Image(img_path)
    iw, ih = im.imageWidth, im.imageHeight
    scale = min(max_w / iw, max_h / ih)
    im.drawWidth = iw * scale
    im.drawHeight = ih * scale
    flows.append(Spacer(1, 4))
    flows.append(im)
    flows.append(Paragraph(f"<i>{caption}</i>", styles["Caption"]))
    flows.append(Spacer(1, 6))


def build_pdf():
    base = getSampleStyleSheet()
    styles = {
        "Title": ParagraphStyle("TitleCustom", parent=base["Title"], fontSize=18, leading=22, textColor=colors.HexColor("#13294b"), spaceAfter=6),
        "Sub": ParagraphStyle("SubCustom", parent=base["Normal"], fontSize=10.5, leading=14, textColor=colors.HexColor("#444444"), spaceAfter=10),
        "H1": ParagraphStyle("H1Custom", parent=base["Heading1"], fontSize=14, leading=18, textColor=colors.HexColor("#1f3a5f"), spaceBefore=6, spaceAfter=6),
        "H2": ParagraphStyle("H2Custom", parent=base["Heading2"], fontSize=11, leading=14, textColor=colors.HexColor("#1f3a5f"), spaceBefore=7, spaceAfter=3),
        "H3": ParagraphStyle("H3Custom", parent=base["Heading3"], fontSize=9.8, leading=13, textColor=colors.HexColor("#2c5282"), spaceBefore=5, spaceAfter=2),
        "Body": ParagraphStyle("BodyCustom", parent=base["Normal"], fontSize=9, leading=12.2, spaceAfter=3),
        "Bullet": ParagraphStyle("BulletCustom", parent=base["Normal"], fontSize=9, leading=12, leftIndent=12, spaceAfter=2.5),
        "BulletSub": ParagraphStyle("BulletSubCustom", parent=base["Normal"], fontSize=8.6, leading=11.5, leftIndent=24, spaceAfter=2),
        "TblHdr": ParagraphStyle("TblHdr", parent=base["Normal"], fontSize=8, leading=10, textColor=colors.white, fontName="Helvetica-Bold"),
        "TblCell": ParagraphStyle("TblCell", parent=base["Normal"], fontSize=7.8, leading=10),
        "Caption": ParagraphStyle("CaptionCustom", parent=base["Normal"], fontSize=8, leading=10, alignment=1, textColor=colors.HexColor("#555555")),
    }

    doc = SimpleDocTemplate(
        PDF_PATH, pagesize=A4,
        leftMargin=1.5 * cm, rightMargin=1.5 * cm,
        topMargin=1.4 * cm, bottomMargin=1.4 * cm,
        title="AI255TBD Edge AI Module 2 - Team 11 GigaChad",
    )
    max_w = A4[0] - 3.0 * cm
    story = []

    # Cover / Team Reflection (Page 1)
    story.append(Paragraph("AI255TBD Edge AI — Module 2: The Doorbell's Ears", styles["Title"]))
    story.append(Paragraph("<b>Team 11 (GigaChad)</b> · ESP32-S3-N16R8 · Submitted 28 November 2026", styles["Sub"]))
    story.append(Paragraph(
        "<b>Team Roster (TEAMS.csv):</b> LALAN P, DHANUSH K M, LIKHITH RAJ, MANISH SHANMUKHAGOUDA HIREGOUDAR.<br/><br/>"
        "<b>Execution &amp; Role Reflection:</b> Complete hardware bring-up, firmware modifications (LittleFS persistence, "
        "radix-2 FFT optimization, packet-gap timeline tracking), Python experiments, data card, and analysis were "
        "executed end-to-end on Team 11's ESP32-S3-N16R8 hardware. Across Missions 1–5, each mission followed the "
        "structured Predict → Measure → Explain → Log workflow (Builder, Measurer, Skeptic, Scribe checks).",
        styles["Body"],
    ))
    story.append(Spacer(1, 10))
    story.append(Paragraph("Submission Package Contents (team_11_module2/)", styles["H2"]))
    for item in [
        "<b>Team_11_Module2_Report.pdf</b> — Commitment Memo, Mission 1–5 8-heading records, Data Card, LLM &amp; Role Log.",
        "<b>Python Pipeline:</b> board_link.py, team_audio.py, mission1_pipe.py, mission2_storage.py, mission3_features.py, mission4_accounting.py, mission5_domain_shift.py, live_demo_check.py.",
        "<b>ESP32-S3 Sketch:</b> doorbell_board_starter/doorbell_board_starter.ino, features.h, partitions.csv, TOOLS_SETTINGS.txt.",
        "<b>Dataset &amp; Metadata:</b> team_11_dataset.npz (7,056 pure labelled frames), data_card.md, commitment_memo.md, plots/.",
    ]:
        story.append(Paragraph("• " + item, styles["Bullet"]))
    story.append(PageBreak())

    # Dedicated One-Page Commitment Memo (Page 2)
    story.extend(parse_md_to_flowables("commitment_memo.md", styles, max_w))
    story.append(PageBreak())

    # Mission 1 + plots
    story.extend(parse_md_to_flowables("mission1_report.md", styles, max_w))
    add_image(story, "m1_speed_vs_baud.png", "Figure 1.1: Throughput vs Baud Rate on COM3 (UART) and COM10 (Native USB).", styles, max_w)
    add_image(story, "m1_packet_size.png", "Figure 1.2: Effect of samples_per_packet on effective audio throughput (speed=0).", styles, max_w)
    story.append(PageBreak())

    # Mission 2 + plots
    story.extend(parse_md_to_flowables("mission2_report.md", styles, max_w))
    add_image(story, "m2_aliasing_spectra.png", "Figure 2.1: Team 11 Silence Clip 120 Spectrum — 48 kHz vs 8 kHz (Unfiltered Alias at 1260 Hz vs Filtered).", styles, max_w, max_h=9.5 * cm)
    add_image(story, "m2_sqnr_vs_scale.png", "Figure 2.2: int8 SQNR vs Scale S on Word vs Silence Clips.", styles, max_w)
    story.append(PageBreak())

    # Mission 3 + plot
    story.extend(parse_md_to_flowables("mission3_report.md", styles, max_w))
    add_image(story, "m3_logmel_classes.png", "Figure 3.1: Team 11 Log-Mel Features (16 kHz, 40 mels) across all 6 classes.", styles, max_w)
    story.append(PageBreak())

    # Mission 4 + Data Card
    story.extend(parse_md_to_flowables("mission4_report.md", styles, max_w))
    story.append(PageBreak())
    story.extend(parse_md_to_flowables("data_card.md", styles, max_w))
    story.append(PageBreak())

    # Mission 5 + plots
    story.extend(parse_md_to_flowables("mission5_report.md", styles, max_w))
    add_image(story, "m5_diff_heatmaps.png", "Figure 5.1: Frame-by-Frame Domain Shift Heatmaps (dB) across 4 settings.", styles, max_w, max_h=8.5 * cm)
    add_image(story, "m5_classifier_accuracy.png", "Figure 5.2: Nearest-Centroid Classifier Test Accuracy (Laptop vs Board).", styles, max_w)

    doc.build(story)
    print(f"Built PDF: {PDF_PATH}")


def assemble_folder_and_zip():
    if os.path.exists(OUT_DIR):
        shutil.rmtree(OUT_DIR)
    os.makedirs(os.path.join(OUT_DIR, "doorbell_board_starter"), exist_ok=True)
    os.makedirs(os.path.join(OUT_DIR, "plots"), exist_ok=True)

    py_files = [
        "board_link.py",
        "team_audio.py",
        "mission1_pipe.py",
        "mission2_storage.py",
        "mission3_features.py",
        "mission4_accounting.py",
        "mission5_domain_shift.py",
        "live_demo_check.py",
    ]
    for fn in py_files:
        shutil.copy2(fn, os.path.join(OUT_DIR, fn))

    for fn in ("data_card.md", "commitment_memo.md", "team_11_dataset.npz"):
        shutil.copy2(fn, os.path.join(OUT_DIR, fn))

    for fn in ("doorbell_board_starter.ino", "features.h", "partitions.csv"):
        shutil.copy2(os.path.join("doorbell_board_starter", fn), os.path.join(OUT_DIR, "doorbell_board_starter", fn))

    with open(os.path.join(OUT_DIR, "doorbell_board_starter", "TOOLS_SETTINGS.txt"), "w", encoding="utf-8") as f:
        f.write(TOOLS_TXT)

    for png in (
        "m1_speed_vs_baud.png", "m1_packet_size.png",
        "m2_aliasing_spectra.png", "m2_sqnr_vs_scale.png",
        "m3_logmel_classes.png",
        "m5_diff_heatmaps.png", "m5_classifier_accuracy.png",
    ):
        if os.path.exists(png):
            shutil.copy2(png, os.path.join(OUT_DIR, "plots", png))

    build_pdf()

    zip_path = "team_11_module2.zip"
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for root, _, files in os.walk(OUT_DIR):
            for file in sorted(files):
                full = os.path.join(root, file)
                zf.write(full, arcname=full)
    print(f"Created {zip_path} ({os.path.getsize(zip_path):,} bytes)")


if __name__ == "__main__":
    assemble_folder_and_zip()
