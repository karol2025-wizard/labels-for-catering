import base64
import html
import os
import re
import zlib
from io import BytesIO
from typing import NamedTuple

import streamlit as st
import streamlit.components.v1 as components
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from reportlab.lib.units import inch

st.set_page_config(
    page_title="Labels for Catering",
    page_icon="✦",
    layout="centered",
    initial_sidebar_state="collapsed",
)

ALLERGIES = [
    "Lait",
    "Lait et noix",
    "Végan et noix",
    "Végan et gluten",
    "Gluten, viande et lait",
    "Gluten, viande et noix",
    "Gluten et noix",
    "Végan",
    "Contient des noix",
    "Contient du gluten",
    "Ne contient pas d'ail",
]

ITEMS = {
    "Salades": [
        "Fattouch Classique",
        "Fattouch Zesté",
        "Chou Frisé",
        "Pour Fattouch",
        "Pour Zesté",
    ],
    "Mezzes": [
        "Kibbeh Pistaches",
    ],
    "Kit": [
        "Kit Taouk Croustillant",
        "Kit Saumon",
        "Kit Shawarma Agneau",
        "Kit Shish Taouk",
        "Riz",
        "Quinoa",
    ],
    "Plats Individus": [
        "Assiette Shawarma Agneau",
        "Assiette Shish Taouk",
        "Assiette Mixte — Shish Taouk + Agneau",
        "Assiette Saumon",
        "Shawarma Hummus — Agneau",
        "Assiette Falafel",
        "Assiette Chou-Fleur",
    ],
    "Sandwiches": [
        "Taouk Croustillant",
        "Shish Taouk",
        "Shawarma — Agneau",
        "Chou-Fleur",
        "Falafel",
        "Shawarma — Poulet",
        "Halloumi",
    ],
    "Dessert": [
        "Biscuit Fraise Amande",
        "Biscuit Baklava Pistache",
        "Biscuit Datte",
        "Kit Biscuits",
    ],
}

NOTES = {"Pour Fattouch", "Pour Zesté"}

RICE_KITS = {
    "Kit Taouk Croustillant",
    "Kit Saumon",
    "Kit Shawarma Agneau",
    "Kit Shish Taouk",
}

SKIP_ORDER_ITEMS = ("yalanji", "trempette", "biscuit", "cookie", "tarator", "garlic sauce", "sauce ail")
DIP_WORDS = ("mouhammara", "muhammara", "mutabbal", "labneh", "pain saj")


def _pdf_lines(data: bytes) -> list[str]:
    lines = []
    for stream in re.findall(rb"stream\r?\n(.*?)\r?\nendstream", data, re.S):
        try:
            text = zlib.decompress(stream).decode("latin1")
        except zlib.error:
            continue
        for block in re.findall(r"\[(.*?)\] TJ", text, re.S):
            parts = re.findall(r"<([0-9A-Fa-f]+)>", block)
            if not parts:
                continue
            line = bytes.fromhex("".join(parts)).decode("cp1252").strip()
            if line:
                lines.append(line)
    return lines


def _skip_order_item(name: str, as_plate: bool = False) -> bool:
    folded = name.lower()
    if any(token in folded for token in SKIP_ORDER_ITEMS):
        return True
    if "hummus" in folded and "shawarma" not in folded and "plate" not in folded and "plat" not in folded:
        return True
    if any(word in folded for word in DIP_WORDS):
        return True
    if "chou-fleur" in folded or "chou fleur" in folded:
        return not as_plate
    return False


def _kit_side(parts: list[str]) -> str:
    if any("quinoa" in part.lower() for part in parts):
        return "Quinoa"
    return "Riz"


def _left_out_label(name: str) -> str:
    folded = name.lower()
    if ("biscuit" in folded or "cookie" in folded) and "noix" not in folded:
        return f"{name} — contient des noix"
    return name


def _sticker_for_item(name: str, as_plate: bool = False) -> str | None:
    if _skip_order_item(name, as_plate):
        return None
    folded = name.lower()
    has_chicken = "chicken" in folded or "poulet" in folded
    has_lamb = "lamb" in folded or "agneau" in folded
    folded = re.sub(r"\s*\(.*?\)", " ", folded)
    folded = re.sub(r"\s*\(traiteur\)", "", folded)
    folded = re.sub(r"\s*-\s*traiteur\s*$", "", folded)
    folded = re.sub(r"\s*-\s*\d+\s*pcs", "", folded)
    folded = re.sub(r"\s+", " ", folded).strip(" -")
    as_plate = as_plate or "plate" in folded or "plat" in folded
    if "fattouch" in folded and "zest" in folded:
        return "Fattouch Zesté"
    if "fattouch" in folded:
        return "Fattouch Classique"
    plain = folded.replace("é", "e").replace("è", "e").replace("ê", "e")
    if "kibbe" in plain or "kebbe" in plain:
        return "Kibbeh Pistaches"
    if "kale" in folded or "chou fris" in folded:
        return "Chou Frisé"
    crispy = "crispy" in folded or "croustillant" in folded
    if "shish" in folded and has_lamb and "kit" not in folded:
        return "Assiette Mixte — Shish Taouk + Agneau"
    if "shish taouk" in folded and "kit" in folded:
        return "Kit Shish Taouk"
    if "shish taouk" in folded:
        return "Assiette Shish Taouk" if as_plate else "Shish Taouk"
    if crispy and "taouk" in folded and "kit" in folded:
        return "Kit Taouk Croustillant"
    if crispy and "taouk" in folded:
        return "Taouk Croustillant"
    if "shawarma" in folded and "hummus" in folded:
        return "Shawarma Hummus — Agneau"
    if "shawarma" in folded and has_lamb and "kit" in folded:
        return "Kit Shawarma Agneau"
    if "shawarma" in folded and has_lamb:
        return "Assiette Shawarma Agneau" if as_plate else "Shawarma — Agneau"
    if "shawarma" in folded and has_chicken:
        return "Shawarma — Poulet"
    if ("saumon" in folded or "salmon" in folded) and "kit" in folded:
        return "Kit Saumon"
    if "saumon" in folded or "salmon" in folded:
        return "Assiette Saumon"
    if "falafel" in folded:
        return "Assiette Falafel" if as_plate else "Falafel"
    if "halloumi" in folded:
        return "Halloumi"
    if "cauliflower" in folded or "chou-fleur" in folded or "chou fleur" in folded:
        return "Assiette Chou-Fleur" if as_plate else "Chou-Fleur"
    if folded == "riz" or folded == "rice":
        return "Riz"
    if "quinoa" in folded:
        return "Quinoa"
    return None


