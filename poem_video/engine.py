"""古诗背诵视频渲染引擎。

绘本场景图 + 代码逐帧动画（落叶、孤雁、孔明灯、云飘、星光等）
+ 底部字幕条 + 结尾看图背诵 + 朗读/场景音效/代码合成配乐混音。
全部由 JSON 配置驱动，换一首诗只改配置，不改代码。
"""
import glob
import json
import math
import os
import random
import shutil
import struct
import subprocess
import sys
import tempfile
import wave
from collections import deque
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

from .music import synthesize_music

# ---------------------------------------------------------------- 字体

_FONT_PATTERNS = {
    "serif": ["NotoSerifCJK-Bold", "NotoSerifCJK", "SourceHanSerif", "Songti", "SimSun", "STSong"],
    "sans": ["NotoSansCJK-Regular", "NotoSansCJK", "SourceHanSans", "PingFang", "Microsoft YaHei", "msyh", "WenQuanYi"],
    "sans_bold": ["NotoSansCJK-Bold", "SourceHanSans-Bold", "PingFang", "Microsoft YaHei Bold", "msyhbd", "WenQuanYi"],
}
_FC_QUERY = {
    "serif": "Noto Serif CJK SC:bold",
    "sans": "Noto Sans CJK SC",
    "sans_bold": "Noto Sans CJK SC:bold",
}


def _find_font(kind):
    """自动查找系统字体，返回 (路径, TTC 索引) 或 None。"""
    fc = shutil.which("fc-match")
    if fc:
        try:
            out = subprocess.run([fc, "-f", "%{file}:%{index}", _FC_QUERY[kind]],
                                 capture_output=True, text=True, timeout=10).stdout.strip()
            path, _, index = out.rpartition(":")
            if path and os.path.exists(path) and any(p.lower() in path.lower()
                                                     for p in ("noto", "sourcehan", "wqy", "wenquanyi")):
                return path, int(index or 0)
        except Exception:
            pass
    dirs = ["/usr/share/fonts", "/usr/local/share/fonts",
            os.path.expanduser("~/.fonts"), os.path.expanduser("~/.local/share/fonts"),
            "/System/Library/Fonts", "/Library/Fonts", "C:/Windows/Fonts"]
    for pattern in _FONT_PATTERNS[kind]:
        for d in dirs:
            hits = sorted(glob.glob(os.path.join(d, "**", f"*{pattern}*"),
                                    recursive=True))
            hits = [h for h in hits if h.lower().endswith((".ttc", ".ttf", ".otf"))]
            if hits:
                # TTC 里简体中文通常在索引 2，找不到规律时用 0
                return hits[0], 2 if hits[0].lower().endswith(".ttc") else 0
    return None


class Fonts:
    """三类字体：serif（诗句/标题）、sans（大白话）、sans_bold（关键词）。"""

    def __init__(self, config=None):
        config = config or {}
        self.specs = {}
        for kind in ("serif", "sans", "sans_bold"):
            configured = config.get(kind)
            if configured:
                self.specs[kind] = (configured, int(config.get(kind + "_index", 0)))
            else:
                self.specs[kind] = _find_font(kind)
        self._cache = {}

    def get(self, kind, size):
        size = max(10, int(size))
        key = (kind, size)
        if key not in self._cache:
            spec = self.specs.get(kind)
            font = None
            if spec:
                try:
                    font = ImageFont.truetype(spec[0], size, index=spec[1])
                except Exception:
                    try:
                        font = ImageFont.truetype(spec[0], size, index=0)
                    except Exception:
                        font = None
            if font is None:  # 找不到中文字体时回退默认字体（中文可能显示为方框）
                try:
                    font = ImageFont.load_default(size=size)
                except TypeError:
                    font = ImageFont.load_default()
            self._cache[key] = font
        return self._cache[key]


# ---------------------------------------------------------------- 粒子精灵

def _ginkgo_sprite(color, size=56):
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    m = 6
    d.pieslice([m, m, size - m, size - m], start=195, end=345, fill=color + (235,))
    d.line([size / 2, size / 2, size / 2, size - 2], fill=color + (235,), width=3)
    return im


def _maple_sprite(color, size=56):
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    cx = cy = size / 2
    pts = []
    for i in range(10):
        r = size * 0.46 if i % 2 == 0 else size * 0.20
        a = -math.pi / 2 + i * math.pi / 5
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    d.polygon(pts, fill=color + (235,))
    return im


