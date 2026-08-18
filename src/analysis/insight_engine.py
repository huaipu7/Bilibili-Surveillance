"""
AI营销洞察引擎 — 聚合多维数据 → LLM 分析 → 结构化 InsightReport
"""
import json
import datetime
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Optional

from openai import OpenAI

from config import BASE_DIR, AI, INSIGHT
from src.logger import setup_logger

logger = setup_logger("insight_engine")


@dataclass
class KeyFinding:
    severity: str
    category: str
    title: str
    detail: str


@dataclass
class OpportunitySignal:
    signal: str
    evidence: str
    suggested_action: str


@dataclass
class StrategicRecommendation:
    priority: str
    recommendation: str
    expected_impact: str


@dataclass
class InsightReport:
    generated_at: str
    data_window_days: int
    data_date_range: str

    overall_score: float = 0.0
    sentiment_score: float = 0.0
    engagement_score: float = 0.0
    content_diversity_score: float = 0.0
    creator_health_score: float = 0.0

    key_findings: list = field(default_factory=list)
    sentiment_trend: str = "stable"
    sentiment_avg: float = 0.0
    sentiment_positive_pct: float = 0.0
    sentiment_negative_pct: float = 0.0
    content_health: dict = field(default_factory=dict)
    opportunity_signals: list = field(default_factory=list)
    strategic_recommendations: list = field(default_factory=list)
    context_summary: dict = field(default_factory=dict)
    source: str = "llm"


