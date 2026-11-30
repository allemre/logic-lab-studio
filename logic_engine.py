"""
Logic Lab Studio - Boolean Cebri, Quine-McCluskey Sadeleştirici ve Kapı Kısıtlamalı Sentez Motoru
1..6 giriş (2..64 satır Truth Table), 1..12 çıkış ve kullanıcının seçtiği kapı kümesine
(AND, OR, NOT, NAND, NOR, XOR, XNOR + isteğe bağlı 2-girişli kapı sınırı) göre %100 doğrulamalı devre üretir.
"""

from __future__ import annotations

import itertools
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Set, Tuple


ALL_GATE_TYPES = ("AND", "OR", "NOT", "NAND", "NOR", "XOR", "XNOR")
MAX_OUTPUTS = 12


@dataclass(frozen=True)
class ExprNode:
    """Boolean AST düğümü: kind in ('CONST', 'VAR', 'NOT', 'AND', 'OR', 'NAND', 'NOR', 'XOR', 'XNOR')."""

    kind: str
    value: str = ""  # VAR adı veya CONST ('0'/'1')
    children: Tuple["ExprNode", ...] = ()

    def evaluate(self, env: Dict[str, int]) -> int:
        k = self.kind
        if k == "CONST":
            return 1 if self.value == "1" else 0
        if k == "VAR":
            return int(env.get(self.value, 0)) & 1
        if k == "NOT":
            return 1 - self.children[0].evaluate(env)
        vals = [c.evaluate(env) for c in self.children]
        if k == "AND":
            return 1 if all(v == 1 for v in vals) else 0
        if k == "NAND":
            return 0 if all(v == 1 for v in vals) else 1
        if k == "OR":
            return 1 if any(v == 1 for v in vals) else 0
        if k == "NOR":
            return 0 if any(v == 1 for v in vals) else 1
        if k == "XOR":
            res = 0
            for v in vals:
                res ^= v
            return res
        if k == "XNOR":
            res = 0
            for v in vals:
                res ^= v
            return 1 - res
        raise ValueError(f"Bilinmeyen düğüm tipi: {k}")

    def to_formula(self) -> str:
        k = self.kind
        if k == "CONST":
            return self.value
        if k == "VAR":
            return self.value
        if k == "NOT":
            ch = self.children[0]
            if ch.kind in ("VAR", "CONST"):
                return f"{ch.to_formula()}'"
            return f"({ch.to_formula()})'"
        if k == "AND":
            parts = []
            for c in self.children:
                s = c.to_formula()
                if c.kind in ("OR", "XOR", "XNOR", "NOR", "NAND"):
                    s = f"({s})"
                parts.append(s)
            return "·".join(parts)
        if k == "OR":
            return " + ".join(c.to_formula() for c in self.children)
        if k == "XOR":
            return " ^ ".join(
                f"({c.to_formula()})" if c.kind in ("OR", "NOR", "NAND") else c.to_formula()
                for c in self.children
            )
        if k == "XNOR":
            return " XNOR ".join(
                f"({c.to_formula()})" if c.kind in ("OR", "NOR", "NAND") else c.to_formula()
                for c in self.children
            )
        if k in ("NAND", "NOR"):
            inner = ", ".join(c.to_formula() for c in self.children)
            return f"{k}({inner})"
        return k


@dataclass
class GateInstance:
    gate_id: str          # örn. "G1"
    gate_type: str        # AND, OR, NOT, NAND, NOR, XOR, XNOR
    inputs: List[str]     # Sinyal isimleri: giriş değişkeni ("A"), sabit ("VCC"/"GND") veya başka kapı ("G1")
    stage: int = 0        # Soldan sağa katman indeksi (0..K)
    number: int = 1       # Öğrencinin şemada göreceği sıra numarası: 1, 2, 3, 4...
    ic_hint: str = ""     # örn. "7408 (Pin 1,2→3)"


@dataclass
class SynthesizedCircuit:
    input_names: List[str]
    output_names: List[str]
    gates: List[GateInstance]
    output_drivers: Dict[str, str]          # output_name -> signal_name ("U4", "A", "VCC", "GND")
    minimized_equations: Dict[str, str]     # SOP / okunaklı denklem
    mapped_equations: Dict[str, str]        # Seçilen kapılarla elde edilen denklem
    gate_counts: Dict[str, int] = field(default_factory=dict)
    is_sequential: bool = False             # Flip-Flop / Latch geri beslemeli ardışıl devre mi?
    circuit_title: str = ""                 # Örn: "Master-Slave JK Flip-Flop (Pr & Cr)"

    def _eval_single_gate(self, g: GateInstance, sig: Dict[str, int]) -> int:
        in_vals = [sig.get(inp, 0) for inp in g.inputs]
        gt = g.gate_type
        if gt == "NOT":
            return 1 - (in_vals[0] if in_vals else 0)
        if gt == "AND":
            return 1 if all(v == 1 for v in in_vals) else 0
        if gt == "NAND":
            return 0 if all(v == 1 for v in in_vals) else 1
        if gt == "OR":
            return 1 if any(v == 1 for v in in_vals) else 0
        if gt == "NOR":
            return 0 if any(v == 1 for v in in_vals) else 1
        if gt == "XOR":
            val = 0
            for v in in_vals:
                val ^= v
            return val
        if gt == "XNOR":
            val = 0
            for v in in_vals:
                val ^= v
            return 1 - val
        return 0

    def default_initial_signals(self) -> Dict[str, int]:
        """Ardışıl (Flip-Flop / Latch) devreler için kararlı Q=0, Q'=1 başlangıç belleği üretir."""
        init_sig: Dict[str, int] = {"GND": 0, "0": 0, "VCC": 1, "1": 1}
        q_drivers = {
            drv
            for oname, drv in self.output_drivers.items()
            if not (oname.endswith("'") or "bar" in oname.lower() or oname.lower().endswith("n"))
        }
        comp_drivers = {
            drv
            for oname, drv in self.output_drivers.items()
            if oname.endswith("'") or "bar" in oname.lower() or oname.lower().endswith("n")
        }
        for g in self.gates:
            if g.gate_id in comp_drivers:
                init_sig[g.gate_id] = 1
            elif g.gate_id in q_drivers:
                init_sig[g.gate_id] = 0
            else:
                # Ara kapılar için NAND mandal tutma seviyesi (1), NOR için (0) başlat
                init_sig[g.gate_id] = 1 if g.gate_type == "NAND" else 0
        return init_sig

    def evaluate_state(
        self,
        input_bits: Dict[str, int],
        prev_signals: Optional[Dict[str, int]] = None,
    ) -> Tuple[Dict[str, int], Dict[str, int]]:
        """
        Verilen giriş bitleri için tüm sinyallerin (kapı çıkışları dahil) ve devre çıkışlarının
        0/1 değerlerini hesaplar. Geri beslemeli (Flip-Flop / Latch) devrelerde prev_signals
        bellek durumundan başlayarak katman sıralı Gauss-Seidel yakınsaması uygular.
        Dönüş: (signal_values, output_values)
        """
        sig: Dict[str, int] = {"GND": 0, "0": 0, "VCC": 1, "1": 1}
        if prev_signals:
            for k, v in prev_signals.items():
                sig[k] = 1 if v else 0
        elif self.is_sequential:
            sig.update(self.default_initial_signals())

        for name in self.input_names:
            sig[name] = 1 if input_bits.get(name, 0) else 0

        if not self.is_sequential:
            for g in self.gates:
                sig[g.gate_id] = self._eval_single_gate(g, sig)
        else:
            ordered = sorted(self.gates, key=lambda x: (x.stage, x.number))
            for _ in range(48):
                changed = False
                for oname, drv in self.output_drivers.items():
                    if drv in sig:
                        sig[oname] = sig[drv]
                for g in ordered:
                    new_v = self._eval_single_gate(g, sig)
                    if sig.get(g.gate_id) != new_v:
                        sig[g.gate_id] = new_v
                        changed = True
                for oname, drv in self.output_drivers.items():
                    if drv in sig:
                        sig[oname] = sig[drv]
                if not changed:
                    break

        out_vals = {out_name: sig.get(drv, 0) for out_name, drv in self.output_drivers.items()}
        for out_name, val in out_vals.items():
            sig[out_name] = val
        return sig, out_vals


# ==============================================================================
# 1) BOOLEAN DENKLEM & MINTERM AYRIŞTIRICI (PARSER)
# ==============================================================================

def parse_minterm_spec(expr: str, num_vars: int) -> Optional[Tuple[Set[int], Set[int]]]:
    """
    'Σm(1,3,5,7) + d(2,6)' veya 'm(0, 2, 4)' gibi minterm ifadelerini çözer.
    Maxterm 'ΠM(0,1,4)' biçimini de destekler.
    """
    s = expr.strip()
    max_idx = (1 << num_vars) - 1

    m_match = re.search(r"(?:[Σ∑]\s*m|minterms?|(?<![A-Za-z0-9_])m)\s*\(([\d,\s\-]+)\)", s, re.IGNORECASE)
    big_m_match = re.search(r"(?:[Π∏]\s*M|maxterms?|(?<![A-Za-z0-9_])M)\s*\(([\d,\s\-]+)\)", s)
    d_match = re.search(r"(?:[Σ∑]?\s*d|dontcare)\s*\(([\d,\s\-]+)\)", s, re.IGNORECASE)

    def _extract_nums(raw: str) -> Set[int]:
        out: Set[int] = set()
        for part in raw.split(","):
            part = part.strip()
            if not part:
                continue
            if "-" in part:
                a, b = part.split("-", 1)
                if a.strip().isdigit() and b.strip().isdigit():
                    lo, hi = int(a.strip()), int(b.strip())
                    for k in range(min(lo, hi), max(lo, hi) + 1):
                        if 0 <= k <= max_idx:
                            out.add(k)
            elif part.isdigit():
                v = int(part)
                if 0 <= v <= max_idx:
                    out.add(v)
        return out

    dont_cares = _extract_nums(d_match.group(1)) if d_match else set()
    if m_match:
        ones = _extract_nums(m_match.group(1)) - dont_cares
        return ones, dont_cares
    if big_m_match:
        zeros = _extract_nums(big_m_match.group(1))
        all_idx = set(range(1 << num_vars))
        ones = all_idx - zeros - dont_cares
        return ones, dont_cares
    return None