def _petal_sprite(color, size=40):
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    ImageDraw.Draw(im).ellipse(
        [size * 0.2, size * 0.05, size * 0.8, size * 0.95], fill=color + (200,))
    return im


def _dot_sprite(color, size=48):
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for r in range(size // 2, 0, -2):
        a = int(160 * (1 - r / (size / 2)) ** 1.5)
        d.ellipse([size / 2 - r, size / 2 - r, size / 2 + r, size / 2 + r],
                  fill=color + (a,))
    return im


def _sparkle_sprite(size=44):
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    c = size / 2
    pts = [(c, 2), (c + 5, c - 5), (size - 2, c), (c + 5, c + 5),
           (c, size - 2), (c - 5, c + 5), (2, c), (c - 5, c - 5)]
    ImageDraw.Draw(im).polygon(pts, fill=(255, 230, 150, 255))
    return im


def _cloud_sprite(w=420, h=130):
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    rng = random.Random(7)
    for _ in range(16):
        cx, cy = rng.uniform(w * 0.15, w * 0.85), rng.uniform(h * 0.35, h * 0.7)
        r = rng.uniform(28, 62)
        d.ellipse([cx - r * 1.6, cy - r * 0.55, cx + r * 1.6, cy + r * 0.55],
                  fill=(255, 255, 255, 70))
    return im.filter(ImageFilter.GaussianBlur(14))


def _variants(sprite, scales=(0.7, 1.0, 1.35)):
    """预渲染 12 个旋转角 × 几个尺寸，避免逐帧旋转。"""
    out = []
    for s in scales:
        sz = max(10, int(sprite.width * s))
        base = sprite.resize((sz, sz), Image.LANCZOS)
        out.append([base.rotate(a, resample=Image.BICUBIC, expand=True)
                    for a in range(0, 360, 30)])
    return out


def _alpha_variants(sprite, levels=16):
    """预渲染不同透明度的版本。"""
    alpha = sprite.split()[3]
    out = []
    for i in range(levels + 1):
        im = sprite.copy()
        im.putalpha(alpha.point(lambda v, k=i / levels: int(v * k)))
        out.append(im)
    return out


def _ease(t):
    return t * t * (3 - 2 * t)


# ---------------------------------------------------------------- 渲染器

class Renderer:
    def __init__(self, config, base_dir):
        video = config.get("video", {})
        self.W = int(video.get("width", 1280))
        self.H = int(video.get("height", 720))
        self.FPS = int(video.get("fps", 24))
        self.crossfade = float(video.get("crossfade", 0.6))
        self.preset = video.get("preset", "medium")
        self.scale = self.H / 720
        self.base_dir = Path(base_dir)
        self.fonts = Fonts(config.get("fonts"))
        self._images = {}
        self._sprites = {}

    # ---- 素材 ----
    def resolve(self, rel):
        return (self.base_dir / rel) if rel else None

    def load_image(self, rel):
        """载入场景图，居中裁成画面比例并放大留出镜头运动余量。"""
        if rel not in self._images:
            path = self.resolve(rel)
            if not path.exists():
                raise FileNotFoundError(f"场景图不存在: {path}")
            im = Image.open(path).convert("RGB")
            target = self.W / self.H
            if im.width / im.height > target:
                w = int(im.height * target)
                x = (im.width - w) // 2
                im = im.crop((x, 0, x + w, im.height))
            else:
                h = int(im.width / target)
                y = (im.height - h) // 2
                im = im.crop((0, y, im.width, y + h))
            self._images[rel] = im.resize(
                (round(self.W * 1.25), round(self.H * 1.25)), Image.LANCZOS)
        return self._images[rel]

    def sprite_set(self, name):
        if name not in self._sprites:
            if name == "ginkgo":
                self._sprites[name] = [_variants(_ginkgo_sprite(c)) for c in
                                       [(242, 182, 60), (232, 155, 46), (217, 123, 41)]]
            elif name == "maple":
                self._sprites[name] = [_variants(_maple_sprite(c)) for c in
                                       [(217, 95, 46), (201, 79, 42), (226, 122, 53)]]
            elif name == "petal":
                self._sprites[name] = [_variants(_petal_sprite(c)) for c in
                                       [(248, 183, 197), (252, 205, 160)]]
            elif name == "dot":
                self._sprites[name] = _alpha_variants(_dot_sprite((255, 205, 110)))
            elif name == "sparkle":
                self._sprites[name] = _alpha_variants(_sparkle_sprite())
            elif name == "cloud":
                self._sprites[name] = _cloud_sprite()
            elif name == "glow":
                self._sprites[name] = _dot_sprite((255, 205, 110))
        return self._sprites[name]

    # ---- 镜头运动 ----
    def kenburns(self, im, t, cam_from, cam_to):
        """cam = [中心x, 中心y, 裁剪宽占底图比例]，t 为 0..1。"""
        cx = cam_from[0] + (cam_to[0] - cam_from[0]) * t
        cy = cam_from[1] + (cam_to[1] - cam_from[1]) * t
        frac = cam_from[2] + (cam_to[2] - cam_from[2]) * t
        cw = min(max(frac, 0.4), 1.0) * im.width
        ch = cw * self.H / self.W
        x = min(max(cx * im.width - cw / 2, 0), im.width - cw)
        y = min(max(cy * im.height - ch / 2, 0), im.height - ch)
        return im.crop((int(x), int(y), int(x + cw), int(y + ch))).resize(
            (self.W, self.H), Image.LANCZOS)

    @staticmethod
    def camera_of(seg):
        cam = seg.get("camera", {})
        return (cam.get("from", [0.5, 0.5, 1.0]),
                cam.get("to", [0.5, 0.5, 0.86]))

    # ---- 动效 ----
    def _particles(self, rng, kind, count):
        parts = []
        for _ in range(count):
            p = {
                "x": rng.uniform(-40, self.W + 40),
                "y": rng.uniform(-self.H * 0.2, self.H),
                "phase": rng.uniform(0, 6.28),
                "sway_f": rng.uniform(0.5, 1.1),
                "sway_a": rng.uniform(14, 34) * self.scale,
                "rot_v": rng.uniform(-50, 50),
                "ci": rng.randrange(3), "si": rng.randrange(3),
            }
            if kind == "leaf":
                p["vy"] = rng.uniform(26, 52) * self.scale
                p["vx"] = rng.uniform(-16, 10) * self.scale
            elif kind == "petal":
                p["vy"] = rng.uniform(14, 30) * self.scale
                p["vx"] = rng.uniform(-22, -6) * self.scale
            else:  # dot 上升
                p["vy"] = rng.uniform(-20, -9) * self.scale
                p["vx"] = rng.uniform(-6, 6) * self.scale
                p["y"] = rng.uniform(0, self.H)
            parts.append(p)
        return parts

    def _pos(self, p, t):
        x = p["x"] + p["vx"] * t + math.sin(t * p["sway_f"] + p["phase"]) * p["sway_a"]
        y = p["y"] + p["vy"] * t
        y = ((y + 80) % (self.H + 160)) - 80
        x = ((x + 80) % (self.W + 160)) - 80
        return x, y

    def _setup_effects(self, effects, seed):
        """把配置里的 effect 列表准备成逐帧绘制所需的数据。"""
        rng = random.Random(seed)
        prepared = []
        defaults = {"ginkgo_leaves": 34, "maple_leaves": 24, "petals": 20,
                     "light_dots": 44, "clouds": 3, "sparkles": 20}
        for eff in effects or []:
            if isinstance(eff, str):
                eff = {"type": eff}
            kind = eff.get("type", "")
            count = int(eff.get("count", defaults.get(kind, 0)))
            if kind in ("ginkgo_leaves", "maple_leaves"):
                prepared.append((kind, self._particles(rng, "leaf", count)))
            elif kind == "petals":
                prepared.append((kind, self._particles(rng, "petal", count)))
            elif kind == "light_dots":
                prepared.append((kind, self._particles(rng, "dot", count)))
            elif kind == "clouds":
                cloud = self.sprite_set("cloud")
                items = []
                for _ in range(count):
                    sc = rng.uniform(0.8, 1.3) * self.scale
                    spr = cloud.resize((int(420 * sc), int(130 * sc)), Image.LANCZOS)
                    items.append((rng.uniform(0, self.W), rng.uniform(6, 90) * self.scale,
                                  rng.uniform(16, 26) * self.scale, spr))
                prepared.append((kind, items))
            elif kind == "sparkles":
                items = [(rng.uniform(80, self.W - 80),
                          rng.uniform(60, self.H * 0.62),
                          rng.uniform(0, 6.28), rng.uniform(1.2, 2.2))
                         for _ in range(count)]
                prepared.append((kind, items))
            elif kind in ("goose", "sky_lanterns"):
                prepared.append((kind, None))
            elif kind in ("none", ""):
                pass
            else:
                print(f"警告: 未知动效 {kind}，已跳过", file=sys.stderr)
        return prepared

    def _draw_effects(self, frame, prepared, t, dur):
        for kind, items in prepared:
            if kind in ("ginkgo_leaves", "maple_leaves", "petals"):
                sprites = self.sprite_set(
                    {"ginkgo_leaves": "ginkgo", "maple_leaves": "maple",
                     "petals": "petal"}[kind])
                for p in items:
                    x, y = self._pos(p, t)
                    ang = int(((p["phase"] * 57 + p["rot_v"] * t) % 360) // 30)
                    spr = sprites[p["ci"] % len(sprites)][p["si"]][ang]
                    frame.alpha_composite(
                        spr, (int(x - spr.width / 2), int(y - spr.height / 2)))
            elif kind == "light_dots":
                variants = self.sprite_set("dot")
                for p in items:
                    x, y = self._pos(p, t)
                    a = 0.45 + 0.55 * (0.5 + 0.5 * math.sin(t * 1.7 + p["phase"]))
                    spr = variants[int(a * 16)]
                    frame.alpha_composite(spr, (int(x - 24), int(y - 24)))
            elif kind == "clouds":
                for x0, y, v, spr in items:
                    x = ((x0 + v * t + 460) % (self.W + 920)) - 460
                    frame.alpha_composite(spr, (int(x), int(y)))
            elif kind == "sparkles":
                variants = self.sprite_set("sparkle")
                for x, y, ph, sp in items:
                    a = max(0.0, math.sin(t * sp + ph)) ** 2
                    if a < 0.05:
                        continue
                    spr = variants[int(a * 16)]
                    frame.alpha_composite(spr, (int(x - 22), int(y - 22)))
            elif kind == "goose":
                self._draw_goose(frame, t, dur)
            elif kind == "sky_lanterns":
                self._draw_lanterns(frame, t)

    def _draw_goose(self, frame, t, dur):
        """一只孤雁剪影从左飞到右，翅膀扇动。"""
        p = (t - 0.8) / max(dur - 1.6, 1)
        if p < 0 or p > 1:
            return
        s = self.scale
        x = -120 * s + (self.W + 240 * s) * p
        y = (168 - 62 * p) * s + math.sin(t * 1.6) * 10 * s
        flap = math.sin(t * 7.0) * 26
        ov = Image.new("RGBA", (190, 120), (0, 0, 0, 0))
        d = ImageDraw.Draw(ov)
        col = (52, 64, 82, 225)
        d.ellipse([52, 52, 138, 76], fill=col)                       # 身体
        d.line([128, 58, 158, 40], fill=col, width=11)               # 脖子
        d.ellipse([150, 30, 172, 50], fill=col)                      # 头
        d.polygon([(170, 38), (188, 43), (170, 48)], fill=(214, 140, 52, 255))
        d.polygon([(56, 58), (26, 48), (34, 68), (56, 70)], fill=col)  # 尾巴
        d.polygon([(88, 60), (58, 24 - flap), (104, 52)],
                  fill=(64, 78, 98, 235))                            # 翅膀
        if s != 1:
            ov = ov.resize((int(190 * s), int(120 * s)), Image.LANCZOS)
        frame.alpha_composite(ov, (int(x - ov.width / 2), int(y - ov.height / 2)))

    def _draw_lanterns(self, frame, t):
        """三盏孔明灯缓缓升起。"""
        glow = self.sprite_set("glow")
        for i in range(3):
            x0 = [self.W * 0.68, self.W * 0.82, self.W * 0.56][i]
            speed = [46, 38, 54][i] * self.scale
            y = self.H + 90 * self.scale - speed * (t + i * 2.6)
            if y < -120 * self.scale:
                continue
            x = x0 + math.sin(t * 0.7 + i * 2.1) * 26 * self.scale
            s = [1.0, 0.78, 0.62][i] * self.scale
            g = glow.resize((int(190 * s), int(190 * s)), Image.LANCZOS)
            frame.alpha_composite(g, (int(x - 95 * s), int(y - 95 * s)))
            ov = Image.new("RGBA", (90, 110), (0, 0, 0, 0))
            d = ImageDraw.Draw(ov)
            d.rounded_rectangle([18, 8, 72, 84], radius=22, fill=(246, 158, 76, 238))
            d.ellipse([30, 22, 60, 74], fill=(255, 205, 120, 238))
            d.rectangle([34, 84, 56, 92], fill=(150, 84, 40, 255))
            ov = ov.resize((int(90 * s), int(110 * s)), Image.LANCZOS)
            frame.alpha_composite(ov, (int(x - 45 * s), int(y - 55 * s)))

    # ---- 字幕条 ----
    def _caption_variants(self, line, expl):
        """底部小字幕条：诗句 + 大白话，预渲染 21 档透明度。"""
        s = self.scale
        size1, size2 = 48 * s, 31 * s
        tmp = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
        while size1 > 20:
            f1 = self.fonts.get("serif", size1)
            f2 = self.fonts.get("sans", size2)
            w = max(tmp.textlength(line, font=f1),
                    tmp.textlength(expl, font=f2)) + 84 * s
            if w <= self.W - 60:
                break
            size1 *= 0.92
            size2 *= 0.92
        w, h = int(w), int(132 * s)
        im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rounded_rectangle([1, 1, w - 2, h - 2], radius=int(26 * s),
                            fill=(18, 28, 44, 172))
        d.text((w / 2, 40 * s), line, font=f1, fill=(255, 255, 255, 255), anchor="mm")
        d.text((w / 2, 96 * s), expl, font=f2, fill=(255, 233, 184, 255), anchor="mm")
        return _alpha_variants(im, levels=20)

    def _paste_caption(self, frame, variants, t, dur):
        a_in = _ease(min(max((t - 0.45) / 0.6, 0), 1))
        a_out = _ease(min(max((dur - t) / 0.5, 0), 1))
        a = min(a_in, a_out)
        if a <= 0:
            return
        pill = variants[int(a * 20)]
        x = (self.W - pill.width) // 2
        y = self.H - int(162 * self.scale) + int((1 - a_in) * 26 * self.scale)
        frame.alpha_composite(pill, (x, y))

    # ---- 各段帧生成器 ----
    def seg_title(self, seg, dur):
        im = self.load_image(seg["image"])
        cam_from, cam_to = self.camera_of(seg)
        effects = self._setup_effects(seg.get("effects"), seed=11)
        s = self.scale
        overlay = Image.new("RGBA", (self.W, self.H), (0, 0, 0, 0))
        d = ImageDraw.Draw(overlay)
        title = seg.get("text", "")
        size = 78 * s
        while size > 24 and d.textlength(title, font=self.fonts.get("serif", size)) > self.W - 120:
            size *= 0.92
        f_title = self.fonts.get("serif", size)
        f_sub = self.fonts.get("serif", 42 * s)
        for dx, dy in [(2, 2), (-2, 2), (2, -2), (-2, -2), (0, 3)]:
            d.text((self.W / 2 + dx, 108 * s + dy), title, font=f_title,
                   fill=(255, 248, 230, 200), anchor="mm")
            if seg.get("subtitle"):
                d.text((self.W / 2 + dx, 182 * s + dy), seg["subtitle"],
                       font=f_sub, fill=(255, 248, 230, 200), anchor="mm")
        d.text((self.W / 2, 108 * s), title, font=f_title,
               fill=(74, 47, 29, 255), anchor="mm")
        if seg.get("subtitle"):
            d.text((self.W / 2, 182 * s), seg["subtitle"], font=f_sub,
                   fill=(110, 72, 40, 255), anchor="mm")
        overlays = _alpha_variants(overlay, levels=20)
        for i in range(int(dur * self.FPS)):
            t = i / self.FPS
            frame = self.kenburns(im, t / dur, cam_from, cam_to).convert("RGBA")
            self._draw_effects(frame, effects, t, dur)
            a = (_ease(min(max((t - 0.5) / 0.9, 0), 1))
                 * _ease(min(max((dur - t) / 0.5, 0), 1)))
            if a > 0:
                frame.alpha_composite(overlays[int(a * 20)])
            yield frame.convert("RGB")

    def seg_scene(self, seg, dur, seed):
        im = self.load_image(seg["image"])
        cam_from, cam_to = self.camera_of(seg)
        effects = self._setup_effects(seg.get("effects"), seed=seed)
        pill = self._caption_variants(seg.get("text", ""), seg.get("explanation", ""))
        for i in range(int(dur * self.FPS)):
            t = i / self.FPS
            frame = self.kenburns(im, t / dur, cam_from, cam_to).convert("RGBA")
            self._draw_effects(frame, effects, t, dur)
            self._paste_caption(frame, pill, t, dur)
            yield frame.convert("RGB")

    def seg_review(self, seg, scenes, dur):
        """结尾看图背诵：缩略图网格 + 关键词逐个高亮，场景数自适应。"""
        n = len(scenes)
        bg_rel = seg.get("background") or scenes[min(2, n - 1)]["image"]
        bg = self.load_image(bg_rel).resize((self.W, self.H), Image.LANCZOS)
        bg = ImageEnhance.Brightness(
            bg.filter(ImageFilter.GaussianBlur(16))).enhance(0.52)
        cols = min(4, n)
        rows = math.ceil(n / cols)
        gap = int(28 * self.scale)
        avail_w = self.W - int(120 * self.scale)
        tw = min(int(272 * self.scale), (avail_w - gap * (cols - 1)) // cols)
        th = int(tw * 9 / 16)
        word_h = int(64 * self.scale)
        avail_h = self.H - int(190 * self.scale)
        if rows * (th + word_h) > avail_h:  # 行数多时整体缩小
            k = avail_h / (rows * (th + word_h))
            tw, th, word_h = int(tw * k), int(th * k), int(word_h * k)
        grid_w = tw * cols + gap * (cols - 1)
        grid_h = rows * (th + word_h) - (word_h - int(52 * self.scale))
        x0 = (self.W - grid_w) // 2
        y0 = int(150 * self.scale) + max(0, (avail_h - grid_h) // 2)

        thumbs, thumbs_big = [], []
        for sc in scenes:
            src = self.load_image(sc["image"])
            for store, (w, h) in ((thumbs, (tw, th)),
                                  (thumbs_big, (int(tw * 1.06), int(th * 1.06)))):
                im = src.resize((w, h), Image.LANCZOS)
                mask = Image.new("L", (w, h), 0)
                ImageDraw.Draw(mask).rounded_rectangle(
                    [0, 0, w - 1, h - 1], radius=max(6, int(18 * self.scale)), fill=255)
                store.append((im, mask))

        f_title = self.fonts.get("serif", 48 * self.scale)
        f_word = self.fonts.get("sans_bold", max(20, 40 * self.scale * tw / (272 * self.scale)))
        prompt = seg.get("text") or "看图试着背一背"

        def render_state(hl):
            frame = bg.copy().convert("RGBA")
            d = ImageDraw.Draw(frame)
            d.text((self.W / 2 + 2, 98 * self.scale + 2), prompt, font=f_title,
                   fill=(0, 0, 0, 160), anchor="mm")
            d.text((self.W / 2, 98 * self.scale), prompt, font=f_title,
                   fill=(255, 255, 255, 255), anchor="mm")
            for j, sc in enumerate(scenes):
                x = x0 + (j % cols) * (tw + gap)
                y = y0 + (j // cols) * (th + word_h)
                if j == hl:
                    im, mask = thumbs_big[j]
                    bx, by = x - (im.width - tw) // 2, y - (im.height - th) // 2
                    frame.paste(im, (bx, by), mask)
                    d.rounded_rectangle(
                        [bx, by, bx + im.width - 1, by + im.height - 1],
                        radius=max(6, int(19 * self.scale)),
                        outline=(255, 205, 92, 255), width=max(3, int(6 * self.scale)))
                    color = (255, 215, 106, 255)
                else:
                    im, mask = thumbs[j]
                    dim = ImageEnhance.Brightness(im).enhance(0.8 if hl >= 0 else 1.0)
                    frame.paste(dim, (x, y), mask)
                    d.rounded_rectangle(
                        [x, y, x + tw - 1, y + th - 1],
                        radius=max(6, int(18 * self.scale)),
                        outline=(255, 255, 255, 90), width=2)
                    color = (235, 235, 235, 255)
                d.text((x + tw / 2, y + th + word_h * 0.55),
                       sc.get("keyword", ""), font=f_word, fill=color, anchor="mm")
            return frame.convert("RGB")

        lead = float(seg.get("lead_in", 2.0))
        per = float(seg.get("per_item", 3.0))
        states = [render_state(hl) for hl in range(-1, n)]
        for i in range(int(dur * self.FPS)):
            t = i / self.FPS
            hl = int((t - lead) // per) if t >= lead else -1
            yield states[min(hl, n - 1) + 1]


# ---------------------------------------------------------------- 音频工具

def _probe_duration(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", str(path)], capture_output=True, text=True)
    try:
        return float(out.stdout.strip())
    except ValueError:
        return None


def _make_tone(path, freq, dur, vol):
    """合成提示音（钟声/轻敲）。"""
    sr = 44100
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        frames = b""
        for i in range(int(sr * dur)):
            t = i / sr
            v = (math.sin(2 * math.pi * freq * t)
                 + 0.4 * math.sin(2 * math.pi * freq * 2 * t)
                 + 0.15 * math.sin(2 * math.pi * freq * 3 * t)) \
                * math.exp(-3.2 * t) * vol
            frames += struct.pack("<h", int(max(-1, min(1, v)) * 32767))
        wf.writeframes(frames)


# ---------------------------------------------------------------- 构建

def build(config_path, output_path=None):
    config_path = Path(config_path).resolve()
    config = json.loads(config_path.read_text(encoding="utf-8"))
    base_dir = config_path.parent
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        raise RuntimeError("未找到 ffmpeg/ffprobe，请先安装 ffmpeg 并加入 PATH")

    renderer = Renderer(config, base_dir)
    scenes = config.get("scenes", [])
    if not scenes:
        raise ValueError("配置里至少要有一个场景（scenes）")

    # 组装时间线：片头（可选）+ 每句场景 + 看图背诵（可选）
    segments = []  # (kind, 配置, 时长, 朗读延迟)
    title = config.get("title")
    if title:
        segments.append(("title", title, float(title.get("duration", 6.5)),
                         float(title.get("audio_delay", 0.6))))
    for sc in scenes:
        dur = sc.get("duration")
        if not dur:
            audio = renderer.resolve(sc.get("audio"))
            audio_dur = _probe_duration(audio) if audio and audio.exists() else None
            dur = max(8.0, audio_dur + 3.0) if audio_dur else 9.0
        segments.append(("scene", sc, float(dur),
                         float(sc.get("audio_delay", 0.7))))
    review = config.get("review")
    if review is not None:
        dur = review.get("duration") or (
            float(review.get("lead_in", 2.0))
            + float(review.get("per_item", 3.0)) * len(scenes) + 1.0)
        segments.append(("review", review, float(dur),
                         float(review.get("audio_delay", 0.5))))

    starts, acc = [], 0.0
    for _, _, dur, _ in segments:
        starts.append(acc)
        acc += dur - renderer.crossfade
    total = acc + renderer.crossfade
    print(f"共 {len(segments)} 段，总时长约 {total:.1f} 秒")

    def frame_generators():
        gens = []
        for idx, (kind, seg, dur, _) in enumerate(segments):
            if kind == "title":
                gens.append(renderer.seg_title(seg, dur))
            elif kind == "scene":
                gens.append(renderer.seg_scene(seg, dur, seed=100 + idx))
            else:
                gens.append(renderer.seg_review(seg, scenes, dur))
        return gens

    def frame_stream():
        """逐段流式输出，段间交叉淡化，只缓存淡化所需的尾帧。"""
        xf = int(renderer.crossfade * renderer.FPS)
        prev_tail = None
        for gen in frame_generators():
            if prev_tail is not None:
                for k in range(xf):
                    try:
                        head = next(gen)
                    except StopIteration:
                        head = prev_tail[k]
                    yield Image.blend(prev_tail[k], head, (k + 1) / (xf + 1))
            tail = deque(maxlen=xf)
            for frame in gen:
                if len(tail) == xf:
                    yield tail[0]
                tail.append(frame)
            prev_tail = list(tail)
        if prev_tail:
            yield from prev_tail

    output = Path(output_path) if output_path else \
        base_dir / config.get("output", "poem-video.mp4")
    output.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="poem-video-") as tmp:
        tmp = Path(tmp)
        silent = tmp / "silent.mp4"
        proc = subprocess.Popen(
            ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
             "-s", f"{renderer.W}x{renderer.H}", "-r", str(renderer.FPS), "-i", "-",
             "-c:v", "libx264", "-preset", renderer.preset, "-crf", "19",
             "-pix_fmt", "yuv420p", str(silent)], stdin=subprocess.PIPE)
        count = 0
        for frame in frame_stream():
            proc.stdin.write(frame.tobytes())
            count += 1
            if count % (renderer.FPS * 10) == 0:
                print(f"已渲染 {count // renderer.FPS} 秒…")
        proc.stdin.close()
        if proc.wait() != 0:
            raise RuntimeError("ffmpeg 视频编码失败")
        print(f"画面渲染完成，共 {count} 帧")

        # ---- 收集音频轨：朗读 + 场景音效 + 提示音 + 配乐 ----
        tracks = []  # (路径, 绝对延迟秒, 音量, 文件内起点, 时长或None, 淡入, 淡出时长)

        def add_track(path, delay, volume=1.0, start=0.0, dur=None,
                      fade_in=0.0, fade_out=0.0, required=False):
            if path is None:
                return
            path = Path(path)
            if not path.exists():
                level = "错误" if required else "提示"
                try:
                    shown = path.relative_to(base_dir)
                except ValueError:
                    shown = path.name
                print(f"{level}: 音频文件不存在，已跳过: {shown}", file=sys.stderr)
                return
            tracks.append((path, delay, volume, start, dur, fade_in, fade_out))

        for (kind, seg, dur, audio_delay), seg_start in zip(segments, starts):
            if seg.get("audio"):
                add_track(renderer.resolve(seg["audio"]),
                          seg_start + audio_delay, volume=float(seg.get("audio_volume", 1.0)))
            for sfx in seg.get("sfx", []):
                sfx_dur = float(sfx.get("duration", dur - float(sfx.get("delay", 0))))
                add_track(renderer.resolve(sfx.get("file")),
                          seg_start + float(sfx.get("delay", 0)),
                          volume=float(sfx.get("volume", 0.15)),
                          start=float(sfx.get("start", 0)),
                          dur=sfx_dur, fade_in=1.2, fade_out=1.6)

        if review is not None:
            review_start = starts[-1]
            if review.get("chime", True):
                chime = tmp / "chime.wav"
                _make_tone(chime, 1568, 1.4, 0.16)
                add_track(chime, review_start + 0.25)
            if review.get("ticks", True):
                tick = tmp / "tick.wav"
                _make_tone(tick, 2093, 0.5, 0.05)
                lead = float(review.get("lead_in", 2.0))
                per = float(review.get("per_item", 3.0))
                for j in range(len(scenes)):
                    add_track(tick, review_start + lead + j * per)

        music = config.get("music", {})
        if music.get("enabled"):
            bgm = tmp / "bgm.wav"
            print("合成配乐…")
            synthesize_music(bgm, total + 2, bpm=float(music.get("bpm", 72)))
            add_track(bgm, 0.0, volume=float(music.get("volume", 0.32)),
                      dur=total, fade_in=2.0, fade_out=5.0)

        if not tracks:
            shutil.copy(silent, output)
            print(f"完成（无音频）: {output}")
            return output

        inputs = ["-i", str(silent)]
        filters, labels = [], []
        for i, (path, delay, volume, start, dur, fade_in, fade_out) in enumerate(tracks, 1):
            if start or dur:
                inputs += ["-ss", str(start)]
                if dur:
                    inputs += ["-t", str(dur)]
            inputs += ["-i", str(path)]
            chain = []
            if fade_in:
                chain.append(f"afade=t=in:d={fade_in}")
            if fade_out and dur:
                chain.append(f"afade=t=out:st={max(dur - fade_out, 0.1):.2f}:d={fade_out}")
            chain.append(f"volume={volume}")
            chain.append(f"adelay={int(delay * 1000)}:all=1")
            filters.append(f"[{i}:a]" + ",".join(chain) + f"[a{i}]")
            labels.append(f"[a{i}]")
        filters.append("".join(labels)
                       + f"amix=inputs={len(labels)}:normalize=0,alimiter=limit=0.95[aout]")
        cmd = ["ffmpeg", "-y", "-v", "error"] + inputs + [
            "-filter_complex", ";".join(filters),
            "-map", "0:v", "-map", "[aout]",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "160k",
            "-t", f"{total:.2f}", "-movflags", "+faststart", str(output)]
        subprocess.run(cmd, check=True)

    print(f"完成: {output}")
    return output