class MarketingInsight:
    """营销洞察引擎 — 数据聚合 + LLM 分析 + 规则回退"""

    def __init__(self):
        self.insight_dir = Path(BASE_DIR) / INSIGHT["insight_data_dir"]
        self.insight_dir.mkdir(parents=True, exist_ok=True)

        self.llm_client = OpenAI(
            api_key=AI["llm_api_key"],
            base_url=AI["llm_base_url"],
        )
        self.llm_model = AI["llm_model"]
        self.window_days = INSIGHT["analysis_window_days"]

    # ── 数据聚合 ──

    def _aggregate_context_data(self, days: int = None) -> dict:
        """收集8个数据源的多维上下文数据（每个 try/except 独立容错）"""
        window = days if days is not None else self.window_days
        from src.dashboard.data_provider import (
            get_overview_stats, get_hot_videos, get_sentiment_overview,
            get_creator_matrix, get_category_distribution, get_view_trend,
            get_sentiment_trend, get_negative_comments,
        )

        context = {}

        try:
            context["overview"] = get_overview_stats()
        except Exception as e:
            logger.warning(f"获取概览数据失败: {e}")
            context["overview"] = {}

        try:
            hot = get_hot_videos(limit=10)
            context["hot_videos"] = [
                {"title": v["title"], "author": v["author"],
                 "views": v["view_count"], "engagement_rate": v["engagement_rate"],
                 "heat_index": v["heat_index"]}
                for v in hot
            ]
        except Exception as e:
            logger.warning(f"获取热门视频失败: {e}")
            context["hot_videos"] = []

        try:
            context["sentiment"] = get_sentiment_overview()
        except Exception as e:
            logger.warning(f"获取情感数据失败: {e}")
            context["sentiment"] = {}

        try:
            creators = get_creator_matrix()
            context["creators"] = {
                "total": len(creators),
                "top_creators": [
                    {"name": c["name"], "grade": c["grade"], "er": c["engagement_rate"]}
                    for c in creators[:5]
                ],
            }
        except Exception as e:
            logger.warning(f"获取创作者数据失败: {e}")
            context["creators"] = {}

        try:
            context["categories"] = get_category_distribution()
        except Exception as e:
            logger.warning(f"获取分类数据失败: {e}")
            context["categories"] = []

        try:
            trend = get_view_trend(days=window)
            if trend:
                total = sum(t["views"] for t in trend)
                has_data = any(t["views"] > 0 for t in trend)
                context["view_trend"] = {
                    "dates": [t["date"] for t in trend],
                    "total_views": total,
                    "avg_daily_views": round(total / len(trend)) if has_data else 0,
                    "daily_counts": [t["views"] for t in trend],
                }
            else:
                context["view_trend"] = {}
        except Exception as e:
            logger.warning(f"获取播放量趋势失败: {e}")
            context["view_trend"] = {}

        try:
            st_trend = get_sentiment_trend(days=window)
            if st_trend:
                scores = [s["avg_score"] for s in st_trend if s["avg_score"] is not None]
                context["sentiment_trend"] = {
                    "dates": [s["date"] for s in st_trend],
                    "avg": round(sum(scores) / len(scores), 3) if scores else 0,
                    "min": round(min(scores), 3) if scores else 0,
                    "max": round(max(scores), 3) if scores else 0,
                    "recent": scores[-3:] if len(scores) >= 3 else scores,
                }
            else:
                context["sentiment_trend"] = {}
        except Exception as e:
            logger.warning(f"获取情感趋势失败: {e}")
            context["sentiment_trend"] = {}

        try:
            neg = get_negative_comments(limit=5)
            context["negative_comments"] = [
                {"content": n["content"], "score": n["score"]} for n in neg
            ]
        except Exception as e:
            logger.warning(f"获取负面评论失败: {e}")
            context["negative_comments"] = []

        return context

    # ── Prompt 构建 ──

    def _build_prompt(self, context: dict, days: int = None) -> str:
        """构建多段式结构化分析 Prompt"""
        window = days if days is not None else self.window_days
        ov = context.get("overview", {})
        st = context.get("sentiment", {})
        cr = context.get("creators", {})
        vt = context.get("view_trend", {})
        snt = context.get("sentiment_trend", {})
        hv = context.get("hot_videos", [])
        cat = context.get("categories", [])
        neg = context.get("negative_comments", [])

        prompt = f"""你是一位资深的游戏行业市场营销分析师，专注于《崩坏：星穹铁道》的B站内容生态分析。请基于以下多维数据，输出一份结构化的营销洞察分析。

## 数据概览（近{window}天）

### 1. 生态总览
- 追踪UP主数: {ov.get('total_owners', 'N/A')}
- 累计视频数: {ov.get('total_videos', 'N/A')}
- 总播放量: {ov.get('total_views', 'N/A')}
- 平均互动率: {ov.get('avg_engagement', 'N/A')}%

### 2. 情感概况
- 评论总数: {st.get('total', 'N/A')}
- 正面: {st.get('positive_pct', 0)}% / 中性: {st.get('neutral_pct', 0)}% / 负面: {st.get('negative_pct', 0)}%
- 平均情感分: {st.get('avg_score', 'N/A')} (0~1)

### 3. 热门视频 Top 5
"""
        for i, v in enumerate(hv[:5], 1):
            prompt += f"- {i}. 《{v.get('title', '')}》 by {v.get('author', '')} | 播放{v.get('views', 0)} | 互动率{v.get('engagement_rate', 0)}%\n"

        prompt += f"""
### 4. 创作者概况
- 追踪UP主数: {cr.get('total', 'N/A')}
- Top UP主: {', '.join([c.get('name', '') for c in cr.get('top_creators', [])])}

### 5. 内容分类分布
"""
        for c in cat[:6]:
            prompt += f"- {c.get('category', '')}: {c.get('count', 0)}个 ({c.get('pct', 0)}%)\n"

        prompt += f"""
### 6. 播放量趋势
- 近{window}天总播放: {vt.get('total_views', 'N/A')}
- 日均播放: {vt.get('avg_daily_views', 'N/A')}

### 7. 情感趋势
- 平均情感分: {snt.get('avg', 'N/A')}
- 最低: {snt.get('min', 'N/A')} / 最高: {snt.get('max', 'N/A')}

### 8. 负面评论样本
"""
        for n in neg[:3]:
            prompt += f"- 「{n.get('content', '')}」(情感分:{n.get('score', 0)})\n"

        prompt += """
## 分析要求

请基于以上数据，输出严格的 JSON 格式（不要包含其他文字），schema 如下：

{
  "overall_score": <综合健康评分 0-100>,
  "key_findings": [
    {
      "severity": "high|medium|low",
      "category": "数据异常|舆情风向|内容表现|创作者生态",
      "title": "<发现标题>",
      "detail": "<详细描述，包含具体数据>"
    }
  ],
  "sentiment_barometer": {
    "trend": "improving|stable|declining",
    "interpretation": "<一句话解读当前舆情态势>",
    "risk_level": "low|medium|high"
  },
  "content_health": {
    "category_diversity": {"score": <0-100>, "comment": "<评价>"},
    "engagement_quality": {"score": <0-100>, "comment": "<评价>"},
    "creator_activity": {"score": <0-100>, "comment": "<评价>"},
    "trending_alignment": {"score": <0-100>, "comment": "<评价>"}
  },
  "opportunity_signals": [
    {
      "signal": "<机会信号>",
      "evidence": "<数据证据>",
      "suggested_action": "<建议行动>"
    }
  ],
  "strategic_recommendations": [
    {
      "priority": "high|medium|low",
      "recommendation": "<策略建议>",
      "expected_impact": "<预期效果>"
    }
  ]
}

确保分析关注异常数据、舆情风险、机会信号，并给出可执行的营销策略建议。
"""
        return prompt

    # ── LLM 分析 ──

    def _llm_analysis(self, context: dict, days: int = None) -> dict:
        """调用 DeepSeek 进行分析"""
        prompt = self._build_prompt(context, days=days)

        kwargs = {
            "model": self.llm_model,
            "messages": [
                {"role": "system", "content": "你是一位资深的游戏行业市场营销数据分析专家。请严格按用户要求的 JSON schema 输出结构化分析报告。"},
                {"role": "user", "content": prompt},
            ],
            "temperature": INSIGHT["llm_temperature"],
            "max_tokens": INSIGHT["llm_max_tokens"],
        }

        # 先尝试带 response_format 调用（OpenAI 兼容模式）
        try:
            kwargs_with_rf = {**kwargs, "response_format": {"type": "json_object"}}
            response = self.llm_client.chat.completions.create(**kwargs_with_rf)
        except Exception as e:
            logger.info(f"response_format 不受支持 ({e})，尝试普通模式")
            response = self.llm_client.chat.completions.create(**kwargs)

        content = response.choices[0].message.content.strip()
        # 清理可能的 markdown 代码块包裹
        if content.startswith("```"):
            content = content.split("\n", 1)[-1]
            content = content.rsplit("```", 1)[0]
        # 尝试提取 JSON 子串（兼容 LLM 返回多余文本的情况）
        try:
            return json.loads(content)
        except json.JSONDecodeError:
            import re
            match = re.search(r'\{.*\}', content, re.DOTALL)
            if match:
                return json.loads(match.group())
            raise

    # ── 规则回退 ──

    def _fallback_analysis(self, context: dict, days: int = None) -> dict:
        """当 LLM 不可用时的规则回退分析"""
        window = days if days is not None else self.window_days
        st = context.get("sentiment", {})
        ov = context.get("overview", {})
        hv = context.get("hot_videos", [])
        snt = context.get("sentiment_trend", {})

        avg_score = st.get("avg_score", 0.5)
        findings = []

        if avg_score < INSIGHT["fallback_sentiment_low"]:
            findings.append({
                "severity": "high", "category": "舆情风向",
                "title": "社区情感偏低，需关注舆情风险",
                "detail": f"平均情感分 {avg_score}，低于阈值 {INSIGHT['fallback_sentiment_low']}。"
            })
        elif avg_score < 0.5:
            findings.append({
                "severity": "medium", "category": "舆情风向",
                "title": "社区情感处于中等水平",
                "detail": f"平均情感分 {avg_score}，中性偏下。"
            })
        else:
            findings.append({
                "severity": "low", "category": "舆情风向",
                "title": "社区情感整体健康",
                "detail": f"平均情感分 {avg_score}，正面占比 {st.get('positive_pct', 0)}%。"
            })

        avg_er = ov.get("avg_engagement", 0)
        if avg_er > INSIGHT["fallback_engagement_high"]:
            findings.append({
                "severity": "low", "category": "内容表现",
                "title": "用户互动活跃度高",
                "detail": f"平均互动率 {avg_er}%，高于阈值 {INSIGHT['fallback_engagement_high']}%。"
            })

        if hv:
            top = hv[0]
            findings.append({
                "severity": "low", "category": "内容表现",
                "title": "热门视频表现",
                "detail": f"最热视频《{top.get('title', '')}》by {top.get('author', '')}，播放 {top.get('views', 0)}。"
            })

        recent = snt.get("recent", [])
        if len(recent) >= 2 and recent[-1] < recent[0] - 0.05:
            trend_dir = "declining"
        elif len(recent) >= 2 and recent[-1] > recent[0] + 0.05:
            trend_dir = "improving"
        else:
            trend_dir = "stable"

        return {
            "overall_score": round(min(100, max(0, avg_score * 100 + 10)), 1),
            "key_findings": findings,
            "sentiment_barometer": {
                "trend": trend_dir,
                "interpretation": f"近{window}天平均情感分{avg_score}",
                "risk_level": "high" if avg_score < 0.4 else ("medium" if avg_score < 0.5 else "low"),
            },
            "content_health": {
                "category_diversity": {"score": 60, "comment": "基于规则回退估算"},
                "engagement_quality": {"score": round(min(100, avg_er * 10)), "comment": "基于互动率估算"},
                "creator_activity": {"score": 50, "comment": "基于规则回退估算"},
                "trending_alignment": {"score": 50, "comment": "基于规则回退估算"},
            },
            "opportunity_signals": [
                {
                    "signal": "LLM分析不可用，机会信号受限",
                    "evidence": "回退模式",
                    "suggested_action": "检查LLM API连接后重新生成",
                }
            ],
            "strategic_recommendations": [
                {
                    "priority": "medium",
                    "recommendation": "检查LLM API配置以启用完整AI分析",
                    "expected_impact": "获得更深入的数据洞察和可执行策略",
                }
            ],
        }

    # ── 报告解析 ──

    def _parse_to_report(self, result: dict, context: dict, days: int = None) -> InsightReport:
        """解析 LLM/回退结果为 InsightReport"""
        st = context.get("sentiment", {})
        window = days if days is not None else self.window_days

        report = InsightReport(
            generated_at=datetime.datetime.now().isoformat(),
            data_window_days=window,
            data_date_range=f"近{window}天",
            overall_score=result.get("overall_score", 0),
            sentiment_score=st.get("avg_score", 0) * 100,
            context_summary={
                "total_videos": context.get("overview", {}).get("total_videos", 0),
                "total_owners": context.get("overview", {}).get("total_owners", 0),
                "total_comments": st.get("total", 0),
            },
        )

        kf_fields = {f.name for f in KeyFinding.__dataclass_fields__.values()}
        for f in result.get("key_findings", []):
            report.key_findings.append(KeyFinding(**{k: v for k, v in f.items() if k in kf_fields}))

        sb = result.get("sentiment_barometer", {})
        report.sentiment_trend = sb.get("trend", "stable")
        report.sentiment_avg = st.get("avg_score", 0)
        report.sentiment_positive_pct = st.get("positive_pct", 0)
        report.sentiment_negative_pct = st.get("negative_pct", 0)
        report.content_health = result.get("content_health", {})

        os_fields = {f.name for f in OpportunitySignal.__dataclass_fields__.values()}
        for o in result.get("opportunity_signals", []):
            report.opportunity_signals.append(OpportunitySignal(**{k: v for k, v in o.items() if k in os_fields}))
        sr_fields = {f.name for f in StrategicRecommendation.__dataclass_fields__.values()}
        for r in result.get("strategic_recommendations", []):
            report.strategic_recommendations.append(StrategicRecommendation(**{k: v for k, v in r.items() if k in sr_fields}))

        return report

    # ── 公开接口 ──

    def generate_insight_report(self, days: int = None) -> InsightReport:
        """入口：聚合数据 → LLM 分析 → 结构化报告（LLM 失败则回退）"""
        context = self._aggregate_context_data(days=days)
        try:
            result = self._llm_analysis(context, days=days)
            report = self._parse_to_report(result, context, days=days)
            report.source = "llm"
            logger.info("LLM 洞察分析成功")
        except Exception as e:
            logger.warning(f"LLM 分析失败，使用规则回退: {e}")
            result = self._fallback_analysis(context, days=days)
            report = self._parse_to_report(result, context, days=days)
            report.source = "fallback"
        return report

    def save_report(self, report: InsightReport) -> str:
        """持久化报告到 JSON"""
        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        path = self.insight_dir / f"insight_{ts}.json"
        data = {
            "generated_at": report.generated_at,
            "data_window_days": report.data_window_days,
            "data_date_range": report.data_date_range,
            "overall_score": report.overall_score,
            "sentiment_score": report.sentiment_score,
            "engagement_score": report.engagement_score,
            "content_diversity_score": report.content_diversity_score,
            "creator_health_score": report.creator_health_score,
            "key_findings": [asdict(f) for f in report.key_findings],
            "sentiment_trend": report.sentiment_trend,
            "sentiment_avg": report.sentiment_avg,
            "sentiment_positive_pct": report.sentiment_positive_pct,
            "sentiment_negative_pct": report.sentiment_negative_pct,
            "content_health": report.content_health,
            "opportunity_signals": [asdict(o) for o in report.opportunity_signals],
            "strategic_recommendations": [asdict(r) for r in report.strategic_recommendations],
            "context_summary": report.context_summary,
            "source": report.source,
        }
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        logger.info(f"洞察报告已保存: {path}")
        return str(path)

    def load_latest_report(self) -> Optional[InsightReport]:
        """加载最新报告"""
        files = sorted(self.insight_dir.glob("insight_*.json"), reverse=True)
        if not files:
            return None
        data = json.loads(files[0].read_text(encoding="utf-8"))
        report = InsightReport(
            generated_at=data["generated_at"],
            data_window_days=data["data_window_days"],
            data_date_range=data.get("data_date_range", ""),
            overall_score=data["overall_score"],
            sentiment_score=data.get("sentiment_score", 0),
            engagement_score=data.get("engagement_score", 0),
            content_diversity_score=data.get("content_diversity_score", 0),
            creator_health_score=data.get("creator_health_score", 0),
            sentiment_trend=data.get("sentiment_trend", "stable"),
            sentiment_avg=data.get("sentiment_avg", 0),
            sentiment_positive_pct=data.get("sentiment_positive_pct", 0),
            sentiment_negative_pct=data.get("sentiment_negative_pct", 0),
            context_summary=data.get("context_summary", {}),
            source=data.get("source", "unknown"),
        )
        for f in data.get("key_findings", []):
            report.key_findings.append(KeyFinding(**f))
        report.content_health = data.get("content_health", {})
        for o in data.get("opportunity_signals", []):
            report.opportunity_signals.append(OpportunitySignal(**o))
        for r in data.get("strategic_recommendations", []):
            report.strategic_recommendations.append(StrategicRecommendation(**r))
        return report