def _tokenize_boolean(expr: str, var_names: Sequence[str]) -> List[Tuple[str, str]]:
    s = expr.strip()
    # Unicode sembollerini standartlaştır
    replacements = {
        "’": "'",
        "‘": "'",
        "`": "'",
        "′": "'",
        "¬": "~",
        "!": "~",
        "⊕": "^",
        "⊙": "@",
        "·": "*",
        "•": "*",
        "×": "*",
        "∧": "*",
        "∨": "+",
        "∣": "+",
        "|": "+",
        "&": "*",
        ".": "*",
    }
    for k, v in replacements.items():
        s = s.replace(k, v)

    # Kelime operatörlerini dönüştür (büyük/küçük harf duyarsız, ama tek harfli değişkenleri bozmadan)
    s = re.sub(r"\bXNOR\b", " @ ", s, flags=re.IGNORECASE)
    s = re.sub(r"\bXOR\b", " ^ ", s, flags=re.IGNORECASE)
    s = re.sub(r"\bNAND\b", " NAND ", s, flags=re.IGNORECASE)
    s = re.sub(r"\bNOR\b", " NOR ", s, flags=re.IGNORECASE)
    s = re.sub(r"\bAND\b", " * ", s, flags=re.IGNORECASE)
    s = re.sub(r"\bOR\b", " + ", s, flags=re.IGNORECASE)
    s = re.sub(r"\bNOT\b", " ~ ", s, flags=re.IGNORECASE)

    # Uzun değişken isimlerini önce eşleştir (örn. Cin, A0, X1 vs A, B, C)
    sorted_vars = sorted(var_names, key=len, reverse=True)
    tokens: List[Tuple[str, str]] = []
    i = 0
    n = len(s)

    while i < n:
        ch = s[i]
        if ch.isspace():
            i += 1
            continue
        if s[i : i + 4].upper() == "NAND" and (i + 4 == n or not s[i + 4].isalnum()):
            tokens.append(("FUNC", "NAND"))
            i += 4
            continue
        if s[i : i + 3].upper() == "NOR" and (i + 3 == n or not s[i + 3].isalnum()):
            tokens.append(("FUNC", "NOR"))
            i += 3
            continue

        matched_var = None
        for v in sorted_vars:
            if s[i : i + len(v)].lower() == v.lower():
                # Eğer çok harfli bir değişken varsa (örn. Cin), arkasından alfanümerik gelmemeli;
                # tek harfli değişkense (A, B, C) bitişik yazımı ("AB'C") desteklemek için doğrudan kabul et!
                if len(v) == 1 or (i + len(v) == n or not s[i + len(v)].isalnum()):
                    matched_var = v
                    break
        if matched_var is not None:
            tokens.append(("VAR", matched_var))
            i += len(matched_var)
            continue

        if ch in ("0", "1"):
            tokens.append(("CONST", ch))
            i += 1
        elif ch == "(":
            tokens.append(("LP", "("))
            i += 1
        elif ch == ")":
            tokens.append(("RP", ")"))
            i += 1
        elif ch == ",":
            tokens.append(("COMMA", ","))
            i += 1
        elif ch == "'":
            tokens.append(("POST_NOT", "'"))
            i += 1
        elif ch == "~":
            tokens.append(("PRE_NOT", "~"))
            i += 1
        elif ch in ("*", "+", "^", "@"):
            tokens.append(("OP", ch))
            i += 1
        elif ch.isalpha():
            # Tanımlı listede olmayan tek harfli değişken varsa büyük harfiyle yakala
            tokens.append(("VAR", ch.upper()))
            i += 1
        else:
            raise ValueError(f"Denklemde geçersiz karakter: '{ch}'")

    # Örtük çarpma (implicit AND) ekle: örn. A B -> A * B, A' B -> A' * B, ) ( -> ) * (, A ( -> A * (
    out: List[Tuple[str, str]] = []
    for idx, tok in enumerate(tokens):
        out.append(tok)
        if idx + 1 < len(tokens):
            cur_t, _ = tok
            nxt_t, _ = tokens[idx + 1]
            left_ends_term = cur_t in ("VAR", "CONST", "RP", "POST_NOT")
            right_starts_term = nxt_t in ("VAR", "CONST", "LP", "PRE_NOT", "FUNC")
            if left_ends_term and right_starts_term:
                out.append(("OP", "*"))
    return out


def parse_boolean_expression(expr: str, var_names: Sequence[str]) -> ExprNode:
    """Boolean denklemini ExprNode ağacına dönüştürür."""
    clean = expr.strip()
    if "=" in clean:
        clean = clean.split("=", 1)[1].strip()
    if not clean:
        return ExprNode("CONST", "0")

    tokens = _tokenize_boolean(clean, var_names)
    pos = 0

    def peek() -> Optional[Tuple[str, str]]:
        return tokens[pos] if pos < len(tokens) else None

    def consume() -> Tuple[str, str]:
        nonlocal pos
        tok = tokens[pos]
        pos += 1
        return tok

    def parse_or() -> ExprNode:
        node = parse_xor()
        items = [node]
        while peek() == ("OP", "+"):
            consume()
            items.append(parse_xor())
        return items[0] if len(items) == 1 else ExprNode("OR", children=tuple(items))

    def parse_xor() -> ExprNode:
        node = parse_and()
        while peek() in (("OP", "^"), ("OP", "@")):
            _, op = consume()
            rhs = parse_and()
            kind = "XOR" if op == "^" else "XNOR"
            node = ExprNode(kind, children=(node, rhs))
        return node

    def parse_and() -> ExprNode:
        node = parse_unary()
        items = [node]
        while peek() == ("OP", "*"):
            consume()
            items.append(parse_unary())
        return items[0] if len(items) == 1 else ExprNode("AND", children=tuple(items))

    def parse_unary() -> ExprNode:
        if peek() == ("PRE_NOT", "~"):
            consume()
            return ExprNode("NOT", children=(parse_unary(),))
        node = parse_primary()
        while peek() == ("POST_NOT", "'"):
            consume()
            node = ExprNode("NOT", children=(node,))
        return node

    def parse_primary() -> ExprNode:
        tok = peek()
        if tok is None:
            raise ValueError("Denklem beklenmedik şekilde bitti.")
        t_type, t_val = tok
        if t_type == "FUNC":
            consume()
            if peek() != ("LP", "("):
                raise ValueError(f"{t_val} fonksiyonundan sonra '(' bekleniyor.")
            consume()
            args = [parse_or()]
            while peek() == ("COMMA", ","):
                consume()
                args.append(parse_or())
            if peek() != ("RP", ")"):
                raise ValueError(f"{t_val}(...) kapanış parantezi eksik.")
            consume()
            if len(args) == 1:
                return ExprNode("NOT", children=(args[0],))
            return ExprNode(t_val, children=tuple(args))
        if t_type == "LP":
            consume()
            inner = parse_or()
            if peek() != ("RP", ")"):
                raise ValueError("Kapanış parantezi ')' eksik.")
            consume()
            return inner
        if t_type == "VAR":
            consume()
            return ExprNode("VAR", value=t_val)
        if t_type == "CONST":
            consume()
            return ExprNode("CONST", value=t_val)
        raise ValueError(f"Beklenmeyen sembol: '{t_val}'")

    root = parse_or()
    if pos != len(tokens):
        raise ValueError(f"Denklem sonunda çözümlenemeyen ifade: '{tokens[pos][1]}'")
    return root


# ==============================================================================
# 2) QUINE-McCLUSKEY + PETRICK EN SADE SOP / POS SADELEŞTİRİCİ (1..6 DEĞİŞKEN)
# ==============================================================================

def _combine_implicants(a: str, b: str) -> Optional[str]:
    diff = 0
    res = []
    for ca, cb in zip(a, b):
        if ca == cb:
            res.append(ca)
        elif ca != "-" and cb != "-":
            diff += 1
            if diff > 1:
                return None
            res.append("-")
        else:
            return None
    return "".join(res) if diff == 1 else None


def _covers(implicant: str, minterm: int, num_vars: int) -> bool:
    bits = format(minterm, f"0{num_vars}b")
    return all(ic == "-" or ic == bc for ic, bc in zip(implicant, bits))


def quine_mccluskey_implicants(
    ones: Set[int], dont_cares: Set[int], num_vars: int
) -> List[str]:
    """En az terimli ve en az literalli asal bileşen (prime implicant) kümesini bulur."""
    if not ones:
        return []
    all_terms = ones | dont_cares
    if len(all_terms) == (1 << num_vars):
        return ["-" * num_vars]

    current = {format(m, f"0{num_vars}b") for m in all_terms}
    primes: Set[str] = set()

    while current:
        next_gen: Set[str] = set()
        used: Set[str] = set()
        by_ones: Dict[int, List[str]] = {}
        for imp in current:
            by_ones.setdefault(imp.count("1"), []).append(imp)

        keys = sorted(by_ones.keys())
        for k in keys:
            if k + 1 not in by_ones:
                continue
            for a in by_ones[k]:
                for b in by_ones[k + 1]:
                    merged = _combine_implicants(a, b)
                    if merged is not None:
                        used.add(a)
                        used.add(b)
                        next_gen.add(merged)

        for imp in current:
            if imp not in used:
                primes.add(imp)
        current = next_gen

    prime_list = sorted(primes, key=lambda s: (num_vars - s.count("-"), s))
    uncovered = set(ones)
    chosen: List[str] = []

    # Önce mutlak gerekli (essential) asal bileşenleri seç
    while uncovered:
        essential_found = False
        for m in list(uncovered):
            cov = [p for p in prime_list if _covers(p, m, num_vars)]
            if len(cov) == 1:
                p0 = cov[0]
                if p0 not in chosen:
                    chosen.append(p0)
                uncovered -= {x for x in uncovered if _covers(p0, x, num_vars)}
                essential_found = True
        if essential_found or not uncovered:
            if not uncovered:
                break

        # Kalan mintermler için Petrick / dal-sınır seçimi (6 değişkende çok hızlı)
        rem_primes = [
            p for p in prime_list
            if p not in chosen and any(_covers(p, m, num_vars) for m in uncovered)
        ]
        if not rem_primes:
            break

        # Küçük kalan kümelerde kesin en küçük örtüyü bul, büyükse açgözlü en çok örten + en kısa
        if len(rem_primes) <= 18 and len(uncovered) <= 24:
            best_subset: Optional[Tuple[str, ...]] = None
            best_cost = (9999, 9999)
            cov_masks = {
                p: {m for m in uncovered if _covers(p, m, num_vars)} for p in rem_primes
            }
            for r in range(1, len(rem_primes) + 1):
                if r > best_cost[0]:
                    break
                for comb in itertools.combinations(rem_primes, r):
                    merged_cov: Set[int] = set()
                    for p in comb:
                        merged_cov |= cov_masks[p]
                    if merged_cov >= uncovered:
                        lit_cost = sum(num_vars - p.count("-") for p in comb)
                        cost = (r, lit_cost)
                        if cost < best_cost:
                            best_cost = cost
                            best_subset = comb
                if best_subset is not None:
                    break
            if best_subset is not None:
                chosen.extend(best_subset)
                break

        best_p = max(
            rem_primes,
            key=lambda p: (
                sum(1 for m in uncovered if _covers(p, m, num_vars)),
                p.count("-"),
            ),
        )
        chosen.append(best_p)
        uncovered -= {m for m in uncovered if _covers(best_p, m, num_vars)}

    return chosen


def minimize_to_sop_ast(
    ones: Set[int], dont_cares: Set[int], var_names: Sequence[str]
) -> ExprNode:
    num_vars = len(var_names)
    if not ones:
        return ExprNode("CONST", "0")
    if len(ones | dont_cares) == (1 << num_vars):
        return ExprNode("CONST", "1")

    imps = quine_mccluskey_implicants(ones, dont_cares, num_vars)
    if imps == ["-" * num_vars]:
        return ExprNode("CONST", "1")

    terms: List[ExprNode] = []
    for imp in imps:
        lits: List[ExprNode] = []
        for ch, vname in zip(imp, var_names):
            if ch == "1":
                lits.append(ExprNode("VAR", vname))
            elif ch == "0":
                lits.append(ExprNode("NOT", children=(ExprNode("VAR", vname),)))
        if not lits:
            return ExprNode("CONST", "1")
        terms.append(lits[0] if len(lits) == 1 else ExprNode("AND", children=tuple(lits)))

    return terms[0] if len(terms) == 1 else ExprNode("OR", children=tuple(terms))


def minimize_to_pos_ast(
    ones: Set[int], dont_cares: Set[int], var_names: Sequence[str]
) -> ExprNode:
    """Sıfırlar üzerinde Quine-McCluskey çalıştırıp De Morgan ile en sade POS ağacını üretir."""
    num_vars = len(var_names)
    all_idx = set(range(1 << num_vars))
    zeros = all_idx - ones - dont_cares
    if not zeros:
        return ExprNode("CONST", "1")
    if len(zeros | dont_cares) == (1 << num_vars):
        return ExprNode("CONST", "0")

    imps = quine_mccluskey_implicants(zeros, dont_cares, num_vars)
    if imps == ["-" * num_vars]:
        return ExprNode("CONST", "0")

    clauses: List[ExprNode] = []
    for imp in imps:
        lits: List[ExprNode] = []
        for ch, vname in zip(imp, var_names):
            # Sıfır asal bileşeninin tümleyeni: '1' -> V', '0' -> V
            if ch == "1":
                lits.append(ExprNode("NOT", children=(ExprNode("VAR", vname),)))
            elif ch == "0":
                lits.append(ExprNode("VAR", vname))
        if not lits:
            return ExprNode("CONST", "0")
        clauses.append(lits[0] if len(lits) == 1 else ExprNode("OR", children=tuple(lits)))

    return clauses[0] if len(clauses) == 1 else ExprNode("AND", children=tuple(clauses))


