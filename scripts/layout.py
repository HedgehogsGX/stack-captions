"""Assemble a full first frame and compact, time-specific subtitle strips."""
import re
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

CJK = re.compile(r'[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af\uf900-\ufaff]')
MAC = "/System/Library/Fonts/"
NOTO = "/usr/share/fonts/opentype/noto/"


@lru_cache(maxsize=40)
def font(size, script="latin", custom=None):
    if custom:
        return ImageFont.truetype(custom, size)
    if script == "latin":
        candidates = [(MAC+"HelveticaNeue.ttc", 10),
                      ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 0),
                      ("C:/Windows/Fonts/arial.ttf", 0)]
    else:
        candidates = {"ko": [(MAC+"AppleSDGothicNeo.ttc", 0), ("C:/Windows/Fonts/malgun.ttf", 0)],
                      "ja": [(MAC+"ヒラギノ角ゴシック W4.ttc", 0), ("C:/Windows/Fonts/meiryo.ttc", 0)],
                      "zh": [(MAC+"STHeiti Medium.ttc", 1), (MAC+"Hiragino Sans GB.ttc", 0),
                             ("C:/Windows/Fonts/msyh.ttc", 0)]}[script]
        candidates += [(NOTO+"NotoSansCJK-Regular.ttc", {"zh": 2, "ja": 0, "ko": 1}[script])]
    for path, index in candidates:
        if Path(path).is_file():
            return ImageFont.truetype(path, size, index=index)
    if script == "latin":
        return ImageFont.truetype("DejaVuSans.ttf", size)
    raise ValueError("No suitable CJK font found. Provide --font with a local font file.")


def script_for(text):
    if re.search(r'[\uac00-\ud7af]', text):
        return "ko"
    if re.search(r'[\u3040-\u30ff]', text):
        return "ja"
    return "zh" if CJK.search(text) else "latin"


def wrap(text, face, limit):
    # Break between words or CJK characters. Reserve room for closing punctuation.
    prefix = ""
    for word in re.findall(r'[\u3000-\u9fff\uac00-\ud7af]|[^\s\u3000-\u9fff\uac00-\ud7af]+|\s+', text):
        if face.getlength(prefix + word) > limit and prefix.strip():
            if word[0] in '。，！？：、）】”》…' and len(prefix) > 1:
                yield prefix[:-1].strip()
                prefix = prefix[-1]
            else:
                yield prefix.strip()
                prefix = ""
        for char in word:
            if prefix and face.getlength(prefix + char) > limit:
                yield prefix.strip()
                prefix = ""
            prefix = (prefix + char).lstrip()
    if prefix:
        yield prefix.rstrip()


def captioned(picture, lines, custom):
    width, height = picture.size
    scale = 2
    w = width * scale
    kinds = [script_for(line) for line in lines]
    bilingual = len(set(kinds)) > 1
    spacing = max(1, round(w * .0025))
    outline = max(1, round(w * .0013))
    rows = []
    for i, text in enumerate(lines):
        size = .023 if i and bilingual else (.034 if kinds[i] != "latin" else .031)
        face = font(round(w * size), kinds[i], custom)
        for part in wrap(text, face, w * .917):
            if not part:
                continue
            left, top, right, bottom = face.getbbox(part, stroke_width=outline)
            rows.append((face, part, left, top, right - left, bottom - top))
    if not rows:
        raise ValueError("A cue has no visible text.")
    # Center the top line on the picture/black boundary, as in a film subtitle still.
    overlap = rows[0][-1] // 2
    ink_height = sum(row[-1] for row in rows) + (len(rows) - 1) * spacing
    extra = (ink_height - overlap + round(w * .005)) // scale
    pane = Image.new("RGB", (width, height + extra))
    pane.paste(picture)
    fade = min(height, round(width * .065))
    shade = Image.new("L", (1, fade))
    shade.putdata([round(155 * (y / fade) ** 1.6) for y in range(fade)])
    pane.paste((0, 0, 0), (0, height - fade, width, height), shade.resize((width, fade)))
    ink = Image.new("RGBA", (w, ink_height + 2 * outline))
    draw = ImageDraw.Draw(ink)
    y = outline
    for face, part, left, top, tw, th in rows:
        draw.text(((w - tw) // 2 - left, y - top), part, font=face, fill="white",
                  stroke_width=outline, stroke_fill=(0, 0, 0, 222))
        y += th + spacing
    ink = ink.resize((width, round(ink.height / scale)), Image.Resampling.LANCZOS)
    pane.paste(ink, (0, height - (overlap + outline) // scale), ink)
    return pane


def panel(frame, first, lines, band, trim, bottom, strip, custom):
    w, h = frame.size
    if lines is None:
        # Copy the actual pixels, including all languages and source typography.
        lo = trim[0] if first else band[0]
        return frame.crop((0, round(h * lo), w, round(h * band[1])))
    picture = frame.crop((0, round(h * trim[0]), w, round(h * trim[1])))
    if not first:
        y = round(picture.height * bottom)
        picture = picture.crop((0, max(0, y - round(w * strip)), w, y))
    return captioned(picture, lines, custom)


def save_stack(panels, target):
    width = panels[0].width
    height = sum(p.height for p in panels)
    stack = Image.new("RGB", (width, height))
    y = 0
    for pane in panels:
        stack.paste(pane, (0, y))
        y += pane.height
    target.parent.mkdir(parents=True, exist_ok=True)
    stack.save(target, "PNG")
    print(f"{len(panels)} panels, {width} x {height} pixels → {target}")
