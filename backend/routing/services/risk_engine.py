from dataclasses import dataclass
from enum import IntEnum


class RiskLevel(IntEnum):
    LOW = 1
    MODERATE = 2
    HIGH = 3
    SEVERE = 4
    NO_TRAVEL = 5

    @property
    def label(self) -> str:
        return {
            RiskLevel.LOW: "Low",
            RiskLevel.MODERATE: "Moderate",
            RiskLevel.HIGH: "High",
            RiskLevel.SEVERE: "Severe",
            RiskLevel.NO_TRAVEL: "No Travel",
        }[self]

    @property
    def slug(self) -> str:
        return {
            RiskLevel.LOW: "low",
            RiskLevel.MODERATE: "moderate",
            RiskLevel.HIGH: "high",
            RiskLevel.SEVERE: "severe",
            RiskLevel.NO_TRAVEL: "no_travel",
        }[self]


@dataclass(frozen=True)
class CheckpointRisk:
    level: RiskLevel
    wind_risk: RiskLevel
    rain_risk: RiskLevel
    snow_risk: RiskLevel
    load_adjusted: bool
    reasons: list[str]

    @property
    def score(self) -> int:
        return int(self.level)


def classify_wind(wind_mph: float) -> RiskLevel:
    """Classify sustained wind speed (mph) using continuous intervals matching spec."""
    w = max(0.0, float(wind_mph))
    if w >= 55.0:
        return RiskLevel.NO_TRAVEL
    if w >= 45.0:
        return RiskLevel.SEVERE
    if w >= 35.0:
        return RiskLevel.HIGH
    if w >= 25.0:
        return RiskLevel.MODERATE
    return RiskLevel.LOW


def classify_rain(rain_in_hr: float) -> RiskLevel:
    """Classify rainfall rate (in/hr) per spec thresholds."""
    r = max(0.0, float(rain_in_hr))
    if r > 1.00:
        return RiskLevel.NO_TRAVEL
    if r >= 0.50:
        return RiskLevel.SEVERE
    if r >= 0.25:
        return RiskLevel.HIGH
    if r >= 0.10:
        return RiskLevel.MODERATE
    return RiskLevel.LOW


def classify_snow(snow_in_hr: float) -> RiskLevel:
    """Classify snowfall rate (in/hr) per spec thresholds."""
    s = max(0.0, float(snow_in_hr))
    if s > 3.0:
        return RiskLevel.NO_TRAVEL
    if s >= 2.0:
        return RiskLevel.SEVERE
    if s >= 1.0:
        return RiskLevel.HIGH
    if s >= 0.5:
        return RiskLevel.MODERATE
    return RiskLevel.LOW


def apply_load_rules(
    wind_mph: float, load_weight_lb: float, base_wind_risk: RiskLevel
) -> tuple[RiskLevel, str | None]:
    """Escalate wind risk based on gross load weight per PDF load rules."""
    w = max(0.0, float(wind_mph))
    load = max(0.0, float(load_weight_lb))
    if w >= 55.0:
        return RiskLevel.NO_TRAVEL, f"Wind {w:.1f} mph (>=55 mph) -> No Travel for any load"
    if w >= 45.0 and load > 30000.0:
        return (
            RiskLevel.NO_TRAVEL,
            f"Wind {w:.1f} mph (45-54 mph) with {load:,.0f} lb (>30,000 lb) -> No Travel",
        )
    if w >= 35.0 and load > 40000.0:
        return (
            RiskLevel.SEVERE,
            f"Wind {w:.1f} mph (35-44 mph) with {load:,.0f} lb (>40,000 lb) -> Severe",
        )
    return base_wind_risk, None


def evaluate_checkpoint_risk(
    wind_mph: float,
    rain_in_hr: float,
    snow_in_hr: float,
    load_weight_lb: float,
) -> CheckpointRisk:
    """Compute overall checkpoint risk from wind, rain, snow, and truck load weight."""
    base_wind = classify_wind(wind_mph)
    wind_risk, load_reason = apply_load_rules(wind_mph, load_weight_lb, base_wind)
    rain_risk = classify_rain(rain_in_hr)
    snow_risk = classify_snow(snow_in_hr)

    overall = max(wind_risk, rain_risk, snow_risk)
    reasons: list[str] = []

    if load_reason and wind_risk >= RiskLevel.MODERATE:
        reasons.append(load_reason)
    elif wind_risk >= RiskLevel.MODERATE:
        reasons.append(f"Wind {wind_mph:.1f} mph -> {wind_risk.label}")

    if rain_risk >= RiskLevel.MODERATE:
        reasons.append(f"Rain {rain_in_hr:.2f} in/hr -> {rain_risk.label}")

    if snow_risk >= RiskLevel.MODERATE:
        reasons.append(f"Snow {snow_in_hr:.2f} in/hr -> {snow_risk.label}")

    if not reasons:
        reasons.append("Clear conditions within safe limits")

    return CheckpointRisk(
        level=overall,
        wind_risk=wind_risk,
        rain_risk=rain_risk,
        snow_risk=snow_risk,
        load_adjusted=wind_risk > base_wind,
        reasons=reasons,
    )
