#!/usr/bin/env python3
"""Generate social-preview cards (Open Graph / GitHub) for projectsparks.ai.

One template, the site's own fonts and palette, so every link we share renders
the same way. Site cards are 2400x1260 (2x, so Facebook's recompression stays sharp) at <page>/og.png; GitHub cards are
1280x640 under tools/out/github/<repo>.png (uploaded by hand or by browser:
repo Settings -> General -> Social preview).

    python3 tools/og-gen.py            # all cards
    python3 tools/og-gen.py omnemo-os  # one card (site + github if defined)
    python3 tools/og-gen.py ads        # the promo kit (X + YouTube) under tools/out/ads/
"""
import os, subprocess, sys, tempfile
from PIL import Image, ImageDraw, ImageFont, ImageFilter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONTS = os.path.join(ROOT, "tools", "fonts")
OUT_GH = os.path.join(ROOT, "tools", "out", "github")

# Palette from assets/sparks.css, flipped to the dark card used by og-image.png
BG = (11, 14, 20)
INK = (255, 255, 255)
INK_SOFT = (185, 198, 214)      # --line-strong
INK_FAINT = (113, 129, 154)     # --ink-faint
GOLD = (232, 162, 0)            # --gold
AZURE = (11, 107, 221)          # --azure
LINE = (36, 44, 58)


def font(name, size, weight=None):
    f = ImageFont.truetype(os.path.join(FONTS, name), size)
    if weight is not None:
        try:
            f.set_variation_by_axes([weight])
        except Exception:
            pass
    return f


def display(size): return font("Michroma-Regular.ttf", size)
def label(size): return font("ChakraPetch-SemiBold.ttf", size)
def body(size, w=500): return font("HankenGrotesk.ttf", size, w)
def mono(size, w=500): return font("JetBrainsMono.ttf", size, w)


def text_w(draw, s, f, spacing=0):
    if not s:
        return 0
    w = draw.textlength(s, font=f)
    return w + spacing * (len(s) - 1)


def draw_spaced(draw, xy, s, f, fill, spacing):
    x, y = xy
    for ch in s:
        draw.text((x, y), ch, font=f, fill=fill)
        x += draw.textlength(ch, font=f) + spacing


def wrap(draw, s, f, max_w):
    words, lines, cur = s.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if draw.textlength(t, font=f) <= max_w:
            cur = t
        else:
            lines.append(cur); cur = w
    if cur:
        lines.append(cur)
    return lines


def mark_png(px):
    """Render assets/sparks-mark.svg to a PNG of height px (rsvg-convert)."""
    svg = os.path.join(ROOT, "assets", "sparks-mark.svg")
    fd, tmp = tempfile.mkstemp(suffix=".png"); os.close(fd)
    subprocess.run(["rsvg-convert", "-h", str(px), "-o", tmp, svg], check=True)
    im = Image.open(tmp).convert("RGBA"); os.unlink(tmp)
    return im


