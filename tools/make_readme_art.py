"""Images du README : bannière (docs/banner.png) et démo animée (docs/demo.gif).

Faites à partir des captures de docs/captures (prises dans Kodi avec des titres de test)
et du logo du skin. Usage : python3 tools/make_readme_art.py
"""
import os

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CAPS = os.path.join(ROOT, 'docs', 'captures')
FONTS = os.path.join(ROOT, 'skin.raketaflow', 'fonts')
BG = (8, 11, 22)
CYAN = (34, 211, 238)
TEXT = (245, 247, 250)
MUTED = (171, 176, 189)


def font(name, size):
    return ImageFont.truetype(os.path.join(FONTS, name), size)


def capture(name, width):
    image = Image.open(os.path.join(CAPS, name)).convert('RGB')
    return image.resize((width, width * 9 // 16), Image.LANCZOS)


def rounded(image, radius):
    mask = Image.new('L', image.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, image.size[0] - 1, image.size[1] - 1), radius, fill=255)
    out = image.convert('RGBA')
    out.putalpha(mask)
    return out


def card(name, width, angle):
    """Capture arrondie, fin liseré clair, ombre douce, légèrement penchée."""
    shot = rounded(capture(name, width), 18)
    border = Image.new('RGBA', (shot.size[0] + 4, shot.size[1] + 4), (0, 0, 0, 0))
    ImageDraw.Draw(border).rounded_rectangle((0, 0, border.size[0] - 1, border.size[1] - 1), 20,
                                             fill=(255, 255, 255, 60))
    border.alpha_composite(shot, (2, 2))
    pad = 60
    canvas = Image.new('RGBA', (border.size[0] + pad * 2, border.size[1] + pad * 2), (0, 0, 0, 0))
    shadow = Image.new('RGBA', canvas.size, (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle((pad + 10, pad + 24, pad + border.size[0] + 10,
                                              pad + border.size[1] + 24), 24, fill=(0, 0, 0, 170))
    canvas.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(22)))
    canvas.alpha_composite(border, (pad, pad))
    return canvas.rotate(angle, resample=Image.BICUBIC, expand=True)


def glow(size, centre, radius, colour, strength):
    layer = Image.new('RGBA', size, (0, 0, 0, 0))
    x, y = centre
    ImageDraw.Draw(layer).ellipse((x - radius, y - radius, x + radius, y + radius), fill=colour + (strength,))
    return layer.filter(ImageFilter.GaussianBlur(radius // 2))


def pill(image, xy, text, fnt):
    """Pastille translucide (dessinée à part puis fondue : ImageDraw remplace l'alpha)."""
    x, y = xy
    probe = ImageDraw.Draw(image)
    box = probe.textbbox((0, 0), text, font=fnt)
    w, h = box[2] - box[0], box[3] - box[1]
    layer = Image.new('RGBA', image.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    draw.rounded_rectangle((x, y, x + w + 36, y + h + 22), (h + 22) // 2, fill=(255, 255, 255, 22),
                           outline=(255, 255, 255, 70), width=2)
    image.alpha_composite(layer)
    probe.text((x + 18 - box[0], y + 11 - box[1]), text, font=fnt, fill=TEXT)
    return x + w + 36 + 14


def cactus(size):
    """Le cactus de l'icône, sans le nom ni le fond carré (bords fondus)."""
    icon = Image.open(os.path.join(ROOT, 'plugin.video.raketaflow', 'resources', 'icon.png')).convert('RGBA')
    w, h = icon.size
    art = icon.crop((int(w * 0.12), int(h * 0.02), int(w * 0.88), int(h * 0.74)))
    art = art.resize((size, size * art.size[1] // art.size[0]), Image.LANCZOS)
    mask = Image.new('L', art.size, 0)
    ImageDraw.Draw(mask).ellipse((art.size[0] * 0.08, art.size[1] * 0.04,
                                  art.size[0] * 0.92, art.size[1] * 0.98), fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(size // 12))
    alpha = Image.composite(art.getchannel('A'), Image.new('L', art.size, 0), mask)
    art.putalpha(alpha)
    return art


def banner():
    W, H = 1600, 760
    image = Image.new('RGBA', (W, H), BG + (255,))
    image.alpha_composite(glow((W, H), (300, 200), 360, CYAN, 55))
    image.alpha_composite(glow((W, H), (1250, 620), 420, (168, 85, 247), 60))
    image.alpha_composite(glow((W, H), (1450, 120), 260, (236, 72, 153), 40))

    # Captures, de l'arrière vers l'avant.
    for name, width, angle, xy in (('11-tv-direct.jpg', 560, 6, (1010, 20)),
                                   ('37-bande-annonce.jpg', 560, -5, (980, 380)),
                                   ('02-accueil.jpg', 700, -2, (740, 150))):
        image.alpha_composite(card(name, width, angle), xy)

    # Voile à gauche pour que le texte reste lisible.
    veil = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    vd = ImageDraw.Draw(veil)
    for x in range(0, 900):
        alpha = int(235 * max(0.0, min(1.0, (900 - x) / 360.0)))
        vd.line((x, 0, x, H), fill=BG + (alpha,))
    image.alpha_composite(veil)

    art = cactus(200)
    image.alpha_composite(art, (80, 40))
    word = Image.open(os.path.join(ROOT, 'skin.raketaflow', 'media', 'logo_text.png')).convert('RGBA')
    word = word.resize((560, 560 * word.size[1] // word.size[0]), Image.LANCZOS)
    image.alpha_composite(word, (92, 40 + art.size[1] + 10))

    draw = ImageDraw.Draw(image)
    title = font('Inter-Bold.ttf', 46)
    body = font('Inter-Regular.ttf', 30)
    small = font('Inter-SemiBold.ttf', 22)
    y = 430
    for line in ('Le streaming en un clic,', 'pensé pour la télécommande.'):
        draw.text((96, y), line, font=title, fill=TEXT)
        y += 58
    draw.text((96, y + 14), 'Films, séries, animés et TV en direct, sur Kodi.', font=body, fill=MUTED)
    x = 96
    for text in ('Kodi 21 Omega', 'Mi Box et Android TV', 'Français · English'):
        x = pill(image, (x, y + 76), text, small)
    return image.convert('RGB')


DEMO = ('01-demarrage.jpg', '02-accueil.jpg', '37-bande-annonce.jpg', '06-reprise.jpg',
        '08-episode-suivant.jpg', '09-passer-intro.jpg', '11-tv-direct.jpg', '17-qui-regarde.jpg')


def demo():
    frames = [capture(name, 800) for name in DEMO]
    # Palette commune : moins de scintillement et un fichier plus léger.
    strip = Image.new('RGB', (800, 450 * len(frames)))
    for i, frame in enumerate(frames):
        strip.paste(frame, (0, 450 * i))
    palette = strip.quantize(colors=255, method=Image.Quantize.MEDIANCUT)
    out = [f.quantize(palette=palette, dither=Image.Dither.NONE) for f in frames]
    path = os.path.join(ROOT, 'docs', 'demo.gif')
    out[0].save(path, save_all=True, append_images=out[1:], duration=2200, loop=0, optimize=True)
    return path


def main():
    path = os.path.join(ROOT, 'docs', 'banner.png')
    banner().save(path, optimize=True)
    print(path, os.path.getsize(path) // 1024, 'Ko')
    gif = demo()
    print(gif, os.path.getsize(gif) // 1024, 'Ko')


if __name__ == '__main__':
    main()