def _detect_pure_xor_xnor(
    ones: Set[int], dont_cares: Set[int], var_names: Sequence[str]
) -> Optional[ExprNode]:
    """Eğer fonksiyon saf eşlik (XOR / XNOR) ise doğrudan sade XOR/XNOR ağacı döndürür."""
    n = len(var_names)
    if n < 2 or not ones:
        return None
    # Hangi değişken alt kümesinin XOR/XNOR'u olduğunu kontrol et (2..n değişken)
    for r in range(2, n + 1):
        for idxs in itertools.combinations(range(n), r):
            for invert in (False, True):
                ok = True
                for row in range(1 << n):
                    if row in dont_cares:
                        continue
                    bits = [(row >> (n - 1 - i)) & 1 for i in idxs]
                    parity = 0
                    for b in bits:
                        parity ^= b
                    if invert:
                        parity = 1 - parity
                    expected = 1 if row in ones else 0
                    if parity != expected:
                        ok = False
                        break
                if ok:
                    vnodes = tuple(ExprNode("VAR", var_names[i]) for i in idxs)
                    if not invert:
                        return ExprNode("XOR", children=vnodes)
                    return ExprNode("XNOR", children=vnodes)
    return None


# ==============================================================================
# 3) KULLANICININ SEÇTİĞİ KAPILARA GÖRE TEKNOLOJİ EŞLEME (TECHNOLOGY MAPPER)
# ==============================================================================

def _simplify_double_not(node: ExprNode) -> ExprNode:
    if node.kind == "NOT" and node.children[0].kind == "NOT":
        return _simplify_double_not(node.children[0].children[0])
    if node.children:
        return ExprNode(node.kind, node.value, tuple(_simplify_double_not(c) for c in node.children))
    return node


def _split_fanin(node: ExprNode, max_fanin: Optional[int]) -> ExprNode:
    """Çok girişli kapıları (örn. 4 girişli AND) isteğe bağlı olarak 2 girişli kapı ağacına böler."""
    if not node.children:
        return node
    kids = tuple(_split_fanin(c, max_fanin) for c in node.children)
    node = ExprNode(node.kind, node.value, kids)

    if max_fanin is None or max_fanin < 2 or len(kids) <= max_fanin:
        return node

    if node.kind in ("AND", "OR", "XOR"):
        cur = list(kids)
        while len(cur) > 1:
            nxt = []
            for i in range(0, len(cur), max_fanin):
                chunk = cur[i : i + max_fanin]
                nxt.append(chunk[0] if len(chunk) == 1 else ExprNode(node.kind, children=tuple(chunk)))
            cur = nxt
        return cur[0]

    if node.kind == "NAND":
        # NAND(a,b,c) = NOT(AND(a,b,c)) -> önce AND ağacını böl, en dışını NAND yap
        and_tree = _split_fanin(ExprNode("AND", children=kids), max_fanin)
        return ExprNode("NOT", children=(and_tree,))

    if node.kind == "NOR":
        or_tree = _split_fanin(ExprNode("OR", children=kids), max_fanin)
        return ExprNode("NOT", children=(or_tree,))

    if node.kind == "XNOR":
        xor_tree = _split_fanin(ExprNode("XOR", children=kids), max_fanin)
        return ExprNode("NOT", children=(xor_tree,))

    return node


def map_ast_to_allowed_gates(
    node: ExprNode,
    allowed_gates: Set[str],
    max_fanin: Optional[int] = None,
) -> ExprNode:
    """
    Herhangi bir Boolean AST ağacını YALNIZCA allowed_gates kümesindeki kapıları kullanacak
    şekilde matematiksel olarak eşdeğer devre ağacına dönüştürür.
    """
    allowed = {g.upper() for g in allowed_gates if g.upper() in ALL_GATE_TYPES}
    if not allowed:
        raise ValueError("En az bir kapı türü seçmelisiniz (örn. NAND veya AND+OR+NOT).")

    # Tam fonksiyonel bütünlük kontrolü (sabit veya tek değişken değilse)
    def make_not(x: ExprNode) -> ExprNode:
        x = _simplify_double_not(x)
        if x.kind == "CONST":
            return ExprNode("CONST", "0" if x.value == "1" else "1")
        if x.kind == "NOT":
            return x.children[0]
        if "NOT" in allowed:
            return ExprNode("NOT", children=(x,))
        if "NAND" in allowed:
            return ExprNode("NAND", children=(x, x))
        if "NOR" in allowed:
            return ExprNode("NOR", children=(x, x))
        if "XOR" in allowed:
            return ExprNode("XOR", children=(x, ExprNode("CONST", "1")))
        if "XNOR" in allowed:
            return ExprNode("XNOR", children=(x, ExprNode("CONST", "0")))
        raise ValueError(
            f"Seçilen kapılar ({', '.join(sorted(allowed))}) tümleme (ters alma / NOT) işlemi üretemiyor! "
            "Lütfen NOT, NAND, NOR, XOR veya XNOR kapılarından en az birini ekleyin."
        )

    def make_and(args: Sequence[ExprNode]) -> ExprNode:
        if len(args) == 1:
            return args[0]
        if "AND" in allowed:
            return ExprNode("AND", children=tuple(args))
        if "NAND" in allowed:
            return make_not(ExprNode("NAND", children=tuple(args)))
        if "OR" in allowed:
            return make_not(ExprNode("OR", children=tuple(make_not(a) for a in args)))
        if "NOR" in allowed:
            return ExprNode("NOR", children=tuple(make_not(a) for a in args))
        raise ValueError(
            f"Seçilen kapılar ({', '.join(sorted(allowed))}) VE (AND) işlemi üretemiyor! "
            "AND, NAND, OR+NOT veya NOR kapılarından birini seçin."
        )

    def make_or(args: Sequence[ExprNode]) -> ExprNode:
        if len(args) == 1:
            return args[0]
        if "OR" in allowed:
            return ExprNode("OR", children=tuple(args))
        if "NOR" in allowed:
            return make_not(ExprNode("NOR", children=tuple(args)))
        if "NAND" in allowed:
            return ExprNode("NAND", children=tuple(make_not(a) for a in args))
        if "AND" in allowed:
            return make_not(ExprNode("AND", children=tuple(make_not(a) for a in args)))
        raise ValueError(
            f"Seçilen kapılar ({', '.join(sorted(allowed))}) VEYA (OR) işlemi üretemiyor! "
            "OR, NOR, NAND veya AND+NOT kapılarından birini seçin."
        )

    def make_xor2(a: ExprNode, b: ExprNode) -> ExprNode:
        if "XOR" in allowed:
            return ExprNode("XOR", children=(a, b))
        if "XNOR" in allowed:
            return make_not(ExprNode("XNOR", children=(a, b)))
        if "NAND" in allowed and "AND" not in allowed and "OR" not in allowed:
            # Klasik 4-NAND XOR devresi!
            n1 = ExprNode("NAND", children=(a, b))
            n2 = ExprNode("NAND", children=(a, n1))
            n3 = ExprNode("NAND", children=(b, n1))
            return ExprNode("NAND", children=(n2, n3))
        return make_or([make_and([a, make_not(b)]), make_and([make_not(a), b])])

    # Önce fan-in sınırı varsa standart kapıları böl
    prepared = _split_fanin(_simplify_double_not(node), max_fanin)

    def convert(n: ExprNode) -> ExprNode:
        k = n.kind
        if k in ("CONST", "VAR"):
            return n
        if k == "NOT":
            inner = n.children[0]
            # NAND/NOR sadeleştirmesi: NOT(AND(...)) -> NAND(...), NOT(OR(...)) -> NOR(...)
            if inner.kind == "AND" and "NAND" in allowed and (max_fanin is None or len(inner.children) <= max_fanin):
                return ExprNode("NAND", children=tuple(convert(c) for c in inner.children))
            if inner.kind == "OR" and "NOR" in allowed and (max_fanin is None or len(inner.children) <= max_fanin):
                return ExprNode("NOR", children=tuple(convert(c) for c in inner.children))
            return make_not(convert(inner))

        # Özel 2-seviyeli klasik NAND-NAND dönüşümü: OR(AND(...), b, ...) -> NAND(NAND(...), NOT(b), ...)
        if k == "OR" and "OR" not in allowed and "NAND" in allowed and (max_fanin is None or len(n.children) <= max_fanin):
            nand_inputs = []
            for ch in n.children:
                if ch.kind == "AND" and (max_fanin is None or len(ch.children) <= max_fanin):
                    nand_inputs.append(ExprNode("NAND", children=tuple(convert(x) for x in ch.children)))
                elif ch.kind == "NOT":
                    nand_inputs.append(convert(ch.children[0]))
                else:
                    nand_inputs.append(make_not(convert(ch)))
            return ExprNode("NAND", children=tuple(nand_inputs))

        # Özel 2-seviyeli klasik NOR-NOR dönüşümü: AND(OR(...), b, ...) -> NOR(NOR(...), NOT(b), ...)
        if k == "AND" and "AND" not in allowed and "NOR" in allowed and (max_fanin is None or len(n.children) <= max_fanin):
            nor_inputs = []
            for ch in n.children:
                if ch.kind == "OR" and (max_fanin is None or len(ch.children) <= max_fanin):
                    nor_inputs.append(ExprNode("NOR", children=tuple(convert(x) for x in ch.children)))
                elif ch.kind == "NOT":
                    nor_inputs.append(convert(ch.children[0]))
                else:
                    nor_inputs.append(make_not(convert(ch)))
            return ExprNode("NOR", children=tuple(nor_inputs))

        kids = [convert(c) for c in n.children]
        if k in allowed and (max_fanin is None or len(kids) <= max_fanin):
            return ExprNode(k, children=tuple(kids))

        if k == "AND":
            return make_and(kids)
        if k == "OR":
            return make_or(kids)
        if k == "NAND":
            return make_not(make_and(kids))
        if k == "NOR":
            return make_not(make_or(kids))
        if k == "XOR":
            acc = kids[0]
            for nxt in kids[1:]:
                acc = make_xor2(acc, nxt)
            return acc
        if k == "XNOR":
            acc = kids[0]
            for nxt in kids[1:]:
                acc = make_xor2(acc, nxt)
            return make_not(acc)
        return n

    mapped = convert(prepared)

    # Eğer dönüştürme sırasında çok girişli yeni kapı oluştuysa ve max_fanin aktifse tekrar böl
    if max_fanin is not None and max_fanin >= 2:
        def enforce_fanin(x: ExprNode) -> ExprNode:
            if not x.children:
                return x
            ch = [enforce_fanin(c) for c in x.children]
            if len(ch) <= max_fanin:
                return ExprNode(x.kind, x.value, tuple(ch))
            if x.kind in ("AND", "OR", "XOR") and x.kind in allowed:
                return _split_fanin(ExprNode(x.kind, children=tuple(ch)), max_fanin)
            if x.kind == "NAND" and "NAND" in allowed:
                cur = ch
                while len(cur) > max_fanin:
                    nxt = []
                    for i in range(0, len(cur), max_fanin):
                        part = cur[i : i + max_fanin]
                        if len(part) == 1:
                            nxt.append(part[0])
                        else:
                            nd = ExprNode("NAND", children=tuple(part))
                            nxt.append(make_not(nd))
                    cur = nxt
                return make_not(cur[0]) if len(cur) == 1 else ExprNode("NAND", children=tuple(cur))
            if x.kind == "NOR" and "NOR" in allowed:
                cur = ch
                while len(cur) > max_fanin:
                    nxt = []
                    for i in range(0, len(cur), max_fanin):
                        part = cur[i : i + max_fanin]
                        if len(part) == 1:
                            nxt.append(part[0])
                        else:
                            nr = ExprNode("NOR", children=tuple(part))
                            nxt.append(make_not(nr))
                    cur = nxt
                return make_not(cur[0]) if len(cur) == 1 else ExprNode("NOR", children=tuple(cur))
            return ExprNode(x.kind, x.value, tuple(ch))

        mapped = enforce_fanin(mapped)

    return mapped


