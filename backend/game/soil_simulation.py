"""
Deterministic, per-plot soil changes.

All *_points arguments are game-scale points (0..100), not laboratory
concentrations or physical kg/ha. Weather and plant systems can calculate
these deltas later and pass them into this service.
"""

from dataclasses import dataclass

from .models import Plot


def _bounded(value, minimum=0.0, maximum=100.0):
    return round(max(minimum, min(float(value), maximum)), 2)


def calculate_plot_fertility(plot):
    """Calculate game fertility from current nutrients, organic matter and pH."""
    nutrient_score = (
        plot.nitrogen * 0.30
        + plot.phosphorus * 0.20
        + plot.potassium * 0.20
        + plot.organic_matter * 0.30
    )

    # Near-neutral soil is most suitable for the broad crop range in the game.
    # This is a gameplay suitability factor, not a laboratory soil formula.
    ph_suitability = max(0.0, 1.0 - abs(plot.ph - 6.5) * 0.12)

    return _bounded(nutrient_score * ph_suitability)


@dataclass(frozen=True)
class SoilChanges:
    """Net changes for one game step, expressed in game-scale points."""

    nitrogen_added: float = 0.0
    nitrogen_uptake: float = 0.0
    nitrogen_leached: float = 0.0

    phosphorus_added: float = 0.0
    phosphorus_uptake: float = 0.0
    phosphorus_lost: float = 0.0

    potassium_added: float = 0.0
    potassium_uptake: float = 0.0
    potassium_leached: float = 0.0

    organic_matter_added: float = 0.0
    organic_matter_decomposed: float = 0.0

    # Positive values raise pH; negative values lower it.
    ph_change: float = 0.0

    # Net water balance in moisture points: rainfall/irrigation minus
    # evapotranspiration/drainage. Weather code will calculate this later.
    moisture_gain: float = 0.0
    moisture_loss: float = 0.0


def apply_soil_changes(plot, changes):
    """
    Apply one deterministic soil step to exactly one Plot.

    Farm's natural_* baseline and static texture/CEC/water-holding data are
    deliberately never written here.
    """
    if not isinstance(plot, Plot):
        raise TypeError("plot must be a Plot instance")
    if not isinstance(changes, SoilChanges):
        raise TypeError("changes must be a SoilChanges instance")

    plot.nitrogen = _bounded(
        plot.nitrogen
        + changes.nitrogen_added
        - changes.nitrogen_uptake
        - changes.nitrogen_leached
    )
    plot.phosphorus = _bounded(
        plot.phosphorus
        + changes.phosphorus_added
        - changes.phosphorus_uptake
        - changes.phosphorus_lost
    )
    plot.potassium = _bounded(
        plot.potassium
        + changes.potassium_added
        - changes.potassium_uptake
        - changes.potassium_leached
    )
    plot.organic_matter = _bounded(
        plot.organic_matter
        + changes.organic_matter_added
        - changes.organic_matter_decomposed
    )
    plot.ph = _bounded(plot.ph + changes.ph_change, 3.5, 9.5)
    plot.moisture = _bounded(
        plot.moisture + changes.moisture_gain - changes.moisture_loss
    )
    plot.fertility = calculate_plot_fertility(plot)

    plot.save(update_fields=[
        "nitrogen",
        "phosphorus",
        "potassium",
        "organic_matter",
        "ph",
        "moisture",
        "fertility",
    ])
    return plot
