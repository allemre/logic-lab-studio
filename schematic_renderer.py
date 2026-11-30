"""
Logic Lab Studio - Gerçek SimulIDE 1.1.0 Öğrenci Devre Çizici (4x Supersampled Anti-Aliased PIL) & .sim1 Üretici
• Orijinal SimulIDE sarı/krem kareli kağıt arka planı (#fbfae2)
• Uzun dikey veriyolu şeritleri YOK — doğrudan nokta düğümlü (●) öğrenci işi bağlantılar
• Sol tarafta ortak +5V turuncu kaynak + GND bağlantılı SPDT Anahtar veya Push Button (+ 1 kΩ Pull-Down + GND)
• Kapıların üzerinde sade SimulIDE laciverti sıra numaraları (1, 2, 3, 4...)
• Beyaz IEC 330 Ω dirençler + siyah çerçeveli diyot-sembollü SimulIDE LED'leri + ortak sağ Toprak (GND)
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set, Tuple

from PIL import Image, ImageDraw, ImageFont

from logic_engine import GateInstance, SynthesizedCircuit


LED_PALETTES: Dict[str, Tuple[Tuple[int, int, int], Tuple[int, int, int], Tuple[int, int, int]]] = {
    # (on_core_rgb, on_glow_rgb, off_inner_rgb) — SimulIDE siyah çerçeveli LED renkleri
    "Sarı": ((250, 215, 28), (255, 232, 96), (98, 94, 34)),
    "Kırmızı": ((248, 58, 58), (255, 102, 102), (96, 34, 34)),
    "Yeşil": ((42, 228, 96), (92, 245, 135), (34, 88, 46)),
    "Mavi": ((62, 158, 255), (112, 190, 255), (34, 62, 102)),
}

# Orijinal SimulIDE 1.1.0 Şema Renk Sabitleri
SIM_BG_CREAM = (251, 250, 226, 255)      # Sarımsı SimulIDE kağıt zemini
SIM_GRID_MINOR = (236, 234, 206)         # İnce kare ızgara
SIM_GRID_MAJOR = (220, 217, 182)         # Ana 4'lü kare ızgara
SIM_WIRE_DARK = (32, 38, 44)             # Klasik koyu SimulIDE kablo rengi
SIM_COMP_BLACK = (15, 18, 22)            # Kapı / direnç / GND siyah dış çizgi
SIM_LABEL_BLUE = (28, 32, 138)           # SimulIDE kapı numarası ve isim laciverti (1, 2, 3, A, B, Q)
SIM_VAL_RED = (142, 36, 24)              # SimulIDE direnç değeri bordo-kırmızısı (330 Ω, 1 kΩ)


@dataclass
class RenderOptions:
    input_component: str = "switch"         # Varsayılan: "switch" | "push_button"
    input_modes: Dict[str, str] = field(default_factory=dict)  # Giriş bazlı seçim: {"A": "switch", "B": "push_button", ...}
    led_color: str = "Sarı"                 # Sarı | Kırmızı | Yeşil | Mavi
    animate_wires: bool = False             # False: Klasik siyah SimulIDE kabloları, True: 5V Kırmızı / 0V Mavi
    show_simulide_chrome: bool = False      # Üst/sol SimulIDE pencere çerçevesi (varsayılan kapalı: saf şema)
    show_state_banner: bool = False         # Alt koyu durum şeridi (varsayılan kapalı: saf öğrenci şeması)
    resistor_ohms: str = "330 Ω"
    circuit_title: str = "logic_lab_circuit.sim1"

    def mode_for(self, var_name: str) -> str:
        m = self.input_modes.get(var_name)
        if m in ("switch", "push_button"):
            return m
        return self.input_component


@dataclass
class RenderResult:
    image: Image.Image
    switch_hitboxes: Dict[str, Tuple[int, int, int, int]] = field(default_factory=dict)


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        ["segoeuib.ttf", "arialbd.ttf", "consolab.ttf"]
        if bold
        else ["segoeui.ttf", "arial.ttf", "consola.ttf"]
    )
    for name in candidates:
        try:
            return ImageFont.truetype(name, size)
        except Exception:
            continue
    return ImageFont.load_default()


def _wire_color(val: int, animate: bool) -> Tuple[int, int, int]:
    if not animate:
        return SIM_WIRE_DARK
    return (214, 40, 40) if val == 1 else (37, 99, 235)


def _draw_dot(draw: ImageDraw.ImageDraw, x: float, y: float, s: int, col: Tuple[int, int, int] = SIM_COMP_BLACK) -> None:
    """SimulIDE bağlantı düğümü noktası (●)."""
    r = 3.1 * s
    draw.ellipse([x - r, y - r, x + r, y + r], fill=col)


def _draw_pin_pad(draw: ImageDraw.ImageDraw, x1: float, y1: float, x2: float, y2: float, s: int) -> None:
    """SimulIDE elemanlarının uçlarındaki kalın siyah bacak çıkıntısı."""
    draw.line([(x1, y1), (x2, y2)], fill=SIM_COMP_BLACK, width=max(3, int(3.4 * s)))


def _draw_ground(draw: ImageDraw.ImageDraw, cx: float, top_y: float, s: int) -> None:
    """SimulIDE kalın siyah 3 çizgili Toprak (GND) sembolü."""
    lw_stem = max(2, int(2.4 * s))
    lw_bar = max(3, int(3.4 * s))
    draw.line([(cx, top_y), (cx, top_y + 11 * s)], fill=SIM_COMP_BLACK, width=lw_stem)
    draw.line([(cx - 11 * s, top_y + 11 * s), (cx + 11 * s, top_y + 11 * s)], fill=SIM_COMP_BLACK, width=lw_bar)
    draw.line([(cx - 7 * s, top_y + 16 * s), (cx + 7 * s, top_y + 16 * s)], fill=SIM_COMP_BLACK, width=lw_bar)
    draw.line([(cx - 3 * s, top_y + 21 * s), (cx + 3 * s, top_y + 21 * s)], fill=SIM_COMP_BLACK, width=lw_bar)


def _draw_shared_orange_source(
    draw: ImageDraw.ImageDraw, right_pin_x: float, cy: float, s: int
) -> None:
    """
    SimulIDE'nin sol taraftaki ikonik Turuncu Fixed Voltage (+5V) kaynağı + gri açma/kapama kutusu.
    """
    box_sz = 24 * s
    bx1 = right_pin_x - 8 * s
    bx0 = bx1 - box_sz
    by0 = cy - box_sz / 2.0
    by1 = cy + box_sz / 2.0

    # Sol gri buton kutusu
    gx1 = bx0 - 8 * s
    gx0 = gx1 - 22 * s
    gy0 = cy - 11 * s
    gy1 = cy + 11 * s
    draw.rounded_rectangle(
        [gx0, gy0, gx1, gy1],
        radius=3.5 * s,
        fill=(212, 215, 220),
        outline=(135, 140, 148),
        width=max(1, int(1.6 * s)),
    )
    draw.rounded_rectangle(
        [gx0 + 2 * s, gy0 + 2 * s, gx1 - 2 * s, cy],
        radius=2 * s,
        fill=(232, 235, 239),
    )

    # Sağ turuncu voltaj gövdesi
    draw.rounded_rectangle(
        [bx0, by0, bx1, by1],
        radius=3.5 * s,
        fill=(255, 153, 0),
        outline=SIM_COMP_BLACK,
        width=max(2, int(2.2 * s)),
    )
    # Sağ çıkış bacağı
    _draw_pin_pad(draw, bx1, cy, right_pin_x, cy, s)


def _draw_resistor_h(
    draw: ImageDraw.ImageDraw,
    x1: float,
    x2: float,
    y: float,
    label: str,
    val: int,
    animate: bool,
    s: int,
    font_val,
    label_below: bool = False,
) -> None:
    """SimulIDE beyaz dikdörtgen IEC yatay direnci + bordo '330 Ω' değeri."""
    mid = (x1 + x2) / 2.0
    rw = 34 * s
    rh = 12 * s
    wcol = _wire_color(val, animate)
    lw = max(2, int(2.2 * s))

    p_left = mid - rw / 2.0
    p_right = mid + rw / 2.0
    draw.line([(x1, y), (p_left - 6 * s, y)], fill=wcol, width=lw)
    draw.line([(p_right + 6 * s, y), (x2, y)], fill=wcol, width=lw)
    _draw_pin_pad(draw, p_left - 6 * s, y, p_left, y, s)
    _draw_pin_pad(draw, p_right, y, p_right + 6 * s, y, s)

    draw.rectangle(
        [p_left, y - rh / 2.0, p_right, y + rh / 2.0],
        fill=(255, 255, 255),
        outline=SIM_COMP_BLACK,
        width=max(2, int(2.0 * s)),
    )
    ty = (y + rh / 2.0 + 4 * s) if label_below else (y - rh / 2.0 - 16 * s)
    draw.text((mid - 16 * s, ty), label, fill=SIM_VAL_RED, font=font_val)


def _draw_resistor_v(
    base_img: Image.Image,
    draw: ImageDraw.ImageDraw,
    x: float,
    y_top_wire: float,
    y_bot_wire: float,
    label: str,
    s: int,
    font_val,
    label_side: str = "right",
) -> None:
    """SimulIDE dikey beyaz dikdörtgen pull-down direnci + dikey döndürülmüş '1 kΩ' yazısı."""
    mid_y = (y_top_wire + y_bot_wire) / 2.0
    rw = 11 * s
    rh = 30 * s
    lw = max(2, int(2.2 * s))

    top_body = mid_y - rh / 2.0
    bot_body = mid_y + rh / 2.0
    draw.line([(x, y_top_wire), (x, top_body - 6 * s)], fill=SIM_WIRE_DARK, width=lw)
    draw.line([(x, bot_body + 6 * s), (x, y_bot_wire)], fill=SIM_WIRE_DARK, width=lw)
    _draw_pin_pad(draw, x, top_body - 6 * s, x, top_body, s)
    _draw_pin_pad(draw, x, bot_body, x, bot_body + 6 * s, s)

    draw.rectangle(
        [x - rw / 2.0, top_body, x + rw / 2.0, bot_body],
        fill=(255, 255, 255),
        outline=SIM_COMP_BLACK,
        width=max(2, int(2.0 * s)),
    )
    # SimulIDE gibi dikey (90 derece) bordo '1 kΩ' etiketi
    lbl_img = Image.new("RGBA", (36 * s, 16 * s), (0, 0, 0, 0))
    ld = ImageDraw.Draw(lbl_img)
    ld.text((2 * s, 1 * s), label, fill=SIM_VAL_RED, font=font_val)
    rot_lbl = lbl_img.rotate(-90, expand=True)
    lx = int(x + rw / 2.0 + 1 * s) if label_side == "right" else int(x - rw / 2.0 - rot_lbl.width - 1 * s)
    ly = int(mid_y - rot_lbl.height / 2.0)
    base_img.alpha_composite(rot_lbl, dest=(max(0, lx), max(0, ly)))


def _draw_simulide_led(
    draw: ImageDraw.ImageDraw,
    overlay: Image.Image,
    led_cx: float,
    cy: float,
    out_name: str,
    out_val: int,
    led_color_name: str,
    s: int,
    font_lbl,
) -> Tuple[float, float]:
    """
    SimulIDE'nin siyah çerçeveli, içinde diyot üçgeni görünen yuvarlak LED'ini çizer.
    Dönüş: (left_pin_x, right_pin_x)
    """
    r_outer = 14.5 * s
    r_inner = 10.5 * s
    l_pin = led_cx - r_outer - 7 * s
    r_pin = led_cx + r_outer + 7 * s

    _draw_pin_pad(draw, l_pin, cy, led_cx - r_outer, cy, s)
    _draw_pin_pad(draw, led_cx + r_outer, cy, r_pin, cy, s)

    core_rgb, glow_rgb, off_rgb = LED_PALETTES.get(led_color_name, LED_PALETTES["Sarı"])

    if out_val == 1:
        ov_draw = ImageDraw.Draw(overlay)
        for rad_mul, alpha in ((2.2, 40), (1.6, 78)):
            gr = r_outer * rad_mul
            ov_draw.ellipse(
                [led_cx - gr, cy - gr, led_cx + gr, cy + gr],
                fill=(glow_rgb[0], glow_rgb[1], glow_rgb[2], alpha),
            )

    # Siyah kalın dış SimulIDE LED halkası
    draw.ellipse(
        [led_cx - r_outer, cy - r_outer, led_cx + r_outer, cy + r_outer],
        fill=SIM_COMP_BLACK,
    )
    # İç LED lens rengi
    lens_col = core_rgb if out_val == 1 else off_rgb
    draw.ellipse(
        [led_cx - r_inner, cy - r_inner, led_cx + r_inner, cy + r_inner],
        fill=lens_col,
    )

    # İç diyot sembolü silüeti (▶|) — SimulIDE'nin karakteristik detayı!
    sym_col = (185, 155, 20) if (out_val == 1 and led_color_name == "Sarı") else (
        (45, 45, 45) if out_val == 0 else (255, 255, 255)
    )
    if out_val == 1 and led_color_name != "Sarı":
        sym_col = (max(0, core_rgb[0] - 55), max(0, core_rgb[1] - 55), max(0, core_rgb[2] - 55))
    elif out_val == 0:
        sym_col = (max(0, off_rgb[0] - 28), max(0, off_rgb[1] - 28), max(0, off_rgb[2] - 28))

    tri = [
        (led_cx - 5.5 * s, cy - 5.5 * s),
        (led_cx - 5.5 * s, cy + 5.5 * s),
        (led_cx + 4.5 * s, cy),
    ]
    draw.polygon(tri, fill=sym_col)
    draw.line(
        [(led_cx + 5.0 * s, cy - 5.5 * s), (led_cx + 5.0 * s, cy + 5.5 * s)],
        fill=sym_col,
        width=max(2, int(2.0 * s)),
    )

    # Sol-üstte SimulIDE laciverti çıkış etiketi (Q, F, S, Cout...)
    draw.text((led_cx - r_outer - 8 * s, cy - r_outer - 18 * s), out_name, fill=SIM_LABEL_BLUE, font=font_lbl)
    return l_pin, r_pin


def _draw_gate_symbol(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    gate: GateInstance,
    num_inputs: int,
    s: int,
    font_num,
) -> Tuple[List[Tuple[float, float]], Tuple[float, float]]:
    """
    SimulIDE tarzı kalın siyah dış hatlı, beyaz dolgulu lojik kapı + üstünde sade mavi sıra numarası (1, 2, 3...).
    Dönüş: (input_pin_coords, output_pin_coord)
    """
    gt = gate.gate_type
    w = 44 * s
    h = max(30 * s, (num_inputs * 13) * s)
    left = cx - w / 2.0
    right = cx + w / 2.0
    top = cy - h / 2.0
    bot = cy + h / 2.0
    outline = SIM_COMP_BLACK
    fill = (255, 255, 255)
    lw = max(2, int(2.3 * s))
    has_bubble = gt in ("NAND", "NOR", "XNOR", "NOT")

    if gt == "NOT":
        w_not = 32 * s
        h_not = 28 * s
        l_n = cx - w_not / 2.0
        r_n = cx + w_not / 2.0
        poly = [(l_n, cy - h_not / 2.0), (l_n, cy + h_not / 2.0), (r_n, cy)]
        draw.polygon(poly, fill=fill)
        draw.line(poly + [poly[0]], fill=outline, width=lw)
        br = 4.0 * s
        draw.ellipse([r_n, cy - br, r_n + 2 * br, cy + br], fill=fill, outline=outline, width=lw)
        in_pin = (l_n - 9 * s, cy)
        _draw_pin_pad(draw, in_pin[0], cy, l_n, cy, s)
        out_pin = (r_n + 2 * br + 8 * s, cy)
        _draw_pin_pad(draw, r_n + 2 * br, cy, out_pin[0], cy, s)
        draw.text((l_n, cy - h_not / 2.0 - 19 * s), str(gate.number), fill=SIM_LABEL_BLUE, font=font_num)
        return [in_pin], out_pin

    if gt in ("AND", "NAND"):
        mid_x = left + w * 0.48
        pts = [(left, top), (mid_x, top)]
        rx = right - mid_x
        ry = h / 2.0
        for deg in range(-90, 91, 10):
            rad = math.radians(deg)
            pts.append((mid_x + math.cos(rad) * rx, cy + math.sin(rad) * ry))
        pts.append((left, bot))
        draw.polygon(pts, fill=fill)
        draw.line(pts + [pts[0]], fill=outline, width=lw)
        in_attach_x = [left] * num_inputs
    else:
        pts = []
        steps = 16
        for i in range(steps + 1):
            t = i / steps
            pts.append((left + w * t, top + (h * 0.5) * (t ** 2.1)))
        for i in range(steps, -1, -1):
            t = i / steps
            pts.append((left + w * t, bot - (h * 0.5) * (t ** 2.1)))
        back_curve = []
        for i in range(steps + 1):
            u = 1.0 - (i / steps)
            py = top + h * u
            back_curve.append((left + math.sin(u * math.pi) * (8.5 * s), py))
        full_poly = pts + back_curve[1:-1]
        draw.polygon(full_poly, fill=fill)
        draw.line(full_poly + [full_poly[0]], fill=outline, width=lw)

        if gt in ("XOR", "XNOR"):
            xor_arc = []
            for i in range(steps + 1):
                u = i / steps
                py = top + h * u
                xor_arc.append((left - 6.0 * s + math.sin(u * math.pi) * (8.5 * s), py))
            draw.line(xor_arc, fill=outline, width=lw)

        in_attach_x = [
            left + math.sin(((k + 1) / (num_inputs + 1)) * math.pi) * (8.2 * s)
            for k in range(num_inputs)
        ]

    in_pins: List[Tuple[float, float]] = []
    for k in range(num_inputs):
        frac = (k + 1) / (num_inputs + 1)
        py = top + h * frac
        px_pin = left - 10 * s
        _draw_pin_pad(draw, px_pin, py, in_attach_x[k], py, s)
        in_pins.append((px_pin, py))

    if has_bubble:
        br = 4.0 * s
        draw.ellipse([right, cy - br, right + 2 * br, cy + br], fill=fill, outline=outline, width=lw)
        out_pin = (right + 2 * br + 8 * s, cy)
        _draw_pin_pad(draw, right + 2 * br, cy, out_pin[0], cy, s)
    else:
        out_pin = (right + 9 * s, cy)
        _draw_pin_pad(draw, right, cy, out_pin[0], cy, s)

    # Üst-solda sade SimulIDE mavi kapı numarası: 1, 2, 3, 4...
    draw.text((left - 2 * s, top - 20 * s), str(gate.number), fill=SIM_LABEL_BLUE, font=font_num)
    return in_pins, out_pin


def _compute_gate_pins(
    gx: float, gy: float, gate: GateInstance, s: int
) -> Tuple[List[Tuple[float, float]], Tuple[float, float]]:
    """Kapıyı çizmeden önce bacak koordinatlarını birebir aynı geometriyle döndürür."""
    gt = gate.gate_type
    num_inputs = len(gate.inputs)
    if gt == "NOT":
        w_not = 32 * s
        l_n = gx - w_not / 2.0
        r_n = gx + w_not / 2.0
        br = 4.0 * s
        return [(l_n - 9 * s, gy)], (r_n + 2 * br + 8 * s, gy)

    w = 44 * s
    h = max(30 * s, (num_inputs * 13) * s)
    left = gx - w / 2.0
    right = gx + w / 2.0
    top = gy - h / 2.0
    in_pins = [(left - 10 * s, top + h * ((k + 1) / (num_inputs + 1))) for k in range(num_inputs)]
    if gt in ("NAND", "NOR", "XNOR"):
        br = 4.0 * s
        out_pin = (right + 2 * br + 8 * s, gy)
    else:
        out_pin = (right + 9 * s, gy)
    return in_pins, out_pin


def render_circuit_state(
    circuit: SynthesizedCircuit,
    row_index: int,
    options: Optional[RenderOptions] = None,
    output_scale: float = 1.0,
    explicit_input_bits: Optional[Dict[str, int]] = None,
    explicit_signals: Optional[Dict[str, int]] = None,
    step_label: Optional[str] = None,
) -> RenderResult:
    """
    Orijinal SimulIDE 1.1.0 öğrenci devresi görünümünde (sarı kareli kağıt, ortak +5V turuncu kaynak,
    GND bağlantılı anahtarlar, şeritsiz nokta-düğümlü kablolar, geri besleme hatları, sade mavi 1-2-3 kapı numaraları,
    330 Ω beyaz direnç ve ortak GND'li LED'ler) yüksek çözünürlüklü devre görüntüsü üretir.
    """
    opts = options or RenderOptions()
    s = 4 if output_scale >= 2.0 else 2

    num_in = len(circuit.input_names)
    num_out = len(circuit.output_names)
    if explicit_input_bits is not None:
        input_bits = {v: (1 if explicit_input_bits.get(v, 0) else 0) for v in circuit.input_names}
    else:
        input_bits = {
            circuit.input_names[i]: (row_index >> (num_in - 1 - i)) & 1
            for i in range(num_in)
        }
    if explicit_signals is not None:
        sig_vals = dict(explicit_signals)
        for v in circuit.input_names:
            sig_vals[v] = input_bits[v]
        out_vals = {oname: sig_vals.get(drv, 0) for oname, drv in circuit.output_drivers.items()}
    else:
        sig_vals, out_vals = circuit.evaluate_state(input_bits)

    stages: Dict[int, List[GateInstance]] = {}
    for g in circuit.gates:
        stages.setdefault(g.stage, []).append(g)
    stage_keys = sorted(stages.keys())
    num_stages = max(1, len(stage_keys))
    max_gates_in_stage = max((len(v) for v in stages.values()), default=1)

    chrome_top = 44 if opts.show_simulide_chrome else 0
    chrome_left = 148 if opts.show_simulide_chrome else 0
    banner_bot = 36 if opts.show_state_banner else 0

    modes: List[str] = [opts.mode_for(v) for v in circuit.input_names]
    spdt_indices: List[int] = [i for i, m in enumerate(modes) if m == "switch"]
    pb_indices: List[int] = [i for i, m in enumerate(modes) if m == "push_button"]
    pb_rank_of: Dict[int, int] = {idx: rank for rank, idx in enumerate(pb_indices)}
    num_pb = len(pb_indices)

    # Sol kat yerleşimi: Turuncu +5V -> Anahtarlar (SPDT / Push karma destekli!) -> Doğrudan Dallanma Koridoru
    sw_cx_l = chrome_left + 148
    pulldown_zone = (num_pb * 28 + 24) if num_pb > 0 else 16
    seq_extra_in_zone = 26 if circuit.is_sequential else 0
    in_branch_zone = max(36, num_in * 14 + 22 + seq_extra_in_zone)
    gates_start_x = sw_cx_l + 40 + pulldown_zone + in_branch_zone

    stage_pitch = 176 if circuit.is_sequential else 164
    out_corridor_extra = max(0, (num_out - 3) * 10) + (20 if circuit.is_sequential else 0)
    out_stage_x = gates_start_x + (num_stages * stage_pitch if circuit.gates else 28) + 18 + out_corridor_extra

    logical_w = max(860, out_stage_x + 178)
    top_fb_pad = 66 if circuit.is_sequential else 46
    gnd_bottom_reserve = 104 if circuit.is_sequential else 92
    gate_row_pitch = 96 if circuit.is_sequential else 82
    rows_h = max(
        num_in * 78 + 44,
        max_gates_in_stage * gate_row_pitch + 58,
        num_out * 82 + 54,
        260,
    )
    logical_h = chrome_top + top_fb_pad + rows_h + gnd_bottom_reserve + banner_bot

    W, H = logical_w * s, logical_h * s
    base = Image.new("RGBA", (W, H), SIM_BG_CREAM)
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(base)

    font_val = _load_font(10 * s, bold=False)
    font_xs = _load_font(10 * s, bold=True)
    font_sm = _load_font(11 * s, bold=True)
    font_lbl = _load_font(13 * s, bold=False)
    font_num = _load_font(13 * s, bold=False)
    font_ui = _load_font(11 * s, bold=False)

    # 1) Orijinal SimulIDE Sarı/Krem Kareli Şema Izgarası
    sx0 = chrome_left * s
    sy0 = chrome_top * s
    sy1 = (logical_h - banner_bot) * s
    step_minor = 16 * s
    step_major = 64 * s

    for gx in range(sx0, W, step_minor):
        is_maj = ((gx - sx0) % step_major) == 0
        draw.line([(gx, sy0), (gx, sy1)], fill=SIM_GRID_MAJOR if is_maj else SIM_GRID_MINOR, width=max(1, s // 2))
    for gy in range(sy0, sy1, step_minor):
        is_maj = ((gy - sy0) % step_major) == 0
        draw.line([(sx0, gy), (W, gy)], fill=SIM_GRID_MAJOR if is_maj else SIM_GRID_MINOR, width=max(1, s // 2))

    usable_top = chrome_top + top_fb_pad
    usable_bot = logical_h - banner_bot - gnd_bottom_reserve
    usable_h = max(140, usable_bot - usable_top)
    lw_wire = max(2, int(2.2 * s))

    # 2) Sol Giriş Katı: Ortak Turuncu +5V Kaynak + Anahtarlar + GND Bağlantısı!
    switch_hitboxes: Dict[str, Tuple[int, int, int, int]] = {}
    signal_origins: Dict[str, Tuple[float, float]] = {}

    in_ys: List[float] = [
        (usable_top + (idx + 0.5) * (usable_h / max(1, num_in))) * s
        for idx in range(num_in)
    ]
    mid_in_y = (in_ys[0] + in_ys[-1]) / 2.0 if in_ys else (usable_top + usable_h / 2.0) * s

    orange_pin_x = (chrome_left + 84) * s
    pwr_feed_x = (chrome_left + 102) * s
    _draw_shared_orange_source(draw, orange_pin_x, mid_in_y, s)

    vcc_wire_col = _wire_color(1, opts.animate_wires)
    draw.line([(orange_pin_x, mid_in_y), (pwr_feed_x, mid_in_y)], fill=vcc_wire_col, width=lw_wire)

    sw_cx = sw_cx_l * s
    gnd_floor_y = (usable_bot + 54) * s

    # 2a) Ortak +5V dağıtım hattı (SPDT için üst kontağa, Push Button için sol kontağa bağlanır)
    vcc_ys: List[float] = [
        (in_ys[idx] - 9 * s) if modes[idx] == "switch" else in_ys[idx]
        for idx in range(num_in)
    ]
    if vcc_ys:
        v_top = min(min(vcc_ys), mid_in_y)
        v_bot = max(max(vcc_ys), mid_in_y)
        if v_bot - v_top > 0.5 * s:
            draw.line([(pwr_feed_x, v_top), (pwr_feed_x, v_bot)], fill=vcc_wire_col, width=lw_wire)
        for vy in vcc_ys:
            draw.line([(pwr_feed_x, vy), (sw_cx - 18 * s, vy)], fill=vcc_wire_col, width=lw_wire)

        # pwr_feed_x üzerindeki T-düğümlerine (derece >= 3) SimulIDE noktası (●) koy
        candidate_ys = [mid_in_y] + vcc_ys
        drawn_vcc_dots: List[float] = []
        for py_c in candidate_ys:
            if any(abs(py_c - dy_prev) < 1.0 * s for dy_prev in drawn_vcc_dots):
                continue
            deg = 0
            if abs(py_c - mid_in_y) < 1.0 * s:
                deg += 1  # Soldan gelen turuncu kaynak kolu
            if py_c > v_top + 1.0 * s:
                deg += 1  # Yukarı giden dikey hat
            if py_c < v_bot - 1.0 * s:
                deg += 1  # Aşağı giden dikey hat
            if any(abs(py_c - vy) < 1.0 * s for vy in vcc_ys):
                deg += 1  # Sağa giden anahtar besleme kolu
            if deg >= 3:
                _draw_dot(draw, pwr_feed_x, py_c, s, vcc_wire_col)
                drawn_vcc_dots.append(py_c)

    # 2b) SPDT Anahtarların ortak sol GND hattı (yalnızca en az 1 SPDT seçiliyse çizilir!)
    if spdt_indices:
        gnd_bus_x = (sw_cx_l - 30) * s
        gnd_wire_col = _wire_color(0, opts.animate_wires)
        spdt_bot_ys = [in_ys[i] + 9 * s for i in spdt_indices]
        draw.line([(gnd_bus_x, spdt_bot_ys[0]), (gnd_bus_x, gnd_floor_y)], fill=gnd_wire_col, width=lw_wire)
        for k_spdt, by in enumerate(spdt_bot_ys):
            draw.line([(gnd_bus_x, by), (sw_cx - 18 * s, by)], fill=gnd_wire_col, width=lw_wire)
            if k_spdt > 0:
                _draw_dot(draw, gnd_bus_x, by, s, gnd_wire_col)
        _draw_ground(draw, gnd_bus_x, gnd_floor_y, s)

    # 2c) Her giriş elemanını kendi seçilen türüne göre (SPDT veya Push Button + 1 kΩ) çiz!
    res_top_wire_y = (usable_bot + 4) * s
    res_bot_wire_y = (usable_bot + 46) * s
    pd_xs: List[float] = []

    for idx, vname in enumerate(circuit.input_names):
        cy = in_ys[idx]
        bval = input_bits[vname]
        m_i = modes[idx]

        if m_i == "switch":
            ty = cy - 9 * s
            by = cy + 9 * s

            # Sol üst (+5V) ve sol alt (GND) kontak pedleri + sağ ortak çıkış pedi
            _draw_pin_pad(draw, sw_cx - 18 * s, ty, sw_cx - 10 * s, ty, s)
            _draw_pin_pad(draw, sw_cx - 18 * s, by, sw_cx - 10 * s, by, s)
            _draw_pin_pad(draw, sw_cx + 10 * s, cy, sw_cx + 20 * s, cy, s)

            # Anahtar mandalı (1 ise üst +5V kontağına, 0 ise alt GND kontağına değer!)
            target_y = ty if bval == 1 else by
            draw.line([(sw_cx + 10 * s, cy), (sw_cx - 10 * s, target_y)], fill=SIM_COMP_BLACK, width=max(3, int(3.0 * s)))

            # Üstte SimulIDE gri tıklama butonu
            btn_box = [sw_cx - 9 * s, cy - 28 * s, sw_cx + 9 * s, cy - 10 * s]
            btn_fill = (196, 202, 210) if bval == 1 else (222, 225, 230)
            draw.rounded_rectangle(btn_box, radius=3 * s, fill=btn_fill, outline=(135, 140, 148), width=max(1, int(1.5 * s)))

            # Giriş harfi (gri butonun hemen sol-üstünde, sol GND hattına değmeyecek mesafede)
            lbl_x = sw_cx - min(25.0, 12.0 + len(vname) * 6.0) * s
            draw.text((lbl_x, cy - 31 * s), vname, fill=SIM_LABEL_BLUE, font=font_lbl)

            signal_origins[vname] = (sw_cx + 20 * s, cy)
            switch_hitboxes[vname] = (
                int((sw_cx - 26 * s) // s),
                int((cy - 32 * s) // s),
                int((sw_cx + 24 * s) // s),
                int((cy + 16 * s) // s),
            )
        else:
            wcol = _wire_color(bval, opts.animate_wires)
            pb_rank = pb_rank_of[idx]

            # Sol ve sağ kontak pedleri
            _draw_pin_pad(draw, sw_cx - 18 * s, cy, sw_cx - 8 * s, cy, s)
            _draw_pin_pad(draw, sw_cx + 8 * s, cy, sw_cx + 18 * s, cy, s)

            # Üstteki siyah Push-Bar (1 iken aşağı basılı köprüler, 0 iken yukarıda açık durur!)
            bar_y = (cy - 1.5 * s) if bval == 1 else (cy - 9 * s)
            draw.line([(sw_cx - 14 * s, bar_y), (sw_cx + 14 * s, bar_y)], fill=SIM_COMP_BLACK, width=max(3, int(3.4 * s)))

            # Alttaki gri SimulIDE buton tuşu (içinde küçük harf etiketi: a, b, c...)
            cap_box = [sw_cx - 9.5 * s, cy + 5 * s, sw_cx + 9.5 * s, cy + 24 * s]
            draw.rounded_rectangle(cap_box, radius=3 * s, fill=(222, 225, 230), outline=(135, 140, 148), width=max(1, int(1.5 * s)))
            key_ch = vname[:2].lower()
            draw.text((sw_cx - (3.5 * len(key_ch)) * s, cy + 6 * s), key_ch, fill=(30, 35, 42), font=font_val)

            # Üstte mavi giriş adı (sol GND hattına değmeden net okunur)
            lbl_x = sw_cx - (len(vname) * 3.8) * s
            draw.text((lbl_x, cy - 29 * s), vname, fill=SIM_LABEL_BLUE, font=font_lbl)

            # Çıkış hattı üzerinde 1 kΩ pull-down düğüm noktası (●)
            pd_x = (sw_cx_l + 32 + pb_rank * 28) * s
            pd_xs.append(pd_x)
            draw.line([(sw_cx + 18 * s, cy), (pd_x, cy)], fill=wcol, width=lw_wire)
            _draw_dot(draw, pd_x, cy, s)
            draw.line([(pd_x, cy), (pd_x, res_top_wire_y)], fill=SIM_WIRE_DARK, width=lw_wire)
            _draw_resistor_v(
                base,
                draw,
                pd_x,
                res_top_wire_y,
                res_bot_wire_y,
                "1 kΩ",
                s,
                font_val,
                label_side="left" if (pb_rank == 0 and num_pb > 1) else "right",
            )

            signal_origins[vname] = (pd_x, cy)
            switch_hitboxes[vname] = (
                int((sw_cx - 24 * s) // s),
                int((cy - 28 * s) // s),
                int((sw_cx + 24 * s) // s),
                int((cy + 26 * s) // s),
            )

    # Pull-down dirençlerinin alt uçlarını tek bir ortak GND sembolünde birleştir
    if pd_xs:
        gnd_x = pd_xs[-1]
        if len(pd_xs) > 1:
            draw.line([(pd_xs[0], res_bot_wire_y), (pd_xs[-1], res_bot_wire_y)], fill=SIM_WIRE_DARK, width=lw_wire)
            for px in pd_xs[1:]:
                _draw_dot(draw, px, res_bot_wire_y, s)
        draw.line([(gnd_x, res_bot_wire_y), (gnd_x, gnd_floor_y)], fill=SIM_WIRE_DARK, width=lw_wire)
        _draw_ground(draw, gnd_x, gnd_floor_y, s)

    # 3) Kapıların Konum ve Pin Koordinatlarını Hesapla
    gate_centers: Dict[str, Tuple[float, float, GateInstance]] = {}
    gate_stage_of: Dict[str, int] = {}
    gate_in_coords: Dict[str, List[Tuple[float, float]]] = {}
    all_gate_boxes: List[Tuple[float, float, float, float, str]] = []

    for s_idx, st_num in enumerate(stage_keys):
        g_list = stages[st_num]
        gx = (gates_start_x + s_idx * stage_pitch + 38) * s
        cnt = len(g_list)
        for g_i, gate in enumerate(g_list):
            gy = (usable_top + (g_i + 0.5) * (usable_h / max(1, cnt))) * s
            gate_centers[gate.gate_id] = (gx, gy, gate)
            gate_stage_of[gate.gate_id] = s_idx
            in_pins, out_pin = _compute_gate_pins(gx, gy, gate, s)
            gate_in_coords[gate.gate_id] = in_pins
            signal_origins[gate.gate_id] = out_pin
            if gate.gate_type == "NOT":
                all_gate_boxes.append((gx - 16 * s, gy - 16 * s, gx + 25 * s, gy + 16 * s, gate.gate_id))
                all_gate_boxes.append((gx - 18 * s, gy - 34 * s, gx - 2 * s, gy - 16 * s, gate.gate_id))
            else:
                h_box = max(30 * s, len(gate.inputs) * 13 * s)
                all_gate_boxes.append((gx - 23 * s, gy - h_box / 2 - 4 * s, gx + 31 * s, gy + h_box / 2 + 4 * s, gate.gate_id))
                all_gate_boxes.append((gx - 24 * s, gy - h_box / 2 - 21 * s, gx - 4 * s, gy - h_box / 2, gate.gate_id))

    # 4) Tüm Sinyallerin Hedef Pinlerini Topla (Şeritsiz, Nokta Düğümlü Doğrudan Bağlantı!)
    # sig -> [(dst_x, dst_y, dst_owner_id), ...]
    raw_targets: Dict[str, List[Tuple[float, float, str]]] = {}

    for s_idx, st_num in enumerate(stage_keys):
        for gate in stages[st_num]:
            pins = gate_in_coords[gate.gate_id]
            for p_idx, sig_name in enumerate(gate.inputs):
                px_dst, py_dst = pins[p_idx]
                raw_targets.setdefault(sig_name, []).append((px_dst, py_dst, gate.gate_id))

    out_ys: List[float] = [
        (usable_top + (o_idx + 0.5) * (usable_h / max(1, num_out))) * s
        for o_idx in range(num_out)
    ]
    ox_in = out_stage_x * s
    for o_idx, out_name in enumerate(circuit.output_names):
        drv = circuit.output_drivers[out_name]
        raw_targets.setdefault(drv, []).append((ox_in, out_ys[o_idx], f"OUT_{out_name}"))

    def _hits_any_gate(x_a: float, x_b: float, y_line: float, ignore_ids: Set[str]) -> bool:
        lo, hi = min(x_a, x_b) + 2 * s, max(x_a, x_b) - 2 * s
        if hi <= lo:
            return False
        for bx0, by0, bx1, by1, gid in all_gate_boxes:
            if gid in ignore_ids:
                continue
            if not (hi < bx0 or lo > bx1) and (by0 <= y_line <= by1):
                return True
        return False

    # Her sinyali doğrudan kaynağından hedeflerine çiz; çakışan X/Y hatlarını otomatik ayrıştır!
    used_vertical_xs: List[float] = list(pd_xs)
    used_horiz_segs: List[Tuple[float, float, float, str]] = []  # (y, x0, x1, owner_sig)

    for s_key, (ox_s, oy_s) in signal_origins.items():
        used_horiz_segs.append((oy_s, ox_s - 2 * s, ox_s + 12 * s, s_key))

    def _alloc_x(pref_x: float, step_dir: float = 1.0) -> float:
        cand = pref_x
        while any(abs(cand - ux) < 7.5 * s for ux in used_vertical_xs):
            cand += step_dir * 8.5 * s
        used_vertical_xs.append(cand)
        return cand

    def _horiz_collides(y_val: float, xa: float, xb: float, owner: str) -> bool:
        lo, hi = min(xa, xb), max(xa, xb)
        for uy, ux0, ux1, uown in used_horiz_segs:
            if uown != owner and abs(y_val - uy) < 5.0 * s and not (hi < ux0 - 2 * s or lo > ux1 + 2 * s):
                return True
        return False

    def _alloc_free_y(pref_y: float, xa: float, xb: float, owner: str, step_sign: float, ignore_ids: Set[str]) -> float:
        cand = pref_y
        for _ in range(18):
            if not _hits_any_gate(xa, xb, cand, ignore_ids) and not _horiz_collides(cand, xa, xb, owner):
                used_horiz_segs.append((cand, min(xa, xb), max(xa, xb), owner))
                return cand
            cand += step_sign * 7.5 * s
        used_horiz_segs.append((cand, min(xa, xb), max(xa, xb), owner))
        return cand

    mid_canvas_y = ((usable_top + usable_bot) / 2.0) * s
    top_zone_y = (usable_top + usable_h * 0.34) * s
    bot_zone_y = (usable_top + usable_h * 0.66) * s

    # AŞAMA 1: Hedefleri hazırla, cetvel gibi düz gidebilenleri çiz ve kalan tüm sinyallerin
    # yatay çıkış kollarını (sx -> trunk_x) ÖNCEDEN rezerve et ki hiçbir kablo başka anahtarın hattına binmesin!
    pending_routes: List[
        Tuple[str, float, float, float, Tuple[int, int, int], List[Tuple[float, float, str]], List[Tuple[float, float, List[Tuple[float, float]]]]]
    ] = []

    for sig_name, r_targets in raw_targets.items():
        if not r_targets:
            continue
        s_val = sig_vals.get(sig_name, 0)
        wcol = _wire_color(s_val, opts.animate_wires)

        if sig_name == "VCC":
            for dx, dy, _ in r_targets:
                draw.line([(dx - 16 * s, dy), (dx, dy)], fill=_wire_color(1, opts.animate_wires), width=lw_wire)
                draw.text((dx - 38 * s, dy - 8 * s), "+5V", fill=SIM_VAL_RED, font=font_xs)
            continue
        if sig_name == "GND":
            for dx, dy, _ in r_targets:
                gx_c = dx - 14 * s
                draw.line([(gx_c, dy), (dx, dy)], fill=wcol, width=lw_wire)
                _draw_ground(draw, gx_c, dy, s)
            continue
        if sig_name not in signal_origins:
            continue

        sx, sy = signal_origins[sig_name]

        # Aynı hedef kapının birden fazla bacağına (örn. NOR(x,x) / NAND(x,x) tersleyici!) aynı sinyal gidiyorsa
        # köprü düğümünü rastgele bir noktadan değil; üstteyse en üstten, ortadaysa tam ortadan, alttaysa en alttan böl!
        by_owner: Dict[str, List[Tuple[float, float]]] = {}
        for dx, dy, owner_id in r_targets:
            by_owner.setdefault(owner_id, []).append((dx, dy))

        targets: List[Tuple[float, float, str]] = []
        bridged_ties: List[Tuple[float, float, List[Tuple[float, float]]]] = []
        for owner_id, pts in by_owner.items():
            if len(pts) == 1:
                targets.append((pts[0][0], pts[0][1], owner_id))
            else:
                bridge_x = min(p[0] for p in pts) - 7 * s
                mid_py = sum(p[1] for p in pts) / len(pts)
                min_py, max_py = min(p[1] for p in pts), max(p[1] for p in pts)
                if abs(sy - mid_py) <= 1.5 * s:
                    entry_y = mid_py
                elif mid_py < top_zone_y:
                    entry_y = min_py
                elif mid_py > bot_zone_y:
                    entry_y = max_py
                else:
                    entry_y = mid_py
                targets.append((bridge_x, entry_y, owner_id))
                bridged_ties.append((bridge_x, entry_y, pts))

        # ÖZEL DURUM: Tek İLERİ hedef varsa ve aynı Y hizasında önünde kapı yoksa CETVEL GİBİ DÜZ ÇİZ!
        if len(targets) == 1 and targets[0][0] > sx + 2 * s:
            dx, dy, dst_id = targets[0]
            ign = {sig_name, dst_id}
            if abs(sy - dy) < 1.5 * s and not _hits_any_gate(sx, dx, sy, ign) and not _horiz_collides(sy, sx, dx, sig_name):
                draw.line([(sx, sy), (dx, dy)], fill=wcol, width=lw_wire)
                used_horiz_segs.append((sy, min(sx, dx), max(sx, dx), sig_name))
                for bx, ey, pts in bridged_ties:
                    py0, py1 = min(p[1] for p in pts), max(p[1] for p in pts)
                    draw.line([(bx, py0), (bx, py1)], fill=wcol, width=lw_wire)
                    for px_p, py_p in pts:
                        draw.line([(bx, py_p), (px_p, py_p)], fill=wcol, width=lw_wire)
                    _draw_dot(draw, bx, ey, s, wcol if opts.animate_wires else SIM_COMP_BLACK)
                continue

        if sig_name in circuit.input_names:
            v_idx = circuit.input_names.index(sig_name)
            in_corr_left = (sw_cx_l + 32 + pulldown_zone) * s
            in_corr_right = (gates_start_x - 14) * s
            in_corr_mid = (in_corr_left + in_corr_right) / 2.0
            centered_off = (v_idx - (num_in - 1) / 2.0) * 10.5 * s
            trunk_x = _alloc_x(max(in_corr_left, in_corr_mid + centered_off), 1.0)
        else:
            fwd_dxs = [t[0] for t in targets if t[0] > sx + 24 * s]
            has_fb = any(t[0] < sx for t in targets)
            if fwd_dxs and not has_fb:
                # İki katman arasındaki boşluğun TAM ORTASINDAN böl!
                min_fwd_dx = min(fwd_dxs)
                if min_fwd_dx - sx <= (stage_pitch * 1.25) * s:
                    pref_tx = (sx + min_fwd_dx) / 2.0
                else:
                    pref_tx = sx + (stage_pitch * 0.42) * s
            else:
                pref_tx = sx + 18 * s
            trunk_x = _alloc_x(pref_tx, 1.0)

        draw.line([(sx, sy), (trunk_x, sy)], fill=wcol, width=lw_wire)
        used_horiz_segs.append((sy, min(sx, trunk_x), max(sx, trunk_x), sig_name))
        pending_routes.append((sig_name, sx, sy, trunk_x, wcol, targets, bridged_ties))

    # AŞAMA 2: Düğümleri rastgele ara yüksekliklerden değil;
    # üst bölgedeyse EN ÜSTTEN, ortadaysa TAM ORTADAN, alt bölgedeyse EN ALTTAN böl!
    for sig_name, sx, sy, trunk_x, wcol, targets, bridged_ties in pending_routes:
        tap_ys: List[float] = []
        for dx, dy, dst_id in targets:
            is_feedback = (dx < trunk_x - 2 * s)
            if is_feedback:
                is_local_latch = (sx - dx) < (stage_pitch * 1.35) * s
                drop_x = _alloc_x(dx - (13 if is_local_latch else 16) * s, -1.0)
                lane_y: Optional[float] = None
                if is_local_latch:
                    mid_pair_y = (sy + dy) / 2.0
                    offs = [-6.0, 6.0, -12.5, 12.5, -19.0, 19.0] if sy < dy else [6.0, -6.0, 12.5, -12.5, 19.0, -19.0]
                    for off in offs:
                        cand_y = mid_pair_y + off * s
                        if not _hits_any_gate(trunk_x, drop_x, cand_y, set()) and not _horiz_collides(cand_y, trunk_x, drop_x, sig_name):
                            lane_y = cand_y
                            used_horiz_segs.append((lane_y, min(trunk_x, drop_x), max(trunk_x, drop_x), sig_name))
                            break
                if lane_y is None:
                    if dy <= mid_canvas_y:
                        base_fb_y = (usable_top - 22) * s
                        lane_y = _alloc_free_y(base_fb_y, trunk_x, drop_x, sig_name, -1.0, set())
                    else:
                        base_fb_y = (usable_bot + 10) * s
                        lane_y = _alloc_free_y(base_fb_y, trunk_x, drop_x, sig_name, 1.0, set())

                tap_ys.append(lane_y)
                draw.line([(trunk_x, lane_y), (drop_x, lane_y), (drop_x, dy), (dx, dy)], fill=wcol, width=lw_wire)
                used_horiz_segs.append((dy, min(drop_x, dx), max(drop_x, dx), sig_name))
                continue

            ign = {sig_name, dst_id}
            # Kademe 1: Önünde kapı yoksa doğrudan hedef bacak hizasından (dy) gir
            if not _hits_any_gate(trunk_x, dx, dy, ign) and not _horiz_collides(dy, trunk_x, dx, sig_name):
                tap_ys.append(dy)
                draw.line([(trunk_x, dy), (dx, dy)], fill=wcol, width=lw_wire)
                used_horiz_segs.append((dy, min(trunk_x, dx), max(trunk_x, dx), sig_name))
                continue

            drop_x = _alloc_x(dx - 16 * s, -1.0)
            chosen_lane: Optional[float] = None

            # Kademe 2: Kaynağın kendi yüksekliği (sy) zaten üst/orta/alt hizasındaysa ve yol boşsa düz devam et
            if (
                drop_x > trunk_x + 3 * s
                and abs(sy - dy) > 2 * s
                and not _hits_any_gate(trunk_x, drop_x, sy, ign)
                and not _horiz_collides(sy, trunk_x, drop_x, sig_name)
                and not _horiz_collides(dy, drop_x, dx, sig_name)
            ):
                chosen_lane = sy
                used_horiz_segs.append((sy, min(trunk_x, drop_x), max(trunk_x, drop_x), sig_name))

            # Kademe 3: 3-Bölge Kuralı!
            # • Düğüm devrenin ÜST kısmındaysa -> EN ÜSTTEN böl
            # • Düğüm devrenin ORTA kısmındaysa -> TAM ORTADAN böl
            # • Düğüm devrenin ALT kısmındaysa  -> EN ALTTAN böl
            if chosen_lane is None and abs(sy - dy) <= 80 * s:
                # Hedef kaynağa yakınsa tabana/tavana inip çıkma; ara kapıların hemen üstünden/altından en kısa boş kanalı kullan
                lo_y, hi_y = min(sy, dy) - 9 * s, max(sy, dy) + 9 * s
                near_set = [lo_y + k * 4.0 * s for k in range(int((hi_y - lo_y) / (4.0 * s)) + 1)]
                for bx0, by0, bx1, by1, gid_b in all_gate_boxes:
                    if bx1 > trunk_x and bx0 < drop_x:
                        near_set.append(by0 - 4.0 * s)
                        near_set.append(by1 + 4.0 * s)
                near_cands = sorted(
                    {round(c, 1) for c in near_set if (sy - 80 * s) <= c <= (dy + 80 * s) or (dy - 80 * s) <= c <= (sy + 80 * s)},
                    key=lambda cy_c: abs(cy_c - sy) + abs(cy_c - dy),
                )
                for cand_y in near_cands:
                    if not _hits_any_gate(trunk_x, drop_x, cand_y, ign) and not _horiz_collides(cand_y, trunk_x, drop_x, sig_name):
                        chosen_lane = cand_y
                        used_horiz_segs.append((cand_y, min(trunk_x, drop_x), max(trunk_x, drop_x), sig_name))
                        break

            if chosen_lane is None:
                if sy < top_zone_y:
                    chosen_lane = _alloc_free_y((usable_top - 16) * s, trunk_x, drop_x, sig_name, -1.0, ign)
                elif sy > bot_zone_y:
                    chosen_lane = _alloc_free_y((usable_bot + 10) * s, trunk_x, drop_x, sig_name, 1.0, ign)
                else:
                    # Orta bölge: Önce devrenin tam orta eksenini (mid_canvas_y) ve simetrik merkez koridorunu dene!
                    for c_off in (0.0, -8.5, 8.5, -17.0, 17.0, -25.5, 25.5):
                        cand_mid = mid_canvas_y + c_off * s
                        if not _hits_any_gate(trunk_x, drop_x, cand_mid, ign) and not _horiz_collides(cand_mid, trunk_x, drop_x, sig_name):
                            chosen_lane = cand_mid
                            used_horiz_segs.append((cand_mid, min(trunk_x, drop_x), max(trunk_x, drop_x), sig_name))
                            break
                    if chosen_lane is None:
                        if dy <= mid_canvas_y:
                            chosen_lane = _alloc_free_y((usable_top - 16) * s, trunk_x, drop_x, sig_name, -1.0, ign)
                        else:
                            chosen_lane = _alloc_free_y((usable_bot + 10) * s, trunk_x, drop_x, sig_name, 1.0, ign)

            tap_ys.append(chosen_lane)
            draw.line([(trunk_x, chosen_lane), (drop_x, chosen_lane), (drop_x, dy), (dx, dy)], fill=wcol, width=lw_wire)
            used_horiz_segs.append((dy, min(drop_x, dx), max(drop_x, dx), sig_name))

        for bx, ey, pts in bridged_ties:
            py0, py1 = min(p[1] for p in pts), max(p[1] for p in pts)
            draw.line([(bx, py0), (bx, py1)], fill=wcol, width=lw_wire)
            for px_p, py_p in pts:
                draw.line([(bx, py_p), (px_p, py_p)], fill=wcol, width=lw_wire)
            _draw_dot(draw, bx, ey, s, wcol if opts.animate_wires else SIM_COMP_BLACK)

        all_ys = [sy] + tap_ys
        min_y, max_y = min(all_ys), max(all_ys)
        if max_y - min_y > 0.5:
            draw.line([(trunk_x, min_y), (trunk_x, max_y)], fill=wcol, width=lw_wire)

        # Gerçek düğüm hesabı: trunk_x üzerinde bir Y noktasında >= 3 kol birleşiyorsa siyah nokta (●) koy!
        unique_ys: List[float] = []
        for yv in all_ys:
            if not any(abs(yv - u) < 1.5 * s for u in unique_ys):
                unique_ys.append(yv)

        for uy in unique_ys:
            deg = 0
            if abs(uy - sy) < 1.5 * s:
                deg += 1  # Soldan gelen kaynak kolu
            deg += sum(1 for ty in tap_ys if abs(ty - uy) < 1.5 * s)  # Sağa giden hedef kolları
            if uy > min_y + 1.5 * s:
                deg += 1  # Yukarı devam eden dikey gövde
            if uy < max_y - 1.5 * s:
                deg += 1  # Aşağı devam eden dikey gövde
            if deg >= 3:
                _draw_dot(draw, trunk_x, uy, s, wcol if opts.animate_wires else SIM_COMP_BLACK)

    # 5) Kapı Gövdelerini ve Üstündeki Sade Mavi Numaraları (1, 2, 3...) Çiz
    for gid, (gx, gy, gate) in gate_centers.items():
        _draw_gate_symbol(draw, gx, gy, gate, len(gate.inputs), s, font_num)

    # 6) Sağ Çıkış Katı: Beyaz 330 Ω Direnç + Siyah Çerçeveli SimulIDE LED + Ortak Sağ GND!
    res_end_x = ox_in + 58 * s
    led_cx = res_end_x + 30 * s
    gnd_right_x = led_cx + 34 * s
    right_gnd_col = _wire_color(0, opts.animate_wires)

    led_ys: List[float] = []
    for o_idx, out_name in enumerate(circuit.output_names):
        oy = out_ys[o_idx]
        led_ys.append(oy)
        oval = out_vals[out_name]
        wcol = _wire_color(oval, opts.animate_wires)

        _draw_resistor_h(
            draw,
            ox_in,
            res_end_x,
            oy,
            opts.resistor_ohms,
            oval,
            opts.animate_wires,
            s,
            font_val,
            label_below=(o_idx % 2 == 1 and num_out <= 3),
        )
        l_pin, r_pin = _draw_simulide_led(
            draw, overlay, led_cx, oy, out_name, oval, opts.led_color, s, font_lbl
        )
        draw.line([(res_end_x, oy), (l_pin, oy)], fill=wcol, width=lw_wire)
        draw.line([(r_pin, oy), (gnd_right_x, oy)], fill=right_gnd_col, width=lw_wire)

    if led_ys:
        draw.line([(gnd_right_x, led_ys[0]), (gnd_right_x, gnd_floor_y)], fill=right_gnd_col, width=lw_wire)
        for o_idx, ly in enumerate(led_ys):
            if o_idx > 0:
                _draw_dot(draw, gnd_right_x, ly, s, right_gnd_col if opts.animate_wires else SIM_COMP_BLACK)
        _draw_ground(draw, gnd_right_x, gnd_floor_y, s)

    combined = Image.alpha_composite(base, overlay)
    draw = ImageDraw.Draw(combined)

    # 7) İsteğe Bağlı SimulIDE Üst Araç Çubuğu ve Sol Bileşen Paneli
    if opts.show_simulide_chrome:
        lp_w = chrome_left * s
        draw.rectangle([0, sy0, lp_w, H], fill=(232, 235, 240), outline=(190, 197, 208), width=s)
        draw.rectangle([0, sy0, lp_w, sy0 + 24 * s], fill=(216, 221, 230))
        draw.text((8 * s, sy0 + 5 * s), "Components", fill=(30, 41, 59), font=font_sm)

        comp_items = [
            ("> Sources", True),
            ("   • Fixed Volt. (5V)", False),
            ("   • Switch / Push", False),
            ("   • Ground (0V)", False),
            ("> Logic / Gates", True),
            ("   • " + ", ".join(sorted(circuit.gate_counts.keys()) or ["Wire"]), False),
            ("> Passive", True),
            (f"   • Resistor ({opts.resistor_ohms})", False),
            ("> Outputs", True),
            (f"   • LED ({opts.led_color})", False),
        ]
        cy_tree = sy0 + 32 * s
        for txt, is_hdr in comp_items:
            if cy_tree + 18 * s > H - banner_bot * s:
                break
            draw.text(
                (8 * s, cy_tree),
                txt,
                fill=(15, 23, 42) if is_hdr else (71, 85, 105),
                font=font_xs if is_hdr else font_ui,
            )
            cy_tree += 20 * s

        tb_h = chrome_top * s
        draw.rectangle([0, 0, W, tb_h], fill=(222, 226, 234), outline=(180, 188, 200), width=s)
        draw.text((12 * s, 6 * s), f"SimulIDE 1.1.0  —  {opts.circuit_title}", fill=(15, 23, 42), font=font_sm)
        run_box = [12 * s, 23 * s, 132 * s, 39 * s]
        draw.rounded_rectangle(run_box, radius=4 * s, fill=(220, 38, 38), outline=(153, 27, 27), width=s)
        draw.text((20 * s, 24 * s), "● Simülasyon: AÇIK", fill=(255, 255, 255), font=font_xs)

    # 8) İsteğe Bağlı Alt Durum Özeti Şeridi
    if opts.show_state_banner:
        by0 = (logical_h - banner_bot) * s
        draw.rectangle([0, by0, W, H], fill=(15, 23, 42))
        in_summary = "  ".join(f"{k}={input_bits[k]}" for k in circuit.input_names)
        out_summary = "  ".join(f"{k}={out_vals[k]}" for k in circuit.output_names)
        bits_bin = "".join(str(input_bits[k]) for k in circuit.input_names)
        if step_label:
            banner_txt = f"{step_label} ({bits_bin})   |   Girişler: {in_summary}   →   Çıkış: {out_summary}"
        else:
            total_rows = 1 << num_in
            banner_txt = (
                f"Durum #{row_index:02d}/{total_rows - 1:02d} ({bits_bin})   |   "
                f"Girişler: {in_summary}   →   Çıkış: {out_summary}"
            )
        draw.text((14 * s, by0 + 10 * s), banner_txt, fill=(248, 250, 252), font=font_sm)

    out_w = max(1, int(round(logical_w * output_scale)))
    out_h = max(1, int(round(logical_h * output_scale)))
    if (out_w, out_h) == (W, H):
        final_img = combined.convert("RGB")
    else:
        final_img = combined.convert("RGB").resize((out_w, out_h), Image.Resampling.LANCZOS)
    if output_scale != 1.0:
        switch_hitboxes = {
            k: (
                int(round(v[0] * output_scale)),
                int(round(v[1] * output_scale)),
                int(round(v[2] * output_scale)),
                int(round(v[3] * output_scale)),
            )
            for k, v in switch_hitboxes.items()
        }
    return RenderResult(image=final_img, switch_hitboxes=switch_hitboxes)


def create_contact_sheet(images: List[Image.Image], cols: int = 2) -> Image.Image:
    """Seçilen tüm simülasyon ekran görüntülerini tek bir yüksek çözünürlüklü (4K) özet paftasında birleştirir."""
    if not images:
        return Image.new("RGB", (1200, 600), (251, 250, 226))
    cols = max(1, min(cols, len(images)))
    rows = math.ceil(len(images) / cols)
    pad = 24
    thumb_w = 1380 if cols >= 2 else 1920
    aspect = images[0].height / max(1, images[0].width)
    thumb_h = int(thumb_w * aspect)

    sheet_w = cols * thumb_w + (cols + 1) * pad
    sheet_h = rows * thumb_h + (rows + 1) * pad
    sheet = Image.new("RGB", (sheet_w, sheet_h), (30, 41, 59))

    for idx, img in enumerate(images):
        r, c = divmod(idx, cols)
        resized = img.resize((thumb_w, thumb_h), Image.Resampling.LANCZOS)
        x = pad + c * (thumb_w + pad)
        y = pad + r * (thumb_h + pad)
        sheet.paste(resized, (x, y))
    return sheet


# ==============================================================================
# GERÇEK SIMULIDE 1.1.0 (SR0/SR1/SR2) UYUMLU (.sim1) DEVRE ŞEMASI ÜRETİCİ
# ==============================================================================

SIMULIDE_GATE_MAP = {
    "AND": ("And Gate", False),
    "NAND": ("And Gate", True),
    "OR": ("Or Gate", False),
    "NOR": ("Or Gate", True),
    "XOR": ("Xor Gate", False),
    "XNOR": ("Xor Gate", True),
    "NOT": ("Buffer", True),
}

SIMULIDE_LED_COLORS = {
    "Kırmızı": "Red",
    "Yeşil": "Green",
    "Sarı": "Yellow",
    "Mavi": "Blue",
}


def _snap4(val: int | float) -> int:
    return int(round(val / 4.0)) * 4


def _ortho_points(x1: int, y1: int, x2: int, y2: int, mid_x: Optional[int] = None) -> str:
    if x2 < x1:
        # Geri besleme bağlantısı (.sim1 içinde kapı gövdesini kesmeden üst/orta boşluktan dön)
        loop_y = _snap4((y1 + y2) / 2.0) if abs(y1 - y2) >= 48 else _snap4(min(y1, y2) - 44)
        rx = _snap4(x1 + 12)
        lx = _snap4(x2 - 12)
        return f"{x1},{y1},{rx},{y1},{rx},{loop_y},{lx},{loop_y},{lx},{y2},{x2},{y2}"
    if x1 == x2 or y1 == y2:
        return f"{x1},{y1},{x2},{y2}"
    mx = _snap4(mid_x if mid_x is not None else (x1 + x2) / 2.0)
    if mx == x1 or mx == x2:
        return f"{x1},{y1},{x2},{y1},{x2},{y2}"
    return f"{x1},{y1},{mx},{y1},{mx},{y2},{x2},{y2}"


def _xml_attr_escape(val: str) -> str:
    return (
        str(val)
        .replace("&", "&amp;")
        .replace('"', "&quot;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace("\n", "&#xa;")
    )


def _format_item_line(attrs: Dict[str, str]) -> str:
    parts = [f'{k}="{_xml_attr_escape(v)}"' for k, v in attrs.items()]
    return f'<item {" ".join(parts)} />'


def export_simulide_sim1(circuit: SynthesizedCircuit, options: Optional[RenderOptions] = None) -> str:
    """
    SimulIDE 1.1.0 (SR0/SR1/SR2) ile %100 birebir uyumlu, öğrenci tarzı .sim1 devre şeması üretir:
    - Sol tarafta ortak +5V Fixed Voltage kaynağı -> Switch veya Push Button + 1 kΩ Pull-Down + GND
    - Kapıların üzerinde sade sıra numaraları (1, 2, 3...)
    - 330 Ω Direnç + Renkli LED + Ground
    - Çoklu dallanmalarda SimulIDE'nin 3-bacaklı Node (Node-k-0/1/2) ağacı
    """
    opts = options or RenderOptions()
    uid_counter = 1

    def next_id() -> int:
        nonlocal uid_counter
        val = uid_counter
        uid_counter += 1
        return val

    items_xml: List[str] = []
    nodes_xml: List[str] = []
    conns_xml: List[str] = []

    # SimulIDE Xor Gate sabit 2 girişli olduğundan >2 girişli XOR/XNOR varsa 2'li zincire aç
    sim_gates: List[GateInstance] = []
    remap_sig: Dict[str, str] = {}
    for g in circuit.gates:
        mapped_ins = [remap_sig.get(inp, inp) for inp in g.inputs]
        if g.gate_type in ("XOR", "XNOR") and len(mapped_ins) > 2:
            acc = mapped_ins[0]
            for step_i, nxt_in in enumerate(mapped_ins[1:], start=1):
                is_last = step_i == len(mapped_ins) - 1
                sub_id = g.gate_id if is_last else f"{g.gate_id}_x{step_i}"
                sub_type = g.gate_type if is_last else "XOR"
                sim_gates.append(
                    GateInstance(
                        gate_id=sub_id,
                        gate_type=sub_type,
                        inputs=[acc, nxt_in],
                        stage=g.stage,
                        number=g.number,
                        ic_hint=g.ic_hint,
                    )
                )
                acc = sub_id
            remap_sig[g.gate_id] = acc
        else:
            sim_gates.append(
                GateInstance(
                    gate_id=g.gate_id,
                    gate_type=g.gate_type,
                    inputs=mapped_ins,
                    stage=g.stage,
                    number=g.number,
                    ic_hint=g.ic_hint,
                )
            )

    signal_sources: Dict[str, Tuple[str, int, int]] = {}
    signal_sinks: Dict[str, List[Tuple[str, int, int]]] = {}

    def add_sink(sig: str, dst_pin: str, dx: int, dy: int) -> None:
        signal_sinks.setdefault(sig, []).append((dst_pin, dx, dy))

    base_x = -384
    num_in = len(circuit.input_names)
    num_out = len(circuit.output_names)

    stages: Dict[int, List[GateInstance]] = {}
    for g in sim_gates:
        stages.setdefault(g.stage, []).append(g)
    stage_keys = sorted(stages.keys())
    max_rows = max(num_in, num_out, max((len(v) for v in stages.values()), default=1))
    base_y = _snap4(-max(120, (max_rows * 72) // 2))

    # 1) Sol Ortak Turuncu +5V Fixed Voltage Kaynağı + Giriş Bazlı Switch/Push + 1 kΩ Pull-Down + GND!
    fv_x = _snap4(base_x - 88)
    mid_in_y = _snap4(base_y + ((num_in - 1) * 76) / 2.0)
    fv_cid = f"Fixed Volt.-{next_id()}"

    items_xml.append(
        _format_item_line(
            {
                "itemtype": "Fixed Voltage",
                "CircId": fv_cid,
                "mainComp": "false",
                "Show_id": "false",
                "Show_Val": "false",
                "Pos": f"{fv_x},{mid_in_y}",
                "rotation": "0",
                "hflip": "1",
                "vflip": "1",
                "label": "+5V",
                "idLabPos": "-44,-7",
                "labelrot": "0",
                "valLabPos": "0,0",
                "valLabRot": "0",
                "Voltage": "5 V",
                "Out": "true",
            }
        )
    )
    signal_sources["__SHARED_5V__"] = (f"{fv_cid}-outnod", fv_x + 16, mid_in_y)

    for idx, vname in enumerate(circuit.input_names):
        sw_item_type = "Push" if opts.mode_for(vname) == "push_button" else "Switch"
        iy = _snap4(base_y + idx * 76)
        sw_cid = f"{sw_item_type}-{next_id()}"
        res_cid = f"Resistor-{next_id()}"
        gnd_cid = f"Ground-{next_id()}"
        pd_node_cid = f"Node-{next_id()}"

        px_sw = _snap4(base_x)
        nx_pd = _snap4(base_x + 28)

        items_xml.append(
            _format_item_line(
                {
                    "itemtype": sw_item_type,
                    "CircId": sw_cid,
                    "mainComp": "false",
                    "Show_id": "true",
                    "Show_Val": "false",
                    "Pos": f"{px_sw},{iy}",
                    "rotation": "0",
                    "hflip": "1",
                    "vflip": "1",
                    "label": vname,
                    "idLabPos": "-12,-28",
                    "labelrot": "0",
                    "valLabPos": "0,0",
                    "valLabRot": "0",
                    "Norm_Close": "false",
                    "Poles": "1",
                }
            )
        )
        items_xml.append(
            _format_item_line(
                {
                    "itemtype": "Resistor",
                    "CircId": res_cid,
                    "mainComp": "false",
                    "ShowProp": "Resistance",
                    "Show_id": "false",
                    "Show_Val": "true",
                    "Pos": f"{nx_pd},{iy + 24}",
                    "rotation": "90",
                    "hflip": "1",
                    "vflip": "1",
                    "label": res_cid,
                    "idLabPos": "-16,-24",
                    "labelrot": "0",
                    "valLabPos": "6,-6",
                    "valLabRot": "0",
                    "Resistance": "1 kΩ",
                }
            )
        )
        items_xml.append(
            _format_item_line(
                {
                    "itemtype": "Ground",
                    "CircId": gnd_cid,
                    "mainComp": "false",
                    "Show_id": "false",
                    "Show_Val": "false",
                    "Pos": f"{nx_pd},{iy + 64}",
                    "rotation": "0",
                    "hflip": "1",
                    "vflip": "1",
                    "label": gnd_cid,
                    "idLabPos": "-16,8",
                    "labelrot": "0",
                    "valLabPos": "0,0",
                    "valLabRot": "0",
                }
            )
        )
        nodes_xml.append(
            _format_item_line({"itemtype": "Node", "CircId": pd_node_cid, "mainComp": "false", "Pos": f"{nx_pd},{iy}"})
        )

        # Ortak +5V kaynağından her anahtarın sol bacağına (pinP0) besleme
        add_sink("__SHARED_5V__", f"{sw_cid}-pinP0", px_sw - 16, iy)

        conns_xml.append(
            _format_item_line(
                {
                    "itemtype": "Connector",
                    "uid": f"Connector-{next_id()}",
                    "startpinid": f"{sw_cid}-switch0pinN",
                    "endpinid": f"{pd_node_cid}-0",
                    "pointList": f"{px_sw + 16},{iy},{nx_pd},{iy}",
                }
            )
        )
        conns_xml.append(
            _format_item_line(
                {
                    "itemtype": "Connector",
                    "uid": f"Connector-{next_id()}",
                    "startpinid": f"{pd_node_cid}-1",
                    "endpinid": f"{res_cid}-lPin",
                    "pointList": f"{nx_pd},{iy},{nx_pd},{iy + 8}",
                }
            )
        )
        conns_xml.append(
            _format_item_line(
                {
                    "itemtype": "Connector",
                    "uid": f"Connector-{next_id()}",
                    "startpinid": f"{res_cid}-rPin",
                    "endpinid": f"{gnd_cid}-Gnd",
                    "pointList": f"{nx_pd},{iy + 40},{nx_pd},{iy + 48}",
                }
            )
        )
        signal_sources[vname] = (f"{pd_node_cid}-2", nx_pd, iy)

    def ensure_const_source(const_name: str) -> None:
        if const_name in signal_sources:
            return
        cy = _snap4(base_y + num_in * 76 + (16 if const_name == "VCC" else 64))
        if const_name == "VCC":
            rcid = f"Rail-{next_id()}"
            items_xml.append(
                _format_item_line(
                    {
                        "itemtype": "Rail",
                        "CircId": rcid,
                        "mainComp": "false",
                        "ShowProp": "Voltage",
                        "Show_id": "false",
                        "Show_Val": "true",
                        "Pos": f"{base_x},{cy}",
                        "rotation": "0",
                        "hflip": "1",
                        "vflip": "1",
                        "label": "VCC",
                        "idLabPos": "-16,-24",
                        "labelrot": "0",
                        "valLabPos": "-28,-6",
                        "valLabRot": "0",
                        "Voltage": "5 V",
                    }
                )
            )
            signal_sources["VCC"] = (f"{rcid}-outnod", base_x + 16, cy)
        elif const_name == "GND":
            gcid = f"Ground-{next_id()}"
            items_xml.append(
                _format_item_line(
                    {
                        "itemtype": "Ground",
                        "CircId": gcid,
                        "mainComp": "false",
                        "Show_id": "false",
                        "Show_Val": "false",
                        "Pos": f"{base_x},{cy}",
                        "rotation": "0",
                        "hflip": "1",
                        "vflip": "1",
                        "label": "GND",
                        "idLabPos": "-16,8",
                        "labelrot": "0",
                        "valLabPos": "0,0",
                        "valLabRot": "0",
                    }
                )
            )
            signal_sources["GND"] = (f"{gcid}-Gnd", base_x, cy - 16)

    # 2) Lojik Kapılar (Üstünde sade '1', '2', '3'... sıra numaralarıyla!)
    bus_width = max(48, num_in * 16 + 32)
    gates_x0 = _snap4(base_x + 76 + bus_width)
    stage_step_x = 140

    for s_idx, st in enumerate(stage_keys):
        g_list = stages[st]
        gx = _snap4(gates_x0 + s_idx * stage_step_x)
        for g_idx, g in enumerate(g_list):
            gy = _snap4(base_y + g_idx * 76)
            sim_type, inverted = SIMULIDE_GATE_MAP.get(g.gate_type, ("And Gate", False))
            cid = f"{sim_type}-{next_id()}"

            attrs: Dict[str, str] = {
                "itemtype": sim_type,
                "CircId": cid,
                "mainComp": "false",
                "Show_id": "true",
                "Show_Val": "false",
                "Pos": f"{gx},{gy}",
                "rotation": "0",
                "hflip": "1",
                "vflip": "1",
                "label": str(g.number),
                "idLabPos": "-16,-24",
                "labelrot": "0",
                "valLabPos": "0,0",
                "valLabRot": "0",
                "Input_High_V": "2.5 V",
                "Input_Low_V": "2.5 V",
                "Input_Imped": "1e+14 Ω",
                "Invert_Inputs": "false",
            }
            n_in = len(g.inputs)
            if sim_type in ("And Gate", "Or Gate"):
                attrs["Num_Inputs"] = f"{max(2, n_in)} _Inputs"
            attrs.update(
                {
                    "Out_High_V": "5 V",
                    "Out_Low_V": "0 V",
                    "Out_Imped": "40 Ω",
                    "initHigh": "false",
                    "Inverted": "true" if inverted else "false",
                    "Open_Collector": "false",
                }
            )
            if sim_type == "Buffer":
                attrs["Tristate"] = "false"
            attrs.update({"Tpd_ps": "10000 ps", "Tr_ps": "3000 ps", "Tf_ps": "4000 ps"})
            items_xml.append(_format_item_line(attrs))

            signal_sources[g.gate_id] = (f"{cid}-out", gx + 16, gy)

            if sim_type == "Buffer":
                inp_sig = g.inputs[0]
                if inp_sig in ("VCC", "GND"):
                    ensure_const_source(inp_sig)
                add_sink(inp_sig, f"{cid}-in0", gx - 16, gy)
            else:
                eff_n = max(2, n_in)
                for p_i, inp_sig in enumerate(g.inputs):
                    if inp_sig in ("VCC", "GND"):
                        ensure_const_source(inp_sig)
                    py = gy - (eff_n - 1) * 4 + p_i * 8
                    add_sink(inp_sig, f"{cid}-in{p_i}", gx - 16, py)

    # 3) Çıkış Katı: 330 Ω Direnç + LED + Ground
    out_x0 = _snap4(gates_x0 + max(1, len(stage_keys)) * stage_step_x + 40)
    led_col_en = SIMULIDE_LED_COLORS.get(opts.led_color, "Yellow")

    for o_idx, oname in enumerate(circuit.output_names):
        oy = _snap4(base_y + o_idx * 76)
        drv = remap_sig.get(circuit.output_drivers[oname], circuit.output_drivers[oname])
        if drv in ("VCC", "GND"):
            ensure_const_source(drv)

        rcid = f"Resistor-{next_id()}"
        lcid = f"Led-{next_id()}"
        gcid = f"Ground-{next_id()}"

        rx = out_x0
        lx = _snap4(out_x0 + 56)
        gx_gnd = _snap4(out_x0 + 96)

        items_xml.append(
            _format_item_line(
                {
                    "itemtype": "Resistor",
                    "CircId": rcid,
                    "mainComp": "false",
                    "ShowProp": "Resistance",
                    "Show_id": "false",
                    "Show_Val": "true",
                    "Pos": f"{rx},{oy}",
                    "rotation": "0",
                    "hflip": "1",
                    "vflip": "1",
                    "label": f"R{o_idx + 1}",
                    "idLabPos": "-16,-24",
                    "labelrot": "0",
                    "valLabPos": "-14,-20",
                    "valLabRot": "0",
                    "Resistance": "330 Ω",
                }
            )
        )
        items_xml.append(
            _format_item_line(
                {
                    "itemtype": "Led",
                    "CircId": lcid,
                    "mainComp": "false",
                    "Show_id": "true",
                    "Show_Val": "false",
                    "Pos": f"{lx},{oy}",
                    "rotation": "0",
                    "hflip": "1",
                    "vflip": "1",
                    "label": oname,
                    "idLabPos": "-8,-26",
                    "labelrot": "0",
                    "valLabPos": "0,0",
                    "valLabRot": "0",
                    "Color": led_col_en,
                    "Grounded": "false",
                    "Threshold": "2.0 V",
                    "MaxCurrent": "0.03 A",
                    "Resistance": "0.6 Ω",
                }
            )
        )
        items_xml.append(
            _format_item_line(
                {
                    "itemtype": "Ground",
                    "CircId": gcid,
                    "mainComp": "false",
                    "Show_id": "false",
                    "Show_Val": "false",
                    "Pos": f"{gx_gnd},{oy + 24}",
                    "rotation": "0",
                    "hflip": "1",
                    "vflip": "1",
                    "label": gcid,
                    "idLabPos": "-16,8",
                    "labelrot": "0",
                    "valLabPos": "0,0",
                    "valLabRot": "0",
                }
            )
        )

        add_sink(drv, f"{rcid}-lPin", rx - 16, oy)
        conns_xml.append(
            _format_item_line(
                {
                    "itemtype": "Connector",
                    "uid": f"Connector-{next_id()}",
                    "startpinid": f"{rcid}-rPin",
                    "endpinid": f"{lcid}-lPin",
                    "pointList": f"{rx + 16},{oy},{lx - 16},{oy}",
                }
            )
        )
        conns_xml.append(
            _format_item_line(
                {
                    "itemtype": "Connector",
                    "uid": f"Connector-{next_id()}",
                    "startpinid": f"{lcid}-rPin",
                    "endpinid": f"{gcid}-Gnd",
                    "pointList": f"{lx + 16},{oy},{gx_gnd},{oy},{gx_gnd},{oy + 8}",
                }
            )
        )

    # 4) Tüm Sinyalleri Tekil Pin Kuralına Göre (Node-k-0/1/2 Ağacıyla) Bağla
    used_node_coords: Set[Tuple[int, int]] = set()
    gate_lane_counter = 0

    for sig_name, sinks in signal_sinks.items():
        if not sinks or sig_name not in signal_sources:
            continue
        src_pin, sx, sy = signal_sources[sig_name]
        sinks_sorted = sorted(sinks, key=lambda t: (t[2], t[1]))

        if len(sinks_sorted) == 1:
            dst_pin, dx, dy = sinks_sorted[0]
            if sig_name == "__SHARED_5V__":
                mid_x = _snap4(base_x - 48)
            elif sig_name in circuit.input_names:
                v_idx = circuit.input_names.index(sig_name)
                mid_x = _snap4(base_x + 56 + v_idx * 16)
            else:
                mid_x = _snap4((sx + dx) / 2.0)
            conns_xml.append(
                _format_item_line(
                    {
                        "itemtype": "Connector",
                        "uid": f"Connector-{next_id()}",
                        "startpinid": src_pin,
                        "endpinid": dst_pin,
                        "pointList": _ortho_points(sx, sy, dx, dy, mid_x=mid_x),
                    }
                )
            )
        else:
            if sig_name == "__SHARED_5V__":
                rail_x = _snap4(base_x - 48)
            elif sig_name in circuit.input_names:
                v_idx = circuit.input_names.index(sig_name)
                rail_x = _snap4(base_x + 56 + v_idx * 16)
            else:
                gate_lane_counter += 1
                rail_x = _snap4(sx + 16 + (gate_lane_counter % 5) * 12)

            m = len(sinks_sorted)
            node_list: List[Tuple[str, int, int]] = []
            for k in range(m - 1):
                ny = _snap4(sy if k == 0 else sinks_sorted[k][2])
                while (rail_x, ny) in used_node_coords:
                    ny += 8
                used_node_coords.add((rail_x, ny))
                ncid = f"Node-{next_id()}"
                nodes_xml.append(
                    _format_item_line({"itemtype": "Node", "CircId": ncid, "mainComp": "false", "Pos": f"{rail_x},{ny}"})
                )
                node_list.append((ncid, rail_x, ny))

            n0_id, n0_x, n0_y = node_list[0]
            conns_xml.append(
                _format_item_line(
                    {
                        "itemtype": "Connector",
                        "uid": f"Connector-{next_id()}",
                        "startpinid": src_pin,
                        "endpinid": f"{n0_id}-0",
                        "pointList": _ortho_points(sx, sy, n0_x, n0_y),
                    }
                )
            )

            for k in range(m - 2):
                nk_id, nk_x, nk_y = node_list[k]
                nk1_id, nk1_x, nk1_y = node_list[k + 1]
                dst_pin, dx, dy = sinks_sorted[k]
                conns_xml.append(
                    _format_item_line(
                        {
                            "itemtype": "Connector",
                            "uid": f"Connector-{next_id()}",
                            "startpinid": f"{nk_id}-1",
                            "endpinid": dst_pin,
                            "pointList": _ortho_points(nk_x, nk_y, dx, dy),
                        }
                    )
                )
                conns_xml.append(
                    _format_item_line(
                        {
                            "itemtype": "Connector",
                            "uid": f"Connector-{next_id()}",
                            "startpinid": f"{nk_id}-2",
                            "endpinid": f"{nk1_id}-0",
                            "pointList": _ortho_points(nk_x, nk_y, nk1_x, nk1_y),
                        }
                    )
                )

            nl_id, nl_x, nl_y = node_list[-1]
            d1_pin, d1_x, d1_y = sinks_sorted[-2]
            d2_pin, d2_x, d2_y = sinks_sorted[-1]
            conns_xml.append(
                _format_item_line(
                    {
                        "itemtype": "Connector",
                        "uid": f"Connector-{next_id()}",
                        "startpinid": f"{nl_id}-1",
                        "endpinid": d1_pin,
                        "pointList": _ortho_points(nl_x, nl_y, d1_x, d1_y),
                    }
                )
            )
            conns_xml.append(
                _format_item_line(
                    {
                        "itemtype": "Connector",
                        "uid": f"Connector-{next_id()}",
                        "startpinid": f"{nl_id}-2",
                        "endpinid": d2_pin,
                        "pointList": _ortho_points(nl_x, nl_y, d2_x, d2_y),
                    }
                )
            )

    anim_flag = "1" if opts.animate_wires else "0"
    header = (
        f'<circuit version="" rev="2224" stepSize="1000000" stepsPS="1000000" '
        f'NLsteps="100000" reaStep="1000000" animate="{anim_flag}" >'
    )
    all_blocks = [header, ""] + items_xml + [""] + nodes_xml + [""] + conns_xml + ["", "</circuit>", ""]
    return "\n".join(all_blocks)