# ==============================================================================
# 4) NETLIST OLUŞTURUCU (ORTAK ALT-İFADE PAYLAŞIMI + KATMAN SIRALAMA + DOĞRULAMA)
# ==============================================================================

def synthesize_from_truth_table(
    input_names: Sequence[str],
    output_names: Sequence[str],
    table_outputs: Dict[str, List[str]],
    allowed_gates: Sequence[str],
    max_fanin: Optional[int] = None,
    custom_asts: Optional[Dict[str, ExprNode]] = None,
) -> SynthesizedCircuit:
    """
    Truth table (0 / 1 / X) verisinden veya verilen özel AST'den:
    1) En sade Boolean denklemlerini bulur,
    2) Yalnızca seçilen kapılara (allowed_gates) dönüştürür,
    3) Ortak kapıları birleştirip (CSE) katmanlı netlist üretir,
    4) Tüm 2^N satırda %100 doğruluk kontrolü yapar.
    """
    in_list = list(input_names)
    out_list = list(output_names)
    num_vars = len(in_list)
    num_rows = 1 << num_vars
    allowed_set = {g.upper() for g in allowed_gates if g.upper() in ALL_GATE_TYPES}
    if not allowed_set:
        raise ValueError("En az bir kapı seçmelisiniz.")

    prefer_pos = ("NOR" in allowed_set and "OR" not in allowed_set and "NAND" not in allowed_set)
    minimized_eqs: Dict[str, str] = {}
    mapped_eqs: Dict[str, str] = {}
    mapped_roots: Dict[str, ExprNode] = {}

    for out_name in out_list:
        col = table_outputs.get(out_name, ["0"] * num_rows)
        ones = {r for r in range(min(num_rows, len(col))) if str(col[r]).upper() == "1"}
        dcs = {r for r in range(min(num_rows, len(col))) if str(col[r]).upper() == "X"}

        if custom_asts and out_name in custom_asts:
            base_ast = custom_asts[out_name]
            minimized_eqs[out_name] = base_ast.to_formula()
        else:
            xor_ast = _detect_pure_xor_xnor(ones, dcs, in_list) if ("XOR" in allowed_set or "XNOR" in allowed_set) else None
            if xor_ast is not None:
                base_ast = xor_ast
            elif prefer_pos:
                base_ast = minimize_to_pos_ast(ones, dcs, in_list)
            else:
                base_ast = minimize_to_sop_ast(ones, dcs, in_list)
            sop_preview = minimize_to_sop_ast(ones, dcs, in_list)
            minimized_eqs[out_name] = base_ast.to_formula() if xor_ast is not None else sop_preview.to_formula()

        mapped = map_ast_to_allowed_gates(base_ast, allowed_set, max_fanin=max_fanin)
        mapped_roots[out_name] = mapped
        mapped_eqs[out_name] = mapped.to_formula()

    # Ortak kapıları paylaşarak (CSE) kapı örneklerini ve katmanlarını (stage) üret
    memo: Dict[Tuple[str, Tuple[str, ...]], Tuple[str, int]] = {}
    gates: List[GateInstance] = []
    comm_gates = {"AND", "OR", "NAND", "NOR", "XOR", "XNOR"}

    def emit(node: ExprNode) -> Tuple[str, int]:
        if node.kind == "CONST":
            return ("VCC" if node.value == "1" else "GND"), -1
        if node.kind == "VAR":
            return node.value, -1

        child_sigs = [emit(c) for c in node.children]
        in_names = [s for s, _ in child_sigs]
        max_child_stage = max((st for _, st in child_sigs), default=-1)
        canon_inputs = tuple(sorted(in_names)) if node.kind in comm_gates else tuple(in_names)
        key = (node.kind, canon_inputs)
        if key in memo:
            return memo[key]

        gid = f"U{len(gates) + 1}"
        stage = max_child_stage + 1
        gates.append(GateInstance(gate_id=gid, gate_type=node.kind, inputs=in_names, stage=stage))
        memo[key] = (gid, stage)
        return gid, stage

    output_drivers: Dict[str, str] = {}
    for out_name in out_list:
        sig_name, _ = emit(mapped_roots[out_name])
        output_drivers[out_name] = sig_name

    # Katmanlara göre soldan sağa ve giriş sinyallerinin dikey ağırlık merkezine (barycenter) göre
    # yukarıdan aşağıya sırala; değişmeli kapıların bacaklarını da yukarıdan aşağıya hizala ki kablolar çaprazlanmasın!
    if gates:
        sig_y_pos: Dict[str, float] = {
            vname: (idx + 0.5) / max(1, num_vars)
            for idx, vname in enumerate(in_list)
        }
        sig_y_pos["VCC"] = 0.05
        sig_y_pos["GND"] = 0.95

        by_stage: Dict[int, List[GateInstance]] = {}
        for g in gates:
            by_stage.setdefault(g.stage, []).append(g)

        sorted_gates: List[GateInstance] = []
        for st_idx in sorted(by_stage.keys()):
            st_gates = by_stage[st_idx]

            def _bary_key(g_item: GateInstance) -> Tuple[float, float, int]:
                ys = [sig_y_pos.get(inp, 0.5) for inp in g_item.inputs]
                avg_y = sum(ys) / max(1, len(ys))
                max_y = max(ys, default=0.5)
                span_y = max_y - min(ys, default=0.5)
                # Tek sinyalli tersleyiciler (span=0, örn. NOR(y,y)) tam o girişin hizasında dursun!
                weighted_y = 0.88 * avg_y + 0.12 * max_y
                t_ord = ALL_GATE_TYPES.index(g_item.gate_type) if g_item.gate_type in ALL_GATE_TYPES else 99
                return (round(weighted_y, 4), round(span_y, 4), t_ord)

            st_sorted = sorted(st_gates, key=_bary_key)
            cnt_st = len(st_sorted)
            for pos_i, g_item in enumerate(st_sorted):
                if g_item.gate_type in comm_gates and len(g_item.inputs) > 1:
                    g_item.inputs.sort(key=lambda s_in: sig_y_pos.get(s_in, 0.5))
                sig_y_pos[g_item.gate_id] = (pos_i + 0.5) / max(1, cnt_st)
                sorted_gates.append(g_item)

        id_map = {old.gate_id: f"G{i + 1}" for i, old in enumerate(sorted_gates)}
        clean_gates: List[GateInstance] = []
        ic_slots_used: Dict[str, int] = {}

        for i, old in enumerate(sorted_gates):
            num = i + 1
            new_inputs = [id_map.get(inp, inp) for inp in old.inputs]
            ic_hint = _assign_74xx_pin_hint(old.gate_type, len(new_inputs), ic_slots_used)
            clean_gates.append(
                GateInstance(
                    gate_id=id_map[old.gate_id],
                    gate_type=old.gate_type,
                    inputs=new_inputs,
                    stage=old.stage,
                    number=num,
                    ic_hint=ic_hint,
                )
            )
        gates = clean_gates
        output_drivers = {k: id_map.get(v, v) for k, v in output_drivers.items()}

    counts: Dict[str, int] = {}
    for g in gates:
        counts[g.gate_type] = counts.get(g.gate_type, 0) + 1

    circuit = SynthesizedCircuit(
        input_names=in_list,
        output_names=out_list,
        gates=gates,
        output_drivers=output_drivers,
        minimized_equations=minimized_eqs,
        mapped_equations=mapped_eqs,
        gate_counts=counts,
    )

    # %100 Doğruluk Kontrolü (tüm 0..2^N-1 satırlarda!)
    for row in range(num_rows):
        env = {in_list[i]: (row >> (num_vars - 1 - i)) & 1 for i in range(num_vars)}
        _, out_vals = circuit.evaluate_state(env)
        for out_name in out_list:
            expected_str = str(table_outputs[out_name][row]).upper()
            if expected_str in ("0", "1"):
                if out_vals[out_name] != int(expected_str):
                    raise RuntimeError(
                        f"Sentez doğrulama hatası ({out_name}, satır {row}): beklenen={expected_str}, üretilen={out_vals[out_name]}"
                    )

    return circuit


def evaluate_equations_to_table(
    equations_text: str,
    input_names: Sequence[str],
) -> Tuple[List[str], Dict[str, List[str]]]:
    """
    Kullanıcının yazdığı bir veya birden fazla denklemi / minterm ifadesini ayrıştırıp
    2^N satırlık Truth Table sözlüğüne dönüştürür.
    Örn:
      F = A'B + CD
      veya
      S = A ^ B ^ C; Cout = AB + BC + AC
      veya
      F = m(1, 3, 5, 7) + d(2)
    """
    in_list = list(input_names)
    num_vars = len(in_list)
    num_rows = 1 << num_vars

    raw_lines = [
        ln.strip()
        for chunk in equations_text.splitlines()
        for ln in chunk.split(";")
        if ln.strip()
    ]
    if not raw_lines:
        raise ValueError("Lütfen en az bir denklem veya minterm ifadesi girin.")

    out_names: List[str] = []
    table: Dict[str, List[str]] = {}

    for idx, line in enumerate(raw_lines[:MAX_OUTPUTS]):
        if "=" in line:
            lhs, rhs = line.split("=", 1)
            lhs_clean = re.sub(r"\(.*?\)", "", lhs).strip()
            out_name = lhs_clean or f"F{idx + 1}"
        else:
            out_name = "F" if len(raw_lines) == 1 else f"F{idx + 1}"
            rhs = line

        if out_name in out_names:
            out_name = f"{out_name}_{idx + 1}"
        out_names.append(out_name)

        minterm_parsed = parse_minterm_spec(rhs, num_vars)
        if minterm_parsed is not None:
            ones, dcs = minterm_parsed
            col = []
            for r in range(num_rows):
                if r in dcs:
                    col.append("X")
                elif r in ones:
                    col.append("1")
                else:
                    col.append("0")
            table[out_name] = col
        else:
            ast_node = parse_boolean_expression(rhs, in_list)
            col = []
            for r in range(num_rows):
                env = {in_list[i]: (r >> (num_vars - 1 - i)) & 1 for i in range(num_vars)}
                col.append(str(ast_node.evaluate(env)))
            table[out_name] = col

    return out_names, table


# ==============================================================================
# 5) ÖĞRENCİ DOSTU 74xx ENTEGRE BACAK ATAMASI & ADIM ADIM DEVRE KURULUM REHBERİ
# ==============================================================================

IC_74XX_SPECS: Dict[str, Tuple[str, List[Tuple[Tuple[int, ...], int]]]] = {
    # gate_type: (entegre_kodu, [((giris_bacaklari), cikis_bacagi), ...])
    "NOT": ("7404", [((1,), 2), ((3,), 4), ((5,), 6), ((9,), 8), ((11,), 10), ((13,), 12)]),
    "AND": ("7408", [((1, 2), 3), ((4, 5), 6), ((9, 10), 8), ((12, 13), 11)]),
    "OR": ("7432", [((1, 2), 3), ((4, 5), 6), ((9, 10), 8), ((12, 13), 11)]),
    "NAND": ("7400", [((1, 2), 3), ((4, 5), 6), ((9, 10), 8), ((12, 13), 11)]),
    "NOR": ("7402", [((2, 3), 1), ((5, 6), 4), ((8, 9), 10), ((11, 12), 13)]),
    "XOR": ("7486", [((1, 2), 3), ((4, 5), 6), ((9, 10), 8), ((12, 13), 11)]),
    "XNOR": ("74266", [((1, 2), 3), ((5, 6), 4), ((8, 9), 10), ((12, 13), 11)]),
}

IC_3INPUT_74XX_SPECS: Dict[str, Tuple[str, List[Tuple[Tuple[int, ...], int]]]] = {
    "NAND": ("7410", [((1, 2, 13), 12), ((3, 4, 5), 6), ((9, 10, 11), 8)]),
    "AND": ("7411", [((1, 2, 13), 12), ((3, 4, 5), 6), ((9, 10, 11), 8)]),
    "NOR": ("7427", [((1, 2, 13), 12), ((3, 4, 5), 6), ((9, 10, 11), 8)]),
}

