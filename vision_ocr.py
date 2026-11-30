"""
Logic Lab Studio - Föy / Ödev Ekran Görüntüsü (SS) Okuyucu (Gemini Vision OCR)
Panodan yapıştırılan (Ctrl+V) veya yüklenen görseldeki Truth Table, K-Map,
Boolean denklemi ve kapı kısıtlamalarını ("only NAND gates" vb.) otomatik çıkarır.
"""

from __future__ import annotations

import base64
import io
import json
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from PIL import Image

_CACHED_MODELS: List[str] = []


def detect_default_api_key() -> str:
    """Kullanıcının mevcut WinIsland ayarlarında kayıtlı Gemini API anahtarı varsa otomatik okur."""
    candidates = [
        Path.home() / "OneDrive" / "Masaüstü" / "WinIsland_Jarvis_v26" / "WinIsland" / "settings.json",
        Path.home() / "Desktop" / "WinIsland_Jarvis_v26" / "WinIsland" / "settings.json",
    ]
    for p in candidates:
        try:
            if p.is_file():
                data = json.loads(p.read_text(encoding="utf-8"))
                key = str(data.get("gemini_api_key", "")).strip()
                if key:
                    return key
        except Exception:
            continue
    return ""


def _discover_models(api_key: str) -> List[str]:
    global _CACHED_MODELS
    if _CACHED_MODELS:
        return list(_CACHED_MODELS)

    fallback = [
        "models/gemini-2.5-flash",
        "models/gemini-2.0-flash",
        "models/gemini-flash-latest",
        "models/gemini-2.5-pro",
    ]
    try:
        url = f"https://generativelanguage.googleapis.com/v1beta/models?key={urllib.parse.quote(api_key)}"
        req = urllib.request.Request(url, headers={"User-Agent": "LogicLabStudio/1.0"})
        with urllib.request.urlopen(req, timeout=8) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        avail = []
        for m in payload.get("models", []):
            name = m.get("name", "")
            methods = m.get("supportedGenerationMethods", [])
            if "generateContent" in methods and "gemini" in name and "tts" not in name and "image-generation" not in name:
                avail.append(name)
        if avail:
            preferred = sorted(
                avail,
                key=lambda n: (
                    0 if "2.5-flash" in n else (1 if "2.0-flash" in n else (2 if "flash" in n else 3)),
                    n,
                ),
            )
            _CACHED_MODELS = preferred[:6]
            return list(_CACHED_MODELS)
    except Exception:
        pass
    return fallback


def extract_logic_from_image(image: Image.Image, api_key: str) -> Tuple[Optional[dict], Optional[str]]:
    """
    Görseldeki doğruluk tablosunu (maks. 6 giriş / 64 satır), K-haritasını veya
    lojik denklemleri yapılandırılmış JSON olarak çözümler.
    Dönüş: (parsed_dict, error_msg)
    """
    key = (api_key or "").strip().strip('"').strip("'")
    if not key:
        return None, "Ekran görüntüsü okumak için sağ üstten Gemini API anahtarı girin."

    # Görseli netliği koruyarak JPEG base64'e dönüştür
    rgb = image.convert("RGB")
    max_dim = 1600
    if max(rgb.width, rgb.height) > max_dim:
        scale = max_dim / float(max(rgb.width, rgb.height))
        rgb = rgb.resize((int(rgb.width * scale), int(rgb.height * scale)), Image.Resampling.LANCZOS)

    buf = io.BytesIO()
    rgb.save(buf, format="JPEG", quality=88)
    b64_img = base64.b64encode(buf.getvalue()).decode("ascii")

    prompt = """Sen bir Sayısal Tasarım (Logic Design) laboratuvar asistanısın.
Verilen ekran görüntüsündeki (doğruluk tablosu / truth table, Karnaugh haritası, Boolean denklemi, minterm Σm(...) ifadesi veya devre sorusu) verileri dikkatle oku ve SADECE geçerli bir JSON nesnesi döndür (markdown kod bloğu dışında açıklama yazma).

JSON şeması:
{
  "inputs": ["A", "B", "C"],
  "outputs": ["F"],
  "equations": ["F = A'B + BC"],
  "truth_table": {
    "F": ["0", "0", "0", "1", "0", "1", "0", "1"]
  },
  "allowed_gates": [],
  "summary": "Kısa Türkçe özet"
}

KURALLAR:
1. "inputs": Giriş değişken isimleri (en az 1, en fazla 6 değişken, örn. ["A","B","C","D"]).
2. "outputs": Çıkış isimleri (1 ile 12 arası, örn. ["F"], ["S", "Cout"] veya 7-segment ["a","b","c","d","e","f","g"]).
3. Görselde Truth Table veya Karnaugh Haritası varsa, "truth_table" içinde her çıkış için 2^(giriş sayısı) uzunluğunda ("0" indeksinden 2^N-1 indeksine standart ikili sırayla: 000, 001, 010, ...) "0", "1" veya "X" (don't care) dizisi ver.
4. Görselde yalnız denklem veya Σm(...) varsa "truth_table" boş {} bırakılabilir, "equations" dizisine standart biçimde (NOT için A', XOR için ^, OR için +, AND için * kullanarak, örn. "F = A'*B + C*D" veya "F = m(1,3,5,7) + d(2)") yaz.
5. Eğer soruda kapı kısıtlaması belirtilmişse (örn. "only NAND gates", "sadece NOR kapıları ile", "using AND, OR, NOT") "allowed_gates" listesine ["NAND"] gibi büyük harfle ekle; belirtilmemişse [] bırak."""

    req_body = {
        "contents": [
            {
                "parts": [
                    {"text": prompt},
                    {"inline_data": {"mime_type": "image/jpeg", "data": b64_img}},
                ]
            }
        ],
        "generationConfig": {"temperature": 0.1},
    }
    raw_bytes = json.dumps(req_body).encode("utf-8")

    last_err = "Model yanıt vermedi."
    for model_name in _discover_models(key):
        mp = model_name if model_name.startswith("models/") else f"models/{model_name}"
        url = f"https://generativelanguage.googleapis.com/v1beta/{mp}:generateContent?key={urllib.parse.quote(key)}"
        try:
            req = urllib.request.Request(
                url,
                data=raw_bytes,
                headers={"Content-Type": "application/json", "User-Agent": "LogicLabStudio/1.0"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=25) as resp:
                res = json.loads(resp.read().decode("utf-8"))
            cands = res.get("candidates") or []
            if not cands:
                continue
            txt = "".join(p.get("text", "") for p in cands[0].get("content", {}).get("parts", [])).strip()
            s_idx = txt.find("{")
            e_idx = txt.rfind("}")
            if s_idx != -1 and e_idx != -1 and e_idx > s_idx:
                parsed = json.loads(txt[s_idx : e_idx + 1])
                return parsed, None
            last_err = "Görselden geçerli tablo/denklem formatı çıkarılamadı."
        except urllib.error.HTTPError as he:
            if he.code in (404, 429):
                last_err = f"API Limit/Model ({he.code})"
                continue
            return None, f"Gemini API Hatası ({he.code}) — API anahtarını kontrol edin."
        except Exception as exc:
            last_err = f"Bağlantı/Okuma hatası: {str(exc)[:60]}"
            break

    return None, last_err
