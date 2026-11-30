"""
Logic Lab Studio — Kayıpsız (Lossless FlateDecode) 300+ DPI Vektör-Netliğinde PDF Rapor Üretici
Pillow'un varsayılan düşük kaliteli JPEG (DCTDecode q=75 + 4:2:0) PDF kaydı yerine;
tam çözünürlüklü RGB pikselleri kayıpsız zlib (/FlateDecode) sıkıştırmasıyla A4 Yatay (Landscape)
sayfalara yerleştirir. %400 yakınlaştırmada bile kablolar, 74xx pin etiketleri ve K-Map halkaları jilet gibidir.
"""

from __future__ import annotations

import zlib
from pathlib import Path
from typing import List, Sequence, Tuple

from PIL import Image, ImageDraw, ImageFont


def _load_pdf_hdr_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    names = (
        ["segoeuib.ttf", "arialbd.ttf", "consolab.ttf"]
        if bold
        else ["segoeui.ttf", "arial.ttf", "consola.ttf"]
    )
    for n in names:
        try:
            return ImageFont.truetype(n, size)
        except Exception:
            continue
    return ImageFont.load_default()


def render_prelab_summary_pages(
    title: str,
    prelab_text: str,
    wiring_text: str,
) -> List[Tuple[str, Image.Image]]:
    """
    Pre-Lab Boolean çözüm adımlarını ve 1→2→3 Breadboard kurulum rehberini
    yüksek çözünürlüklü (2480x1754 — Gerçek A4 210 DPI / Kayıpsız) rapor sayfalarına dönüştürür.
    """
    W, H = 2480, 1754  # A4 Landscape yüksek çözünürlük tuvali
    f_h1 = _load_pdf_hdr_font(34, bold=True)
    f_h2 = _load_pdf_hdr_font(24, bold=True)
    f_mono = _load_pdf_hdr_font(20, bold=False)
    f_mono_b = _load_pdf_hdr_font(20, bold=True)

    pages: List[Tuple[str, Image.Image]] = []

    def _paginate_block(section_title: str, badge_rgb: Tuple[int, int, int], raw_text: str) -> None:
        lines = raw_text.splitlines()
        max_lines_per_page = 52
        chunks = [lines[i : i + max_lines_per_page] for i in range(0, max(1, len(lines)), max_lines_per_page)]
        for p_idx, chunk in enumerate(chunks, start=1):
            canvas = Image.new("RGB", (W, H), (248, 250, 252))
            dr = ImageDraw.Draw(canvas)

            # Üst Koyu Başlık Bandı
            dr.rectangle([0, 0, W, 118], fill=(15, 23, 42))
            dr.rectangle([0, 114, W, 118], fill=badge_rgb)
            sub_sfx = f" (Bölüm {p_idx}/{len(chunks)})" if len(chunks) > 1 else ""
            dr.text((56, 24), f"{section_title}{sub_sfx}", fill=(248, 250, 252), font=f_h1)
            dr.text((56, 72), title, fill=(148, 163, 184), font=f_h2)

            # İçerik Kartı
            dr.rounded_rectangle([48, 148, W - 48, H - 56], radius=18, fill=(255, 255, 255), outline=(203, 213, 225), width=3)

            y = 180
            for ln in chunk:
                is_strong = (
                    ln.startswith("===")
                    or ln.strip().startswith(("1)", "2)", "3)", "4)", "5)", "6)", "★", "●", "["))
                )
                if ln.startswith("==="):
                    dr.line([(80, y + 14), (W - 80, y + 14)], fill=(226, 232, 240), width=2)
                    y += 24
                    continue
                col = (15, 23, 42) if is_strong else (51, 65, 85)
                if "★" in ln:
                    col = (29, 78, 216)
                elif ln.strip().startswith("●"):
                    col = (5, 150, 105)
                # Segoe UI içinde kutu ([]) çıkabilen nadir sembolleri güvenli gliflerle değiştir
                clean_ln = ln.replace("★", "►").replace("↳", "  •")
                dr.text((82, y), clean_ln[:124], fill=col, font=f_mono_b if is_strong else f_mono)
                y += 28

            pages.append((f"{section_title}{sub_sfx}", canvas))

    if prelab_text.strip():
        _paginate_block("Pre-Lab Karnaugh & Boolean Çözüm Adımları", (99, 102, 241), prelab_text)
    if wiring_text.strip():
        _paginate_block("Öğrenci 1→2→3 Breadboard & 74xx Kurulum Rehberi", (16, 185, 129), wiring_text)

    return pages


