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

    def evaluate_state(self, input_bits: Dict[str, int]) -> Tuple[Dict[str, int], Dict[str, int]]:
        """
        Verilen giriş bitleri için tüm sinyallerin (kapı çıkışları dahil) ve devre çıkışlarının
        0/1 değerlerini hesaplar.
        Dönüş: (signal_values, output_values)
        """
        sig: Dict[str, int] = {"GND": 0, "0": 0, "VCC": 1, "1": 1}
        for name in self.input_names:
            sig[name] = 1 if input_bits.get(name, 0) else 0

        for g in self.gates:
            in_vals = [sig.get(inp, 0) for inp in g.inputs]
            gt = g.gate_type
            if gt == "NOT":
                val = 1 - in_vals[0]
            elif gt == "AND":
                val = 1 if all(v == 1 for v in in_vals) else 0
            elif gt == "NAND":
                val = 0 if all(v == 1 for v in in_vals) else 1
            elif gt == "OR":
                val = 1 if any(v == 1 for v in in_vals) else 0
            elif gt == "NOR":
                val = 0 if any(v == 1 for v in in_vals) else 1
            elif gt == "XOR":
                val = 0
                for v in in_vals:
                    val ^= v
            elif gt == "XNOR":
                val = 0
                for v in in_vals:
                    val ^= v
                val = 1 - val
            else:
                val = 0
            sig[g.gate_id] = val

        out_vals = {out_name: sig.get(drv, 0) for out_name, drv in self.output_drivers.items()}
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

    # Katmanlara göre soldan sağa, yukarıdan aşağıya 1, 2, 3, 4... şeklinde numaralandır
    if gates:
        sorted_gates = sorted(
            gates,
            key=lambda g: (g.stage, ALL_GATE_TYPES.index(g.gate_type) if g.gate_type in ALL_GATE_TYPES else 99),
        )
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

IC_MULTI_INPUT_NAMES: Dict[Tuple[str, int], str] = {
    ("AND", 3): "7411",
    ("AND", 4): "7421",
    ("NAND", 3): "7410",
    ("NAND", 4): "7420",
    ("NOR", 3): "7427",
    ("OR", 3): "4075",
}


def _assign_74xx_pin_hint(gate_type: str, num_inputs: int, slots_used: Dict[str, int]) -> str:
    if gate_type == "NOT" or num_inputs == 2:
        spec = IC_74XX_SPECS.get(gate_type)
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
    for g in circuit.gates:
        if g.gate_type == "NOT" or len(g.inputs) == 2:
            spec = IC_74XX_SPECS.get(g.gate_type)
            if spec:
                code, plist = spec
                chip_totals[code] = chip_totals.get(code, 0) + 1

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
