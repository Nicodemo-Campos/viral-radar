def calculate_opportunity_score(
    viral_score: float,
    niche_score: float,
    *,
    viral_weight: float = 0.55,
) -> float:
    viral_weight = max(0.0, min(1.0, viral_weight))
    niche_weight = 1.0 - viral_weight
    return round(
        max(
            0.0,
            min(
                100.0,
                viral_score * viral_weight + niche_score * niche_weight,
            ),
        ),
        2,
    )