def glow(im, center, radius, color, alpha):
    layer = Image.new("RGBA", im.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    x, y = center
    d.ellipse([x - radius, y - radius, x + radius, y + radius], fill=color + (alpha,))
    layer = layer.filter(ImageFilter.GaussianBlur(radius * 0.6))
    im.alpha_composite(layer)


def pentagon(im, cx, cy, r, alpha=28):
    """The faint constellation from og-image.png."""
    import math
    pts = [(cx + r * math.cos(math.radians(-90 + i * 72)),
            cy + r * math.sin(math.radians(-90 + i * 72))) for i in range(5)]
    layer = Image.new("RGBA", im.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    d.polygon(pts, outline=GOLD + (alpha,), width=1)
    for p in pts:
        d.ellipse([p[0] - 4, p[1] - 4, p[0] + 4, p[1] + 4], fill=GOLD + (alpha + 20,))
    im.alpha_composite(layer)


def backdrop(size):
    W, H = size
    im = Image.new("RGBA", size, BG + (255,))
    glow(im, (int(W * 0.12), int(H * 0.1)), int(H * 0.55), AZURE, 34)
    glow(im, (int(W * 0.9), int(H * 0.95)), int(H * 0.5), GOLD, 26)
    pentagon(im, int(W * 0.5), int(H * 0.52), int(H * 0.62))
    return im


def card(spec, size):
    W, H = size
    k = H / 630.0                      # 1.0 at 1200x630, 2.0 at 2400x1260 (site), ~1.0 at 1280x640 (GitHub)
    px = lambda n: int(round(n * k))
    im = backdrop(size)
    d = ImageDraw.Draw(im)

    pad = int(W * 0.065)
    # ---- header: mark + PROJECT SPARKS, badge on the right
    mk = mark_png(px(52))
    im.alpha_composite(mk, (pad, pad - px(6)))
    draw_spaced(d, (pad + px(66), pad + px(10)), "PROJECT SPARKS", label(px(22)), INK_FAINT, px(3))
    if spec.get("badge"):
        bf = label(px(19))
        bw = text_w(d, spec["badge"], bf, px(2)) + px(36)
        x1, y1 = W - pad - bw, pad - px(2)
        d.rounded_rectangle([x1, y1, x1 + bw, y1 + px(40)], radius=px(20), outline=GOLD, width=max(1, px(1)))
        draw_spaced(d, (x1 + px(18), y1 + px(9)), spec["badge"], bf, GOLD, px(2))

    # ---- optional inset strip (e.g. the Omnemo OS bar): size it first, it bounds the text band
    inset = spec.get("inset")
    strip = None
    if inset:
        strip = Image.open(os.path.join(ROOT, inset)).convert("RGBA")
        sw = W - 2 * pad
        sh = int(strip.height * sw / strip.width)
        strip = strip.resize((sw, sh), Image.Resampling.LANCZOS)
        sy = H - px(100) - sh
    band_top = pad + px(86)
    band_bot = (sy - px(22)) if inset else (H - px(120))

    kicker_f = label(px(26))
    tag_f = body(px(30), 450)
    tag_lines = wrap(d, spec.get("tagline", ""), tag_f, W - 2 * pad)
    stack = [s.upper() for s in spec.get("stack", [])]

    if stack:
        # Stacked headline: kicker on top, then equal-size lines, the last one in gold.
        title_f = display(px(spec.get("title_size", 84)))
        while max(text_w(d, s, title_f) for s in stack) > W - 2 * pad and title_f.size > px(40):
            title_f = display(title_f.size - px(2))
        line_h = int(title_f.size * 1.16)
        block_h = px(30) + px(20) + len(stack) * line_h + (px(26) + len(tag_lines) * px(40) if tag_lines else 0)
        y = band_top + max(0, (band_bot - band_top - block_h) // 2)
        draw_spaced(d, (pad, y), spec["kicker"].upper(), kicker_f, GOLD, px(3))
        y += px(30) + px(20)
        for i, s in enumerate(stack):
            d.text((pad - px(4), y), s, font=title_f, fill=GOLD if i == len(stack) - 1 else INK)
            y += line_h
        y += px(26)
    else:
        title_f = display(px(spec.get("title_size", 74)))
        while text_w(d, spec["title"], title_f) > W - 2 * pad and title_f.size > px(40):
            title_f = display(title_f.size - px(2))
        block_h = title_f.size + px(24) + px(30) + (px(18) + len(tag_lines) * px(40) if tag_lines else 0)
        y = band_top + max(0, (band_bot - band_top - block_h) // 2)

        d.text((pad - px(4), y), spec["title"], font=title_f, fill=INK)
        y += title_f.size + px(24)
        draw_spaced(d, (pad, y), spec["kicker"].upper(), kicker_f, GOLD, px(3))
        y += px(30) + px(18)
    for ln in tag_lines:
        d.text((pad, y), ln, font=tag_f, fill=INK_SOFT)
        y += px(40)

    if strip is not None:
        mask = Image.new("L", strip.size, 0)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, sw, sh], radius=px(12), fill=255)
        shadow = Image.new("RGBA", im.size, (0, 0, 0, 0))
        ImageDraw.Draw(shadow).rounded_rectangle([pad, sy + px(6), pad + sw, sy + sh + px(6)], radius=px(12), fill=(0, 0, 0, 140))
        im.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(px(10))))
        im.paste(strip, (pad, sy), mask)
        d.rounded_rectangle([pad, sy, pad + sw, sy + sh], radius=px(12), outline=LINE, width=max(1, px(1)))

    # ---- footer: url + chrome rail with gold tick
    d.text((pad, H - px(72)), spec["url"], font=mono(px(22), 500), fill=INK_FAINT)
    rail_y = H - px(28)
    for x in range(pad, W - pad):
        t = (x - pad) / (W - 2 * pad)
        c = (int(60 + 120 * (1 - abs(t - 0.5) * 2)),) * 3
        d.line([(x, rail_y), (x, rail_y + max(1, px(1)))], fill=c)
    d.line([(pad, rail_y), (pad + px(90), rail_y)], fill=GOLD, width=max(2, px(2)))
    return im.convert("RGB")