_FATTOUCH_EXTRAS = (
    ("halloumi", "Halloumi"),
    ("saumon", "Saumon"),
    ("salmon", "Saumon"),
    ("falafel", "Falafel"),
    ("poulet", "Poulet"),
    ("chicken", "Poulet"),
    ("agneau", "Agneau"),
    ("lamb", "Agneau"),
    ("chou-fleur", "Chou-Fleur"),
    ("chou fleur", "Chou-Fleur"),
    ("cauliflower", "Chou-Fleur"),
)


def _fattouch_extra(name: str) -> str:
    folded = name.lower()
    for needle, label in _FATTOUCH_EXTRAS:
        if needle in folded:
            return label
    if "+" not in name:
        return ""
    extra = name.split("+", 1)[1]
    extra = re.sub(r"\s*/\s*.*$", "", extra)
    extra = re.sub(r"\(.*?\)", "", extra).strip(" -")
    if not extra:
        return ""
    return extra[:1].upper() + extra[1:]


def _choice_stickers(name: str, as_plate: bool = False) -> list[str]:
    folded = name.lower()
    if "fattouch" in folded and not _skip_order_item(name, as_plate):
        kind = "Fattouch Zesté" if "zest" in folded else "Fattouch Classique"
        extra = _fattouch_extra(name)
        return [f"{kind} — {extra}"] if extra else [kind]
    mapped = _sticker_for_item(name, as_plate)
    return [mapped] if mapped else []


def _order_stickers_for(name: str, detail: str | None) -> list[str]:
    as_plate = "plat" in name.lower()
    if "assortiment" in name.lower() and detail:
        return _choice_stickers(detail, as_plate=as_plate)
    return _choice_stickers(name, as_plate=as_plate)


def _component_parent(sticker: str | None) -> str | None:
    if not sticker:
        return None
    if sticker.startswith("Fattouch Classique"):
        return "Fattouch Classique"
    if sticker.startswith("Fattouch Zesté"):
        return "Fattouch Zesté"
    return sticker


def _is_detail_line(line: str) -> bool:
    if re.fullmatch(r"\d+x", line) or re.fullmatch(r"\d+", line):
        return False
    if "MANAGER" in line or line.startswith("Sous-total") or line.startswith("!"):
        return False
    return True


def _sticker_for_component(parent: str | None, name: str) -> str | None:
    if not parent:
        return None
    folded = name.lower()
    if "fried pita" in folded or "dressing" in folded:
        if parent == "Fattouch Zesté":
            return "Pour Zesté"
        return "Pour Fattouch"
    return None


class OrderLabels(NamedTuple):
    order_id: str
    queue: list[tuple[str, int]]
    left_out: list[str]
    client: str
    allergy: str
    allergy_notes: list[str]


_ALLERGY_RE = re.compile(r"allerg|intol[eé]ran|anaphyla", re.I)
ATTENTION_COPIES = 2


def _is_page_chrome(line: str) -> bool:
    if line.startswith("FOL-") or re.fullmatch(r"\d+/\d+", line):
        return True
    folded = line.lower()
    if folded in {"gérant", "gerant", "livraison", "articles", "client", "sous-total", "total"}:
        return True
    return folded.startswith("commande complète") or folded.startswith("commande complete")


def _client_name(lines: list[str]) -> str:
    try:
        index = lines.index("CLIENT") + 1
    except ValueError:
        return ""
    if index >= len(lines):
        return ""
    name = lines[index].strip()
    if not name or _is_page_chrome(name) or "@" in name:
        return ""
    return name


def _instruction_lines(lines: list[str]) -> list[str]:
    start = None
    for index, line in enumerate(lines):
        folded = line.lower().replace("é", "e").replace("è", "e")
        if folded.startswith("instructions speciales"):
            start = index + 1
            break
    if start is None:
        return []
    collected: list[str] = []
    for line in lines[start:]:
        if line in {"ARTICLES", "CLIENT", "NOTES DE LIVRAISON"} or line.startswith("Sous-total"):
            break
        if _is_page_chrome(line):
            continue
        cleaned = line.strip()
        if cleaned:
            collected.append(cleaned)
    return collected


def _instruction_blocks(lines: list[str]) -> list[str]:
    blocks: list[str] = []
    for line in lines:
        if blocks and line[:1].islower():
            blocks[-1] = f"{blocks[-1]} {line}"
        else:
            blocks.append(line)
    return blocks


