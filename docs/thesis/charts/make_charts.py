"""Charts for the thesis. Every number here is read from a result file or copied from a cited report (see SOURCES)."""
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parents[1] / "figures"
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
    res = ROOT / "evals/results"
    plain = json.loads((res / "recall-holdout-plain-20261130.json").read_text(encoding="utf-8"))
    ctx = json.loads((res / "recall-holdout-ctx-20261130.json").read_text(encoding="utf-8"))
    labels = ["Đoạn đúng\ntrong top 5", "Đoạn đúng\ntrong top 12", "Câu trích gold\ntrong top 5", "Câu trích gold\ntrong top 12"]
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
    base = json.loads((ROOT / "evals/results/rag-gate/20261127-004107/report.json").read_text(encoding="utf-8"))["suites"]
    after = json.loads((ROOT / "evals/results/rag-gate/20261127-065114/report.json").read_text(encoding="utf-8"))["suites"]
    keys = [("core", "Lõi"), ("holdout", "Giữ lại"), ("multiturn", "Nhiều lượt"), ("conflict", "Xung đột"), ("realstyle", "Văn phong thật")]
    labels = [f"{name}\n(n = {after[k]['answerable']})" for k, name in keys]
    fig, ax = plt.subplots(figsize=(7.2, 3.6))
    bars(ax, labels, [[base[k]["helpful"] * 100 for k, _ in keys], [after[k]["helpful"] * 100 for k, _ in keys]],
         ["Trước sửa (27/11, 00:41)", "Sau sửa (27/11, 06:51)"], [GREY, BLUE], ylim=(0, 108))
    ax.set_ylabel("Câu trả lời hữu ích (%)")
    ax.legend(frameon=False, loc="upper center", ncol=2, bbox_to_anchor=(0.5, 1.12))
    fig.savefig(OUT / "chart-gate.png")
    plt.close(fig)


def tutor():
    # docs/05-ai/LECTURE_TUTOR_DESIGN_20261215.md §7, run evals/results/lecture-tutor-20261215/summary-20261215T202641.json
    labels = ["Trích dẫn đúng\ntrang gold", "Câu một trang\ntrả lời đúng", "Câu nhiều trang\ntrả lời đúng", "Từ chối đúng"]
    new = [97.9, 95.8, 100.0, 100.0]
    old = [50.0, 4.2, 0.0, 100.0]
    fig, ax = plt.subplots(figsize=(7.2, 3.6))
    bars(ax, labels, [old, new], ["Giải thích một trang (cũ)", "Trợ giảng trên cả bài (mới)"], [GREY, GREEN], ylim=(0, 112))
    ax.set_ylabel("Tỉ lệ (%)")
    ax.legend(frameon=False, loc="upper center", ncol=2, bbox_to_anchor=(0.5, 1.12))
    fig.savefig(OUT / "chart-tutor.png")
    plt.close(fig)


def load():
    # docs/LOAD_CAPACITY_PLAN_20261216.md (staging, fake provider): chat p95 at each milestone after the fixes
    labels = ["100 người\n4 vCPU", "1000 người\n8 vCPU", "1000 người\n16 vCPU", "2000 người\n16 vCPU"]
    p95 = [7.7, 6.2, 6.1, 8.6]
    p50 = [5.3, 4.65, 4.6, 5.6]
    fig, ax = plt.subplots(figsize=(7.2, 3.6))
    bars(ax, labels, [p50, p95], ["Trung vị (p50)", "Phân vị 95 (p95)"], [GREY, ORANGE], ylim=(0, 10.5))
    ax.set_ylabel("Thời gian một lượt chat (giây)")
    ax.legend(frameon=False, loc="upper center", ncol=2, bbox_to_anchor=(0.5, 1.12))
    fig.savefig(OUT / "chart-load.png")
    plt.close(fig)


if __name__ == "__main__":
    recall(); gate(); tutor(); load()
    print("charts written")
