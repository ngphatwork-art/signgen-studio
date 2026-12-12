# -*- coding: utf-8 -*-
"""Chế độ Pro (theo spec PDF): tự đọc ảnh main + 5 prompt riêng + ảnh mẫu bố cục."""

READ_PROMPT = """You are given a product photo of a personalized wooden name sign for a child's room. Look only at the sign and return a JSON object with exactly these keys:
- "name": the name written on the sign, spelled exactly as shown, with the same capitalization. Do not translate or correct it.
- "theme": a short English phrase (3-8 words) describing the sign's decorative motifs and main colors, for example "pastel pink unicorn and rainbow" or "blue and green dinosaur jungle".
- "accent": one English color name taken from the sign's own colors that would work as a small accent color in a graphic design, for example "soft pink" or "sage green".
Return only the JSON object, with no other text."""

PREAMBLE = """I attach two images. IMAGE 1 is the product reference: the only source for how the sign looks. IMAGE 2 is a layout and style reference only: copy its composition, camera angle, scene arrangement and graphic layout, but replace its sign completely with the exact product from IMAGE 1. Do not copy any sign, name, text, size number, badge, logo or brand from IMAGE 2. Use only the text written in this prompt."""

# Ràng buộc khung hình dùng chung: thiếu dòng này model dễ bố cục ngang kiểu
# poster rồi nhồi vào canvas vuông -> ảnh trông bị bè/kéo ngang.
_SQUARE = ("Square 1:1 canvas, and the composition fills it edge to edge in a "
           "balanced way. Never stretch, squeeze or anamorphically scale any "
           "photo or graphic: every inset keeps its natural proportions, with "
           "even margins, nothing cropped and nothing distorted.")

_LOCK = ('Use the attached reference photo as the exact product. Reproduce this '
         'personalized wooden name sign exactly: identical silhouette and outer '
         'contour, light birch plywood with visible grain, laser-cut edges, two '
         'stacked layers about 10mm thick, identical raised 3D decorative elements, '
         'identical colors and paint placement, identical script name "[NAME]" in '
         'the same lettering style, spelled exactly [NAME], fully legible and never '
         'covered. Do not redesign, recolor, simplify, mirror, or add or remove any '
         'element. CRITICAL: the sign must keep its true real-world proportions '
         'exactly as in the reference photo — never make the sign look wider, '
         'flatter or more elongated than it really is, and never widen the name '
         'lettering to fill space; if a zone is wider than the sign, center the '
         'sign with side margins instead of stretching it.')

PRO_ANGLES = []

_P1 = _LOCK + """
Scene: wide, straight-on lifestyle photo of a child's bedroom. The sign is mounted on the wall, centered above the head of a child's single wooden bed. Below it: headboard, pillows and blanket in [THEME] colors, a soft plush toy matching the theme, a warm lamp on a nightstand, a window with soft curtains, a plant, a small shelf. The sign is about as wide as two pillows, fully inside the frame with a small margin. Warm natural light, cozy, photorealistic, real contact shadow.
TEXT: none at all. No headline, label, badge or banner. The only lettering in the image is the name "[NAME]" on the sign.
""" + _SQUARE

_P2 = _LOCK + """
Graphic style: warm cream and peach tones; bold, friendly, rounded dark-brown headline at the top with a short warm-yellow underline stroke and 3-4 small spark marks; cream label pills with rounded corners and dark-brown text; one small accent color [ACCENT] for graphic details.
Layout: headline at top: "Find Your Perfect Size".
Left and center: THREE copies of the SAME sign hung one under another on one wall, at 12 inch, 16 inch and 20 inch. Their widths are exactly proportional (12:16:20). Under each sign a thin double-headed dimension arrow with only the number: 12", 16", 20". Part of a bed, a shelf and a nightstand are visible around the wall for believable scale; every sign is clearly smaller than the furniture and the wall.
Right side: a rounded badge reading "Sizes 6 to 24 inch" with large numerals. Below it four rounded pills, each with a simple line icon: "Bedroom Door" (door icon), "Nursery" (bed icon), "Playroom" (ABC blocks icon), "Classroom" (graduation cap icon).
The only text in the image is exactly the text quoted above, spelled correctly, high contrast, readable at thumbnail size. No other words. The signs are never cropped.
""" + _SQUARE



