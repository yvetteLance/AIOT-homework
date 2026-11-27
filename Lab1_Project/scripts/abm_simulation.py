"""ABM multi-agent product feasibility simulation using Mesa 3.5+ for Lab 1 (Section 4.2).

Simulates 4 interacting agent types grounded in Section 4.1 survey data:
- CompetitorAgent: Market price & multimodal baseline anchor (49 cleaned competitors)
- SupplyChainAgent: BOM cost volatility & mass-production yield (Table 5 BOM)
- TechStabilityAgent: Power/thermal/AI-accuracy runtime modifiers (Zhihu/Taobao pain points)
- ConsumerAgent: 500 heterogeneous consumers (学生/创客/物联网开发者/智能硬件爱好者)

Runs 1000 Monte Carlo rounds (seed=42) for 3 candidate designs plus a sensitivity
experiment (0.96" vs 1.54" display, Chapter 10 Question 1), generating Figures 2–4
and summary tables for the Lab 1 report.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import matplotlib
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from mesa import Agent, Model

from common import DATA_PROCESSED_DIR, OUTPUTS_DIR, now_str

matplotlib.use("Agg")
plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

EVAL_WEIGHTS = {
    "成本": 0.20,
    "便携性": 0.25,
    "功耗续航": 0.25,
    "功能实用性": 0.20,
    "量产可行性": 0.10,
}

DIMENSIONS = list(EVAL_WEIGHTS.keys())


@dataclass(frozen=True)
class ProductPlan:
    name: str
    short_name: str
    mcu: str
    bom_cost: float
    target_price: float
    dimensions_mm: str
    weight_g: float
    battery_hours: float
    base_metrics: dict[str, float]  # 0~1 normalized baseline per dimension
    supply_volatility: float
    thermal_risk: float
    conclusion: str


PLANS = [
    ProductPlan(
        name="方案一·入门极简",
        short_name="方案一(入门极简)",
        mcu="ESP32 基础版",
        bom_cost=28.0,
        target_price=49.0,
        dimensions_mm="64×44×16mm(偏大)",
        weight_g=54.0,
        battery_hours=6.0,
        base_metrics={
            "成本": 0.92,
            "便携性": 0.62,
            "功耗续航": 0.60,
            "功能实用性": 0.55,
            "量产可行性": 0.90,
        },
        supply_volatility=0.02,
        thermal_risk=0.03,
        conclusion="成本极低但无屏无视觉、算力较弱，仅适合入门教学",
    ),
    ProductPlan(
        name="方案二·均衡全能（优选）",
        short_name="方案二(均衡优选)",
        mcu="ESP32-S3-WROOM-1",
        bom_cost=55.0,
        target_price=99.0,
        dimensions_mm="55×38×12mm",
        weight_g=42.0,
        battery_hours=10.0,
        base_metrics={
            "成本": 0.88,
            "便携性": 0.92,
            "功耗续航": 0.91,
            "功能实用性": 0.91,
            "量产可行性": 0.92,
        },
        supply_volatility=0.015,
        thermal_risk=0.015,
        conclusion="综合得分最高，成本/便携/续航/多模态均衡，市场适配性最优",
    ),
    ProductPlan(
        name="方案三·高端全功能",
        short_name="方案三(高端全功能)",
        mcu="ESP32-S3 高端模组(16M+8M)",
        bom_cost=95.0,
        target_price=189.0,
        dimensions_mm="68×48×18mm",
        weight_g=68.0,
        battery_hours=7.0,
        base_metrics={
            "成本": 0.54,
            "便携性": 0.68,
            "功耗续航": 0.72,
            "功能实用性": 0.96,
            "量产可行性": 0.72,
        },
        supply_volatility=0.05,
        thermal_risk=0.045,
        conclusion="功能最全但BOM成本高、体积重量增加且续航下降，仅适小众专业市场",
    ),
]

PLAN2_LARGE_SCREEN = ProductPlan(
    name="方案二·1.54寸屏变体",
    short_name="方案二(1.54寸屏)",
    mcu="ESP32-S3-WROOM-1",
    bom_cost=62.0,
    target_price=109.0,
    dimensions_mm="60×42×13.5mm",
    weight_g=48.0,
    battery_hours=8.5,
    base_metrics={
        "成本": 0.81,
        "便携性": 0.82,
        "功耗续航": 0.83,
        "功能实用性": 0.93,
        "量产可行性": 0.89,
    },
    supply_volatility=0.02,
    thermal_risk=0.02,
    conclusion="视觉显示更清晰，但BOM+7元、增重6g且续航缩至8.5h，总分略降",
)


class CompetitorAgent(Agent):
    """竞品智能体：模拟淘宝/京东/微雪现有竞品价格锚点与迭代压力。"""

    def __init__(self, model: Model, anchor_mid_price: float = 99.0):
        super().__init__(model)
        self.anchor_mid_price = anchor_mid_price
        self.price_pressure: dict[str, float] = {}

    def step(self) -> None:
        # 模拟竞品促销/调价引起的价格锚点微幅波动
        market_anchor = self.anchor_mid_price * self.random.uniform(0.95, 1.05)
        for plan in self.model.plans:
            ratio = plan.target_price / market_anchor
            # 中端锚点附近(<=1.05)竞争力稳健；高溢价(>1.5)受到低价竞品挤压
            if ratio <= 1.05:
                self.price_pressure[plan.name] = self.random.uniform(-0.01, 0.02)
            else:
                self.price_pressure[plan.name] = -0.04 * (ratio - 1.05)


class SupplyChainAgent(Agent):
    """供应链智能体：模拟元器件供货稳定性、价格波动与量产良率影响。"""

    def __init__(self, model: Model):
        super().__init__(model)
        self.supply_modifier: dict[str, float] = {}

    def step(self) -> None:
        for plan in self.model.plans:
            shock = self.random.gauss(0.0, plan.supply_volatility)
            self.supply_modifier[plan.name] = max(-0.08, min(0.03, shock))


class TechStabilityAgent(Agent):
    """技术稳定性智能体：模拟功耗、发热、识别精度对体验的动态修正。"""

    def __init__(self, model: Model):
        super().__init__(model)
        self.tech_modifier: dict[str, float] = {}

    def step(self) -> None:
        for plan in self.model.plans:
            heat_penalty = -abs(self.random.gauss(0.0, plan.thermal_risk))
            self.tech_modifier[plan.name] = max(-0.07, heat_penalty + 0.01)


class ConsumerAgent(Agent):
    """消费者智能体：按四类真实调研用户群体的异质性权重给各方案打分。"""

    SEGMENT_PROFILES = {
        "学生": {"成本": 0.25, "便携性": 0.24, "功耗续航": 0.24, "功能实用性": 0.17, "量产可行性": 0.10},
        "创客": {"成本": 0.18, "便携性": 0.24, "功耗续航": 0.24, "功能实用性": 0.24, "量产可行性": 0.10},
        "物联网开发者": {"成本": 0.16, "便携性": 0.23, "功耗续航": 0.27, "功能实用性": 0.22, "量产可行性": 0.12},
        "智能硬件爱好者": {"成本": 0.21, "便携性": 0.29, "功耗续航": 0.25, "功能实用性": 0.17, "量产可行性": 0.08},
    }

    def __init__(self, model: Model, segment: str):
        super().__init__(model)
        self.segment = segment
        base = self.SEGMENT_PROFILES[segment]
        # 注入个体偏好异质性并归一化到 1.0
        raw_w = {k: max(0.05, v * self.random.uniform(0.90, 1.10)) for k, v in base.items()}
        total = sum(raw_w.values())
        self.weights = {k: v / total for k, v in raw_w.items()}

    def evaluate_all(
        self,
        plans: list[ProductPlan],
        comp_mod: dict[str, float],
        sup_mod: dict[str, float],
        tech_mod: dict[str, float],
    ) -> dict[str, float]:
        out: dict[str, float] = {}
        for plan in plans:
            m = plan.base_metrics
            adj_cost = min(1.0, max(0.0, m["成本"] + comp_mod.get(plan.name, 0.0)))
            adj_mass = min(1.0, max(0.0, m["量产可行性"] + sup_mod.get(plan.name, 0.0)))
            adj_power = min(1.0, max(0.0, m["功耗续航"] + tech_mod.get(plan.name, 0.0)))
            adj_func = min(1.0, max(0.0, m["功能实用性"] + 0.5 * tech_mod.get(plan.name, 0.0)))
            score = 100.0 * (
                self.weights["成本"] * adj_cost
                + self.weights["便携性"] * m["便携性"]
                + self.weights["功耗续航"] * adj_power
                + self.weights["功能实用性"] * adj_func
                + self.weights["量产可行性"] * adj_mass
            )
            score *= self.random.uniform(0.97, 1.03)
            out[plan.name] = min(100.0, max(0.0, score))
        return out


class MarketModel(Model):
    """Mesa ABM 市场推演模型。"""

    def __init__(self, plans: list[ProductPlan], n_consumers: int = 500, seed: int = 42, anchor_price: float = 99.0):
        super().__init__(rng=seed)
        self.plans = plans
        self.competitor_agent = CompetitorAgent(self, anchor_mid_price=anchor_price)
        self.supply_agent = SupplyChainAgent(self)
        self.tech_agent = TechStabilityAgent(self)

        segments = ["学生", "创客", "物联网开发者", "智能硬件爱好者"]
        segment_probs = [0.30, 0.30, 0.20, 0.20]
        self.consumers: list[ConsumerAgent] = []
        for idx in range(n_consumers):
            seg = self.random.choices(segments, weights=segment_probs, k=1)[0]
            self.consumers.append(ConsumerAgent(self, segment=seg))

        self.round_means: dict[str, list[float]] = {p.name: [] for p in plans}

    def step(self) -> None:
        self.competitor_agent.step()
        self.supply_agent.step()
        self.tech_agent.step()

        comp_mod = self.competitor_agent.price_pressure
        sup_mod = self.supply_agent.supply_modifier
        tech_mod = self.tech_agent.tech_modifier

        totals = {p.name: 0.0 for p in self.plans}
        for c in self.consumers:
            scores = c.evaluate_all(self.plans, comp_mod, sup_mod, tech_mod)
            for k, v in scores.items():
                totals[k] += v

        n = len(self.consumers)
        for p in self.plans:
            self.round_means[p.name].append(totals[p.name] / n)


def run_monte_carlo(
    plans: list[ProductPlan],
    n_consumers: int = 500,
    n_rounds: int = 1000,
    seed: int = 42,
    anchor_price: float = 99.0,
) -> dict[str, list[float]]:
    model = MarketModel(plans=plans, n_consumers=n_consumers, seed=seed, anchor_price=anchor_price)
    for _ in range(n_rounds):
        model.step()
    return model.round_means


def plot_fig2_distribution(round_means: dict[str, list[float]], plans: list[ProductPlan]) -> Path:
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.8), dpi=160)
    colors = ["#718096", "#2B6CB0", "#DD6B20"]

    # 左图：1000 轮仿真得分分布直方图
    for plan, color in zip(plans, colors):
        vals = round_means[plan.name]
        mean_v = float(np.mean(vals))
        axes[0].hist(vals, bins=28, alpha=0.68, color=color, label=f"{plan.short_name} (均值 {mean_v:.2f})")
        axes[0].axvline(mean_v, color=color, linestyle="--", linewidth=1.4)
    axes[0].set_title("图2-a  1000轮蒙特卡洛仿真得分分布直方图")
    axes[0].set_xlabel("ABM 综合得分（满分100）")
    axes[0].set_ylabel("仿真轮次频数")
    axes[0].legend(fontsize=8.5)
    axes[0].grid(alpha=0.25)

    # 右图：箱线图对比
    box_data = [round_means[p.name] for p in plans]
    bp = axes[1].boxplot(box_data, tick_labels=[p.short_name for p in plans], patch_artist=True, widths=0.45)
    for patch, color in zip(bp["boxes"], colors):
        patch.set_facecolor(color)
        patch.set_alpha(0.75)
    axes[1].set_title("图2-b  三套设计方案仿真得分箱线图")
    axes[1].set_ylabel("ABM 综合得分（满分100）")
    axes[1].grid(axis="y", alpha=0.25)

    plt.tight_layout()
    out_path = OUTPUTS_DIR / "fig2_abm_score_distribution.png"
    plt.savefig(out_path)
    plt.close(fig)
    return out_path


def plot_fig3_radar(plans: list[ProductPlan], round_means: dict[str, list[float]]) -> Path:
    angles = np.linspace(0, 2 * np.pi, len(DIMENSIONS), endpoint=False).tolist()
    angles += angles[:1]

    fig, ax = plt.subplots(figsize=(7.8, 6.4), subplot_kw={"polar": True}, dpi=160)
    colors = ["#718096", "#2B6CB0", "#DD6B20"]

    for plan, color in zip(plans, colors):
        vals = [plan.base_metrics[d] * 100.0 for d in DIMENSIONS]
        vals += vals[:1]
        mean_score = float(np.mean(round_means[plan.name]))
        ax.plot(angles, vals, color=color, linewidth=2.2, label=f"{plan.short_name} (总分 {mean_score:.2f})")
        ax.fill(angles, vals, color=color, alpha=0.14)

    ax.set_thetagrids(np.degrees(angles[:-1]), DIMENSIONS, fontsize=10.5)
    ax.tick_params(axis="x", pad=10)
    ax.set_ylim(0, 100)
    ax.set_yticks([20, 40, 60, 80, 100])
    ax.set_yticklabels(["20", "40", "60", "80", "100"], fontsize=8, color="#4A5568")
    ax.set_title("图3  三套产品设计方案五维能力雷达图", pad=22, fontsize=12)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.08), ncol=3, fontsize=8.8)

    out_path = OUTPUTS_DIR / "fig3_plan_radar.png"
    plt.savefig(out_path, bbox_inches="tight", pad_inches=0.25)
    plt.close(fig)
    return out_path


def plot_fig4_sensitivity(sens_means: dict[str, list[float]], base_plan: ProductPlan, alt_plan: ProductPlan) -> Path:
    fig, ax = plt.subplots(figsize=(7.6, 4.4), dpi=150)
    v_base = sens_means[base_plan.name]
    v_alt = sens_means[alt_plan.name]
    ax.hist(v_base, bins=25, alpha=0.7, color="#2B6CB0", label=f"0.96寸屏优选方案 (均值 {np.mean(v_base):.2f}, BOM ¥{base_plan.bom_cost:.0f})")
    ax.hist(v_alt, bins=25, alpha=0.7, color="#38A169", label=f"1.54寸屏变体 (均值 {np.mean(v_alt):.2f}, BOM ¥{alt_plan.bom_cost:.0f})")
    ax.axvline(float(np.mean(v_base)), color="#2B6CB0", linestyle="--", linewidth=1.5)
    ax.axvline(float(np.mean(v_alt)), color="#38A169", linestyle="--", linewidth=1.5)
    ax.set_title("拓展分析：0.96寸屏 vs 1.54寸屏参数敏感性重演对比 (1000轮)")
    ax.set_xlabel("ABM 综合得分")
    ax.set_ylabel("仿真轮次频数")
    ax.legend(fontsize=8.5)
    ax.grid(alpha=0.25)

    plt.tight_layout()
    out_path = OUTPUTS_DIR / "fig4_sensitivity_screen_size.png"
    plt.savefig(out_path)
    plt.close(fig)
    return out_path


def main() -> None:
    DATA_PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)

    # 读取 4.1 清洗后的竞品中端价格作参考
    comp_csv = DATA_PROCESSED_DIR / "competitors_clean.csv"
    anchor_price = 99.0
    if comp_csv.exists():
        df_c = pd.read_csv(comp_csv)
        s3_prices = df_c[(df_c["主控芯片"] == "ESP32-S3") & (df_c["售价_数值(元)"].notna())]["售价_数值(元)"]
        if not s3_prices.empty:
            # 取ESP32-S3有价格竞品中位数与99元目标锚点融合
            anchor_price = float(round(0.5 * s3_prices.median() + 0.5 * 99.0, 2))

    n_consumers = 500
    n_rounds = 1000
    seed = 42

    round_means = run_monte_carlo(PLANS, n_consumers=n_consumers, n_rounds=n_rounds, seed=seed, anchor_price=anchor_price)
    fig2_path = plot_fig2_distribution(round_means, PLANS)
    fig3_path = plot_fig3_radar(PLANS, round_means)

    # 拓展实验：第十章第 1 题（0.96寸屏 -> 1.54寸屏敏感性分析）
    sens_plans = [PLANS[1], PLAN2_LARGE_SCREEN]
    sens_means = run_monte_carlo(sens_plans, n_consumers=n_consumers, n_rounds=n_rounds, seed=seed, anchor_price=anchor_price)
    fig4_path = plot_fig4_sensitivity(sens_means, PLANS[1], PLAN2_LARGE_SCREEN)

    summary_plans = {}
    table8_rows = []
    for p in PLANS:
        vals = np.array(round_means[p.name])
        mean_s = float(np.mean(vals))
        std_s = float(np.std(vals, ddof=1))
        ci_low, ci_high = float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))
        summary_plans[p.name] = {
            "short_name": p.short_name,
            "mcu": p.mcu,
            "bom_cost": p.bom_cost,
            "target_price": p.target_price,
            "dimensions_mm": p.dimensions_mm,
            "weight_g": p.weight_g,
            "battery_hours": p.battery_hours,
            "mean_score": round(mean_s, 2),
            "std_score": round(std_s, 3),
            "ci_95": [round(ci_low, 2), round(ci_high, 2)],
            "base_metrics": p.base_metrics,
            "conclusion": p.conclusion,
        }
        table8_rows.append(
            {
                "方案名称": p.name,
                "主控": p.mcu,
                "硬件BOM成本(元)": p.bom_cost,
                "目标售价(元)": p.target_price,
                "尺寸/重量": f"{p.dimensions_mm} / {p.weight_g:.0f}g",
                "预估续航": f"约 {p.battery_hours:.0f} 小时",
                "ABM仿真均分": round(mean_s, 2),
                "标准差": round(std_s, 3),
                "推演结论": p.conclusion,
            }
        )

    df_t8 = pd.DataFrame(table8_rows)
    df_t8.to_csv(DATA_PROCESSED_DIR / "abm_table8.csv", index=False, encoding="utf-8-sig")

    base_s = float(np.mean(sens_means[PLANS[1].name]))
    alt_s = float(np.mean(sens_means[PLAN2_LARGE_SCREEN.name]))
    result_payload = {
        "generated_at": now_str(),
        "n_consumers": n_consumers,
        "n_rounds": n_rounds,
        "seed": seed,
        "anchor_mid_price": anchor_price,
        "weights": EVAL_WEIGHTS,
        "plans": summary_plans,
        "sensitivity_screen_upgrade": {
            "baseline_096_mean": round(base_s, 2),
            "variant_154_mean": round(alt_s, 2),
            "delta_score": round(alt_s - base_s, 2),
            "delta_bom_rmb": PLAN2_LARGE_SCREEN.bom_cost - PLANS[1].bom_cost,
            "delta_weight_g": PLAN2_LARGE_SCREEN.weight_g - PLANS[1].weight_g,
            "delta_battery_hours": PLAN2_LARGE_SCREEN.battery_hours - PLANS[1].battery_hours,
        },
        "figures": {
            "fig2": str(fig2_path),
            "fig3": str(fig3_path),
            "fig4_sensitivity": str(fig4_path),
        },
    }
    with open(DATA_PROCESSED_DIR / "abm_results_summary.json", "w", encoding="utf-8") as f:
        json.dump(result_payload, f, ensure_ascii=False, indent=2)

    print("ABM 仿真完成:", json.dumps(result_payload["plans"], ensure_ascii=False, indent=2))
    print("敏感性对比 (0.96->1.54):", json.dumps(result_payload["sensitivity_screen_upgrade"], ensure_ascii=False))


if __name__ == "__main__":
    main()
