#!/usr/bin/env python3
"""The dare video: kinetic type in the promo-kit look, every entrance on a beat of the music.

    python3 tools/ad-clip.py <music.mp4|.m4a> <out-dir>

Measures the beat grid of the track (onset envelope, autocorrelation tempo, dynamic-programming
beat tracker, so a human's drift is followed, not flattened), then renders one storyboard in two
shapes: dare-tall.mp4 (1080x1920) and dare-wide.mp4 (1920x1080), plus dare-sheet.png (one frame
from the middle of each section). The audio stream is copied as-is. 30 fps, H.264 yuv420p.
"""
import importlib.util, os, subprocess, sys
import numpy as np
from scipy.signal import stft
from PIL import Image, ImageDraw, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("og_gen", os.path.join(HERE, "og-gen.py"))
og = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(og)

FPS = 30
SHAPES = {"tall": (1080, 1920), "wide": (1920, 1080)}
SAFE = 0.08                      # words stay inside 8 % of every edge


# ---------------------------------------------------------------- beats
def beat_times(path, sr=22050, hop=256):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-vn", "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"],
                         check=True, capture_output=True).stdout
    x = np.frombuffer(raw, dtype=np.float32)
    _, t, Z = stft(x, sr, nperseg=1024, noverlap=1024 - hop, boundary=None, padded=False)
    mag = np.log1p(100 * np.abs(Z))
    env = np.concatenate([[0], np.maximum(0, np.diff(mag, axis=1)).sum(axis=0)])
    env = np.maximum(env - np.convolve(env, np.ones(16) / 16, mode="same"), 0)
    env /= env.max()
    fr = sr / hop
    # tempo: autocorrelation peak in 60-200 BPM, gently weighted toward 120
    ac = np.correlate(env, env, mode="full")[len(env) - 1:]
    lag = np.arange(len(ac)); bpm = 60 * fr / np.maximum(lag, 1)
    score = np.where((bpm >= 60) & (bpm <= 200), ac * np.exp(-0.5 * np.log2(bpm / 120) ** 2), 0)
    p = float(np.argmax(score))
    # Ellis-style DP: each beat = onset strength + best predecessor about one period back
    n = len(env); cum = env.copy(); back = -np.ones(n, int)
    for i in range(n):
        js = np.arange(max(0, i - int(2 * p)), max(0, i - int(0.5 * p) + 1))
        if len(js):
            pen = -100.0 * np.log((i - js) / p) ** 2
            k = int(np.argmax(cum[js] + pen)); cum[i] = env[i] + cum[js[k]] + pen[k]; back[i] = js[k]
    tail = np.arange(max(0, n - int(2 * p)), n)
    i = int(tail[np.argmax(cum[tail])]); idx = []
    while i >= 0:
        idx.append(i); i = back[i]
    beats = t[np.array(idx[::-1])]
    # drop "beats" the tracker extrapolated into the silence before the music starts
    loud = [np.sqrt(np.mean(x[max(0, int(b * sr) - 1100): int(b * sr) + 1100] ** 2)) for b in beats]
    first = next(k for k, v in enumerate(loud) if v >= 0.1 * max(loud))
    beats = beats[first:]
    dur = len(x) / sr
    return beats, dur


