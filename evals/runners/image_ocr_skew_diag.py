"""F8 diagnosis for image_ocr_cer_eval: one distortion at a time (rotation, noise, brightness) on the same 4 lines.

Result 2026-11-28: rotate 2/4 deg CER 0, rotate 7 deg 0.72, rotate -7 deg 1.0 (empty); noise up to 1 % <= 0.039; brightness 0.75/1.2 CER 0."""
import io, random, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]  # repository root
sys.path.insert(0, str(ROOT / "services/api/src"))
sys.path.insert(0, str(ROOT / "evals/runners"))
from PIL import Image, ImageDraw, ImageEnhance, ImageFont
from image_ocr_cer_eval import LINES, levenshtein, norm
from campus247.application.input_media.image_ocr import ImageOcrService, WslTesseractEngine

ws = Path("C:/Users/Duong Vinh/Vinh")
temp = ws / ".pytest-tmp" / "image-ocr-diag"; temp.mkdir(parents=True, exist_ok=True)
svc = ImageOcrService(WslTesseractEngine(ws, ws / ".tooling/learning-ocr-native-20261117-01"), temp_root=temp, daily_limit=10000)
lines = LINES[:4]
gold = norm(" ".join(lines))

def base():
    font = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", 34)
    im = Image.new("L", (1300, 80 + 64 * len(lines)), 255); d = ImageDraw.Draw(im)
    for i, l in enumerate(lines): d.text((40, 40 + i * 64), l, fill=0, font=font)
    return im

def noise(im, frac, rng):
    px = im.load()
    for _ in range(int(im.size[0] * im.size[1] * frac)):
        px[rng.randrange(im.size[0]), rng.randrange(im.size[1])] = rng.choice([0, 255, 128])
    return im

def run(name, im):
    b = io.BytesIO(); im.save(b, format="PNG")
    r = svc.ocr("diag", b.getvalue()); t = norm(r["text"])
    print(f"{name:28s} cer={levenshtein(t, gold)/len(gold):.3f} size={im.size} conf={r.get('mean_confidence')}", flush=True)

rng = random.Random(1)
for a in (2, 4, 7, -7):
    run(f"rotate {a}", base().rotate(a, expand=True, fillcolor=255, resample=Image.BICUBIC))
for f in (0.002, 0.005, 0.01):
    run(f"noise {f}", noise(base(), f, rng))
for k in (0.75, 1.2):
    run(f"brightness {k}", ImageEnhance.Brightness(base()).enhance(k))
run("rotate 4 + noise .01", noise(base().rotate(4, expand=True, fillcolor=255, resample=Image.BICUBIC), 0.01, rng))