def _short_allergy_clause(block: str) -> str:
    cleaned = block.strip(" .;")
    if len(cleaned) <= 42:
        return cleaned
    match = _ALLERGY_RE.search(cleaned)
    if not match:
        return "Allergie"
    tail = cleaned[match.start() :]
    tail = re.split(r"[,:]|\.(?:\s|$)", tail, maxsplit=1)[0].strip(" .;:")
    if len(tail) > 42:
        tail = tail[:42].rsplit(" ", 1)[0]
    return tail or "Allergie"


def _allergy_from(lines: list[str]) -> tuple[str, list[str]]:
    blocks = [block for block in _instruction_blocks(lines) if _ALLERGY_RE.search(block)]
    if not blocks:
        return "", []
    phrases: list[str] = []
    for block in blocks:
        phrase = _short_allergy_clause(block)
        if phrase not in phrases:
            phrases.append(phrase)
    if len(phrases) == 1:
        return phrases[0], blocks
    joined = " · ".join(phrases)
    return (joined if len(joined) <= 42 else "Allergie"), blocks


def _short_client(client: str) -> str:
    parts = client.split()
    if len(parts) < 2:
        return client
    return f"{' '.join(parts[:-1])} {parts[-1][:1].upper()}"


def order_stickers(data: bytes) -> OrderLabels:
    lines = _pdf_lines(data)
    order_id = next((line for line in lines if line.startswith("FOL-") and "MANAGER" not in line), "")
    try:
        index = lines.index("ARTICLES") + 1
    except ValueError:
        client = _client_name(lines)
        allergy, notes = _allergy_from(_instruction_lines(lines))
        return OrderLabels(order_id, [], [], client, allergy, notes)
    queue: list[tuple[str, int]] = []
    left_out: list[str] = []
    while index < len(lines):
        line = lines[index]
        if line.startswith("Sous-total"):
            break
        if "MANAGER" in line:
            index += 1
            continue
        qty_match = re.fullmatch(r"(\d+)x", line)
        if not qty_match:
            index += 1
            continue
        quantity = int(qty_match.group(1))
        index += 1
        if index >= len(lines):
            break
        raw_name = lines[index]
        index += 1
        detail = None
        if "assortiment" in raw_name.lower() and index < len(lines) and _is_detail_line(lines[index]):
            detail = lines[index]
            index += 1
        stickers = _order_stickers_for(raw_name, detail)
        side_notes = [raw_name, detail or ""]
        components: list[tuple[int, str]] = []
        notes: list[str] = []
        while index < len(lines) and not re.fullmatch(r"\d+x", lines[index]) and "MANAGER" not in lines[index]:
            if re.fullmatch(r"\d+", lines[index]):
                component_qty = int(lines[index])
                index += 1
                if index >= len(lines):
                    break
                components.append((component_qty, lines[index]))
                side_notes.append(lines[index])
                index += 1
            else:
                notes.append(lines[index])
                side_notes.append(lines[index])
                index += 1
        if stickers:
            for sticker in stickers:
                queue.append((sticker, quantity))
                if sticker in RICE_KITS:
                    queue.append((_kit_side(side_notes), quantity))
        parent = _component_parent(stickers[0] if stickers else None)
        saw_accompaniment = False
        printed_extra = False
        for component_qty, component in components:
            if any(word in component.lower() for word in ("quinoa", "riz", "rice")) and stickers and stickers[0] in RICE_KITS:
                continue
            child = _sticker_for_component(parent, component)
            if child:
                queue.append((child, component_qty))
                saw_accompaniment = True
            else:
                mapped = _sticker_for_item(component)
                if mapped:
                    queue.append((mapped, component_qty))
                    printed_extra = True
                elif parent and not _skip_order_item(component, as_plate=False):
                    left_out.append(_left_out_label(component))
        for note in notes:
            if note.startswith("!"):
                continue
            mapped = _sticker_for_item(note)
            if mapped and mapped not in {"Riz", "Quinoa"}:
                queue.append((mapped, quantity))
                printed_extra = True
        if not stickers and not printed_extra:
            left_out.append(_left_out_label(detail or raw_name))
        if parent in {"Fattouch Classique", "Fattouch Zesté"} and not saw_accompaniment:
            dressing = "Pour Zesté" if parent == "Fattouch Zesté" else "Pour Fattouch"
            queue.append((dressing, quantity * 2))
    merged: list[tuple[str, int]] = []
    for name, count in queue:
        if merged and merged[-1][0] == name:
            merged[-1] = (name, merged[-1][1] + count)
        else:
            merged.append((name, count))
    client = _client_name(lines)
    allergy, notes = _allergy_from(_instruction_lines(lines))
    return OrderLabels(order_id, merged, left_out, client, allergy, notes)


TEAL = "#6EAFC0"
LABEL_W = 3 * inch
LABEL_H = 1 * inch
FONT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts")


def burst(color: str, size: int = 78) -> str:
    petals = []
    for angle in (0, 45, 90, 135):
        petals.append(
            f'<ellipse cx="50" cy="50" rx="15" ry="40" fill="{color}" '
            f'transform="rotate({angle} 50 50)"/>'
        )
    return (
        f'<svg class="burst" width="{size}" height="{size}" viewBox="0 0 100 100" '
        f'aria-hidden="true">{"".join(petals)}</svg>'
    )


def label_lines(name: str) -> list[str]:
    if " — " in name:
        return [part.strip() for part in name.split(" — ", 1)]
    return [name]


