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


def generate_pie_chart(category_totals: dict[str, float], period_label: str, title_prefix: str = "Расходы") -> io.BytesIO:
    labels = list(category_totals.keys())
    values = list(category_totals.values())
    colors = [CATEGORY_COLORS.get(cat, "#B0B0B0") for cat in labels]

    fig, ax = plt.subplots(figsize=(8, 6))
    wedges, texts, autotexts = ax.pie(
        values,
        labels=labels,
        autopct="%1.1f%%",
        colors=colors,
        startangle=140,
        textprops={"fontsize": 11},
    )
    for autotext in autotexts:
        autotext.set_fontsize(10)
        autotext.set_fontweight("bold")

    total = sum(values)
    ax.set_title(f"{title_prefix} за {period_label}\nВсего: {total:,.0f}", fontsize=14, fontweight="bold")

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
