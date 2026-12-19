"""为印核 README 生成封面横幅（日/夜两版）、1 张主预览卡和 2 张截图拼图卡。

用法：在仓库根目录运行
    python3 docs/readme/make_art.py . --fonts <字体目录>
需要 Pillow。<字体目录> 里要有 MaShanZheng.ttf（马善政楷书）和 NotoSansSC-VF.ttf（思源黑体可变字重），
两者都是 SIL Open Font License 1.1，可从 github.com/googlefonts/mashanzheng 和 github.com/notofonts/noto-cjk 下载。
字体不放进仓库。

素材只用本仓库已跟踪的图片：
- evidence/*.png、evidence/motion/*.png：真实应用截图（隔离测试栈，1586×992）
- evidence/deploy/390-*.png：线上静态版的手机宽度截图
- frontend/public/assets/logo.png：应用图标
截图里的作品是 docs/fixtures 的程序合成测试卡，数据均为演示数据。配色取自 frontend/src/styles.css。
"""
import argparse
import os

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ap = argparse.ArgumentParser()
ap.add_argument('root')
ap.add_argument('--fonts', required=True, help='含 MaShanZheng.ttf 和 NotoSansSC-VF.ttf 的目录')
args = ap.parse_args()

ROOT = args.root
OUT = os.path.join(ROOT, 'docs', 'readme')
os.makedirs(OUT, exist_ok=True)
BRUSH = os.path.join(args.fonts, 'MaShanZheng.ttf')
SANS = os.path.join(args.fonts, 'NotoSansSC-VF.ttf')
EV = os.path.join(ROOT, 'evidence')


def brush(size):
    return ImageFont.truetype(BRUSH, size)


def sans(size, weight=400):
    f = ImageFont.truetype(SANS, size)
    f.set_variation_by_axes([weight])
    return f


# 取自 frontend/src/styles.css 的设计变量
GREEN_900 = (13, 59, 43)      # --green-900
GREEN_700 = (15, 116, 72)     # --green-700
GREEN_600 = (21, 138, 85)     # --green-600
GREEN_500 = (31, 157, 99)     # --green-500
MINT_50 = (243, 250, 246)     # --mint-50
MINT_100 = (230, 244, 236)    # --mint-100
MINT_200 = (205, 232, 218)    # --mint-200
INK = (29, 43, 37)            # --ink
INK_2 = (68, 84, 76)          # --ink-2
INK_3 = (111, 127, 119)       # --ink-3
AMBER_BG = (253, 236, 210)    # --amber-bg
AMBER_INK = (184, 101, 15)    # --amber-ink

JPG = dict(quality=85, optimize=True, progressive=True)


def gradient(size, c0, c1, horizontal=False):
    w, h = size
    base = Image.new('RGB', (1, 256) if not horizontal else (256, 1))
    for i in range(256):
        t = i / 255
        c = tuple(round(a + (b - a) * t) for a, b in zip(c0, c1))
        base.putpixel((0, i) if not horizontal else (i, 0), c)
    return base.resize((w, h), Image.BILINEAR).convert('RGBA')


def glow(card, center, radius, color, alpha):
    layer = Image.new('RGBA', card.size, color + (0,))   # 只模糊透明度，避免边缘发灰
    x, y = center
    ImageDraw.Draw(layer).ellipse((x - radius, y - radius, x + radius, y + radius), fill=color + (alpha,))
    layer = layer.filter(ImageFilter.GaussianBlur(radius * 0.45))
    card.alpha_composite(layer)


def spaced(draw, xy, text, font, fill, gap):
    x, y = xy
    for ch in text:
        draw.text((x, y), ch, font=font, fill=fill)
        x += draw.textlength(ch, font=font) + gap
    return x


def rounded(im, r):
    m = Image.new('L', im.size, 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, im.size[0] - 1, im.size[1] - 1), radius=r, fill=255)
    out = Image.new('RGBA', im.size)
    out.paste(im.convert('RGBA'), (0, 0), m)
    return out, m