def _register_fonts() -> None:
    if "Outfit-Bold" in pdfmetrics.getRegisteredFontNames():
        return
    pdfmetrics.registerFont(TTFont("Outfit", os.path.join(FONT_DIR, "Outfit-Regular.ttf")))
    pdfmetrics.registerFont(TTFont("Outfit-Bold", os.path.join(FONT_DIR, "Outfit-Bold.ttf")))


def _fit_size(text: str, font: str, max_width: float, start: float, minimum: float) -> float:
    size = start
    while size > minimum and pdfmetrics.stringWidth(text, font, size) > max_width:
        size -= 0.25
    return size


def _draw_burst(pdf: canvas.Canvas, cx: float, cy: float, ink: tuple[float, float, float]) -> None:
    pdf.setFillColorRGB(*ink)
    for angle in (0, 45, 90, 135):
        pdf.saveState()
        pdf.translate(cx, cy)
        pdf.rotate(angle)
        pdf.ellipse(-5.2, -15.5, 5.2, 15.5, fill=1, stroke=0)
        pdf.restoreState()


def build_label_pdf(name: str, kicker: str, inverted: bool = False) -> bytes:
    _register_fonts()
    buffer = BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=(LABEL_W, LABEL_H))
    ink = (1, 1, 1) if inverted else (0, 0, 0)
    if inverted:
        pdf.setFillColorRGB(0, 0, 0)
        pdf.rect(0, 0, LABEL_W, LABEL_H, fill=1, stroke=0)
    _draw_burst(pdf, 26, LABEL_H / 2, ink)

    lines = label_lines(name)
    text_x = 48
    max_width = LABEL_W - text_x - 8
    pdf.setFillColorRGB(*ink)
    if kicker and len(lines) == 1:
        kicker_size = 7
        name_size = _fit_size(lines[0], "Outfit-Bold", max_width, 16, 10)
        block = kicker_size + 4 + name_size
        top = (LABEL_H + block) / 2
        pdf.setFont("Outfit-Bold", kicker_size)
        pdf.drawString(text_x, top - kicker_size, kicker.upper())
        pdf.setFont("Outfit-Bold", name_size)
        pdf.drawString(text_x, top - kicker_size - 4 - name_size, lines[0])
    elif kicker:
        kicker_size = 7
        first = _fit_size(lines[0], "Outfit-Bold", max_width, 13, 9)
        second = _fit_size(lines[1], "Outfit-Bold", max_width, 11, 8)
        block = kicker_size + 3 + first + 2 + second
        top = (LABEL_H + block) / 2
        pdf.setFont("Outfit-Bold", kicker_size)
        pdf.drawString(text_x, top - kicker_size, kicker.upper())
        pdf.setFont("Outfit-Bold", first)
        pdf.drawString(text_x, top - kicker_size - 3 - first, lines[0])
        pdf.setFont("Outfit-Bold", second)
        pdf.drawString(text_x, top - kicker_size - 3 - first - 2 - second, lines[1])
    elif len(lines) == 1:
        name_size = _fit_size(lines[0], "Outfit-Bold", max_width, 22, 12)
        pdf.setFont("Outfit-Bold", name_size)
        pdf.drawString(text_x, (LABEL_H - name_size) / 2 + 1, lines[0])
    else:
        first = _fit_size(lines[0], "Outfit-Bold", max_width, 16, 11)
        second = _fit_size(lines[1], "Outfit-Bold", max_width, 13, 9)
        block = first + 3 + second
        top = (LABEL_H + block) / 2
        pdf.setFont("Outfit-Bold", first)
        pdf.drawString(text_x, top - first, lines[0])
        pdf.setFont("Outfit-Bold", second)
        pdf.drawString(text_x, top - first - 3 - second, lines[1])

    pdf.showPage()
    pdf.save()
    return buffer.getvalue()


def warning_triangle(color: str, size: str = "0.64in") -> str:
    return (
        f'<svg class="warn" width="{size}" height="{size}" viewBox="0 0 100 100" '
        f'aria-hidden="true">'
        f'<polygon points="50,7 95,90 5,90" fill="none" stroke="{color}" '
        f'stroke-width="7" stroke-linejoin="round"/>'
        f'<rect x="46" y="34" width="8" height="28" fill="{color}"/>'
        f'<circle cx="50" cy="74" r="5.2" fill="{color}"/>'
        f"</svg>"
    )


def _ink_plate() -> str:
    return (
        '<svg class="ink-plate" xmlns="http://www.w3.org/2000/svg" '
        'width="3in" height="1in" viewBox="0 0 300 100" preserveAspectRatio="none">'
        '<rect width="300" height="100" fill="#000000"/></svg>'
    )


def label_markup(name: str, kicker: str, inverted: bool, footer: str = "") -> str:
    lines = label_lines(name)
    if len(lines) == 1:
        if len(lines[0]) > 24:
            size = "label-name label-name-long"
        elif len(lines[0]) > 18:
            size = "label-name label-name-medium"
        else:
            size = "label-name"
        if not kicker:
            size += " label-solo"
        if name in NOTES:
            size += " label-script"
        name_html = f'<div class="{size}">{html.escape(lines[0])}</div>'
    else:
        name_html = (
            f'<div class="label-name label-name-two">{html.escape(lines[0])}</div>'
            f'<div class="label-name label-name-sub">{html.escape(lines[1])}</div>'
        )
    kicker_html = (
        f'<div class="label-kicker">{html.escape(kicker)}</div>' if kicker else ""
    )
    allergy = " label-allergy" if inverted else ""
    tagged = " label-tagged" if footer else ""
    star = burst("#ffffff" if inverted else "#111111", "0.58in")
    footer_html = (
        f'<div class="label-footer">{html.escape(footer)}</div>' if footer else ""
    )
    return (
        f'<div class="label{allergy}{tagged}">{star}'
        f'<div class="label-copy">{kicker_html}{name_html}</div>{footer_html}</div>'
    )