_P3 = _LOCK + """
Graphic style: warm cream and peach tones; bold, friendly, rounded dark-brown headline with a short warm-yellow underline stroke and 3-4 small spark marks; cream label pills with rounded corners and dark-brown text; thin white borders on photo circles; accent color [ACCENT].
Square image in three separate zones that never overlap.
TOP: headline "Quality You Can See".
MIDDLE (hero): the whole sign standing upright on a light wooden shelf at a slight three-quarter angle, soft warm light, small soft-focus props matching [THEME]. In the upper-right corner a round white-bordered zoom bubble shows the stacked plywood edge of the SAME sign with a thin double arrow and the label "10mm", plus a small curved arrow from the bubble to the sign's edge.
BOTTOM: exactly FOUR equal white-bordered circular macro close-ups of the SAME sign, each with a label pill under it, in this order:
1) the first raised letter of the name -> "Raised 3D Lettering"
2) the stacked plywood edge -> "2 Layers of Real Plywood, 10mm"
3) a laser-cut contour of one decorative element -> "Laser Cut to Shape"
4) a full-color printed decorative element -> "Full-Color Print"
The only text is the headline, "10mm" and the four labels, copied exactly. No people. No other words.
""" + _SQUARE

_P4 = _LOCK + """
Graphic style: warm cream and peach tones; bold, friendly, rounded dark-brown headline at the top with a short warm-yellow underline stroke and 3-4 small spark marks; cream label pills with rounded corners and dark-brown text; accent color [ACCENT].
Vertical layout, stacked top to bottom inside one square frame, in four zones that never overlap. No side-by-side poster, no wide banner layout.
1) HEADLINE (top, full width): "3 Ways to Display".
2) HERO (about half of the height, full width): the whole sign hanging on a bedroom wall by a natural jute twine loop from a small wall hook, photographed straight on, with a bed, a plant and a shelf softly visible around it. The sign is centered and fully visible.
3) THREE INSETS (one single row of three equal rounded squares, same size, same height): the SAME sign shown as
   a) jute twine hanging detail -> pill label "Jute Twine"
   b) the back of the sign with a simple metal sawtooth picture hanger -> pill label "Hanger"
   c) the sign standing upright on a shelf or desk -> pill label "Standing"
4) BOTTOM BANNER (full width, one line of text): "3 Ways to Display: Jute Twine, Hanger, or Standing".
Keep every photo inside its zone at its natural proportions; do not stretch the insets or the banner horizontally to fill the width.
""" + _SQUARE


_P5 = _LOCK + """
Scene: a smiling child about 5-7 years old in a cozy bedroom with [THEME] colors holds the sign with both hands in front of the chest. The whole sign and the name are fully visible and not covered by the hands or fingers. The sign is the 16-20 inch version: about as wide as, or slightly wider than, the child's shoulders. Warm natural light, photorealistic.
Graphic style: warm cream and peach tones; a cream cloud-shaped banner across the bottom with the headline "A Meaningful Gift for Kids" in bold, rounded dark-brown letters with a short warm-yellow underline stroke and 3-4 small spark marks. Under the headline three rounded cream pills, each with a simple line icon: "Birthday" (cake icon), "New Baby" (swaddled baby icon), "Baby Shower" (gift box icon). Accent color [ACCENT].
The only text is the headline and the three pill labels, spelled exactly, high contrast. No other words.
""" + _SQUARE

PRO_ANGLES = [
    {"id": "01", "key": "lifestyle", "label": "Lifestyle", "has_text": False, "prompt": _P1},
    {"id": "02", "key": "size", "label": "Kích thước", "has_text": True, "prompt": _P2},
    {"id": "03", "key": "quality", "label": "Chất lượng", "has_text": True, "prompt": _P3},
    {"id": "04", "key": "display", "label": "Trưng bày", "has_text": True, "prompt": _P4},
    {"id": "05", "key": "gift", "label": "Quà tặng", "has_text": True, "prompt": _P5},
]


def build_pro_prompt(angle, name, theme, accent, has_ref=False):
    """Thay [NAME]/[THEME]/[ACCENT]. Có ảnh mẫu -> preamble + 2 dòng trống + prompt.
    Trả (prompt, lỗi)."""
    text = angle["prompt"].replace("[NAME]", name or "").replace(
        "[THEME]", theme or "").replace("[ACCENT]", accent or "")
    left = [t for t in ("[NAME]", "[THEME]", "[ACCENT]") if t in text]
    if left:
        return None, "Prompt còn placeholder: " + ", ".join(left)
    if has_ref:
        return PREAMBLE.strip() + "\n\n\n" + text, None
    return text, None


def parse_read_json(raw):
    """Lọc JSON {name, theme, accent} từ câu trả lời của model đọc ảnh."""
    import json as _json
    import re as _re
    match = _re.search(r"\{[^{}]*\}", raw or "", _re.S)
    if not match:
        return None, "Không tìm thấy JSON trong câu trả lời"
    try:
        data = _json.loads(match.group(0))
    except _json.JSONDecodeError:
        return None, "JSON không hợp lệ"
    need = ("name", "theme", "accent")
    missing = [k for k in need if not str(data.get(k, "")).strip()]
    if missing:
        return None, "Thiếu trường: " + ", ".join(missing)
    return {k: str(data[k]).strip() for k in need}, None