def fit(im, w=None, h=None):
    """等比缩放，不变形。"""
    if w:
        return im.resize((w, round(im.size[1] * w / im.size[0])), Image.LANCZOS)
    return im.resize((round(im.size[0] * h / im.size[1]), h), Image.LANCZOS)


def place(card, im, xy, r=16, border=0, border_color=(24, 32, 28), shadow=(13, 59, 43, 70), outline=None):
    """把截图圆角、加阴影贴到卡片上，返回占用的外框 (x0, y0, x1, y1)。"""
    if border:
        frame = Image.new('RGB', (im.size[0] + border * 2, im.size[1] + border * 2), border_color)
        inner, m = rounded(im, r)
        frame.paste(inner, (border, border), m)
        im, r = frame, r + border
    img, m = rounded(im, r)
    pad = 44
    sh = Image.new('RGBA', (img.size[0] + pad * 2, img.size[1] + pad * 2), shadow[:3] + (0,))
    ImageDraw.Draw(sh).rounded_rectangle((pad, pad + 12, pad + img.size[0], pad + 12 + img.size[1]), radius=r, fill=shadow)
    sh = sh.filter(ImageFilter.GaussianBlur(16))
    card.alpha_composite(sh, (xy[0] - pad, xy[1] - pad))
    card.paste(img, xy, m)
    if outline:
        ImageDraw.Draw(card).rounded_rectangle((xy[0], xy[1], xy[0] + img.size[0] - 1, xy[1] + img.size[1] - 1),
                                               radius=r, outline=outline, width=1)
    return (xy[0], xy[1], xy[0] + img.size[0], xy[1] + img.size[1])


def shot(rel):
    return Image.open(os.path.join(ROOT, rel)).convert('RGB')


def check_inside(box, size, what):
    assert box[0] >= 0 and box[1] >= 0 and box[2] <= size[0] and box[3] <= size[1], f'{what} 出界: {box}'


def text_box(draw, xy, text, font):
    return draw.textbbox(xy, text, font=font)


def no_overlap(a, b, what):
    assert a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1], f'{what} 重叠: {a} {b}'


# ---------- 封面横幅 ----------
LOCATE = shot('evidence/02-locate-label.png')
CARD_CROP = LOCATE.crop((313, 317, 1076, 785))      # 定位屏里的测试卡和识别框
ZOOM_CROP = LOCATE.crop((1098, 298, 1534, 488))     # 局部放大 400%
ROWS_CROP = LOCATE.crop((1098, 505, 1534, 790))     # 已检出 / 识别文本 / 位置 / 置信度 / 隐式标识
LOGO = Image.open(os.path.join(ROOT, 'frontend/public/assets/logo.png')).convert('RGBA')

BW, BH = 1252, 370


