import io
from datetime import datetime

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker


CATEGORY_COLORS = {
    "Еда": "#FF6B6B",
    "Транспорт": "#4ECDC4",
    "Жилье": "#45B7D1",
    "Развлечения": "#96CEB4",
    "Шоппинг": "#FFEAA7",
    "Здоровье": "#DDA0DD",
    "Услуги": "#98D8C8",
    "Зарплата": "#7BC67E",
    "Прочее": "#B0B0B0",
}


def _format_short(value: float) -> str:
    """Format number compactly: 1234 -> '1 234', 1234567 -> '1.2M'."""
    if value >= 1_000_000:
        return f"{value / 1_000_000:.1f}M"
    if value >= 10_000:
        return f"{value:,.0f}".replace(",", " ")
    if value == int(value):
        return str(int(value))
    return f"{value:,.0f}".replace(",", " ")


def generate_pie_chart(
    category_totals: dict[str, float],
    period_label: str,
    title_prefix: str = "Расходы",
    currency: str = "RUB",
) -> io.BytesIO:
    sorted_items = sorted(category_totals.items(), key=lambda x: x[1], reverse=True)
    labels = [k for k, _ in sorted_items]
    values = [v for _, v in sorted_items]
    total = sum(values)
    colors = [CATEGORY_COLORS.get(cat, "#B0B0B0") for cat in labels]

    fig, ax = plt.subplots(figsize=(8, 6))
    wedges, texts, autotexts = ax.pie(
        values,
        labels=labels,
        autopct=lambda pct: f"{pct:.1f}%",
        colors=colors,
        startangle=140,
        pctdistance=0.75,
        labeldistance=1.12,
        textprops={"fontsize": 11},
    )
    for at in autotexts:
        at.set_fontsize(10)
        at.set_fontweight("bold")

    ax.set_title(
        f"{title_prefix} за {period_label}\nВсего: {_format_short(total)}",
        fontsize=14, fontweight="bold",
    )

    buf = io.BytesIO()
    fig.savefig(buf, format="png", bbox_inches="tight", dpi=120)
    plt.close(fig)
    buf.seek(0)
    return buf


def generate_comparison_chart(
    current_totals: dict[str, float],
    previous_totals: dict[str, float],
    current_label: str,
    previous_label: str,
    currency: str = "RUB",
) -> io.BytesIO:
    """Horizontal grouped bar chart comparing category spending across two periods."""
    all_cats = sorted(
        set(current_totals) | set(previous_totals),
        key=lambda c: current_totals.get(c, 0),
        reverse=True,
    )
    if not all_cats:
        all_cats = ["Нет данных"]

    cur_vals = [current_totals.get(c, 0) for c in all_cats]
    prev_vals = [previous_totals.get(c, 0) for c in all_cats]

    fig, ax = plt.subplots(figsize=(10, max(4, len(all_cats) * 0.7 + 1.5)))

    y = list(range(len(all_cats)))
    bar_h = 0.35
    bars_prev = ax.barh([i + bar_h / 2 for i in y], prev_vals, bar_h,
                        color="#B0B0B0", alpha=0.7, label=previous_label)
    bars_cur = ax.barh([i - bar_h / 2 for i in y], cur_vals, bar_h,
                       color="#4ECDC4", alpha=0.85, label=current_label)

    ax.set_yticks(y)
    ax.set_yticklabels(all_cats, fontsize=11)
    ax.invert_yaxis()
    ax.set_xlabel(currency, fontsize=11)
    ax.set_title("Сравнение расходов по категориям", fontsize=14, fontweight="bold")
    ax.legend(fontsize=10, loc="lower right")
    ax.grid(axis="x", alpha=0.3, linestyle="--")
    ax.xaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: _format_short(v)))

    # Value labels on bars
    for bar in bars_cur:
        w = bar.get_width()
        if w > 0:
            ax.text(w, bar.get_y() + bar.get_height() / 2,
                    f" {_format_short(w)}", va="center", fontsize=9)
    for bar in bars_prev:
        w = bar.get_width()
        if w > 0:
            ax.text(w, bar.get_y() + bar.get_height() / 2,
                    f" {_format_short(w)}", va="center", fontsize=9, color="#666")

    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png", bbox_inches="tight", dpi=120)
    plt.close(fig)
    buf.seek(0)
    return buf


def generate_trend_chart(
    days: list[str],        # sorted YYYY-MM-DD strings, 30 entries
    expenses: list[float],
    incomes: list[float],
    currency: str = "RUB",
) -> io.BytesIO:
    x = list(range(len(days)))
    # Format as DD.MM
    labels = [f"{d[8:10]}.{d[5:7]}" for d in days]

    fig, ax = plt.subplots(figsize=(12, 5))

    bar_w = 0.4
    ax.bar(
        [i - bar_w / 2 for i in x],
        expenses,
        width=bar_w,
        color="#FF6B6B",
        alpha=0.85,
        label="Расходы",
    )
    ax.bar(
        [i + bar_w / 2 for i in x],
        incomes,
        width=bar_w,
        color="#7BC67E",
        alpha=0.85,
        label="Доходы",
    )

    # Show label every 5 days + last day
    shown = set(range(0, len(days), 5)) | {len(days) - 1}
    ax.set_xticks(x)
    ax.set_xticklabels(
        [labels[i] if i in shown else "" for i in x],
        rotation=45,
        ha="right",
        fontsize=9,
    )

    ax.set_ylabel(currency, fontsize=11)
    ax.set_title("Расходы и доходы за 30 дней", fontsize=14, fontweight="bold")
    ax.legend(fontsize=11)
    ax.grid(axis="y", alpha=0.3, linestyle="--")
    ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: f"{v:,.0f}"))
    ax.set_xlim(-0.7, len(days) - 0.3)

    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png", bbox_inches="tight", dpi=120)
    plt.close(fig)
    buf.seek(0)
    return buf