def attention_markup(phrase: str, footer: str) -> str:
    specific = phrase.strip().lower() not in {"", "allergie", "allergy"}
    if specific:
        phrase_class = "label-attention-phrase"
        if len(phrase) > 32:
            phrase_class += " label-attention-phrase-long"
        phrase_html = f'<div class="{phrase_class}">{html.escape(phrase)}</div>'
        title_class = "label-attention-title"
    else:
        phrase_html = ""
        title_class = "label-attention-title label-attention-solo"
    footer_html = (
        f'<div class="label-footer">{html.escape(footer)}</div>' if footer else ""
    )
    return (
        f'<div class="label label-allergy label-attention label-tagged">{_ink_plate()}'
        f'{warning_triangle("#ffffff")}'
        f'<div class="label-copy"><div class="{title_class}">Attention</div>'
        f"{phrase_html}</div>{footer_html}</div>"
    )


def sticker_html(name: str, kicker: str, inverted: bool = False, footer: str = "") -> str:
    return (
        '<div class="label-slot"><div class="label-zoom">'
        f"{label_markup(name, kicker, inverted, footer)}"
        "</div></div>"
    )


def attention_sticker_html(phrase: str, footer: str) -> str:
    return (
        '<div class="label-slot"><div class="label-zoom">'
        f"{attention_markup(phrase, footer)}"
        "</div></div>"
    )


def print_page(name: str, kicker: str, inverted: bool) -> str:
    font = base64.b64encode(
        open(os.path.join(FONT_DIR, "Outfit-Bold.ttf"), "rb").read()
    ).decode("ascii")
    bg = "#111111" if inverted else "#ffffff"
    ink = "#ffffff" if inverted else "#111111"
    plate = (
        '<svg class="ink-plate" xmlns="http://www.w3.org/2000/svg" '
        'width="3in" height="1in" viewBox="0 0 300 100" preserveAspectRatio="none">'
        '<rect width="300" height="100" fill="#000000"/></svg>'
        if inverted
        else ""
    )
    return f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<title>Etiquette</title>
<style>
@font-face {{
  font-family: Outfit;
  font-weight: 700;
  src: url(data:font/ttf;base64,{font}) format("truetype");
}}
@page {{ size: 3in 1in; margin: 0; }}
html, body {{
  margin: 0;
  width: 3in;
  height: 1in;
  overflow: hidden;
  background: {bg};
  -webkit-print-color-adjust: exact;
  print-color-adjust: exact;
}}
body {{ position: relative; }}
.ink-plate {{
  position: absolute;
  left: 0;
  top: 0;
  width: 3in;
  height: 1in;
  z-index: 0;
}}
.label {{
  position: relative;
  z-index: 1;
  width: 3in;
  height: 1in;
  box-sizing: border-box;
  background: {bg};
  color: {ink};
  display: flex;
  align-items: center;
  gap: 0.1in;
  padding: 0.08in 0.12in 0.08in 0.1in;
  font-family: Outfit, Arial, sans-serif;
  -webkit-print-color-adjust: exact;
  print-color-adjust: exact;
}}
.label-copy {{ display: flex; flex-direction: column; justify-content: center; }}
.label-kicker {{
  font-size: 7pt; font-weight: 700; letter-spacing: 0.16em;
  text-transform: uppercase; line-height: 1; margin: 0 0 1px;
}}
.label-name {{ font-size: 16pt; font-weight: 700; letter-spacing: -0.03em; line-height: 1.02; white-space: nowrap; }}
.label-name-medium {{ font-size: 13.5pt; }}
.label-name-long {{ font-size: 12pt; }}
.label-solo {{ font-size: 20pt; }}
.label-name-two {{ font-size: 13pt; }}
.label-name-sub {{ font-size: 11pt; margin-top: 1px; }}
.label-name.label-script {{
  font-family: Georgia, "Palatino Linotype", Palatino, serif;
  font-style: italic;
  font-weight: 500;
  letter-spacing: 0.01em;
}}
</style>
</head>
<body>
{plate}
{label_markup(name, kicker, inverted)}
</body>
</html>"""


def print_batch(entries: list[tuple[str, str, str]]) -> str:
    font = base64.b64encode(
        open(os.path.join(FONT_DIR, "Outfit-Bold.ttf"), "rb").read()
    ).decode("ascii")
    labels = []
    for kind, name, footer in entries:
        if kind == "attention":
            labels.append(attention_markup(name, footer))
        else:
            labels.append(label_markup(name, "", False, footer))
    body = "".join(labels)
    return f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<title>Etiquettes</title>
<style>
@font-face {{
  font-family: Outfit;
  font-weight: 700;
  src: url(data:font/ttf;base64,{font}) format("truetype");
}}
@page {{ size: 3in 1in; margin: 0; }}
html, body {{
  margin: 0;
  background: #ffffff;
  -webkit-print-color-adjust: exact;
  print-color-adjust: exact;
}}
.label {{
  position: relative;
  width: 3in;
  height: 1in;
  box-sizing: border-box;
  background: #ffffff;
  color: #111111;
  display: flex;
  align-items: center;
  gap: 0.1in;
  padding: 0.08in 0.12in 0.08in 0.1in;
  font-family: Outfit, Arial, sans-serif;
  overflow: hidden;
  break-after: page;
  page-break-after: always;
  -webkit-print-color-adjust: exact;
  print-color-adjust: exact;
}}
.label:last-child {{ break-after: auto; page-break-after: auto; }}
.label-allergy {{ background: #111111; color: #ffffff; }}
.label-tagged {{ padding-bottom: 0.16in; }}
.ink-plate {{
  position: absolute;
  left: 0;
  top: 0;
  width: 3in;
  height: 1in;
  z-index: 0;
}}
.warn, .burst, .label-copy {{ position: relative; z-index: 1; }}
.label-copy {{ display: flex; flex-direction: column; justify-content: center; min-width: 0; }}
.label-footer {{
  position: absolute;
  right: 0.1in;
  bottom: 0.045in;
  z-index: 1;
  max-width: 2.35in;
  font-size: 6.5pt;
  font-weight: 700;
  letter-spacing: 0.01em;
  line-height: 1;
  white-space: nowrap;
  overflow: hidden;
}}
.label-attention-title {{
  font-size: 14pt;
  font-weight: 700;
  letter-spacing: 0.12em;
  text-transform: uppercase;
  line-height: 1;
}}
.label-attention-solo {{ font-size: 18pt; }}
.label-attention-phrase {{
  font-size: 10pt;
  font-weight: 700;
  letter-spacing: -0.02em;
  line-height: 1.05;
  margin-top: 2px;
  white-space: normal;
}}
.label-attention-phrase-long {{ font-size: 8.5pt; }}
.label-name {{ font-size: 16pt; font-weight: 700; letter-spacing: -0.03em; line-height: 1.02; white-space: nowrap; }}
.label-name-medium {{ font-size: 13.5pt; }}
.label-name-long {{ font-size: 12pt; }}
.label-solo {{ font-size: 20pt; }}
.label-name-two {{ font-size: 13pt; }}
.label-name-sub {{ font-size: 11pt; margin-top: 1px; }}
.label-name.label-script {{
  font-family: Georgia, "Palatino Linotype", Palatino, serif;
  font-style: italic;
  font-weight: 500;
  letter-spacing: 0.01em;
}}
</style>
</head>
<body>
{body}
</body>
</html>"""