def banner(dst, night):
    if night:
        card = gradient((BW, BH), (12, 52, 38), (8, 36, 27), horizontal=True)
        glow(card, (960, 180), 260, (31, 157, 99), 70)
        title_c, sub_c, note_c, small_c = MINT_100, (214, 238, 225), (150, 200, 176), (128, 178, 154)
        edge = (60, 110, 88)
        shadow = (0, 0, 0, 120)
    else:
        card = gradient((BW, BH), (244, 251, 247), (221, 240, 230), horizontal=True)
        glow(card, (980, 170), 240, (255, 255, 255), 120)
        title_c, sub_c, note_c, small_c = GREEN_900, GREEN_700, INK_2, INK_3
        edge = None
        shadow = (13, 59, 43, 46)
    d = ImageDraw.Draw(card)
    x0 = 66
    tf = brush(150)
    d.text((x0, 18), '印核', font=tf, fill=title_c)
    tw = d.textlength('印核', font=tf)
    # 图标自带白底，放在白色圆角底板上，像应用图标
    lx, ly = int(x0 + tw + 18), 54
    d.rounded_rectangle((lx, ly, lx + 76, ly + 76), radius=18, fill=(255, 255, 255))
    card.alpha_composite(LOGO.resize((64, 64), Image.LANCZOS), (lx + 6, ly + 6))
    d = ImageDraw.Draw(card)
    right = spaced(d, (x0 + 4, 196), 'AIGC 作品标识和版权自查工具', sans(33, 500), sub_c, 4)
    right = max(right, spaced(d, (x0 + 4, 252), '显式标识 · 授权补标 · 隐式读回 · 来源登记', sans(22, 400), note_c, 3))
    small = 'SAIG 黑客松 · 赛题 #25　｜　界面为真实截图，样图为程序合成的测试卡'
    sb = text_box(d, (x0 + 4, 306), small, sans(16, 400))
    d.text((x0 + 4, 306), small, font=sans(16, 400), fill=small_c)
    text_right = max(right, sb[2])

    # 测试卡右下角的红色识别框要露出来：结果表压左上，放大框压左下
    a = place(card, fit(CARD_CROP, h=272), (786, 26), r=14, shadow=shadow, outline=edge)
    c = place(card, fit(ROWS_CROP, w=212), (700, 40), r=12, shadow=shadow, outline=edge)
    b = place(card, fit(ZOOM_CROP, w=232), (718, 222), r=12, shadow=shadow, outline=edge)
    for box, what in ((a, '测试卡'), (b, '放大'), (c, '结果')):
        check_inside(box, (BW, BH), what)
        assert box[0] > text_right + 12, f'{what} 压到文字: {box[0]} <= {text_right}'
    card.convert('RGB').save(os.path.join(OUT, dst), **JPG)


banner('banner-light.jpg', False)
banner('banner-dark.jpg', True)

# ---------- 主预览卡 ----------
CW, CH = 1600, 900


def card_base():
    card = gradient((CW, CH), (244, 250, 246), (226, 241, 233))
    glow(card, (1150, 420), 420, (255, 255, 255), 140)
    return card


