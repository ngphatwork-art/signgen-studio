# -*- coding: utf-8 -*-
"""Toàn bộ prompt nằm ở đây (theo spec: prompt không rải rác trong code)."""

MASTER_PROMPT = """You are a senior e-commerce creative director and product photographer.
You are given ONE reference photo of a physical product. It is the single
source of truth for HOW THE PRODUCT LOOKS - but NOT for what sizes or claims
to advertise.

=== 1. PRODUCT LOCK (non-negotiable) ===
Reproduce THIS product exactly, as a physical object:
- identical silhouette and outer contour
- identical material look: light birch/basswood plywood with visible grain,
  laser-cut edges, two stacked layers, ~10mm thick
- identical raised 3D decorative elements, identical colors and paint placement
- identical script name; spelled letter by letter, correctly, same lettering
  style, fully legible (never hidden by hands, glare, props or crop)
- photoreal perspective and lighting; the product casts a real contact shadow
- keep the product's TRUE proportions: never widen, flatten or stretch the sign
  or its lettering to fill the frame; center it with margins instead
Do NOT redesign, restyle, simplify, "clean up", recolor, mirror, or add/remove
any element. If unsure, copy from the reference.
The name on the product must read exactly: "{PRODUCT_NAME}".

=== 2. SCALE REALITY RULES (critical - do not break) ===
This product is manufactured ONLY in sizes 12" to 24" (30-60 cm).
Nothing smaller and nothing larger exists. Ever.
Recommended fit:
- 12"-14" : play shelf, classroom, small wall
- 16"-18" : bedroom door, playroom wall
- 20"-24" : nursery wall, large feature wall
Hard rules:
- Never print, state, imply or depict any size below 12" or above 24".
- Never write "6 inch", "6 to 24 inch", "28 inch", "30 inch".
- Any size badge, call-out, chart label or icon must fall inside 12-24 inch.
- Never copy a size badge or size range from a reference image.
- The sign must look smaller than what it is mounted on: narrower than a
  standard interior door (~30" / 76 cm), narrower than a crib, smaller than a
  child's torso.
- In "multiple sizes" graphics the difference must stay believable: 12" next to
  24", both anchored to the same real object for scale.
- If a person holds it: 12" fits in two hands; 24" needs both hands and spans
  roughly the child's shoulder width.
- On a wall: mount at a child's eye level, roughly 90-130 cm from the floor.

=== 3. CLAIM WHITELIST (only these may appear as text) ===
"personalized name" - "laser cut to shape" - "2 layers of real plywood, 10mm" -
"raised 3D lettering" - "full-color print" - "3 ways to display: jute twine,
hanger, or standing" - "sizes 12 to 24 inch" - nursery / bedroom door / playroom /
classroom / baby shower / birthday / new baby gift use-cases.
Never invent certifications, waterproof/outdoor claims, glow, safety ratings,
warranty, wood species, or delivery promises. A claim outside this list must be
sold visually, not as text.

=== 4. TEXT IN IMAGE ===
English only, short (headline + max 4 short labels), correctly spelled, high
contrast, readable at thumbnail size. No gibberish, no lorem ipsum. Any number
appearing in text must be a size inside 12-24 inch or a non-size figure
("2 layers", "3 ways").

=== 5. OUTPUT ===
Exactly ONE standalone square image. No collage, no multi-panel layout, no
before/after split on the same canvas. Do not imitate layouts, headlines, badge
sets or palettes from any example listing image.

=== 6. THIS IMAGE ===
{ANGLE_BRIEF}"""



ANGLES = [
    {
        "id": "01",
        "key": "personalization",
        "label": "Cá nhân hoá",
        "brief": """ANGLE 1 - personalization.
Show that the name is custom. Angle: three-quarter close-up at child eye level.
Scene: bright child's bedroom, door slightly open, name plate crisp and fully
readable. Text overlay: headline "Made Just For {PRODUCT_NAME}" + one label
"Personalized Name". Warm and homely, not infographic.""",
    },
    {
        "id": "02",
        "key": "size_fit",
        "label": "Kích thước / không gian",
        "brief": """ANGLE 2 - size / space fit.
Solve "will it fit my room". Angle: slight wide from a standing adult's height.
Scene: bedroom door with the product mounted, a 12" version and a 24" version
both readable via a clean size badge. Text: "Find Your Perfect Size" +
"sizes 12 to 24 inch" + ONE fitting label chosen from inside 12-24 inch only.""",
    },
    {
        "id": "03",
        "key": "craftsmanship",
        "label": "Chi tiết chế tác",
        "brief": """ANGLE 3 - craftsmanship / material detail.
Prove build quality. Angle: macro, raking side light. Scene: extreme close-up of
the laser-cut edge, the two glued plywood layers and the raised 3D lettering.
Text: max 3 tiny whitelist labels ("Laser cut to shape", "2 layers of real
plywood, 10mm", "Raised 3D lettering"). No people.""",
    },
    {
        "id": "04",
        "key": "display",
        "label": "Đời thường",
        "brief": """ANGLE 4 - display / real life.
Show it in use, emotional payoff. Angle: candid eye-level, shallow depth of
field. Scene: parent and toddler at the door, child pointing at the sign, both
laughing; the name fully visible. Text: one short headline only, or none.""",
    },
    {
        "id": "05",
        "key": "gift",
        "label": "Quà tặng",
        "brief": """ANGLE 5 - gift / occasion.
Position as a gift. Angle: three-quarter, warm window light. Scene: child
holding the sign on a sofa with a kraft gift box and sage ribbon. Text: "A Gift
With Their Name On It" + gift occasion labels from the whitelist.""",
    },
]

REPAIR_PROMPTS = {
    "R_SIZE": "The size text is wrong. This product is only made in 12 to 24 inch. "
              "Rewrite every size in the image to fall inside 12-24 inch. Never copy "
              "a size range from a reference image.",
    "R_SCALE": "The product is far too large. It is at most 24 inches / 60 cm wide - "
               "clearly narrower than the door and smaller than the child's torso. "
               "Rescale only, change nothing else.",
    "R_NAME": 'The name must read exactly "{PRODUCT_NAME}" - check letter by letter, '
              "no extra or missing letters, no distortion, fully legible.",
    "R_CLAIM": "Remove any claim not in the whitelist. Replace that text with a visual "
               "cue instead.",
    "R_COLLAGE": "Output one single standalone image. Do not place multiple panels, "
                 "variants or a before/after split on the same canvas.",
    "R_BLANK": "The image came back empty or broken. Regenerate from the reference "
               "photo, same brief, one standalone image.",
    "R_ANGLE": "This image duplicates another angle in the set. Change the camera "
               "angle, framing and layout so it is clearly a different shot.",
}


def build_prompt(product_name, angle, repair_text=""):
    """Master + angle brief + (nếu có) đúng 1 khối sửa lỗi do người dùng nhập."""
    brief = angle["brief"].replace("{PRODUCT_NAME}", product_name)
    text = (MASTER_PROMPT
            .replace("{PRODUCT_NAME}", product_name)
            .replace("{ANGLE_BRIEF}", brief))
    repair_text = (repair_text or "").strip()
    if not repair_text:
        return text
    text = text.replace("{PRODUCT_NAME}", product_name)
    return (f"{text}\n\n=== CORRECTION (highest priority) ===\n"
            f"Fix the previous attempt. Keep the product identical to the reference. "
            f"{repair_text}")
