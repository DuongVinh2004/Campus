"""Charts for the thesis. Every number here is read from a result file or copied from a cited report (see SOURCES)."""
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parents[1] / "figures"
NOTES = Path(__file__).resolve().parents[1] / "notes"
BLUE, ORANGE, GREY, GREEN = "#2F5F8F", "#D08A2E", "#9AA6B5", "#3F7F4F"
plt.rcParams.update({"font.family": "Times New Roman", "font.size": 12, "axes.spines.top": False,
                     "axes.spines.right": False, "axes.edgecolor": "#555555", "axes.labelcolor": "#222222",
                     "savefig.dpi": 220, "savefig.bbox": "tight"})


def bars(ax, labels, series, names, colors, fmt="{:.1f}", ylim=None):
    n = len(series)
    width = 0.8 / n
    for i, (vals, name, color) in enumerate(zip(series, names, colors)):
        xs = [x + (i - (n - 1) / 2) * width for x in range(len(labels))]
        rects = ax.bar(xs, vals, width * 0.92, label=name, color=color)
        for r, v in zip(rects, vals):
            ax.annotate(fmt.format(v).replace(".", ","), (r.get_x() + r.get_width() / 2, r.get_height()),
                        ha="center", va="bottom", fontsize=10, xytext=(0, 2), textcoords="offset points")
    ax.set_xticks(range(len(labels)), labels)
    if ylim:
        ax.set_ylim(*ylim)
    ax.yaxis.grid(True, color="#E3E6EA")
    ax.set_axisbelow(True)


def recall():
    runs = json.loads((NOTES / "recall-20261130.json").read_text(encoding="utf-8"))["runs"]
    plain, ctx = runs["recall-holdout-plain"], runs["recall-holdout-ctx"]
    labels = ["Đoạn đúng\ntrong top 5", "Đoạn đúng\ntrong top 12", "Câu trích chuẩn\ntrong top 5", "Câu trích chuẩn\ntrong top 12"]
    a = [plain["chunk"]["@5"], plain["chunk"]["@12"], plain["quote"]["@5"], plain["quote"]["@12"]]
    b = [ctx["chunk"]["@5"], ctx["chunk"]["@12"], ctx["quote"]["@5"], ctx["quote"]["@12"]]
    fig, ax = plt.subplots(figsize=(7.2, 3.6))
    bars(ax, labels, [[v * 100 for v in a], [v * 100 for v in b]], ["Không có câu ngữ cảnh", "Có câu ngữ cảnh"],
         [GREY, BLUE], ylim=(0, 108))
    ax.set_ylabel("Tỉ lệ câu hỏi (%)")
    ax.legend(frameon=False, loc="upper center", ncol=2, bbox_to_anchor=(0.5, 1.12))
    fig.savefig(OUT / "chart-recall.png")
    plt.close(fig)


def gate():
    runs = json.loads((NOTES / "rag-gate-20261127.json").read_text(encoding="utf-8"))["runs"]
    base, after = runs["20261127-004107"]["suites"], runs["20261127-065114"]["suites"]
    keys = [(k, k) for k in ("core", "holdout", "realstyle", "multiturn", "conflict")]
    labels = [f"{name}\n(n = {after[k]['answerable']})" for k, name in keys]
    fig, ax = plt.subplots(figsize=(7.2, 3.6))
    bars(ax, labels, [[base[k]["helpful"] * 100 for k, _ in keys], [after[k]["helpful"] * 100 for k, _ in keys]],
         ["Lần gốc", "Sau khi sửa"], [GREY, BLUE], ylim=(0, 108))
    ax.set_ylabel("Câu trả lời hữu ích (%)")
    ax.legend(frameon=False, loc="upper center", ncol=2, bbox_to_anchor=(0.5, 1.12))
    fig.savefig(OUT / "chart-gate.png")
    plt.close(fig)


def tutor():
    # docs/05-ai/LECTURE_TUTOR_DESIGN_20261215.md §9: deployed code on set 2, and the last sealed set (sealedb1-first-run.json)
    labels = ["Trích dẫn\nđúng trang", "Câu có đáp án\ntrả lời đúng", "Câu nhiều trang\ntrả lời đúng", "Từ chối đúng"]
    old = [82.3, 84.1, 62.5, 83.3]
    new = [98.1, 95.5, 87.5, 100.0]
    fig, ax = plt.subplots(figsize=(7.2, 3.6))
    bars(ax, labels, [old, new], ["Trước khi sửa", "Sau khi sửa, bộ niêm phong mới"], [GREY, GREEN], ylim=(0, 112))
    ax.set_ylabel("Tỉ lệ (%)")
    ax.legend(frameon=False, loc="upper center", ncol=2, bbox_to_anchor=(0.5, 1.12))
    fig.savefig(OUT / "chart-tutor.png")
    plt.close(fig)


def load():
    # 16/12: docs/LOAD_CAPACITY_PLAN_20261216.md; 23/12: notes/load-20261223.json. All with a fake model provider, 1,000 users
    runs = json.loads((NOTES / "load-20261223.json").read_text(encoding="utf-8"))["runs"]
    chat = [runs[k]["chat_turn"] for k in ("base1000", "distinct1000", "distinct16")]
    labels = ["8 vCPU\ncâu lặp lại\n(16/12)", "8 vCPU\ncâu lặp lại\n(23/12)", "8 vCPU\ncâu khác nhau\n(23/12)", "16 vCPU\ncâu khác nhau\n(23/12)"]
    fig, ax = plt.subplots(figsize=(7.2, 3.6))
    bars(ax, labels, [[4.65] + [c["p50_s"] for c in chat], [6.2] + [c["p95_s"] for c in chat]],
         ["Trung vị (p50)", "Phân vị 95 (p95)"], [GREY, ORANGE], ylim=(0, 40))
    ax.axhline(15, color="#A03030", linewidth=1, linestyle="--")
    ax.annotate("Ngưỡng p95 ≤ 15 s", (-0.45, 15), xytext=(0, 3), textcoords="offset points", fontsize=10, color="#A03030")
    ax.tick_params(axis="x", labelsize=10)
    ax.set_ylabel("Thời gian một lượt hỏi (giây)")
    ax.legend(frameon=False, loc="upper center", ncol=2, bbox_to_anchor=(0.5, 1.12))
    fig.savefig(OUT / "chart-load.png")
    plt.close(fig)


if __name__ == "__main__":
    recall(); gate(); tutor(); load()
    print("charts written")
