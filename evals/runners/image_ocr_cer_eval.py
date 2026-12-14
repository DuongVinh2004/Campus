"""F8 acceptance §3.1: CER of the real image OCR (pinned Tesseract in WSL + bubblewrap) on 120 rendered images.

Three groups of 40: clean; skewed +-7 degrees with noise and brightness shift; perspective (reported only).
Gold is the rendered text (known by construction). Images are drawn with Pillow (the design names Playwright;
Pillow renders the same known text without a browser). Distortions use a fixed seed. CER = Levenshtein distance /
gold length on whitespace-normalised text, case and diacritics kept.

    python -B evals/runners/image_ocr_cer_eval.py --workspace <repo holding .tooling> --out evals/results/image-ocr-cer-20261128
"""
from __future__ import annotations

import argparse
import io
import json
import random
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "services/api/src"))
SEED = 20261128
LINES = [
    "Thông báo về việc nộp học phí học kỳ 2 năm học 2026-2027",
    "Sinh viên hoàn thành nộp học phí trước ngày 15 tháng 01 năm 2027",
    "Phòng Đào tạo tiếp nhận hồ sơ phúc khảo tại phòng 102 nhà A1",
    "Thời gian làm việc: sáng từ 7 giờ 30 đến 11 giờ 30",
    "Sinh viên mang theo thẻ sinh viên và căn cước công dân",
    "Học phần Cơ học kết cấu được mở thêm lớp vào thứ Bảy",
    "Đơn xin nghỉ học tạm thời nộp tại Phòng Công tác sinh viên",
    "Điểm rèn luyện được công bố trên cổng thông tin đào tạo",
    "Mã học phần: CS2045 - Số tín chỉ: 3 - Phòng: H2.305",
    "Lịch thi kết thúc học phần dự kiến bắt đầu từ ngày 05/01",
    "Sinh viên vắng thi không có lý do sẽ nhận điểm không",
    "Hạn đăng ký học phần trực tuyến kéo dài đến hết ngày 20/12",
    "Kết quả xét học bổng khuyến khích học tập học kỳ 1",
    "Liên hệ Văn phòng Khoa qua số điện thoại 024 3869 1234",
    "Thư viện mở cửa phục vụ từ thứ Hai đến thứ Sáu hằng tuần",
    "STT | Họ và tên | Lớp | Điểm",
    "1 | Nguyễn Văn An | 67XD1 | 8,5",
    "2 | Trần Thị Bình | 67CS2 | 7,0",
]


def levenshtein(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def norm(text: str) -> str:
    return " ".join(text.split())


def render(lines: list[str], group: str, rng: random.Random) -> bytes:
    from PIL import Image, ImageDraw, ImageEnhance, ImageFont
    font = ImageFont.truetype(rng.choice(["C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/times.ttf", "C:/Windows/Fonts/tahoma.ttf"]), rng.choice([30, 34, 38]))
    width, height = 1300, 80 + 64 * len(lines)
    image = Image.new("L", (width, height), 255)
    draw = ImageDraw.Draw(image)
    for i, line in enumerate(lines):
        draw.text((40, 40 + i * 64), line, fill=0, font=font)
    if group == "degraded":
        image = image.rotate(rng.uniform(-7, 7), expand=True, fillcolor=255, resample=Image.BICUBIC)
        image = ImageEnhance.Brightness(image).enhance(rng.uniform(0.75, 1.2))
        pixels = image.load()
        for _ in range(int(image.size[0] * image.size[1] * 0.01)):
            x, y = rng.randrange(image.size[0]), rng.randrange(image.size[1])
            pixels[x, y] = rng.choice([0, 255, 128])
    elif group == "perspective":
        w, h = image.size
        d = lambda: rng.uniform(0.02, 0.08)  # noqa: E731
        src = [(w * d(), h * d()), (w * (1 - d()), h * d()), (w * (1 - d()), h * (1 - d())), (w * d(), h * (1 - d()))]
        coeffs = perspective_coeffs([(0, 0), (w, 0), (w, h), (0, h)], src)
        image = image.transform((w, h), Image.PERSPECTIVE, coeffs, Image.BICUBIC, fillcolor=255)
    out = io.BytesIO()
    image.convert("L").save(out, format="PNG")
    return out.getvalue()


def perspective_coeffs(dst, src):
    import numpy as np
    rows = []
    for (x, y), (u, v) in zip(dst, src):
        rows.append([x, y, 1, 0, 0, 0, -u * x, -u * y])
        rows.append([0, 0, 0, x, y, 1, -v * x, -v * y])
    return list(np.linalg.solve(np.array(rows, float), np.array([c for p in src for c in p], float)))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--workspace", required=True, help="repository holding .tooling and the temp folder for the sandbox")
    parser.add_argument("--bundle", default=".tooling/learning-ocr-native-20261117-01")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    from campus247.application.input_media.image_ocr import ImageOcrService, WslTesseractEngine
    workspace = Path(args.workspace).resolve(strict=True)
    out = (ROOT / args.out).resolve()
    if ROOT not in out.parents:
        raise SystemExit("--out must stay inside the repository")
    out.mkdir(parents=True, exist_ok=True)
    temp = workspace / ".pytest-tmp" / "image-ocr-cer"
    temp.mkdir(parents=True, exist_ok=True)
    service = ImageOcrService(WslTesseractEngine(workspace, workspace / args.bundle), temp_root=temp, daily_limit=10_000)
    rng = random.Random(SEED)
    rows = []
    for group in ("clean", "degraded", "perspective"):
        for n in range(40):
            lines = rng.sample(LINES, rng.randint(3, 5))
            gold = norm(" ".join(lines))
            started = time.monotonic()
            result = service.ocr(f"cer-eval-{group}", render(lines, group, rng))
            got = norm(result["text"])
            rows.append({"id": f"{group}-{n + 1:02d}", "group": group, "gold": gold, "text": got, "cer": levenshtein(got, gold) / len(gold),
                         "confidence": result.get("mean_confidence"), "seconds": round(time.monotonic() - started, 2)})
            print(rows[-1]["id"], round(rows[-1]["cer"], 4), flush=True)
    leftover = sorted(str(p) for p in temp.rglob("*"))
    report = {"seed": SEED, "images": len(rows), "temp_left_over": leftover, "groups": {}}
    for group, limit in (("clean", 0.05), ("degraded", 0.12), ("perspective", None)):
        cers = [r["cer"] for r in rows if r["group"] == group]
        chars = sum(len(r["gold"]) for r in rows if r["group"] == group)
        edits = sum(r["cer"] * len(r["gold"]) for r in rows if r["group"] == group)
        report["groups"][group] = {"images": len(cers), "cer_pooled": round(edits / chars, 4), "cer_median": round(statistics.median(cers), 4),
                                   "cer_max": round(max(cers), 4), "threshold": limit,
                                   "passes": None if limit is None else edits / chars <= limit}
    (out / "cases.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    (out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