def imprimer_button(page: str) -> None:
    encoded = base64.b64encode(page.encode("utf-8")).decode("ascii")
    components.html(
        f"""
        <button id="print" type="button">Imprimer</button>
        <script>
          const binary = atob("{encoded}");
          const bytes = Uint8Array.from(binary, (c) => c.charCodeAt(0));
          const page = new TextDecoder("utf-8").decode(bytes);
          const parentDoc = window.parent.document;
          let frame = parentDoc.getElementById("label-print-frame");
          if (frame) frame.remove();
          frame = parentDoc.createElement("iframe");
          frame.id = "label-print-frame";
          frame.setAttribute("style", "position:fixed;width:3in;height:1in;border:0;left:0;top:0;transform:translate(-120vw,0);pointer-events:none;");
          let ready = false;
          frame.onload = () => {{
            const fonts = frame.contentWindow.document.fonts;
            const mark = () => {{ ready = true; }};
            if (fonts && fonts.ready) fonts.ready.then(mark);
            else mark();
          }};
          parentDoc.body.appendChild(frame);
          frame.srcdoc = page;
          document.getElementById("print").onclick = () => {{
            const go = () => {{
              frame.contentWindow.focus();
              frame.contentWindow.print();
            }};
            if (ready) go();
            else {{
              const fonts = frame.contentWindow.document.fonts;
              (fonts && fonts.ready ? fonts.ready : Promise.resolve()).then(go);
            }}
          }};
        </script>
        <style>
          html, body {{ margin: 0; background: #E4DFD3; }}
          #print {{
            width: 100%;
            height: 44px;
            border: 1px solid rgba(23, 35, 58, 0.2);
            border-radius: 8px;
            background: #F6F2E9;
            color: #17233A;
            font: 600 16px "Segoe UI", sans-serif;
            cursor: pointer;
          }}
        </style>
        """,
        height=52,
    )


if "screen" not in st.session_state:
    st.session_state.screen = "home"
if "category" not in st.session_state:
    st.session_state.category = None
if "sticker_name" not in st.session_state:
    st.session_state.sticker_name = None
if "sticker_from" not in st.session_state:
    st.session_state.sticker_from = None