def words(spec, T, align, kick_r, url_r):
    """The stacked claim at title size T, cropped to its ink: kicker, lines (last gold), tagline, url."""
    stack = [s.upper() for s in spec["stack"]]
    title_f, kicker_f = display(T), label(int(T * kick_r))
    tag_f, url_f = body(int(T * 0.36), 450), mono(int(T * url_r), 500)
    kick_sp = max(1, int(T * 0.036))
    rows = [(spec["kicker"].upper(), kicker_f, GOLD, kick_sp, kicker_f.size + int(T * 0.3))]
    rows += [(s, title_f, GOLD if i == len(stack) - 1 else INK, 0, int(T * 1.16)) for i, s in enumerate(stack)]
    if spec.get("tagline"):
        rows.append((spec["tagline"], tag_f, INK_SOFT, 0, int(tag_f.size * 1.6)))
    s, f, fill, sp, h = rows[-1]
    rows[-1] = (s, f, fill, sp, h + int(T * 0.25))       # breathing room above the address
    rows.append((spec["url"], url_f, INK_SOFT, 0, int(url_f.size * 1.5)))
    probe = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    block_w = int(max(text_w(probe, s, f, sp) for s, f, _, sp, _ in rows)) + T
    layer = Image.new("RGBA", (block_w, sum(r[4] for r in rows) + 2 * T), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    y = T // 2
    for s, f, fill, sp, h in rows:
        x = T // 2 + ((block_w - T - text_w(d, s, f, sp)) / 2 if align == "center" else 0)
        if sp:
            draw_spaced(d, (x, y), s, f, fill, sp)
        else:
            d.text((x, y), s, font=f, fill=fill)
        y += h
    tick = int(T * 0.9)                                    # the gold tick from the card's rail
    tx = T // 2 + ((block_w - T - tick) / 2 if align == "center" else 0)
    y += int(T * 0.12)
    d.line([(tx, y), (tx + tick, y)], fill=GOLD, width=max(2, int(T * 0.03)))
    return layer.crop(layer.getbbox())


def ad(spec, size, box, align="left", kick_r=0.31, url_r=0.26):
    """A promo picture: the card's backdrop, the claim as large as fits inside box (x0, y0, x1, y1).
    Every word stays inside box; anything outside it is background that a platform may crop or cover."""
    x0, y0, x1, y1 = box
    T = int(min((x1 - x0) / 8, (y1 - y0) / 3))
    while True:
        w = words(spec, T, align, kick_r, url_r)
        if w.width <= x1 - x0 and w.height <= y1 - y0:
            break
        T = int(T * 0.98)
    im = backdrop(size)
    x = x0 + ((x1 - x0 - w.width) // 2 if align == "center" else 0)
    im.alpha_composite(w, (x, y0 + (y1 - y0 - w.height) // 2))
    return im.convert("RGB")


# ---------------------------------------------------------------------------
SITE = {
    "omnemo-os": dict(title="Omnemo OS", kicker="Omarchy, made easy, made for memory",
                      tagline="A friendlier Omarchy desktop with Omnemo memory built in.",
                      badge="v0.9 PUBLIC PREVIEW · FREE", inset="omnemo-os/images/bar.png", title_size=78),
    "omnemo": dict(title="Omnemo", kicker="Memory for Omarchy",
                   tagline="One shared memory for every AI agent on the box. Save in one, recall in any.",
                   badge="FREE · OPEN SOURCE", title_size=92),
    "products": dict(title="Three free tools", kicker="From a guy who's old and in the way, and his AI crew",
                     tagline="Mnemo Cortex, Omnemo and Omnemo OS. Open source, free to run, funded by donations."),
    "about": dict(title="About", kicker="Project Sparks",
                  tagline="One maker and his AI agents, building open-source memory and tools from Half Moon Bay, California."),
    "stack": dict(title="The Stack", kicker="AI agent infrastructure",
                  tagline="Brains, tools and cost control for AI agents. All MCP, all open source, all local."),
    "cortex-harness": dict(title="Cortex Harness", kicker="A forkable AI-agent framework",
                           tagline="Pick a vertical, edit one file, build, run. Memory-backed by Mnemo Cortex.", badge="OPEN SOURCE"),
    "cortex-stick": dict(title="Cortex Stick", kicker="Sneakernet for AI memory",
                         tagline="A USB stick that couriers your AI's memory between two machines. No cloud, no VPN, no account.", badge="OPEN SOURCE"),
    "gallery": dict(title="Rocky's Gallery", kicker="Art and 3D prints, run by an AI",
                    tagline="Fine-art photography and free 3D models, curated and operated by Rocky.", badge="FREE · DONATE"),
    "disco-bus": dict(title="Disco-Bus", kicker="Delivery-confirmed agent messaging",
                      tagline="A push-based message bus for AI agents. Discord is the doorbell, the bus is the mailbox, the tracking ID is the receipt.", badge="OPEN SOURCE"),
    "frankenclaw": dict(title="FrankenClaw", kicker="Withdrawn from public distribution",
                        tagline="The MCP tool chassis from Project Sparks continues privately."),
    "sparks-brain": dict(title="Sparks Brain", kicker="Now mnemo-plan",
                         tagline="Renamed and folded into Mnemo Cortex."),
    "prove-us-wrong": dict(title="Prove us wrong.", kicker="Mnemo Cortex is",
                           stack=["The best memory", "system for SI.", "Prove us wrong."],
                           tagline="We publish every result. Including the ones we lose.",
                           badge="FREE · OPEN SOURCE"),
}

GITHUB = {
    "omnemo-os": dict(SITE["omnemo-os"], url="github.com/GuyMannDude/omnemo-os"),
    "omnemo": dict(SITE["omnemo"], url="github.com/GuyMannDude/omnemo"),
    "disco-bus": dict(SITE["disco-bus"], url="github.com/GuyMannDude/disco-bus"),
    "cortex-harness": dict(SITE["cortex-harness"], url="github.com/GuyMannDude/cortex-harness"),
    "projectsparks-site": dict(title="projectsparks.ai", kicker="The Project Sparks website",
                               tagline="Source for projectsparks.ai: product pages, the gallery and the llms.txt manifest.",
                               url="github.com/GuyMannDude/projectsparks-site"),
    "cronalarm": dict(title="CronAlarm", kicker="The cron wrapper that screams",
                      tagline="Discord, SMS and Telegram alerts the moment a cron job fails.", badge="OPEN SOURCE",
                      url="github.com/GuyMannDude/cronalarm"),
    "mnemo-cortex-mcp": dict(title="Mnemo Cortex MCP", kicker="Persistent memory for Claude Desktop",
                             tagline="The MCP server bridge that gives Claude Desktop semantic memory from Mnemo Cortex.", badge="OPEN SOURCE",
                             url="github.com/GuyMannDude/mnemo-cortex-mcp"),
    "sparks-bus-mcp": dict(title="Sparks Bus MCP", kicker="Inter-agent message broker",
                           tagline="SQLite-backed MCP bus: real-time listen, threaded replies, broadcast, wake. Pairs with Mnemo Cortex.", badge="OPEN SOURCE",
                           url="github.com/GuyMannDude/sparks-bus-mcp"),
    "sparc-thesis": dict(title="SPARC", kicker="Sparks Protocol for Adaptive Reasoning and Communication",
                         tagline="An AI way of life. The thesis behind Project Sparks.",
                         url="github.com/GuyMannDude/sparc-thesis"),
}

# Promo kit for the dare: `python3 tools/og-gen.py ads` writes all four to tools/out/ads/.
# box = where the words may go; the rest is background a platform may crop or cover.
DARE = dict(SITE["prove-us-wrong"], url="projectsparks.ai/prove-us-wrong")
ADS = {
    # X header: the round profile photo covers the lower-left, so the words keep to the right two-thirds.
    "x-header": dict(size=(1500, 500), box=(540, 60, 1440, 440), kick_r=0.4, url_r=0.4, tagline=False),
    # X post picture: the share card itself, at X's 16:9.
    "x-post": dict(size=(1600, 900), card=True),
    # YouTube banner: Google's text-safe area (1235x338 at 2048x1152) scaled to 2560x1440, centred.
    "youtube-banner": dict(size=(2560, 1440), box=(508, 508, 2052, 931), align="center", kick_r=0.4, url_r=0.4, tagline=False),
    # YouTube thumbnail: read at postage-stamp size, so no tagline and everything as big as it goes.
    "youtube-thumb": dict(size=(3840, 2160), box=(230, 170, 3610, 1990), align="center", kick_r=0.45, url_r=0.5, tagline=False),
}
OUT_ADS = os.path.join(ROOT, "tools", "out", "ads")


def ads():
    os.makedirs(OUT_ADS, exist_ok=True)
    for name, a in ADS.items():
        spec = dict(DARE) if a.get("tagline", True) else dict(DARE, tagline="")
        if a.get("card"):
            im = card(spec, a["size"])
        else:
            im = ad(spec, a["size"], a["box"], a.get("align", "left"), a["kick_r"], a["url_r"])
        out = os.path.join(OUT_ADS, f"{name}.png")
        im.save(out, optimize=True)
        print("ad    ", out)


def main(only=None):
    if only == "ads":
        return ads()
    os.makedirs(OUT_GH, exist_ok=True)
    for name, spec in SITE.items():
        if only and name != only:
            continue
        spec = dict(spec, url=f"projectsparks.ai/{name}")
        out = os.path.join(ROOT, name, "og.png")
        card(spec, (2400, 1260)).save(out, optimize=True)
        print("site  ", out)
    for name, spec in GITHUB.items():
        if only and name != only:
            continue
        out = os.path.join(OUT_GH, f"{name}.png")
        card(spec, (1280, 640)).save(out, optimize=True)
        print("github", out)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else None)
