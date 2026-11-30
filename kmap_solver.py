"""
Logic Lab Studio - 1..6 Bit Görsel Karnaugh Haritası (K-Map) Çözücü & Pre-Lab Cebirsel Adım Motoru
- 1, 2, 3, 4, 5 (2x 4x4) ve 6 bitlik (4x 4x4 Gray matrisi) Karnaugh haritalarını çizer.
- Quine-McCluskey asal bileşen gruplarını renkli yuvarlak kapsüllerle (kenar taşmalı wrap-around dahil) işaretler.
- Pre-Lab hazırlığı için Σm, ΠM, Kanonik SOP/POS, grup bazlı değişken eleme kanıtı ve De Morgan adımlarını üretir.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Set, Tuple

from PIL import Image, ImageDraw, ImageFont

from logic_engine import (
    minimize_to_pos_ast,
    minimize_to_sop_ast,
    quine_mccluskey_implicants,
)

# Canlı, birbirinden kolay ayırt edilen K-Map grup renkleri (RGBA uyumlu RGB)
GROUP_COLORS: List[Tuple[str, Tuple[int, int, int]]] = [
    ("Kırmızı", (239, 68, 68)),
    ("Mavi", (37, 99, 235)),
    ("Yeşil", (16, 185, 129)),
    ("Turuncu", (245, 158, 11)),
    ("Mor", (139, 92, 246)),
    ("Camgöbeği", (6, 182, 212)),
    ("Pembe", (236, 72, 153)),
    ("Lacivert", (79, 70, 229)),
]

GRAY_1 = ["0", "1"]
GRAY_2 = ["00", "01", "11", "10"]


def _turkish_group_label(size: int) -> str:
    suffixes = {1: "1'li", 2: "2'li", 4: "4'lü", 8: "8'li", 16: "16'lı", 32: "32'li", 64: "64'lü"}
    return suffixes.get(size, f"{size}'li")


@dataclass
class KMapGroupInfo:
    group_id: str                  # "G1", "G2", ...
    color_name: str
    rgb: Tuple[int, int, int]
    pattern: str                   # örn. "0-1-"
    size: int                      # 1, 2, 4, 8, 16, 32, 64
    covered_minterms: List[int]    # kapsanan tüm 1/X hücre indeksleri
    kept_vars: List[str]           # örn. ["A=0 -> A'", "C=1 -> C"]
    eliminated_vars: List[str]     # örn. ["B", "D"]
    term_formula: str              # örn. "A'·C"


@dataclass
class KMapResult:
    output_name: str
    input_names: List[str]
    ones: List[int]
    zeros: List[int]
    dont_cares: List[int]
    sop_formula: str
    pos_formula: str
    groups: List[KMapGroupInfo]
    prelab_text: str
    image: Image.Image
    cell_hitboxes: Dict[int, Tuple[int, int, int, int]] = field(default_factory=dict)


def _load_kmap_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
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


def _implicant_to_group_info(
    idx: int,
    pattern: str,
    var_names: Sequence[str],
    ones: Set[int],
    dcs: Set[int],
) -> KMapGroupInfo:
    cname, rgb = GROUP_COLORS[idx % len(GROUP_COLORS)]
    n = len(var_names)
    covered = []
    for m in range(1 << n):
        bits = format(m, f"0{n}b")
        if all(pc == "-" or pc == bc for pc, bc in zip(pattern, bits)):
            covered.append(m)

    kept: List[str] = []
    elim: List[str] = []
    lits: List[str] = []
    for pc, vname in zip(pattern, var_names):
        if pc == "1":
            kept.append(f"{vname}=1 ({vname})")
            lits.append(vname)
        elif pc == "0":
            kept.append(f"{vname}=0 ({vname}')")
            lits.append(f"{vname}'")
        else:
            elim.append(vname)

    term = "·".join(lits) if lits else "1"
    return KMapGroupInfo(
        group_id=f"G{idx + 1}",
        color_name=cname,
        rgb=rgb,
        pattern=pattern,
        size=len(covered),
        covered_minterms=covered,
        kept_vars=kept,
        eliminated_vars=elim,
        term_formula=term,
    )


def _partition_axes(var_names: Sequence[str]) -> Tuple[List[str], List[str], List[str], List[str], List[str]]:
    """
    Değişken sayısına (1..6) göre (submap_vars, row_vars, col_vars, row_gray, col_gray) döndürür.
    - 1 var (A): sub=[], row=[], col=[A]
    - 2 var (A,B): sub=[], row=[A], col=[B]
    - 3 var (A,B,C): sub=[], row=[A], col=[B,C]
    - 4 var (A,B,C,D): sub=[], row=[A,B], col=[C,D]
    - 5 var (A,B,C,D,E): sub=[A], row=[B,C], col=[D,E]  (2 adet 4x4 harita)
    - 6 var (A,B,C,D,E,F): sub=[A,B], row=[C,D], col=[E,F] (2x2 matriste 4 adet 4x4 harita)
    """
    v = list(var_names)
    n = len(v)
    if n == 1:
        return [], [], v, [""], GRAY_1
    if n == 2:
        return [], [v[0]], [v[1]], GRAY_1, GRAY_1
    if n == 3:
        return [], [v[0]], v[1:3], GRAY_1, GRAY_2
    if n == 4:
        return [], v[0:2], v[2:4], GRAY_2, GRAY_2
    if n == 5:
        return [v[0]], v[1:3], v[3:5], GRAY_2, GRAY_2
    return v[0:2], v[2:4], v[4:6], GRAY_2, GRAY_2


def _axis_segments(active_indices: List[int], total_len: int) -> List[Tuple[float, float, bool, bool]]:
    """
    Bir eksendeki (satır veya sütun) seçili indeksleri kesintisiz aralıklara veya kenar taşmalı
    (wrap-around: 0 ve 3 seçili) açık uçlu aralıklara dönüştürür.
    Dönüş: [(start_idx, end_idx_inclusive, open_start_edge, open_end_edge), ...]
    """
    s_set = sorted(set(active_indices))
    if not s_set:
        return []
    if len(s_set) == total_len:
        return [(0.0, float(total_len - 1), False, False)]
    # 4 uzunluklu Gray ekseninde {0, 3} kenardan taşan (wrap-around) 2'li komşuluktur!
    if total_len == 4 and s_set == [0, 3]:
        return [
            (-0.20, 0.0, True, False),
            (3.0, 3.20, False, True),
        ]
    # Kesintisiz ardışık blokları bul
    segs: List[Tuple[float, float, bool, bool]] = []
    start = s_set[0]
    prev = s_set[0]
    for x in s_set[1:]:
        if x == prev + 1:
            prev = x
        else:
            segs.append((float(start), float(prev), False, False))
            start = prev = x
    segs.append((float(start), float(prev), False, False))
    return segs


def _draw_loop_segment(
    loop_overlay: Image.Image,
    base_draw: ImageDraw.ImageDraw,
    used_badges: List[Tuple[float, float, float, float]],
    grid_x0: float,
    grid_y0: float,
    cell_w: float,
    cell_h: float,
    r_seg: Tuple[float, float, bool, bool],
    c_seg: Tuple[float, float, bool, bool],
    rgb: Tuple[int, int, int],
    inset: float,
    s: int,
    badge_text: str,
    draw_badge: bool,
    font_badge,
) -> None:
    """Tek bir K-Map grup halkasını (normal yuvarlak kapsül veya wrap-around açık kemer) çizer."""
    r0, r1, open_top, open_bot = r_seg
    c0, c1, open_left, open_right = c_seg

    x0 = grid_x0 + c0 * cell_w + (0 if open_left else inset)
    x1 = grid_x0 + (c1 + 1.0) * cell_w - (0 if open_right else inset)
    y0 = grid_y0 + r0 * cell_h + (0 if open_top else inset)
    y1 = grid_y0 + (r1 + 1.0) * cell_h - (0 if open_bot else inset)

    rad = min(18 * s, (x1 - x0) * 0.36, (y1 - y0) * 0.36)
    rad = max(5 * s, rad)
    lw = max(2, int(2.8 * s))

    # Her halka parçasını kendi izole katmanında çizip açık kenarı jilet gibi düz kes
    # (açık uçları rad+lw kadar dışarı uzatıp tam sınırda kırparak köşe çapaklarını %100 önleriz!)
    ext = int(rad + lw * 3) + 4
    pad = lw * 3 + 4
    ix0 = max(0, int(x0 - pad))
    iy0 = max(0, int(y0 - pad))
    ix1 = min(loop_overlay.width, int(x1 + pad))
    iy1 = min(loop_overlay.height, int(y1 + pad))
    if ix1 > ix0 and iy1 > iy0:
        seg_layer = Image.new("RGBA", (ix1 - ix0, iy1 - iy0), (0, 0, 0, 0))
        s_draw = ImageDraw.Draw(seg_layer)
        lx0 = (x0 - ix0) - (ext if open_left else 0)
        lx1 = (x1 - ix0) + (ext if open_right else 0)
        ly0 = (y0 - iy0) - (ext if open_top else 0)
        ly1 = (y1 - iy0) + (ext if open_bot else 0)

        s_draw.rounded_rectangle(
            [lx0, ly0, lx1, ly1],
            radius=rad,
            fill=(rgb[0], rgb[1], rgb[2], 28),
            outline=(rgb[0], rgb[1], rgb[2], 235),
            width=lw,
        )

        # Açık taşma kenarlarını tam x0/x1/y0/y1 hizasından düz kes (Morris Mano ders kitabı stili!)
        if open_left:
            s_draw.rectangle([0, 0, int(x0 - ix0), iy1 - iy0], fill=(0, 0, 0, 0))
        if open_right:
            s_draw.rectangle([int(x1 - ix0), 0, ix1 - ix0, iy1 - iy0], fill=(0, 0, 0, 0))
        if open_top:
            s_draw.rectangle([0, 0, ix1 - ix0, int(y0 - iy0)], fill=(0, 0, 0, 0))
        if open_bot:
            s_draw.rectangle([0, int(y1 - iy0), ix1 - ix0, iy1 - iy0], fill=(0, 0, 0, 0))

        loop_overlay.alpha_composite(seg_layer, dest=(ix0, iy0))

    if draw_badge and badge_text:
        bw = (len(badge_text) * 6.5 + 7) * s
        bh = 12.5 * s
        # Rozeti halkanın sol-üst çizgisi üzerine oturt (merkezdeki 0/1/X rakamına asla değmez!)
        bx = max(grid_x0 + 2 * s, x0 + 1 * s)
        by = max(grid_y0 + 1.5 * s, y0 - 5.5 * s)
        for _ in range(6):
            collision = any(
                not (bx + bw + 2 * s < ux0 or bx > ux1 + 2 * s or by + bh + 2 * s < uy0 or by > uy1 + 2 * s)
                for ux0, uy0, ux1, uy1 in used_badges
            )
            if not collision:
                break
            bx += bw + 3 * s
        used_badges.append((bx, by, bx + bw, by + bh))
        base_draw.rounded_rectangle(
            [bx, by, bx + bw, by + bh],
            radius=3.5 * s,
            fill=rgb,
            outline=(255, 255, 255, 245),
            width=max(1, s),
        )
        base_draw.text((bx + 3.5 * s, by + 0.2 * s), badge_text, fill=(255, 255, 255), font=font_badge)


def build_prelab_derivation(
    output_name: str,
    var_names: Sequence[str],
    ones: Set[int],
    zeros: Set[int],
    dont_cares: Set[int],
    groups: Sequence[KMapGroupInfo],
    sop_str: str,
    pos_str: str,
) -> str:
    """Pre-Lab raporuna doğrudan yazılabilecek eksiksiz cebirsel çözüm adımlarını üretir."""
    n = len(var_names)
    vars_sig = ", ".join(var_names)
    ones_sorted = sorted(ones)
    zeros_sorted = sorted(zeros)
    dcs_sorted = sorted(dont_cares)

    lines: List[str] = []
    lines.append("========================================================================")
    lines.append(f"   PRE-LAB KARNAUGH HARİTASI & BOOLEAN ÇÖZÜM ADIMLARI — Çıkış: {output_name}({vars_sig})")
    lines.append("========================================================================")

    # 1. Minterm ve Maxterm Notasyonu
    m_part = f"Σm({', '.join(map(str, ones_sorted))})" if ones_sorted else "0"
    d_part = f" + Σd({', '.join(map(str, dcs_sorted))})" if dcs_sorted else ""
    lines.append(f"1) Minterm Gösterimi (SOP Tabanı) : {output_name}({vars_sig}) = {m_part}{d_part}")

    big_m_part = f"ΠM({', '.join(map(str, zeros_sorted))})" if zeros_sorted else "1"
    big_d_part = f" · ΠD({', '.join(map(str, dcs_sorted))})" if dcs_sorted else ""
    lines.append(f"2) Maxterm Gösterimi (POS Tabanı) : {output_name}({vars_sig}) = {big_m_part}{big_d_part}")

    # 2. Kanonik SOP (ilk 12 minterm açık gösterilir, çok uzunsa özetlenir)
    if ones_sorted:
        canon_terms = []
        for m in ones_sorted[:12]:
            bits = format(m, f"0{n}b")
            canon_terms.append("".join(v if b == "1" else f"{v}'" for v, b in zip(var_names, bits)))
        suffix = f" + ... (+{len(ones_sorted) - 12} terim)" if len(ones_sorted) > 12 else ""
        lines.append(f"3) Kanonik (Açık) SOP İfadesi     : {output_name} = {' + '.join(canon_terms)}{suffix}")
    lines.append("")

    # 3. K-Map Gruplama ve Değişken Eleme Kanıtı
    lines.append("4) KARNAUGH HARİTASI GRUPLAMALARI (Değişken Eleme Adımları):")
    if not groups:
        lines.append(f"   • Haritada hiç '1' hücresi bulunmadığı için {output_name} = 0 (Sabit Lojik 0).")
    elif len(groups) == 1 and groups[0].term_formula == "1":
        lines.append(f"   • Tüm hücreler ({1 << n}'li tam grup) kapsandığı için tüm değişkenler elenir → {output_name} = 1.")
    else:
        for g in groups:
            m_list_str = ", ".join(f"m{m}({format(m, f'0{n}b')})" for m in g.covered_minterms[:8])
            if len(g.covered_minterms) > 8:
                m_list_str += f", ... (toplam {len(g.covered_minterms)} hücre)"
            lines.append(f"   ● {g.group_id} [{g.color_name} Halka — {_turkish_group_label(g.size)} Grup]:")
            lines.append(f"       - Kapsanan Hücreler  : {m_list_str}")
            lines.append(f"       - Sabit Kalanlar     : {', '.join(g.kept_vars) if g.kept_vars else 'Yok'}")
            lines.append(
                f"       - Elenen Değişkenler : {', '.join(g.eliminated_vars) if g.eliminated_vars else 'Yok (1 hücrelik tekil grup)'}"
            )
            lines.append(f"       - Grup Çarpım Terimi : {g.term_formula}")
    lines.append("")

    # 4. Sonuç Denklemleri + NAND / NOR De Morgan Dönüşümü (Pre-Lab Sık Sorulan Soru!)
    lines.append("5) ELDE EDİLEN EN SADE DENKLEMLER:")
    lines.append(f"   ★ En Sade SOP (Çarpımlar Toplamı) : {output_name} = {sop_str}")
    lines.append(f"   ★ En Sade POS (Toplamlar Çarpımı) : {output_name} = {pos_str}")

    if len(groups) >= 1 and sop_str not in ("0", "1"):
        nand_terms = " · ".join(f"({g.term_formula})'" for g in groups)
        lines.append(f"   ★ Sadece NAND İle (De Morgan)     : {output_name} = ( {nand_terms} )'")

    # 5. Maliyet Karşılaştırması
    canon_lits = len(ones_sorted) * n
    min_lits = sum(len(g.kept_vars) for g in groups)
    saved_pct = int(round((1.0 - min_lits / max(1, canon_lits)) * 100)) if canon_lits > 0 else 0
    lines.append("")
    lines.append(
        f"6) PRE-LAB MALİYET ÖZETİ: Kanonik {canon_lits} literal → Sadeleştirilmiş {min_lits} literal "
        f"({len(groups)} grup, %{max(0, saved_pct)} sadeleşme)."
    )
    return "\n".join(lines)


def solve_and_render_kmap(
    input_names: Sequence[str],
    output_name: str,
    col_values: Sequence[str],
    output_scale: float = 1.0,
) -> KMapResult:
    """
    1..6 bitlik doğruluk tablosu sütununu çözer, grupları renkli halkalar içine alan
    yüksek çözünürlüklü Karnaugh Haritası görseli ve Pre-Lab çözüm metnini döndürür.
    output_scale > 1.0 (örn. 2.5 veya 3.0) verildiğinde PDF/PNG baskı için 300+ DPI üretir.
    """
    in_list = list(input_names)
    n = len(in_list)
    num_rows = 1 << n

    ones = {r for r in range(min(num_rows, len(col_values))) if str(col_values[r]).upper() == "1"}
    dcs = {r for r in range(min(num_rows, len(col_values))) if str(col_values[r]).upper() == "X"}
    zeros = set(range(num_rows)) - ones - dcs

    imps = quine_mccluskey_implicants(ones, dcs, n)
    groups = [_implicant_to_group_info(i, imp, in_list, ones, dcs) for i, imp in enumerate(imps)]

    sop_str = minimize_to_sop_ast(ones, dcs, in_list).to_formula()
    pos_str = minimize_to_pos_ast(ones, dcs, in_list).to_formula()
    prelab_txt = build_prelab_derivation(output_name, in_list, ones, zeros, dcs, groups, sop_str, pos_str)

    # --- Görsel Çizim (Süper-Örnekleme ile Pürüzsüz Halkalar & 300+ DPI Baskı Kalitesi) ---
    s = 4 if output_scale >= 2.0 else 2
    sub_vars, row_vars, col_vars, row_gray, col_gray = _partition_axes(in_list)
    n_sub = 1 << len(sub_vars)
    sub_cols = 2 if n_sub >= 2 else 1
    sub_rows = 2 if n_sub == 4 else 1
    sub_gray_2x2 = ["00", "01", "11", "10"]  # 6 bitte alt haritalar da Gray komşuluklu dizilir!

    cell_w_l = 68 if n <= 4 else 58
    cell_h_l = 60 if n <= 4 else 52
    grid_w_l = len(col_gray) * cell_w_l
    grid_h_l = len(row_gray) * cell_h_l

    sub_pad_x = 112
    sub_pad_y = 84
    top_header_h = 68
    legend_rows = max(1, (len(groups) + 1) // 2)
    legend_h = 74 + legend_rows * 24

    logical_w = max(760, sub_cols * grid_w_l + (sub_cols + 1) * sub_pad_x + 40)
    logical_h = top_header_h + sub_rows * grid_h_l + (sub_rows + 1) * sub_pad_y + legend_h

    W, H = logical_w * s, logical_h * s
    base = Image.new("RGBA", (W, H), (248, 250, 252, 255))
    loop_overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    badge_overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))

    draw = ImageDraw.Draw(base)
    ov_draw = ImageDraw.Draw(loop_overlay)
    bd_draw = ImageDraw.Draw(badge_overlay)

    f_title = _load_kmap_font(15 * s, bold=True)
    f_sub = _load_kmap_font(11 * s, bold=True)
    f_hdr = _load_kmap_font(11 * s, bold=True)
    f_cell = _load_kmap_font(16 * s, bold=True)
    f_idx = _load_kmap_font(8 * s, bold=False)
    f_badge = _load_kmap_font(8 * s, bold=True)

    # Üst Başlık Bandı
    draw.rectangle([0, 0, W, top_header_h * s], fill=(15, 23, 42))
    vars_joined = ", ".join(in_list)
    draw.text(
        (22 * s, 12 * s),
        f"Karnaugh Haritası ({n}-Bit)  —  {output_name}({vars_joined})",
        fill=(248, 250, 252),
        font=f_title,
    )
    eq_banner = f"En Sade SOP:  {output_name} = {sop_str}"
    if len(eq_banner) > 82:
        eq_banner = eq_banner[:79] + "..."
    draw.text((22 * s, 39 * s), eq_banner, fill=(56, 189, 248), font=f_sub)

    cell_hitboxes: Dict[int, Tuple[int, int, int, int]] = {}
    submap_origins: Dict[str, Tuple[float, float]] = {}

    total_block_w = sub_cols * grid_w_l + (sub_cols - 1) * sub_pad_x
    start_x_l = (logical_w - total_block_w) // 2

    for sm_i in range(n_sub):
        sr_i = sm_i // sub_cols
        sc_i = sm_i % sub_cols
        if len(sub_vars) == 0:
            sm_bits = ""
            sm_title = ""
        elif len(sub_vars) == 1:
            sm_bits = str(sm_i)
            sm_title = f"{sub_vars[0]} = {sm_bits}"
        else:
            # 2x2 Gray sırası: üst satır (00, 01), alt satır (10, 11 yerine Gray: 11, 10 -> sol-alt 10, sağ-alt 11?
            # Görsel komşuluk için: Üst-Sol=00, Üst-Sağ=01, Alt-Sol=10, Alt-Sağ=11!
            # Dikkat: 00 ile 01 yatay komşu (B değişir), 00 ile 10 dikey komşu (A değişir),
            # 01 ile 11 dikey komşu (A değişir), 10 ile 11 yatay komşu (B değişir)! %100 komşu!)
            sm_bits = f"{sr_i}{sc_i}"
            sm_title = f"{sub_vars[0]}{sub_vars[1]} = {sm_bits}"

        gx0_l = start_x_l + sc_i * (grid_w_l + sub_pad_x)
        gy0_l = top_header_h + 56 + sr_i * (grid_h_l + sub_pad_y)
        gx0, gy0 = gx0_l * s, gy0_l * s
        cw, ch = cell_w_l * s, cell_h_l * s
        submap_origins[sm_bits] = (gx0, gy0)

        # Alt harita başlığı (5 ve 6 bitte)
        if sm_title:
            draw.rounded_rectangle(
                [gx0, gy0 - 48 * s, gx0 + 104 * s, gy0 - 28 * s],
                radius=5 * s,
                fill=(30, 41, 59),
            )
            draw.text((gx0 + 10 * s, gy0 - 46 * s), sm_title, fill=(255, 255, 255), font=f_hdr)

        # Sol-üst köşe diyagonal değişken etiketi (örn. AB \ CD)
        axis_lbl = ("".join(row_vars) + " \\ " + "".join(col_vars)) if row_vars else "".join(col_vars)
        draw.line([(gx0 - 38 * s, gy0 - 25 * s), (gx0, gy0)], fill=(100, 116, 139), width=max(1, int(1.6 * s)))
        draw.text((gx0 - 54 * s, gy0 - 23 * s), axis_lbl, fill=(30, 41, 59), font=f_hdr)

        # Sütun Gray kod başlıkları (kenar taşma yaylarının üstünde net okunur)
        for c_i, c_code in enumerate(col_gray):
            cx = gx0 + (c_i + 0.5) * cw
            draw.text((cx - len(c_code) * 4 * s, gy0 - 24 * s), c_code, fill=(15, 23, 42), font=f_hdr)

        # Satır Gray kod başlıkları
        for r_i, r_code in enumerate(row_gray):
            if r_code:
                ry = gy0 + (r_i + 0.5) * ch
                draw.text((gx0 - (len(r_code) * 8 + 16) * s, ry - 8 * s), r_code, fill=(15, 23, 42), font=f_hdr)

        # Hücreleri Çiz
        for r_i, r_code in enumerate(row_gray):
            for c_i, c_code in enumerate(col_gray):
                bit_str = sm_bits + r_code + c_code
                m_idx = int(bit_str, 2)
                val_str = str(col_values[m_idx]).upper() if m_idx < len(col_values) else "0"

                cx0 = gx0 + c_i * cw
                cy0 = gy0 + r_i * ch
                cx1 = cx0 + cw
                cy1 = cy0 + ch

                cell_bg = (255, 255, 255) if val_str == "0" else ((240, 253, 244) if val_str == "1" else (254, 252, 232))
                draw.rectangle([cx0, cy0, cx1, cy1], fill=cell_bg, outline=(148, 163, 184), width=max(1, int(1.6 * s)))

                # Sağ alt köşede küçük minterm numarası (m0..m63)
                draw.text((cx1 - (18 if m_idx >= 10 else 12) * s, cy1 - 13 * s), f"m{m_idx}", fill=(148, 163, 184), font=f_idx)

                # Merkezde 0 / 1 / X değeri
                v_col = (15, 23, 42) if val_str == "1" else ((217, 119, 6) if val_str == "X" else (148, 163, 184))
                draw.text(
                    (cx0 + cw * 0.41, cy0 + ch * 0.29),
                    val_str,
                    fill=v_col,
                    font=f_cell,
                )

                cell_hitboxes[m_idx] = (int(cx0 // s), int(cy0 // s), int(cx1 // s), int(cy1 // s))

        # Dış kalın çerçeve
        draw.rectangle([gx0, gy0, gx0 + grid_w_l * s, gy0 + grid_h_l * s], outline=(30, 41, 59), width=max(2, int(2.4 * s)))

    # --- Renkli Yuvarlak Grup Halkalarını Çiz ---
    cw, ch = cell_w_l * s, cell_h_l * s
    n_sub_bits = len(sub_vars)
    n_row_bits = len(row_vars)
    used_badges: List[Tuple[float, float, float, float]] = []

    for g_idx, grp in enumerate(groups):
        pat = grp.pattern
        sub_pat = pat[:n_sub_bits]
        row_pat = pat[n_sub_bits : n_sub_bits + n_row_bits]
        col_pat = pat[n_sub_bits + n_row_bits :]

        # Üst üste binen halkaların kenarlarının net seçilmesi için kademeli iç boşluk (inset)
        inset = (5.0 + (g_idx % 4) * 3.2) * s
        badge_drawn = False

        for sm_bits, (gx0, gy0) in submap_origins.items():
            if any(sp != "-" and sp != sb for sp, sb in zip(sub_pat, sm_bits)):
                continue

            act_rows = [
                ri for ri, rc in enumerate(row_gray)
                if all(rp == "-" or rp == rb for rp, rb in zip(row_pat, rc))
            ]
            act_cols = [
                ci for ci, cc in enumerate(col_gray)
                if all(cp == "-" or cp == cb for cp, cb in zip(col_pat, cc))
            ]

            r_segs = _axis_segments(act_rows, len(row_gray))
            c_segs = _axis_segments(act_cols, len(col_gray))

            for r_s in r_segs:
                for c_s in c_segs:
                    _draw_loop_segment(
                        loop_overlay,
                        bd_draw,
                        used_badges,
                        gx0,
                        gy0,
                        cw,
                        ch,
                        r_s,
                        c_s,
                        grp.rgb,
                        inset,
                        s,
                        grp.group_id,
                        not badge_drawn,
                        f_badge,
                    )
                    badge_drawn = True

    merged = Image.alpha_composite(base, loop_overlay)
    merged = Image.alpha_composite(merged, badge_overlay)
    m_draw = ImageDraw.Draw(merged)

    # --- Alt Grup Lejantı & Boolean Terim Özeti ---
    leg_y0 = (logical_h - legend_h + 10) * s
    m_draw.line([(20 * s, leg_y0 - 6 * s), (W - 20 * s, leg_y0 - 6 * s)], fill=(203, 213, 225), width=s)

    m_part_short = f"Σm({','.join(map(str, sorted(ones)[:14]))}{'...' if len(ones) > 14 else ''})" if ones else "0"
    if dcs:
        m_part_short += f" + d({','.join(map(str, sorted(dcs)[:8]))})"
    m_draw.text((22 * s, leg_y0), f"Minterm: {m_part_short}    |    En Sade POS: {output_name} = {pos_str[:52]}", fill=(51, 65, 85), font=f_hdr)

    if not groups:
        m_draw.text((22 * s, leg_y0 + 26 * s), "Grup yok (Çıkış sabit 0).", fill=(100, 116, 139), font=f_hdr)
    else:
        col_w_leg = (W - 44 * s) // 2
        for idx, grp in enumerate(groups):
            r_l, c_l = divmod(idx, 2)
            lx = 22 * s + c_l * col_w_leg
            ly = leg_y0 + (26 + r_l * 22) * s
            m_draw.rounded_rectangle([lx, ly, lx + 30 * s, ly + 16 * s], radius=4 * s, fill=grp.rgb)
            m_draw.text((lx + 5 * s, ly + 1 * s), grp.group_id, fill=(255, 255, 255), font=f_badge)
            elim_txt = f" [elenen: {','.join(grp.eliminated_vars)}]" if grp.eliminated_vars else ""
            desc = f"{_turkish_group_label(grp.size)} Grup → {grp.term_formula}{elim_txt}"
            m_draw.text((lx + 36 * s, ly), desc, fill=(15, 23, 42), font=f_hdr)

    out_w = max(1, int(round(logical_w * output_scale)))
    out_h = max(1, int(round(logical_h * output_scale)))
    if (out_w, out_h) == (W, H):
        final_img = merged.convert("RGB")
    else:
        final_img = merged.convert("RGB").resize((out_w, out_h), Image.Resampling.LANCZOS)
    if output_scale != 1.0:
        cell_hitboxes = {
            k: (
                int(round(v[0] * output_scale)),
                int(round(v[1] * output_scale)),
                int(round(v[2] * output_scale)),
                int(round(v[3] * output_scale)),
            )
            for k, v in cell_hitboxes.items()
        }
    return KMapResult(
        output_name=output_name,
        input_names=in_list,
        ones=sorted(ones),
        zeros=sorted(zeros),
        dont_cares=sorted(dcs),
        sop_formula=sop_str,
        pos_formula=pos_str,
        groups=groups,
        prelab_text=prelab_txt,
        image=final_img,
        cell_hitboxes=cell_hitboxes,
    )