st.markdown(
    """
    <style>
    @import url('https://fonts.googleapis.com/css2?family=Outfit:wght@400;500;600;700&display=swap');

    html, body, [class*="css"], .stApp, .stMarkdown, button, p, h1 {
        font-family: Outfit, "Segoe UI", sans-serif;
    }
    .stApp {
        background: #E4DFD3;
    }
    header[data-testid="stHeader"] {
        background: transparent;
    }
    .block-container {
        padding-top: 2.2rem;
        max-width: 680px;
    }
    .brand {
        display: flex;
        align-items: center;
        gap: 16px;
        margin: 8px 0 28px;
    }
    .brand-kicker {
        margin: 0;
        color: #C6A45A;
        font-size: 12px;
        font-weight: 600;
        letter-spacing: 0.22em;
        text-transform: uppercase;
    }
    .brand h1 {
        margin: 2px 0 0;
        color: #17233A;
        font-size: 48px;
        line-height: 0.95;
        font-weight: 700;
        letter-spacing: -0.04em;
    }
    div[class*="st-key-choice_"] button,
    div[class*="st-key-allergy_"] button,
    div[class*="st-key-category_"] button,
    div[class*="st-key-item_"] button,
    div[class*="st-key-note_"] button {
        width: 100%;
        background: transparent;
        color: #17233A;
        border: none;
        border-bottom: 1px solid rgba(23, 35, 58, 0.18);
        border-radius: 0;
        min-height: 74px;
        font-size: 22px;
        font-weight: 600;
        text-align: left;
        padding-left: 4px;
        justify-content: flex-start;
    }
    div[class*="st-key-choice_"] button p,
    div[class*="st-key-allergy_"] button p,
    div[class*="st-key-category_"] button p,
    div[class*="st-key-item_"] button p {
        font-size: 22px;
        font-weight: 600;
    }
    div[class*="st-key-note_"] button,
    div[class*="st-key-note_"] button p {
        font-family: Georgia, "Palatino Linotype", Palatino, serif;
        font-style: italic;
        font-weight: 500;
        font-size: 20px;
        letter-spacing: 0.01em;
    }
    div[class*="st-key-choice_"] button:hover,
    div[class*="st-key-allergy_"] button:hover,
    div[class*="st-key-category_"] button:hover,
    div[class*="st-key-item_"] button:hover,
    div[class*="st-key-note_"] button:hover {
        color: #2C6E78;
        border-bottom-color: #17233A;
        background: transparent;
    }
    div.st-key-back button {
        background: transparent;
        border: none;
        color: #17233A;
        font-weight: 600;
        letter-spacing: 0.08em;
        text-transform: uppercase;
        font-size: 13px;
        padding-left: 0;
    }
    .label-slot {
        height: 2.5in;
        display: flex;
        justify-content: center;
        align-items: flex-start;
        margin-top: 10px;
    }
    .label-zoom {
        width: 3in;
        height: 1in;
        transform: scale(2.5);
        transform-origin: top center;
    }
    .label {
        position: relative;
        width: 3in;
        height: 1in;
        box-sizing: border-box;
        background: #ffffff;
        color: #111111;
        display: flex;
        align-items: center;
        gap: 0.1in;
        padding: 0.08in 0.12in 0.08in 0.1in;
        border: 1px solid #111111;
        overflow: hidden;
    }
    .label-allergy {
        background: #111111;
        color: #ffffff;
    }
    .label-tagged { padding-bottom: 0.16in; }
    .ink-plate {
        position: absolute;
        left: 0;
        top: 0;
        width: 3in;
        height: 1in;
        z-index: 0;
    }
    .warn, .burst { position: relative; z-index: 1; flex: 0 0 auto; }
    .label-footer {
        position: absolute;
        right: 0.1in;
        bottom: 0.045in;
        z-index: 1;
        max-width: 2.35in;
        font-size: 6.5pt;
        font-weight: 700;
        letter-spacing: 0.01em;
        line-height: 1;
        white-space: nowrap;
        overflow: hidden;
    }
    .label-attention-title {
        font-size: 14pt;
        font-weight: 700;
        letter-spacing: 0.12em;
        text-transform: uppercase;
        line-height: 1;
    }
    .label-attention-solo { font-size: 18pt; }
    .label-attention-phrase {
        font-size: 10pt;
        font-weight: 700;
        letter-spacing: -0.02em;
        line-height: 1.05;
        margin-top: 2px;
        white-space: normal;
    }
    .label-attention-phrase-long { font-size: 8.5pt; }
    .label-copy {
        position: relative;
        z-index: 1;
        min-width: 0;
        display: flex;
        flex-direction: column;
        justify-content: center;
    }
    .label-allergy .label-kicker {
        font-weight: 700;
    }
    .label-kicker {
        margin: 0 0 1px;
        font-size: 7pt;
        font-weight: 700;
        letter-spacing: 0.16em;
        text-transform: uppercase;
        line-height: 1;
    }
    .label-name {
        font-size: 16pt;
        font-weight: 700;
        letter-spacing: -0.03em;
        line-height: 1.02;
        white-space: nowrap;
    }
    .label-name-medium { font-size: 13.5pt; }
    .label-solo { font-size: 20pt; }
    .label-name-long { font-size: 12pt; }
    .label-name-two { font-size: 13pt; white-space: nowrap; }
    .label-name-sub { font-size: 11pt; margin-top: 1px; white-space: nowrap; }
    .queue-row {
        display: flex;
        gap: 16px;
        align-items: baseline;
        min-height: 52px;
        border-bottom: 1px solid rgba(23, 35, 58, 0.18);
        color: #17233A;
        font-size: 22px;
        font-weight: 600;
        padding: 12px 4px;
    }
    .queue-row span { min-width: 28px; }
    .queue-note {
        font-family: Georgia, "Palatino Linotype", Palatino, serif;
        font-style: italic;
        font-weight: 500;
        font-size: 20px;
    }
    .queue-aside {
        margin: 18px 4px 0;
        color: #17233A;
        font-size: 14px;
        line-height: 1.4;
    }
    .label-name.label-script {
        font-family: Georgia, "Palatino Linotype", Palatino, serif;
        font-style: italic;
        font-weight: 500;
        letter-spacing: 0.01em;
    }
    a.print-link {
        display: block;
        width: min(100%, 7.5in);
        margin: 14px auto 0;
        height: 44px;
        line-height: 44px;
        box-sizing: border-box;
        border: 1px solid rgba(23, 35, 58, 0.2);
        border-radius: 8px;
        background: #F6F2E9;
        color: #17233A;
        font-size: 16px;
        font-weight: 600;
        text-align: center;
        text-decoration: none;
    }
    a.print-link:hover { border-color: #17233A; color: #17233A; }
    @media print {
        @page { size: 3in 1in; margin: 0; }
        html, body, .stApp, [data-testid="stAppViewContainer"],
        [data-testid="stMain"], section.main, .block-container {
            background: #fff !important;
            margin: 0 !important;
            padding: 0 !important;
            height: 1in !important;
            min-height: 0 !important;
            overflow: hidden !important;
        }
        .brand, header, footer, [data-testid="stHeader"],
        [data-testid="stToolbar"], [data-testid="stDecoration"],
        .stButton, iframe {
            display: none !important;
        }
        .label-slot {
            height: 1in !important;
            margin: 0 !important;
            display: block !important;
        }
        .label-zoom { transform: none !important; }
        .label { border: none !important; }
    }
    </style>
    """,
    unsafe_allow_html=True,
)