IC_MULTI_INPUT_NAMES: Dict[Tuple[str, int], str] = {
    ("AND", 3): "7411",
    ("AND", 4): "7421",
    ("NAND", 3): "7410",
    ("NAND", 4): "7420",
    ("NOR", 3): "7427",
    ("OR", 3): "4075",
}


def _assign_74xx_pin_hint(gate_type: str, num_inputs: int, slots_used: Dict[str, int]) -> str:
    spec = None
    if gate_type == "NOT" or num_inputs == 2:
        spec = IC_74XX_SPECS.get(gate_type)
    elif num_inputs == 3:
        spec = IC_3INPUT_74XX_SPECS.get(gate_type)
    if spec:
        chip_code, pin_list = spec
        idx = slots_used.get(chip_code, 0)
        slots_used[chip_code] = idx + 1
        chip_no = (idx // len(pin_list)) + 1
        in_pins, out_pin = pin_list[idx % len(pin_list)]
        in_str = ",".join(str(p) for p in in_pins)
        prefix = f"{chip_code}" if chip_no == 1 else f"{chip_code}#{chip_no}"
        return f"{prefix} (G:{in_str}→Ç:{out_pin})"
    multi = IC_MULTI_INPUT_NAMES.get((gate_type, num_inputs))
    if multi:
        return f"{multi} ({num_inputs}G)"
    return f"{num_inputs}G {gate_type}"


def format_signal_for_student(sig: str, gate_by_id: Dict[str, GateInstance]) -> str:
    if sig in gate_by_id:
        g = gate_by_id[sig]
        return f"[{g.number}] nolu {g.gate_type} kapısının çıkışı"
    if sig == "VCC":
        return "+5V hattı (Lojik 1)"
    if sig == "GND":
        return "GND / Toprak hattı (Lojik 0)"
    return f"'{sig}' anahtarının çıkışı"


def build_student_wiring_guide(
    circuit: SynthesizedCircuit,
    input_mode: str = "switch",
    resistor_ohms: str = "330Ω",
    led_color: str = "Kırmızı",
    input_modes: Optional[Dict[str, str]] = None,
) -> str:
    """Öğrencinin breadboard veya SimulIDE üzerinde 1-2-3 sırasıyla baka baka kurabileceği net rehber üretir."""
    gate_by_id = {g.gate_id: g for g in circuit.gates}
    lines: List[str] = []

    def _mode_of(v: str) -> str:
        if input_modes and v in input_modes and input_modes[v] in ("switch", "push_button"):
            return input_modes[v]
        return input_mode

    spdt_vars = [v for v in circuit.input_names if _mode_of(v) == "switch"]
    pb_vars = [v for v in circuit.input_names if _mode_of(v) == "push_button"]

    lines.append("===================================================================")
    lines.append("   ÖĞRENCİ ADIM ADIM DEVRE KURULUM REHBERİ (1 → 2 → 3 SIRALI)")
    lines.append("===================================================================")
    for oname, eq in circuit.minimized_equations.items():
        lines.append(f"• Sadeleştirilmiş Denklem : {oname} = {eq}")
    lines.append("")

    # Gerekli 74xx entegre / malzeme özeti
    chip_totals: Dict[str, int] = {}
    chip_capacities: Dict[str, int] = {}
    for g in circuit.gates:
        spec = None
        if g.gate_type == "NOT" or len(g.inputs) == 2:
            spec = IC_74XX_SPECS.get(g.gate_type)
        elif len(g.inputs) == 3:
            spec = IC_3INPUT_74XX_SPECS.get(g.gate_type)
        if spec:
            code, plist = spec
            chip_totals[code] = chip_totals.get(code, 0) + 1
            chip_capacities[code] = len(plist)

    lines.append("1) GEREKLİ MALZEME LİSTESİ:")
    if spdt_vars and pb_vars:
        lines.append(f"   • Giriş (SPDT) : {len(spdt_vars)} adet SPDT Toggle Anahtar ({', '.join(spdt_vars)})")
        lines.append(f"   • Giriş (Push) : {len(pb_vars)} adet Push Button + 1 kΩ Pull-Down Direnci ({', '.join(pb_vars)})")
    elif pb_vars:
        lines.append(f"   • Girişler  : {len(pb_vars)} adet Push Button + 1 kΩ Pull-Down Direnci ({', '.join(pb_vars)})")
    else:
        lines.append(f"   • Girişler  : {len(spdt_vars)} adet SPDT Toggle Anahtar ({', '.join(spdt_vars)})")
    if circuit.gates:
        for gt, cnt in sorted(circuit.gate_counts.items()):
            extra = ""
            if gt in IC_74XX_SPECS and all(len(x.inputs) <= 2 for x in circuit.gates if x.gate_type == gt):
                code, plist = IC_74XX_SPECS[gt]
                needed_ics = (cnt + len(plist) - 1) // len(plist)
                extra = f"  →  {needed_ics} adet {code} entegresi yeterli"
            lines.append(f"   • Kapı      : {cnt} adet {gt} kapısı{extra}")
        if any(len(x.inputs) == 3 for x in circuit.gates) and chip_totals:
            ic_summary = ", ".join(
                f"{(used + chip_capacities[c] - 1) // chip_capacities[c]}× {c}"
                for c, used in sorted(chip_totals.items())
            )
            lines.append(f"   • Entegreler: {ic_summary}")
    lines.append(f"   • Çıkışlar  : {len(circuit.output_names)} adet {resistor_ohms} Direnç + {led_color} LED + GND")
    if chip_totals:
        lines.append("   * ÖNEMLİ BREADBOARD NOTU: Kullandığın her 74xx entegresinin")
        lines.append("     14. bacağını +5V (VCC) hattına, 7. bacağını GND (Toprak) hattına bağlamayı unutma!")
        if "7402" in chip_totals:
            lines.append("   * DİKKAT (7402 NOR): 7402'de bacak sırası terstir (Giriş: 2,3 → Çıkış: 1)!")
    lines.append("")

    lines.append("2) GİRİŞ ANAHTARLARININ VE TOPRAK (GND) BAĞLANTISININ KURULUMU:")
    if spdt_vars:
        lines.append(
            f"   • SPDT Anahtar ({', '.join(spdt_vars)}): Üst kontak uçlarını ortak +5V hattına, "
            "alt kontak uçlarını ise ortak GND (Toprak) hattına bağla."
        )
    if pb_vars:
        lines.append(f"   • Push Button ({', '.join(pb_vars)}): Sol bacaklarını ortak +5V kaynağına bağla.")
        lines.append(
            f"   • {', '.join(pb_vars)} butonlarının sağ çıkış bacaklarından GND (Toprak) hattına birer 1 kΩ pull-down direnci bağla."
        )
    lines.append("")

    lines.append("3) NUMARALI KAPILARIN SIRAYLA BAĞLANMASI (Şemadaki Mavi Numaralar):")
    if not circuit.gates:
        lines.append("   • Bu devrede kapı gerekmiyor, doğrudan girişten çıkışa bağlantı var.")
    else:
        for g in circuit.gates:
            lines.append(f"   [{g.number}] NOLU KAPI — {g.gate_type}  [{g.ic_hint}]:")
            if len(g.inputs) == 2 and g.inputs[0] == g.inputs[1]:
                src_desc = format_signal_for_student(g.inputs[0], gate_by_id)
                lines.append(f"       ↳ 1. ve 2. giriş bacaklarını birbirine köprüleyip {src_desc} bağla (Tersleyici/NOT görevi).")
            else:
                for p_i, inp in enumerate(g.inputs, start=1):
                    src_desc = format_signal_for_student(inp, gate_by_id)
                    lines.append(f"       ↳ {p_i}. giriş bacağına: {src_desc} bağla.")
            lines.append(f"       ↳ Çıkış bacağı artık [{g.number}] nolu sinyali üretir.")
    lines.append("")

    lines.append("4) ÇIKIŞ (DİRENÇ + LED + TOPRAK) BAĞLANTISI:")
    for o_idx, oname in enumerate(circuit.output_names, start=1):
        drv = circuit.output_drivers[oname]
        drv_desc = format_signal_for_student(drv, gate_by_id)
        lines.append(
            f"   • '{oname}' Çıkışı: {drv_desc}  →  R{o_idx} ({resistor_ohms}) Direnç  →  "
            f"LED Uzun Bacak (+) Anot  →  LED Kısa Bacak (-) Katot  →  GND (Toprak)"
        )
    return "\n".join(lines)


# ==============================================================================
# 6) DOĞRULUK TABLOSU & DENKLEM -> DOĞRUDAN LaTeX (tabular) ÜRETİCİ
# ==============================================================================

def _format_latex_ident(name: str) -> str:
    """Değişken/çıkış adını LaTeX matematik kipine uygun biçimler (örn. Cin -> C_{in}, Q' -> \\overline{Q})."""
    s = name.strip()
    if s.endswith("'") and len(s) >= 2:
        inner = _format_latex_ident(s[:-1])
        return f"\\overline{{{inner}}}"
    m = re.match(r"^([A-Za-z])([A-Za-z0-9_]+)$", s)
    if m and len(s) > 1:
        base, sub = m.group(1), m.group(2).replace("_", "")
        return f"{base}_{{{sub}}}"
    return s.replace("_", "\\_")


def _formula_to_latex(formula: str, var_names: Sequence[str]) -> str:
    """'A'·C + B'·D' gibi denklemleri '\\overline{A} \\cdot C + \\overline{B} \\cdot \\overline{D}' biçimine çevirir."""
    out = formula
    # Uzun değişken isimlerini önce dönüştür (Cin', A0' vb.)
    for v in sorted(var_names, key=len, reverse=True):
        lv = _format_latex_ident(v)
        out = re.sub(rf"(?<![A-Za-z0-9_]){re.escape(v)}'", lambda _m, x=lv: f"\\overline{{{x}}}", out)
        out = re.sub(rf"(?<![A-Za-z0-9_\\]){re.escape(v)}(?![A-Za-z0-9_])", lambda _m, x=lv: x, out)
    out = out.replace("·", " \\cdot ").replace("^", " \\oplus ").replace("XNOR", "\\odot")
    return out


def build_truth_table_latex(
    input_names: Sequence[str],
    output_names: Sequence[str],
    table_outputs: Dict[str, List[str]],
    minimized_equations: Optional[Dict[str, str]] = None,
    wrap_table_env: bool = False,
) -> str:
    """
    Doğruluk tablosunun doğrudan Overleaf / LaTeX raporuna yapıştırılabilecek
    temiz \\begin{tabular}{...} ... \\end{tabular} kodunu üretir.
    """
    in_list = list(input_names)
    out_list = list(output_names)
    num_in = len(in_list)
    num_rows = 1 << num_in

    col_spec = "|" + "|".join(["c"] * num_in) + "||" + "|".join(["c"] * len(out_list)) + "|"
    hdr_cells = [f"${_format_latex_ident(v)}$" for v in in_list] + [f"${_format_latex_ident(o)}$" for o in out_list]

    tab_lines: List[str] = []
    if wrap_table_env:
        tab_lines.append("\\begin{table}[htbp]")
        tab_lines.append("\\centering")

    tab_lines.append(f"\\begin{{tabular}}{{{col_spec}}}")
    tab_lines.append("\\hline")
    tab_lines.append(" & ".join(hdr_cells) + " \\\\")
    tab_lines.append("\\hline\\hline")

    for r in range(num_rows):
        bits = [str((r >> (num_in - 1 - i)) & 1) for i in range(num_in)]
        outs = [str(table_outputs.get(o, ["0"] * num_rows)[r]).upper() for o in out_list]
        row_str = " & ".join(bits + outs) + " \\\\"
        tab_lines.append(row_str)

    tab_lines.append("\\hline")
    tab_lines.append("\\end{tabular}")

    if wrap_table_env:
        sigs = ", ".join(_format_latex_ident(v) for v in in_list)
        tab_lines.append(f"\\caption{{Doğruluk Tablosu (${sigs}$)}}")
        tab_lines.append("\\label{tab:truth_table}")
        tab_lines.append("\\end{table}")

        if minimized_equations:
            tab_lines.append("")
            tab_lines.append("% --- En Sade Boolean Denklemleri (LaTeX) ---")
            for oname, eq in minimized_equations.items():
                lo = _format_latex_ident(oname)
                leq = _formula_to_latex(eq, in_list)
                tab_lines.append(f"% \\[ {lo} = {leq} \\]")

    return "\n".join(tab_lines)


# ==============================================================================
# 7) ARDIŞIL DEVRE (FLIP-FLOP / LATCH) & KAPI NETLIST SİMÜLASYON MOTORU
# ==============================================================================

def normalize_signal_alias(raw: str) -> str:
    """\\bar{Q}, Q̄, ~Q, /Q, Q_bar gibi tamamlayıcı yazımları standart Q' biçimine çevirir."""
    s = str(raw).strip()
    if not s:
        return s
    # Unicode üst çizgi (combining overline \u0304 / \u0305)
    if "\u0304" in s or "\u0305" in s:
        base = s.replace("\u0304", "").replace("\u0305", "").strip()
        return f"{base}'"
    m_bar = re.match(r"^\\(?:overline|bar)\s*\{\s*([A-Za-z0-9_]+)\s*\}$", s)
    if m_bar:
        return f"{m_bar.group(1)}'"
    if (s.startswith("~") or s.startswith("/") or s.startswith("!")) and len(s) >= 2:
        return f"{s[1:].strip()}'"
    m_suf = re.match(r"^([A-Za-z0-9]+)_(?:bar|not|n)$", s, re.IGNORECASE)
    if m_suf:
        return f"{m_suf.group(1)}'"
    if s.lower() == "qbar":
        return "Q'"
    return s


def build_circuit_from_netlist(
    inputs: Sequence[str],
    outputs: Sequence[str],
    gates_spec: Sequence[Dict[str, object]],
    output_drivers: Dict[str, str],
    title: str = "Ardışıl Flip-Flop / Kapı Devresi",
    force_sequential: Optional[bool] = None,
) -> SynthesizedCircuit:
    """
    Görselden (OCR) veya şablondan gelen kapı bağlantıları (geri besleme döngüleri dahil)
    üzerinden doğrudan numaralı (1..N), 74xx bacak ipuçlu SynthesizedCircuit nesnesi üretir.
    """
    in_list = [normalize_signal_alias(v) for v in inputs if str(v).strip()]
    out_list = [normalize_signal_alias(o) for o in outputs if str(o).strip()]
    if not in_list:
        raise ValueError("Netlist için en az 1 giriş sinyali gereklidir.")
    if not out_list:
        out_list = ["Q"]

    raw_gates: List[Tuple[str, str, List[str], Optional[int]]] = []
    known_gate_ids: Set[str] = set()
    for idx, g_dict in enumerate(gates_spec, start=1):
        gid = str(g_dict.get("id") or f"G{idx}").strip()
        gtype = str(g_dict.get("type") or "NAND").strip().upper()
        if gtype == "INV" or gtype == "INVERTER" or gtype == "BUFFER_INV":
            gtype = "NOT"
        if gtype not in ALL_GATE_TYPES:
            raise ValueError(f"Desteklenmeyen kapı tipi: {gtype}")
        raw_ins = g_dict.get("inputs") or []
        if not isinstance(raw_ins, (list, tuple)) or not raw_ins:
            raise ValueError(f"{gid} kapısının giriş listesi boş.")
        norm_ins = [normalize_signal_alias(str(x)) for x in raw_ins if str(x).strip()]
        if gtype == "NOT":
            norm_ins = [norm_ins[0]]
        elif len(norm_ins) == 1:
            norm_ins = [norm_ins[0], norm_ins[0]]
        st_raw = g_dict.get("stage", None)
        st_val = int(st_raw) if isinstance(st_raw, (int, float)) or (isinstance(st_raw, str) and st_raw.strip().isdigit()) else None
        raw_gates.append((gid, gtype, norm_ins, st_val))
        known_gate_ids.add(gid)

    # Çıkış sürücülerini normalize et (Q -> G8, Q' -> G9 vb.)
    norm_drivers: Dict[str, str] = {}
    for oname in out_list:
        drv = normalize_signal_alias(str(output_drivers.get(oname, "")))
        if not drv:
            # Çıkış ismiyle aynı id'ye sahip kapı varsa veya son kapılarla eşleşiyorsa bul
            for gid, _, _, _ in reversed(raw_gates):
                if gid not in norm_drivers.values():
                    drv = gid
                    break
        norm_drivers[oname] = drv

    # Eğer bir kapının girişinde çıkış etiketi (örn. "Q" veya "Q'") yazılmışsa gerçek sürücü kapı ID'sine çevir!
    alias_to_driver = {oname: drv for oname, drv in norm_drivers.items() if drv in known_gate_ids}
    resolved_gates: List[Tuple[str, str, List[str], Optional[int]]] = []
    for gid, gtype, gins, st_val in raw_gates:
        new_ins = [alias_to_driver.get(inp, inp) for inp in gins]
        resolved_gates.append((gid, gtype, new_ins, st_val))

    # Geri besleme (döngü) tespiti ve otomatik katman (stage) hesabı
    order_index = {gid: i for i, (gid, _, _, _) in enumerate(resolved_gates)}
    has_cycle = False
    adj: Dict[str, List[str]] = {gid: [] for gid in known_gate_ids}
    for gid, _, gins, _ in resolved_gates:
        for inp in gins:
            if inp in known_gate_ids:
                adj[inp].append(gid)
                if order_index[inp] >= order_index[gid]:
                    has_cycle = True

    # DFS ile döngü kontrolü (sıra bağımsız kesin kontrol)
    vis_state: Dict[str, int] = {}

    def _dfs_cycle(u: str) -> bool:
        vis_state[u] = 1
        for v in adj.get(u, []):
            st = vis_state.get(v, 0)
            if st == 1:
                return True
            if st == 0 and _dfs_cycle(v):
                return True
        vis_state[u] = 2
        return False

    for gid in known_gate_ids:
        if vis_state.get(gid, 0) == 0 and _dfs_cycle(gid):
            has_cycle = True

    computed_stage: Dict[str, int] = {}
    if all(st_val is not None for _, _, _, st_val in resolved_gates):
        for gid, _, _, st_val in resolved_gates:
            computed_stage[gid] = int(st_val)  # type: ignore[arg-type]
    else:
        for gid, _, _, st_val in resolved_gates:
            computed_stage[gid] = int(st_val) if st_val is not None else 0
        # İleri yönlü kenarlar üzerinden katman yayılımı (geri besleme kenarlarını hariç tutarak)
        for _ in range(len(resolved_gates) + 2):
            for gid, _, gins, st_val in resolved_gates:
                if st_val is not None:
                    continue
                cand = 0
                for inp in gins:
                    if inp in known_gate_ids and order_index[inp] < order_index[gid]:
                        cand = max(cand, computed_stage[inp] + 1)
                computed_stage[gid] = cand

    # Katmanları 0..K ardışık olacak şekilde sıkıştır ve kapı numaralarını (1..N) ata
    unique_stages = sorted(set(computed_stage.values()))
    stage_remap = {old_s: new_s for new_s, old_s in enumerate(unique_stages)}

    sorted_specs = sorted(
        resolved_gates,
        key=lambda item: (stage_remap[computed_stage[item[0]]], order_index[item[0]]),
    )

    slots_used: Dict[str, int] = {}
    counts: Dict[str, int] = {}
    gate_instances: List[GateInstance] = []
    eq_by_gate: Dict[str, str] = {}

    for num_idx, (gid, gtype, gins, _) in enumerate(sorted_specs, start=1):
        st_norm = stage_remap[computed_stage[gid]]
        ic_hint = _assign_74xx_pin_hint(gtype, len(gins), slots_used)
        counts[gtype] = counts.get(gtype, 0) + 1
        gate_instances.append(
            GateInstance(
                gate_id=gid,
                gate_type=gtype,
                inputs=gins,
                stage=st_norm,
                number=num_idx,
                ic_hint=ic_hint,
            )
        )
        eq_by_gate[gid] = f"{gtype}({', '.join(gins)})"

    is_seq = bool(force_sequential) if force_sequential is not None else has_cycle

    min_eqs: Dict[str, str] = {}
    map_eqs: Dict[str, str] = {}
    gate_num_of = {g.gate_id: g.number for g in gate_instances}
    for oname in out_list:
        drv = norm_drivers[oname]
        if drv in eq_by_gate:
            g_obj = next(g for g in gate_instances if g.gate_id == drv)
            readable_ins = [
                next((ok for ok, dv in norm_drivers.items() if dv == x and ok != oname), f"[{gate_num_of[x]}]" if x in gate_num_of else x)
                for x in g_obj.inputs
            ]
            min_eqs[oname] = f"{g_obj.gate_type}({', '.join(readable_ins)})"
            map_eqs[oname] = f"[{g_obj.number}] {eq_by_gate[drv]}"
        else:
            min_eqs[oname] = drv
            map_eqs[oname] = drv

    return SynthesizedCircuit(
        input_names=in_list,
        output_names=out_list,
        gates=gate_instances,
        output_drivers=norm_drivers,
        minimized_equations=min_eqs,
        mapped_equations=map_eqs,
        gate_counts=counts,
        is_sequential=is_seq,
        circuit_title=title,
    )


def is_netlist_text(text: str) -> bool:
    """Metin kutusundaki ifadenin kapı netlisti (örn. G1 = NAND(Q', J, CLK)) olup olmadığını algılar."""
    gate_pat = re.compile(
        r"^\s*[A-Za-z_][A-Za-z0-9_]*\s*=\s*(?:AND|OR|NOT|NAND|NOR|XOR|XNOR|INV)\s*\(",
        re.IGNORECASE,
    )
    for ln in text.splitlines():
        s = ln.strip()
        if not s or s.startswith("#"):
            continue
        if gate_pat.match(s):
            return True
    return False


def format_circuit_as_netlist_text(circuit: SynthesizedCircuit) -> str:
    """Ardışıl devreyi kullanıcının okuyup düzenleyebileceği netlist metnine dönüştürür."""
    lines: List[str] = []
    if circuit.circuit_title:
        lines.append(f"# {circuit.circuit_title}")
    inv_driver = {drv: oname for oname, drv in circuit.output_drivers.items()}
    for g in circuit.gates:
        ins_disp = [inv_driver.get(x, x) for x in g.inputs]
        lines.append(f"{g.gate_id} = {g.gate_type}({', '.join(ins_disp)}) @{g.stage}")
    for oname in circuit.output_names:
        lines.append(f"{oname} = {circuit.output_drivers[oname]}")
    return "\n".join(lines)


def parse_netlist_text(
    raw_text: str,
    explicit_inputs: Optional[Sequence[str]] = None,
    explicit_outputs: Optional[Sequence[str]] = None,
) -> SynthesizedCircuit:
    """
    Kullanıcının metin kutusuna yazdığı kapı netlistini ayrıştırıp SynthesizedCircuit üretir:
      G1 = NAND(Q', J, CLK) @0
      ...
      Q = G8
      Q' = G9
    """
    title = "Özel Kapı / Flip-Flop Devresi"
    gates_spec: List[Dict[str, object]] = []
    out_drivers: Dict[str, str] = {}
    gate_ids: Set[str] = set()

    gate_re = re.compile(
        r"^([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(AND|OR|NOT|NAND|NOR|XOR|XNOR|INV)\s*\(([^)]*)\)\s*(?:@\s*(\d+))?$",
        re.IGNORECASE,
    )

    assign_lines: List[Tuple[str, str]] = []
    for raw_ln in raw_text.splitlines():
        ln = raw_ln.strip()
        if not ln:
            continue
        if ln.startswith("#"):
            hdr = ln.lstrip("#").strip()
            if hdr:
                title = hdr
            continue
        for sub in ln.split(";"):
            s = sub.strip()
            if not s:
                continue
            m = gate_re.match(s)
            if m:
                gid = m.group(1).strip()
                gtype = m.group(2).upper()
                ins = [normalize_signal_alias(x) for x in m.group(3).split(",") if x.strip()]
                st = int(m.group(4)) if m.group(4) is not None else None
                gates_spec.append({"id": gid, "type": gtype, "inputs": ins, "stage": st})
                gate_ids.add(gid)
            elif "=" in s:
                lhs, rhs = s.split("=", 1)
                assign_lines.append((normalize_signal_alias(lhs.strip()), normalize_signal_alias(rhs.strip())))

    if not gates_spec:
        raise ValueError("Geçerli bir kapı tanımı bulunamadı (Örn: G1 = NAND(A, B)).")

    for lhs, rhs in assign_lines:
        out_drivers[lhs] = rhs

    outs = list(explicit_outputs) if explicit_outputs else list(out_drivers.keys())
    if not outs:
        outs = ["Q"]
        out_drivers["Q"] = str(gates_spec[-1]["id"])

    # Giriş isimleri verilmemişse kapı girişlerinde geçen ama kapı/çıkış olmayan sinyalleri otomatik bul
    if explicit_inputs:
        ins_final = [normalize_signal_alias(x) for x in explicit_inputs if str(x).strip()]
    else:
        known_internal = set(gate_ids) | set(outs) | {"VCC", "GND", "0", "1"}
        ins_final = []
        for g in gates_spec:
            for x in g["inputs"]:  # type: ignore[attr-defined]
                if x not in known_internal and x not in ins_final:
                    ins_final.append(x)

    return build_circuit_from_netlist(
        inputs=ins_final,
        outputs=outs,
        gates_spec=gates_spec,
        output_drivers=out_drivers,
        title=title,
    )


@dataclass
class SequentialStepResult:
    input_bits: Dict[str, int]
    signal_values: Dict[str, int]
    output_values: Dict[str, int]
    note: str = ""


def simulate_sequential_timeline(
    circuit: SynthesizedCircuit,
    steps: Sequence[Tuple[Dict[str, int], str]],
) -> List[SequentialStepResult]:
    """
    Ardışıl (Flip-Flop / Latch) devreyi Adım 0'dan Adım K'ye kadar sırayla koşturur;
    her adımda önceki adımın kapı bellek durumunu (prev_signals) korur!
    """
    results: List[SequentialStepResult] = []
    prev_sig: Optional[Dict[str, int]] = None
    for step_bits, note in steps:
        clean_bits = {v: (1 if step_bits.get(v, 0) else 0) for v in circuit.input_names}
        sig_vals, out_vals = circuit.evaluate_state(clean_bits, prev_signals=prev_sig)
        prev_sig = dict(sig_vals)
        results.append(
            SequentialStepResult(
                input_bits=clean_bits,
                signal_values=sig_vals,
                output_values=out_vals,
                note=note,
            )
        )
    return results


def _describe_sequential_bits(circuit: SynthesizedCircuit, bits: Dict[str, int]) -> str:
    """Verilen giriş kombinasyonunun Flip-Flop / Latch üzerindeki anlamını kısa etiket olarak döndürür."""
    ins = circuit.input_names
    upper_map = {v.upper(): v for v in ins}
    clk_v = next((upper_map[k] for k in ("CLK", "CLOCK", "CP", "C", "EN", "E", "G") if k in upper_map), None)
    pr_v = next((upper_map[k] for k in ("PR", "PRE", "PRESET", "SD") if k in upper_map), None)
    cr_v = next((upper_map[k] for k in ("CR", "CLR", "CLEAR", "RST", "RESET", "RD") if k in upper_map), None)

    if pr_v and cr_v and bits.get(pr_v, 1) == 0 and bits.get(cr_v, 1) == 0:
        return "Yasak / Zorlanmış (Pr=0, Cr=0)"
    if pr_v and bits.get(pr_v, 1) == 0:
        return "Async Preset (Pr=0)"
    if cr_v and bits.get(cr_v, 1) == 0:
        return "Async Clear (Cr=0)"

    if "J" in upper_map and "K" in upper_map:
        jv, kv = bits.get(upper_map["J"], 0), bits.get(upper_map["K"], 0)
        c_val = bits.get(clk_v, 0) if clk_v else 0
        mode_map = {(0, 0): "Hold", (0, 1): "Reset", (1, 0): "Set", (1, 1): "Toggle"}
        m_txt = mode_map[(jv, kv)]
        return f"{m_txt} ({clk_v}={c_val})" if clk_v else m_txt

    if "D" in upper_map:
        dv = bits.get(upper_map["D"], 0)
        if clk_v:
            c_val = bits.get(clk_v, 0)
            return f"{'Yükle' if c_val else 'Tut'} (D={dv}, {clk_v}={c_val})"
        return f"D={dv}"

    if "T" in upper_map:
        tv = bits.get(upper_map["T"], 0)
        if clk_v:
            c_val = bits.get(clk_v, 0)
            return f"{'Toggle' if tv else 'Hold'} ({clk_v}={c_val})"
        return f"T={tv}"

    if "S" in upper_map and "R" in upper_map:
        sv, rv = bits.get(upper_map["S"], 0), bits.get(upper_map["R"], 0)
        is_all_nand = all(g.gate_type == "NAND" for g in circuit.gates) and clk_v is None
        if is_all_nand:
            return {(0, 0): "Yasak (0,0)", (0, 1): "Set", (1, 0): "Reset", (1, 1): "Tutma"}[(sv, rv)]
        return {(0, 0): "Tutma", (0, 1): "Reset", (1, 0): "Set", (1, 1): "Yasak (1,1)"}[(sv, rv)]

    return "Durum (" + "".join(str(bits.get(v, 0)) for v in ins) + ")"


def generate_default_sequential_steps(
    circuit: SynthesizedCircuit,
    ocr_steps: Optional[Sequence[dict]] = None,
) -> List[Tuple[Dict[str, int], str]]:
    """
    N girişli bir Flip-Flop / Latch devresi için varsayılan olarak TÜM 2^N ikili giriş durumunu
    (örn. 5 giriş için 00000..11111 = 32 durum) sırasıyla üretir.
    """
    ins = circuit.input_names
    if ocr_steps:
        parsed_steps: List[Tuple[Dict[str, int], str]] = []
        for item in ocr_steps:
            if isinstance(item, dict) and isinstance(item.get("bits"), dict):
                bmap = {v: (1 if int(item["bits"].get(v, 0)) == 1 else 0) for v in ins}
                parsed_steps.append((bmap, str(item.get("note", "")) or _describe_sequential_bits(circuit, bmap)))
        if len(parsed_steps) >= (1 << min(6, len(ins))):
            return parsed_steps

    eff_n = min(6, len(ins))
    total_rows = 1 << eff_n
    steps: List[Tuple[Dict[str, int], str]] = []
    for r in range(total_rows):
        bmap: Dict[str, int] = {}
        for i, vname in enumerate(ins):
            if i < eff_n:
                bmap[vname] = (r >> (eff_n - 1 - i)) & 1
            else:
                bmap[vname] = 0
        steps.append((bmap, _describe_sequential_bits(circuit, bmap)))
    return steps


def generate_characteristic_test_steps(
    circuit: SynthesizedCircuit,
) -> List[Tuple[Dict[str, int], str]]:
    """
    İsteğe bağlı olarak saat kenarlarını (Hold, Set, Reset, Toggle) adım adım test eden
    kompakt karakteristik darbe dizisini üretir.
    """
    ins = circuit.input_names
    upper_map = {v.upper(): v for v in ins}
    clk_v = next((upper_map[k] for k in ("CLK", "CLOCK", "CP", "C", "EN", "E", "G") if k in upper_map), None)
    pr_v = next((upper_map[k] for k in ("PR", "PRE", "PRESET", "SD") if k in upper_map), None)
    cr_v = next((upper_map[k] for k in ("CR", "CLR", "CLEAR", "RST", "RESET", "RD") if k in upper_map), None)

    def _base() -> Dict[str, int]:
        d = {v: 0 for v in ins}
        # NAND tabanlı Pr / Cr girişleri genellikle aktif-düşüktür (normal çalışmada 1 tutulur)
        if pr_v:
            d[pr_v] = 1
        if cr_v:
            d[cr_v] = 1
        return d

    steps: List[Tuple[Dict[str, int], str]] = []

    # 1) JK Flip-Flop ailesi
    if "J" in upper_map and "K" in upper_map and clk_v:
        jv, kv = upper_map["J"], upper_map["K"]
        if cr_v:
            s0 = _base()
            s0[cr_v] = 0
            steps.append((s0, "Async Clear (Q=0)"))
        steps.append((_base(), "Tutma / Hold (CLK=0)"))
        for j_val, k_val, lbl in [
            (1, 0, "Set (J=1, K=0)"),
            (0, 0, "Tutma (J=0, K=0)"),
            (0, 1, "Reset (J=0, K=1)"),
            (1, 1, "Toggle #1 (J=1, K=1)"),
            (1, 1, "Toggle #2 (J=1, K=1)"),
        ]:
            s_hi = _base()
            s_hi[jv], s_hi[kv], s_hi[clk_v] = j_val, k_val, 1
            steps.append((s_hi, f"{lbl} — CLK=1 (Master)"))
            s_lo = _base()
            s_lo[jv], s_lo[kv], s_lo[clk_v] = j_val, k_val, 0
            steps.append((s_lo, f"{lbl} — CLK=0 (Slave Çıkış)"))
        if pr_v:
            sp = _base()
            sp[pr_v] = 0
            steps.append((sp, "Async Preset (Q=1)"))
        return steps

    # 2) D Latch / D Flip-Flop ailesi
    if "D" in upper_map and clk_v:
        dv = upper_map["D"]
        if cr_v:
            s0 = _base()
            s0[cr_v] = 0
            steps.append((s0, "Async Clear (Q=0)"))
        for d_val, lbl in [(1, "Set (D=1)"), (0, "Reset (D=0)"), (1, "Set (D=1)")]:
            s1 = _base()
            s1[dv], s1[clk_v] = d_val, 1
            steps.append((s1, f"{lbl} — {clk_v}=1"))
            s2 = _base()
            s2[dv], s2[clk_v] = d_val, 0
            steps.append((s2, f"Bellek Tutma — {clk_v}=0"))
        return steps

    # 3) T Flip-Flop ailesi
    if "T" in upper_map and clk_v:
        tv = upper_map["T"]
        if cr_v:
            s0 = _base()
            s0[cr_v] = 0
            steps.append((s0, "Async Clear (Q=0)"))
        steps.append((_base(), "Başlangıç (T=0, CLK=0)"))
        for k_i in range(1, 4):
            s1 = _base()
            s1[tv], s1[clk_v] = 1, 1
            steps.append((s1, f"Toggle #{k_i} (CLK=1)"))
            s2 = _base()
            s2[tv], s2[clk_v] = 1, 0
            steps.append((s2, f"Toggle #{k_i} (CLK=0)"))
        return steps

    # 4) SR Latch ailesi
    if "S" in upper_map and "R" in upper_map:
        sv, rv = upper_map["S"], upper_map["R"]
        is_all_nand = all(g.gate_type == "NAND" for g in circuit.gates) and clk_v is None
        if is_all_nand:
            # Aktif-düşük S' R' NAND Latch
            seq = [
                ({sv: 1, rv: 0}, "Reset (S'=1, R'=0 → Q=0)"),
                ({sv: 1, rv: 1}, "Bellek Tutma (1,1)"),
                ({sv: 0, rv: 1}, "Set (S'=0, R'=1 → Q=1)"),
                ({sv: 1, rv: 1}, "Bellek Tutma (1,1)"),
            ]
            return [({**_base(), **b}, n) for b, n in seq]
        seq_nor = [
            ({sv: 0, rv: 1}, "Reset (S=0, R=1 → Q=0)"),
            ({sv: 0, rv: 0}, "Bellek Tutma (0,0)"),
            ({sv: 1, rv: 0}, "Set (S=1, R=0 → Q=1)"),
            ({sv: 0, rv: 0}, "Bellek Tutma (0,0)"),
        ]
        if clk_v:
            out_s: List[Tuple[Dict[str, int], str]] = []
            for b, n in seq_nor:
                d_en = {**_base(), **b, clk_v: 1}
                out_s.append((d_en, f"{n} ({clk_v}=1)"))
            return out_s
        return [({**_base(), **b}, n) for b, n in seq_nor]

    # Genel geri beslemeli devre için örnek adımlar
    total = min(8, 1 << min(4, len(ins)))
    for idx in range(total):
        b = {ins[i]: (idx >> (len(ins) - 1 - i)) & 1 for i in range(len(ins))}
        steps.append((b, f"Test Adımı #{idx}"))
    return steps


def build_sequential_prelab_report(
    circuit: SynthesizedCircuit,
    step_results: Sequence[SequentialStepResult],
) -> str:
    """Ardışıl (Flip-Flop / Latch) devreler için Pre-Lab Kapı & Durum Geçiş Analizi üretir."""
    lines: List[str] = []
    lines.append("========================================================================")
    lines.append(f"   PRE-LAB ARDIŞIL DEVRE & FLIP-FLOP ANALİZİ — {circuit.circuit_title or 'Ardışıl Devre'}")
    lines.append("========================================================================")
    lines.append(f"• Giriş Sinyalleri : {', '.join(circuit.input_names)}")
    lines.append(f"• Çıkış Sinyalleri : {', '.join(circuit.output_names)}")
    gate_summary = ", ".join(f"{cnt}× {gt}" for gt, cnt in sorted(circuit.gate_counts.items()))
    lines.append(f"• Toplam Kapı      : {len(circuit.gates)} Kapı ({gate_summary}) — Geri Beslemeli (Sequential)")
    lines.append("")

    lines.append("1) KAPI DÜZEYİ BAĞLANTI VE GERİ BESLEME (FEEDBACK) DENKLEMLERİ:")
    inv_drv = {drv: oname for oname, drv in circuit.output_drivers.items()}
    gate_num_map = {g.gate_id: g.number for g in circuit.gates}
    for g in circuit.gates:
        ins_pretty = []
        for x in g.inputs:
            if x in inv_drv:
                ins_pretty.append(f"{inv_drv[x]} (Kapı [{gate_num_map[x]}])" if x in gate_num_map else inv_drv[x])
            elif x in gate_num_map:
                ins_pretty.append(f"Kapı [{gate_num_map[x]}]")
            else:
                ins_pretty.append(x)
        out_tag = f"  ★ ÇIKIŞ: {inv_drv[g.gate_id]}" if g.gate_id in inv_drv else ""
        lines.append(f"   ● [{g.number}] {g.gate_id} = {g.gate_type}({', '.join(ins_pretty)})   [{g.ic_hint}]{out_tag}")
    lines.append("")

    lines.append("2) ADIM ADIM DURUM GEÇİŞ TABLOSU (ZAMAN SIRALI SİMÜLASYON):")
    hdr_in = "  ".join(f"{v:>3}" for v in circuit.input_names)
    hdr_out = "  ".join(f"{o:>3}" for o in circuit.output_names)
    lines.append(f"   Adım | {hdr_in} || {hdr_out} | Açıklama / Durum")
    lines.append("   " + "-" * (28 + 5 * (len(circuit.input_names) + len(circuit.output_names))))
    for idx, sr in enumerate(step_results):
        b_str = "  ".join(f"{sr.input_bits[v]:>3}" for v in circuit.input_names)
        o_str = "  ".join(f"{sr.output_values[o]:>3}" for o in circuit.output_names)
        lines.append(f"    #{idx:02d} | {b_str} || {o_str} | {sr.note}")
    lines.append("")
    lines.append("★ Pre-Lab Notu: Master-Slave mimarisinde CLK=1 iken Master mandalı girişi örnekler,")
    lines.append("  CLK=0'a düştüğünde (düşen kenar) Slave mandalı yeni durumu Q ve Q' çıkışlarına aktarır.")
    return "\n".join(lines)


def build_sequential_latex_table(
    circuit: SynthesizedCircuit,
    step_results: Sequence[SequentialStepResult],
    wrap_table_env: bool = False,
) -> str:
    """Ardışıl Flip-Flop adım adım simülasyon tablosunun hazır LaTeX tabular kodunu üretir."""
    in_list = circuit.input_names
    out_list = circuit.output_names
    col_spec = "|c|" + "|".join(["c"] * len(in_list)) + "||" + "|".join(["c"] * len(out_list)) + "|l|"
    hdr_cells = (
        ["Adım"]
        + [f"${_format_latex_ident(v)}$" for v in in_list]
        + [f"${_format_latex_ident(o)}$" for o in out_list]
        + ["Durum"]
    )

    tab_lines: List[str] = []
    if wrap_table_env:
        tab_lines.append("\\begin{table}[htbp]")
        tab_lines.append("\\centering")

    tab_lines.append(f"\\begin{{tabular}}{{{col_spec}}}")
    tab_lines.append("\\hline")
    tab_lines.append(" & ".join(hdr_cells) + " \\\\")
    tab_lines.append("\\hline\\hline")

    for idx, sr in enumerate(step_results):
        bits = [str(sr.input_bits[v]) for v in in_list]
        outs = [str(sr.output_values[o]) for o in out_list]
        safe_note = (
            sr.note.replace("_", "\\_")
            .replace("&", "\\&")
            .replace("#", "\\#")
            .replace("—", "--")
            .replace("→", "$\\rightarrow$")
        )
        row_cells = [str(idx)] + bits + outs + [safe_note]
        tab_lines.append(" & ".join(row_cells) + " \\\\")

    tab_lines.append("\\hline")
    tab_lines.append("\\end{tabular}")

    if wrap_table_env:
        title_clean = (circuit.circuit_title or "Flip-Flop Simülasyon Tablosu").replace("&", "\\&").replace("_", "\\_")
        tab_lines.append(f"\\caption{{{title_clean}}}")
        tab_lines.append("\\label{tab:seq_sim_table}")
        tab_lines.append("\\end{table}")

    return "\n".join(tab_lines)


# Hazır Laboratuvar Flip-Flop & Latch Şablonları
SEQUENTIAL_TEMPLATES: Dict[str, Dict[str, object]] = {
    "jk_ms_pr_cr": {
        "title": "Master-Slave JK Flip-Flop (Pr & Cr)",
        "inputs": ["Pr", "J", "CLK", "K", "Cr"],
        "outputs": ["Q", "Q'"],
        "input_modes": {"Pr": "switch", "J": "switch", "CLK": "push_button", "K": "switch", "Cr": "switch"},
        "gates": [
            {"id": "G1", "type": "NAND", "inputs": ["Q'", "J", "CLK"], "stage": 0},
            {"id": "G2", "type": "NAND", "inputs": ["CLK", "K", "Q"], "stage": 0},
            {"id": "G3", "type": "NAND", "inputs": ["Pr", "G1", "G4"], "stage": 1},
            {"id": "G4", "type": "NAND", "inputs": ["G3", "G2", "Cr"], "stage": 1},
            {"id": "G5", "type": "NAND", "inputs": ["CLK", "CLK"], "stage": 1},
            {"id": "G6", "type": "NAND", "inputs": ["G3", "G5"], "stage": 2},
            {"id": "G7", "type": "NAND", "inputs": ["G5", "G4"], "stage": 2},
            {"id": "G8", "type": "NAND", "inputs": ["G6", "G9"], "stage": 3},
            {"id": "G9", "type": "NAND", "inputs": ["G8", "G7"], "stage": 3},
        ],
        "output_drivers": {"Q": "G8", "Q'": "G9"},
    },
    "sr_nor_latch": {
        "title": "SR Latch (NOR Kapılı Mandal)",
        "inputs": ["R", "S"],
        "outputs": ["Q", "Q'"],
        "input_modes": {"R": "push_button", "S": "push_button"},
        "gates": [
            {"id": "G1", "type": "NOR", "inputs": ["R", "Q'"], "stage": 0},
            {"id": "G2", "type": "NOR", "inputs": ["Q", "S"], "stage": 0},
        ],
        "output_drivers": {"Q": "G1", "Q'": "G2"},
    },
    "d_latch": {
        "title": "Gated D Latch (EN Kontrol Girişli — 5× NAND)",
        "inputs": ["D", "EN"],
        "outputs": ["Q", "Q'"],
        "input_modes": {"D": "switch", "EN": "push_button"},
        "gates": [
            {"id": "G1", "type": "NAND", "inputs": ["D", "D"], "stage": 0},
            {"id": "G2", "type": "NAND", "inputs": ["D", "EN"], "stage": 1},
            {"id": "G3", "type": "NAND", "inputs": ["EN", "G1"], "stage": 1},
            {"id": "G4", "type": "NAND", "inputs": ["G2", "Q'"], "stage": 2},
            {"id": "G5", "type": "NAND", "inputs": ["Q", "G3"], "stage": 2},
        ],
        "output_drivers": {"Q": "G4", "Q'": "G5"},
    },
    "d_ms_ff": {
        "title": "Master-Slave D Flip-Flop (CLK & D)",
        "inputs": ["CLK", "D"],
        "outputs": ["Q", "Q'"],
        "input_modes": {"CLK": "push_button", "D": "switch"},
        "gates": [
            {"id": "G1", "type": "NAND", "inputs": ["D", "D"], "stage": 0},
            {"id": "G2", "type": "NAND", "inputs": ["CLK", "CLK"], "stage": 0},
            {"id": "G3", "type": "NAND", "inputs": ["D", "CLK"], "stage": 1},
            {"id": "G4", "type": "NAND", "inputs": ["CLK", "G1"], "stage": 1},
            {"id": "G5", "type": "NAND", "inputs": ["G3", "G6"], "stage": 2},
            {"id": "G6", "type": "NAND", "inputs": ["G5", "G4"], "stage": 2},
            {"id": "G7", "type": "NAND", "inputs": ["G5", "G2"], "stage": 3},
            {"id": "G8", "type": "NAND", "inputs": ["G2", "G6"], "stage": 3},
            {"id": "G9", "type": "NAND", "inputs": ["G7", "Q'"], "stage": 4},
            {"id": "G10", "type": "NAND", "inputs": ["Q", "G8"], "stage": 4},
        ],
        "output_drivers": {"Q": "G9", "Q'": "G10"},
    },
    "t_ff": {
        "title": "Master-Slave T Flip-Flop (Cr, CLK, T)",
        "inputs": ["Cr", "CLK", "T"],
        "outputs": ["Q", "Q'"],
        "input_modes": {"Cr": "switch", "CLK": "push_button", "T": "switch"},
        "gates": [
            {"id": "G1", "type": "NAND", "inputs": ["Q'", "T", "CLK"], "stage": 0},
            {"id": "G2", "type": "NAND", "inputs": ["CLK", "T", "Q"], "stage": 0},
            {"id": "G5", "type": "NAND", "inputs": ["CLK", "CLK"], "stage": 0},
            {"id": "G3", "type": "NAND", "inputs": ["G1", "G4"], "stage": 1},
            {"id": "G4", "type": "NAND", "inputs": ["G3", "G2", "Cr"], "stage": 1},
            {"id": "G6", "type": "NAND", "inputs": ["G3", "G5"], "stage": 2},
            {"id": "G7", "type": "NAND", "inputs": ["G5", "G4"], "stage": 2},
            {"id": "G8", "type": "NAND", "inputs": ["G6", "G9"], "stage": 3},
            {"id": "G9", "type": "NAND", "inputs": ["G8", "G7"], "stage": 3},
        ],
        "output_drivers": {"Q": "G8", "Q'": "G9"},
    },
}