def pill(d, x, y, text, font, fg, bg, padx=18, h=42):
    w = d.textlength(text, font=font)
    d.rounded_rectangle((x, y, x + w + padx * 2, y + h), radius=h // 2, fill=bg)
    bb = d.textbbox((0, 0), text, font=font)
    d.text((x + padx, y + (h - (bb[3] - bb[1])) / 2 - bb[1]), text, font=font, fill=fg)
    return x + w + padx * 2


card = card_base()
d = ImageDraw.Draw(card)
x = 72
pr = pill(d, x, 84, '#25', sans(26, 700), (255, 255, 255), GREEN_600)
d.text((pr + 16, 90), 'AIGC 作品标识和版权自查工具', font=sans(22, 500), fill=INK_3)
d.text((x - 4, 146), '标识自查', font=brush(104), fill=GREEN_900)
d.text((x, 290), '本机 OCR 找标识，写入后独立读回', font=sans(27, 600), fill=INK)
y = 356
left_right = 0
for b in ['PP-OCRv4 本机识别，定位到九宫格',
          'blind-20 机器预测 20/20，位置 10/10',
          'ExifTool 独立读回 7/7，原图哈希不变']:
    d.ellipse((x + 2, y + 13, x + 12, y + 23), fill=GREEN_600)
    d.text((x + 26, y), b, font=sans(22, 400), fill=INK_2)
    left_right = max(left_right, text_box(d, (x + 26, y), b, sans(22, 400))[2])
    y += 50
chip = 'SAIG · qwen4-max 第二意见（可选）'
cf = sans(19, 600)
cw = d.textlength(chip, font=cf)
d.rounded_rectangle((x, 540, x + cw + 52, 582), radius=21, fill=(231, 246, 236), outline=(160, 214, 178))
d.ellipse((x + 18, 556, x + 28, 566), fill=GREEN_500)
d.text((x + 38, 549), chip, font=cf, fill=GREEN_700)
left_right = max(left_right, x + cw + 52)
foot = '截图来自本仓库 evidence/ · 样图为程序合成的测试卡 · 数据均为模拟'
fb = text_box(d, (x, CH - 52), foot, sans(15, 400))
d.text((x, CH - 52), foot, font=sans(15, 400), fill=(120, 134, 126))

desk = place(card, fit(LOCATE, w=900), (650, 120), r=16)
phone = place(card, fit(shot('evidence/deploy/390-judge.png'), h=600), (566, 236), r=34, border=9)
check_inside(desk, (CW, CH), '桌面截图')
check_inside(phone, (CW, CH), '手机截图')
assert phone[0] > left_right + 20, f'手机截图压到左栏文字: {phone[0]} <= {left_right}'
no_overlap(fb, phone, '脚注与手机截图')
card.convert('RGB').save(os.path.join(OUT, 'preview-25.jpg'), **JPG)


# ---------- 截图拼图卡 ----------
def collage(dst, title, sub, big, small1, small2, foot):
    card = card_base()
    d = ImageDraw.Draw(card)
    x = 56
    pr = pill(d, x, 52, '#25', sans(24, 700), (255, 255, 255), GREEN_600, h=40)
    d.text((pr + 18, 44), title, font=sans(34, 700), fill=GREEN_900)
    tb = text_box(d, (pr + 18, 44), title, sans(34, 700))
    d.text((tb[2] + 20, 56), sub, font=sans(20, 400), fill=INK_3)
    cap = sans(20, 500)
    boxes = []
    (bp, bc), (s1p, s1c), (s2p, s2c) = big, small1, small2
    bb = place(card, fit(shot(bp), w=1000), (x, 150), r=16)
    d = ImageDraw.Draw(card)
    d.text((x + 4, bb[3] + 14), bc, font=cap, fill=INK_2)
    boxes += [bb, text_box(d, (x + 4, bb[3] + 14), bc, cap)]
    s1 = place(card, fit(shot(s1p), w=480), (1084, 150), r=14)
    d = ImageDraw.Draw(card)
    d.text((1088, s1[3] + 12), s1c, font=cap, fill=INK_2)
    boxes += [s1, text_box(d, (1088, s1[3] + 12), s1c, cap)]
    s2 = place(card, fit(shot(s2p), w=480), (1084, s1[3] + 62), r=14)
    d = ImageDraw.Draw(card)
    d.text((1088, s2[3] + 12), s2c, font=cap, fill=INK_2)
    boxes += [s2, text_box(d, (1088, s2[3] + 12), s2c, cap)]
    fb = text_box(d, (x + 4, CH - 40), foot, sans(15, 400))
    d.text((x + 4, CH - 40), foot, font=sans(15, 400), fill=(120, 134, 126))
    boxes.append(fb)
    for i, a in enumerate(boxes):
        check_inside(a, (CW, CH), f'{dst} 第 {i} 块')
        for bx in boxes[i + 1:]:
            no_overlap(a, bx, dst)
    card.convert('RGB').save(os.path.join(OUT, dst), **JPG)


collage('preview-25-judge.jpg', '批量检查与盲测评分', '检测 → 复核 → 封存 → 评分',
        ('evidence/judge-blind-score.png', '评委页：先封存机器预测和原图哈希，再打开答案评分，20/20'),
        ('evidence/01-batch-check.png', '批量检查：blind-20 检查完成 20/20'),
        ('evidence/motion/locate-scan.png', '定位复核：识别框、400% 放大、置信度'),
        '截图来自本仓库 evidence/ · 样图为程序合成的测试卡 · 数据均为模拟')

collage('preview-25-readback.jpg', '授权补标、隐式读回与来源登记', '原图只读，成果都是新副本',
        ('evidence/04-implicit-readback.png', '隐式标识读回：写入副本后由独立 ExifTool 进程读回，7/7 一致'),
        ('evidence/03-authorized-label.png', '授权补标：字高 5.8% ≥ 5%，对比度 11.08:1'),
        ('evidence/05-archive-export.png', '作品档案：导出登记表 CSV，可再导入'),
        '截图来自本仓库 evidence/ · 样图为程序合成的测试卡 · 数据均为模拟')

for f in sorted(os.listdir(OUT)):
    if f.endswith('.jpg'):
        print(f, Image.open(os.path.join(OUT, f)).size, os.path.getsize(os.path.join(OUT, f)) // 1024, 'KB')