st.markdown(
    f"""
    <div class="brand">
      {burst(TEAL, 72)}
      <div>
        <p class="brand-kicker">Catering</p>
        <h1>Étiquettes</h1>
      </div>
    </div>
    """,
    unsafe_allow_html=True,
)


def open_sticker(name: str, source: str):
    st.session_state.sticker_name = name
    st.session_state.sticker_from = source
    st.session_state.screen = "sticker"
    st.rerun()


if st.session_state.screen == "home":
    if st.button("Allergies", key="choice_allergies", use_container_width=True):
        st.session_state.screen = "allergies"
        st.rerun()
    if st.button("Articles", key="choice_articles", use_container_width=True):
        st.session_state.screen = "articles"
        st.rerun()
    if st.button("Commande", key="choice_order", use_container_width=True):
        st.session_state.screen = "order"
        st.rerun()
elif st.session_state.screen == "sticker":
    if st.button("Retour", key="back"):
        st.session_state.screen = st.session_state.sticker_from
        st.rerun()
    inverted = st.session_state.sticker_from == "allergies"
    kicker = "Allergie" if inverted else ""
    names = [st.session_state.sticker_name]
    if st.session_state.sticker_name in RICE_KITS:
        names.append("Riz")
    for name in names:
        st.markdown(sticker_html(name, kicker, inverted), unsafe_allow_html=True)
    if len(names) == 1:
        imprimer_button(print_page(names[0], kicker, inverted))
    else:
        imprimer_button(print_batch([("dish", name, "") for name in names]))
elif st.session_state.screen == "order":
    if st.button("Retour", key="back"):
        st.session_state.screen = "home"
        st.rerun()
    uploaded = st.file_uploader("PDF de la commande", type=["pdf"])
    if uploaded is not None:
        parsed = order_stickers(uploaded.getvalue())
        tag = _short_client(parsed.client)
        if parsed.order_id:
            st.markdown(
                f'<p class="brand-kicker">{html.escape(parsed.order_id)}</p>',
                unsafe_allow_html=True,
            )
        if tag:
            st.markdown(
                f'<p class="queue-aside">Sur chaque étiquette : {html.escape(tag)}</p>',
                unsafe_allow_html=True,
            )
        if parsed.allergy:
            st.markdown(attention_sticker_html(parsed.allergy, tag), unsafe_allow_html=True)
            for note in parsed.allergy_notes:
                st.markdown(
                    f'<p class="queue-aside">{html.escape(note)}</p>',
                    unsafe_allow_html=True,
                )
        if parsed.queue or parsed.allergy:
            rows = []
            if parsed.allergy:
                rows.append(
                    f'<div class="queue-row"><span>{ATTENTION_COPIES}</span>Attention</div>'
                )
            for name, count in parsed.queue:
                note = " queue-note" if name in NOTES else ""
                rows.append(
                    f'<div class="queue-row{note}"><span>{count}</span>{html.escape(name)}</div>'
                )
            st.markdown("".join(rows), unsafe_allow_html=True)
            copies: list[tuple[str, str, str]] = []
            if parsed.allergy:
                copies.extend(
                    ("attention", parsed.allergy, tag) for _ in range(ATTENTION_COPIES)
                )
            copies.extend(
                ("dish", name, tag) for name, count in parsed.queue for _ in range(count)
            )
            imprimer_button(print_batch(copies))
        else:
            st.markdown('<p class="queue-aside">Aucune étiquette dans ce PDF.</p>', unsafe_allow_html=True)
        if parsed.left_out:
            names = ", ".join(html.escape(name) for name in parsed.left_out)
            st.markdown(f'<p class="queue-aside">Non imprimé : {names}</p>', unsafe_allow_html=True)
else:
    if st.button("Retour", key="back"):
        if st.session_state.screen == "items":
            st.session_state.screen = "articles"
            st.session_state.category = None
        else:
            st.session_state.screen = "home"
        st.rerun()

    if st.session_state.screen == "allergies":
        for index, label in enumerate(ALLERGIES):
            if st.button(label, key=f"allergy_{index}", use_container_width=True):
                open_sticker(label, "allergies")
    elif st.session_state.screen == "articles":
        for index, category in enumerate(ITEMS):
            if st.button(category, key=f"category_{index}", use_container_width=True):
                st.session_state.category = category
                st.session_state.screen = "items"
                st.rerun()
    elif st.session_state.category in ITEMS:
        for index, label in enumerate(ITEMS[st.session_state.category]):
            key = f"note_{index}" if label in NOTES else f"item_{index}"
            if st.button(label, key=key, use_container_width=True):
                open_sticker(label, "items")
