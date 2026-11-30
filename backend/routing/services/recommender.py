from dataclasses import dataclass

from .risk_engine import RiskLevel


@dataclass(frozen=True)
class RouteRiskSummary:
    total_miles: float
    duration_seconds: float
    low_miles: float
    moderate_miles: float
    high_miles: float
    severe_miles: float
    no_travel_miles: float
    avg_risk_score: float
    max_risk: RiskLevel
    has_no_travel: bool

    def sort_key(self) -> tuple[float, float, float, float, float]:
        """
        Rank safest route per spec:
        0. Fewest No Travel miles (safety guard over passable Severe routes)
        1. Fewest Severe miles
        2. Fewest High miles
        3. Lowest average risk
        4. Shortest travel times
        """
        return (
            round(self.no_travel_miles, 2),
            round(self.severe_miles, 2),
            round(self.high_miles, 2),
            round(self.avg_risk_score, 4),
            round(self.duration_seconds, 1),
        )


def summarize_route_risk(
    checkpoints_risks: list[tuple[float, RiskLevel]],
    total_miles: float,
    duration_seconds: float,
) -> RouteRiskSummary:
    """Aggregate miles per risk band and distance-weighted average risk score."""
    buckets = {level: 0.0 for level in RiskLevel}
    weighted_sum = 0.0
    max_risk = RiskLevel.LOW

    for seg_miles, level in checkpoints_risks:
        buckets[level] += seg_miles
        weighted_sum += seg_miles * int(level)
        if level > max_risk:
            max_risk = level

    denom = total_miles if total_miles > 0 else max(1.0, float(len(checkpoints_risks)))
    avg_score = (
        weighted_sum / total_miles
        if total_miles > 0
        else sum(int(lvl) for _, lvl in checkpoints_risks) / denom
    )

    return RouteRiskSummary(
        total_miles=round(total_miles, 2),
        duration_seconds=round(duration_seconds, 1),
        low_miles=round(buckets[RiskLevel.LOW], 2),
        moderate_miles=round(buckets[RiskLevel.MODERATE], 2),
        high_miles=round(buckets[RiskLevel.HIGH], 2),
        severe_miles=round(buckets[RiskLevel.SEVERE], 2),
        no_travel_miles=round(buckets[RiskLevel.NO_TRAVEL], 2),
        avg_risk_score=round(avg_score, 3),
        max_risk=max_risk,
        has_no_travel=buckets[RiskLevel.NO_TRAVEL] > 0,
    )


def explain_recommendation(summaries: list[RouteRiskSummary], best_idx: int) -> tuple[str, str]:
    """Return recommendation status (`RECOMMENDED` | `NO_TRAVEL_ALERT`) and concise reason."""
    best = summaries[best_idx]
    others = [s for i, s in enumerate(summaries) if i != best_idx]

    if all(s.has_no_travel for s in summaries):
        status = "NO_TRAVEL_ALERT"
        prefix = "All routes cross No Travel weather hazards; best available option has "
    else:
        status = "RECOMMENDED"
        prefix = "Recommended: "

    if not others:
        return status, f"{prefix}only route option available ({best.avg_risk_score:.2f} avg risk)."

    runner_up = min(others, key=lambda o: o.sort_key())

    if runner_up.no_travel_miles > best.no_travel_miles:
        return (
            status,
            f"{prefix}avoids No Travel zones ({best.no_travel_miles:.1f} No Travel mi vs "
            f"{runner_up.no_travel_miles:.1f} mi on next-best route).",
        )
    if runner_up.severe_miles > best.severe_miles:
        return (
            status,
            f"{prefix}fewest Severe miles ({best.severe_miles:.1f} mi vs "
            f"{runner_up.severe_miles:.1f} mi on next-best route).",
        )
    if runner_up.high_miles > best.high_miles:
        return (
            status,
            f"{prefix}fewest High-risk miles ({best.high_miles:.1f} mi vs "
            f"{runner_up.high_miles:.1f} mi on next-best route).",
        )
    if round(runner_up.avg_risk_score, 3) > round(best.avg_risk_score, 3):
        return (
            status,
            f"{prefix}lowest average weather risk ({best.avg_risk_score:.2f} vs "
            f"{runner_up.avg_risk_score:.2f} on next-best route).",
        )

    best_min = int(round(best.duration_seconds / 60))
    return status, f"{prefix}tied on weather risk and fastest travel time ({best_min} min)."