# ---------------------------------------------------------------- type
def block(lines, font, fill, spacing=0, line_h=1.16):
    """Centred lines -> one RGBA layer cropped to its ink."""
    probe = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    w = int(max(og.text_w(probe, s, font, spacing) for s in lines)) + font.size
    lh = int(font.size * line_h)
    im = Image.new("RGBA", (w, lh * len(lines) + font.size), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for i, s in enumerate(lines):
        x = (w - og.text_w(d, s, font, spacing)) / 2
        if spacing:
            og.draw_spaced(d, (x, font.size // 2 + i * lh), s, font, fill, spacing)
        else:
            d.text((x, font.size // 2 + i * lh), s, font=font, fill=fill)
    return im.crop(im.getbbox())


def fit(make, lines, max_w, size):
    """Largest font (from size down) whose widest line fits max_w."""
    probe = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    while size > 8 and max(probe.textlength(s, font=make(size)) for s in lines) > max_w:
        size -= 2
    return make(size)


def wrap(text, font, max_w):
    return og.wrap(ImageDraw.Draw(Image.new("RGBA", (1, 1))), text, font, max_w)


class El:
    """One piece of type on screen: appears at t0 (slam), optionally pulses on every beat."""
    def __init__(self, layer, t0, slam=True, pulse=False):
        self.layer, self.t0, self.slam, self.pulse = layer, t0, slam, pulse
        self.cx, self.cy = None, 0.0                  # centre; cx None = centred across the frame


def lead(font):
    """Gap between two separately cropped headline blocks = the gap between lines inside one block."""
    top, bot = font.getbbox("H")[1], font.getbbox("H")[3]
    return int(font.size * 1.16) - (bot - top)


def stack(els, gaps, box):
    """Place elements top-to-bottom, centred as one block inside box (positions final from the start)."""
    _, y0, _, y1 = box
    h = sum(e.layer.height for e in els) + sum(gaps)
    y = y0 + (y1 - y0 - h) / 2
    for i, e in enumerate(els):
        e.cy = y + e.layer.height / 2
        y += e.layer.height + (gaps[i] if i < len(gaps) else 0)
    return els


# ---------------------------------------------------------------- storyboard
def storyboard(shape, b, dur):
    """Sections (name, start, end, elements). b = beat times; bars are 4 beats."""
    W, H = SHAPES[shape]
    m = (int(W * SAFE), int(H * SAFE))
    box = (m[0], m[1], W - m[0], H - m[1])
    sw = (box[2] - box[0]) / SLAM[0][0]               # type fits the safe box even at full slam size
    tall = shape == "tall"
    bar = lambda n: b[4 * n]                          # downbeat of bar n, counted from the first beat

    head_lines = ["THE BEST", "MEMORY", "SYSTEM", "FOR SI."] if tall else ["THE BEST MEMORY", "SYSTEM FOR SI."]
    T = fit(og.display, head_lines, sw, 200).size     # one headline size per shape
    head = og.display(T)
    kick = og.label(int(T * 0.42)); ksp = max(2, int(T * 0.05))
    body = og.body(int(sw * (0.082 if tall else 0.042)), 600)
    gold_label = og.label(body.size)

    def kicker(t0, slam=True):
        return El(block(["MNEMO CORTEX IS"], kick, og.GOLD, ksp), t0, slam)

    def poster(t0, url=False):
        """The kit's stacked block: kicker, three lines, last one gold (+ address)."""
        white, gold = (head_lines, ["PROVE US", "WRONG."]) if tall else (head_lines, ["PROVE US WRONG."])
        pt = fit(og.display, white + gold, sw * 0.96, 200)
        k = og.label(int(pt.size * 0.42))
        els = [El(block(["MNEMO CORTEX IS"], k, og.GOLD, max(2, int(pt.size * 0.05))), t0),
               El(block(white, pt, og.INK), t0), El(block(gold, pt, og.GOLD), t0)]
        gaps = [int(pt.size * 0.35), lead(pt)]
        if url:
            uf = fit(lambda s: og.mono(s, 500), ["projectsparks.ai/prove-us-wrong"], sw * 0.94, 90)
            els.append(El(block(["projectsparks.ai/prove-us-wrong"], uf, og.INK_SOFT), t0))
            gaps.append(int(pt.size * 0.6))
        return els, gaps

    S = []
    # (A) black -> backdrop with the audio fade-in; nothing on screen yet
    S.append(("A", 0.0, bar(0), []))
    # (B) the kicker alone
    S.append(("B", bar(0), bar(2), stack([kicker(bar(0))], [], box)))
    # (C) the claim, two slams on two downbeats
    c1 = head_lines[:2] if tall else head_lines[:1]
    c2 = head_lines[2:] if tall else head_lines[1:]
    S.append(("C", bar(2), bar(4), stack([El(block(c1, head, og.INK), bar(2)), El(block(c2, head, og.INK), bar(3))],
                                         [lead(head)], box)))
    # (D) PROVE / US / WRONG. one word per beat, then the whole poster on the next downbeat
    words = ["PROVE", "US", "WRONG."]
    dfont = fit(og.display, words if tall else ["PROVE US WRONG."], sw, 260)
    if tall:
        dw = stack([El(block([w], dfont, og.GOLD), b[16 + i]) for i, w in enumerate(words)], [lead(dfont)] * 2, box)
    else:                                              # one line, words land left to right in place
        probe = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
        full = "PROVE US WRONG."
        x = (W - probe.textlength(full, font=dfont)) / 2
        dw = []
        for i, w in enumerate(words):
            e = El(block([w], dfont, og.GOLD), b[16 + i])
            prefix = " ".join(words[:i]) + (" " if i else "")
            e.cx = x + probe.textlength(prefix, font=dfont) + e.layer.width / 2
            dw.append(e)
        stack(dw[:1], [], box)
        for e in dw[1:]:
            e.cy = dw[0].cy                            # all caps, no descenders: one row
    S.append(("D", bar(4), bar(5), dw))
    els, gaps = poster(bar(5))
    S.append(("D", bar(5), bar(6), stack(els, gaps, box)))
    # (E) the three dares, two bars each
    dares = ["Runs on your own machine. No cloud needed.", "Every agent keeps its own lane.",
             "Remembers across sessions, across agents, across machines."]
    for i, line in enumerate(dares):
        t0 = bar(6 + 2 * i)
        tag = El(block([f"DARE 0{i + 1}"], gold_label, og.GOLD, max(2, int(gold_label.size * 0.12))), t0)
        txt = El(block(wrap(line, body, sw), body, og.INK, line_h=1.3), t0)
        S.append(("E", t0, bar(8 + 2 * i), stack([tag, txt], [int(body.size * 0.5)], box)))
    # (F) the question, then the dare in gold, pulsing on every beat
    q = El(block(wrap("Think yours is better?", body, sw), body, og.INK, line_h=1.3), bar(12))
    pl = ["PROVE US", "WRONG."] if tall else ["PROVE US WRONG."]
    pf = fit(og.display, pl, sw * 0.96, 260)
    p = El(block(pl, pf, og.GOLD), bar(14), pulse=True)
    S.append(("F", bar(12), bar(16), stack([q, p], [int(body.size * 0.9)], box)))
    # (G) the promise, one line per downbeat
    g = [El(block(wrap("We publish every result.", body, sw), body, og.INK, line_h=1.3), bar(16)),
         El(block(wrap("Including the ones we lose.", body, sw), body, og.INK, line_h=1.3), bar(17)),
         El(block(["Free. Open source."], gold_label, og.GOLD), bar(18))]
    S.append(("G", bar(16), bar(20), stack(g, [int(body.size * 0.5), int(body.size * 0.9)], box)))
    # (H) end card: the poster + the address, steady, music credit at the foot
    els, gaps = poster(bar(20), url=True)
    stack(els, gaps, (box[0], box[1], box[2], box[3] - int(H * 0.06)))
    credit = El(block(["Music: Hit and Miss Music"], og.body(int(body.size * 0.55), 500), og.INK_FAINT), bar(20), slam=False)
    credit.cy = box[3] - credit.layer.height / 2
    S.append(("H", bar(20), dur, els + [credit]))
    return S, box


# ---------------------------------------------------------------- frames
def scaled(layer, s):
    if abs(s - 1) > 1e-3:
        layer = layer.resize((max(1, round(layer.width * s)), max(1, round(layer.height * s))), Image.Resampling.BICUBIC)
    return layer


def glow(layer, strength):
    """The slam's brightness kick: a blurred copy of the type behind it (adds light, so white type kicks too)."""
    g = layer.filter(ImageFilter.GaussianBlur(max(4, layer.height // 10)))
    g.putalpha(g.getchannel("A").point(lambda v: min(255, int(v * strength))))
    return g


SLAM = [(1.12, 1.5), (1.08, 1.0), (1.04, 0.5)]       # (scale, glow strength) for the 3 frames after an entrance


def render(shape, beats, dur, audio, out_dir, sheet_frames):
    W, H = SHAPES[shape]
    S, box = storyboard(shape, beats, dur)
    bg = og.backdrop((W, H)).convert("RGB")
    black = Image.new("RGB", (W, H), (0, 0, 0))
    nframes = int(round(dur * FPS))
    fade_in, fade_out = 2.0, 1.5
    tick_w, tick_y = int(W * 0.08), box[3] + int(H * SAFE * 0.45)
    bframes = [int(round(t * FPS)) for t in beats]
    mids = {}
    for name, t0, t1, _ in S:                         # 60 % into each section (A-H, first part of D): off the slams
        mids.setdefault(name, int(round((t0 + 0.6 * (t1 - t0)) * FPS)))
    entrances = []
    out = os.path.join(out_dir, f"dare-{shape}.mp4")
    part = out + ".part"                              # only a finished, clean render becomes dare-<shape>.mp4

    def fail(msg):
        ff.stdin.close(); ff.kill(); ff.wait()
        if os.path.exists(part):
            os.remove(part)
        sys.exit(msg)

    ff = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                           "-r", str(FPS), "-i", "-", "-i", audio, "-map", "0:v", "-map", "1:a", "-c:v", "libx264",
                           "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "copy",
                           "-movflags", "+faststart", "-f", "mp4", part], stdin=subprocess.PIPE)
    for f in range(nframes):
        t = f / FPS
        im = bg.copy()
        sec = next(s for s in reversed(S) if f >= int(round(s[1] * FPS)))
        last_beat = max((bf for bf in bframes if bf <= f), default=None)
        since_beat = f - last_beat if last_beat is not None else 99
        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ink = None                                    # union of the type boxes (glow and tick are not type)
        for e in sec[3]:
            f0 = int(round(e.t0 * FPS))
            if f < f0:
                continue
            if f == f0 and e.slam:
                entrances.append((shape, sec[0], f0 / FPS, e.t0))
            s, kick = SLAM[f - f0] if e.slam and f - f0 < 3 else (1.0, 0.0)
            if e.pulse and since_beat < 6:            # about 2 % on the beat, easing back over 6 frames
                s *= 1 + 0.02 * (1 - since_beat / 6)
            ly = scaled(e.layer, s)
            cx = W / 2 if e.cx is None else e.cx
            xy = (int(round(cx - ly.width / 2)), int(round(e.cy - ly.height / 2)))
            if kick:
                g = glow(ly, kick)
                layer.alpha_composite(g, (xy[0] - (g.width - ly.width) // 2, xy[1] - (g.height - ly.height) // 2))
            layer.alpha_composite(ly, xy)
            r = (xy[0], xy[1], xy[0] + ly.width, xy[1] + ly.height)
            ink = r if ink is None else (min(ink[0], r[0]), min(ink[1], r[1]), max(ink[2], r[2]), max(ink[3], r[3]))
        if ink and not (box[0] <= ink[0] and box[1] <= ink[1] and ink[2] <= box[2] and ink[3] <= box[3]):
            fail(f"{shape} frame {f}: type {ink} leaves the safe box {box}")
        # the gold tick under everything breathes on every beat (below the safe box: it is not type)
        if t >= beats[0] - 1e-6:
            a = int(70 + 185 * max(0.0, 1 - since_beat / 9))
            ImageDraw.Draw(layer).line([((W - tick_w) // 2, tick_y), ((W + tick_w) // 2, tick_y)],
                                       fill=og.GOLD + (a,), width=max(3, H // 360))
        im = im.convert("RGBA"); im.alpha_composite(layer); im = im.convert("RGB")
        if t < fade_in:                               # backdrop up from black with the audio fade-in; type stays full
            im = Image.composite(im, Image.blend(black, im, t / fade_in), layer.getchannel("A"))
        if t > dur - fade_out:
            im = Image.blend(black, im, max(0.0, (dur - t) / fade_out))
        if f in mids.values():
            name = next(k for k, v in mids.items() if v == f)
            sheet_frames[(shape, name)] = (t, im.copy())
        ff.stdin.write(im.tobytes())
    ff.stdin.close()
    if ff.wait() != 0:
        fail(f"ffmpeg failed for {out}")
    os.replace(part, out)
    print("video ", out)
    return entrances


def sheet(frames, out):
    names = sorted({n for _, n in frames})
    cw, pad, lab = 320, 16, 28
    th = 180 + 320 + 2 * lab + 3 * pad
    im = Image.new("RGB", (len(names) * (cw + pad) + pad, th + pad), og.BG)
    d = ImageDraw.Draw(im); f = og.label(18)
    for i, n in enumerate(names):
        x = pad + i * (cw + pad)
        for shape, (w, h), y in [("wide", (320, 180), pad), ("tall", (180, 320), pad + 180 + lab + pad)]:
            t, fr = frames[(shape, n)]
            im.paste(fr.resize((w, h), Image.Resampling.LANCZOS), (x + (cw - w) // 2, y))
            d.text((x + (cw - w) // 2, y + h + 4), f"{n}  {shape}  {t:.2f}s", font=f, fill=og.INK_SOFT)
    im.save(out, optimize=True)
    print("sheet ", out)


def main(audio, out_dir):
    beats, dur = beat_times(audio)
    ibi = np.diff(beats)
    print(f"beats {len(beats)}  first {beats[0]:.3f}s  tempo {60 / ibi.mean():.2f} BPM  "
          f"(beat-to-beat {ibi.min():.3f}-{ibi.max():.3f}s)  track {dur:.2f}s  bars {len(beats) // 4}")
    if len(beats) < 4 * 20 + 1 or dur - beats[80] < 7 + 1.5:
        sys.exit("track too short for the storyboard: (E) and (H) need stretching or trimming")
    os.makedirs(out_dir, exist_ok=True)
    frames, ent = {}, []
    for shape in SHAPES:
        ent += render(shape, beats, dur, audio, out_dir, frames)
    sheet(frames, os.path.join(out_dir, "dare-sheet.png"))
    for shape, sec, ft, bt in ent:
        print(f"entrance {shape:4} {sec}  frame {ft:7.3f}s  beat {bt:7.3f}s  off {abs(ft - bt) * 1000:5.1f} ms")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2])