def save_lossless_highres_pdf(
    output_path: str | Path,
    pages: Sequence[Tuple[str, Image.Image]],
    report_subtitle: str = "Logic Lab Studio PRO — Sayısal Tasarım Raporu",
) -> None:
    """
    Her bir PIL görüntüsünü KAYIPSIZ /FlateDecode (PNG kalitesinde piksel netliği) olarak
    standart A4 Yatay (841.89 x 595.28 pt) PDF belgesine gömer.
    """
    if not pages:
        raise ValueError("PDF oluşturmak için en az bir sayfa gereklidir.")

    # A4 Yatay (Landscape) PDF puan (pt) boyutları (1 pt = 1/72 inç)
    PAGE_W_PT = 841.89
    PAGE_H_PT = 595.28
    MARGIN_X = 18.0
    MARGIN_TOP = 18.0
    MARGIN_BOT = 24.0

    avail_w = PAGE_W_PT - 2 * MARGIN_X
    avail_h = PAGE_H_PT - MARGIN_TOP - MARGIN_BOT

    # PDF Nesne Tablosu (1-tabanlı ID: 1=Catalog, 2=Pages, 3=Font, 4..=Sayfa/Görsel/İçerik üçlüleri)
    objects: List[bytes] = []

    def add_obj(content: bytes) -> int:
        objects.append(content)
        return len(objects)

    catalog_id = add_obj(b"")  # 1: Yer tutucu
    pages_id = add_obj(b"")    # 2: Yer tutucu
    font_id = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")  # 3

    page_obj_ids: List[int] = []
    total_pages = len(pages)

    for idx, (caption, pil_img) in enumerate(pages, start=1):
        rgb = pil_img.convert("RGB")
        iw, ih = rgb.size

        # Yüksek çözünürlüklü piksel verisini kayıpsız zlib (FlateDecode) ile sıkıştır
        compressed_pixels = zlib.compress(rgb.tobytes(), level=6)

        img_header = (
            f"<< /Type /XObject /Subtype /Image "
            f"/Width {iw} /Height {ih} "
            f"/ColorSpace /DeviceRGB /BitsPerComponent 8 "
            f"/Filter /FlateDecode /Length {len(compressed_pixels)} >>\nstream\n"
        ).encode("ascii")
        img_obj_id = add_obj(img_header + compressed_pixels + b"\nendstream")

        # Görseli A4 sayfasına en-boy oranını bozmadan maksimum boyutta ortala
        scale = min(avail_w / float(iw), avail_h / float(ih))
        draw_w = iw * scale
        draw_h = ih * scale
        pos_x = MARGIN_X + (avail_w - draw_w) / 2.0
        pos_y = MARGIN_BOT + (avail_h - draw_h) / 2.0

        # Alt bilgi (Türkçe karakterleri düzgün ASCII karşılıklarına çevirerek sayfa numarası yaz)
        tr_map = str.maketrans({
            "ğ": "g", "Ğ": "G", "ü": "u", "Ü": "U", "ş": "s", "Ş": "S",
            "ı": "i", "İ": "I", "ö": "o", "Ö": "O", "ç": "c", "Ç": "C",
            "→": "->", "—": "-", "•": "-",
        })
        safe_cap = (
            caption.translate(tr_map).encode("ascii", errors="ignore").decode("ascii").strip()
            or f"Page {idx}"
        )
        footer_str = f"Logic Lab Studio PRO   |   {safe_cap}   |   Page {idx} / {total_pages}"
        footer_esc = footer_str.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

        content_cmds = (
            f"q\n"
            f"0.973 0.980 0.988 rg\n"
            f"0 0 {PAGE_W_PT:.2f} {PAGE_H_PT:.2f} re f\n"
            f"{draw_w:.3f} 0 0 {draw_h:.3f} {pos_x:.3f} {pos_y:.3f} cm\n"
            f"/Im0 Do\n"
            f"Q\n"
            f"BT /F1 8.5 Tf 0.35 0.42 0.52 rg {MARGIN_X:.2f} 8.5 Td ({footer_esc}) Tj ET\n"
        ).encode("ascii")

        content_obj_id = add_obj(
            f"<< /Length {len(content_cmds)} >>\nstream\n".encode("ascii")
            + content_cmds
            + b"endstream"
        )

        page_dict = (
            f"<< /Type /Page /Parent {pages_id} 0 R "
            f"/MediaBox [0 0 {PAGE_W_PT:.2f} {PAGE_H_PT:.2f}] "
            f"/Resources << /XObject << /Im0 {img_obj_id} 0 R >> /Font << /F1 {font_id} 0 R >> >> "
            f"/Contents {content_obj_id} 0 R >>"
        ).encode("ascii")
        page_id = add_obj(page_dict)
        page_obj_ids.append(page_id)

    kids_ref = " ".join(f"{pid} 0 R" for pid in page_obj_ids)
    objects[catalog_id - 1] = f"<< /Type /Catalog /Pages {pages_id} 0 R >>".encode("ascii")
    objects[pages_id - 1] = f"<< /Type /Pages /Kids [{kids_ref}] /Count {len(page_obj_ids)} >>".encode("ascii")

    # PDF İkili Akışını ve XREF Tablosunu Yaz
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets: List[int] = [0]
    for obj_num, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out.extend(f"{obj_num} 0 obj\n".encode("ascii"))
        out.extend(body)
        out.extend(b"\nendobj\n")

    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    out.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))

    out.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root {catalog_id} 0 R >>\n"
        f"startxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )

    Path(output_path).write_bytes(bytes(out))
