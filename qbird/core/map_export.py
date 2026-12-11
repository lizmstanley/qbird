from __future__ import annotations

from collections.abc import Mapping

from qbird.core.area_summary import AreaSummary

ATLAS_LAYOUT_NAME = "QBird Count Area Atlas"
EBIRD_MAP_ATTRIBUTION = "Data: eBird.org — Non-commercial use only."
MAX_PANEL_HOTSPOTS = 8


def format_target_species_panel(summary: AreaSummary) -> str:
    """Format an area's target species and top hotspots for a printed map side panel."""
    sections: list[str] = []

    if summary.notable_species:
        sections.append("Notable sightings:\n" + ", ".join(summary.notable_species))

    if summary.recent_species:
        sections.append("Recent (last 7 days):\n" + ", ".join(summary.recent_species))

    if summary.count_week_species:
        sections.append("Count week:\n" + ", ".join(summary.count_week_species))

    if summary.hotspots:
        lines: list[str] = []
        for hotspot in summary.hotspots[:MAX_PANEL_HOTSPOTS]:
            if hotspot.species_count is not None:
                lines.append(f"• {hotspot.name} ({hotspot.species_count})")
            else:
                lines.append(f"• {hotspot.name}")
        sections.append("Top hotspots:\n" + "\n".join(lines))

    if not sections:
        return "No target species or hotspots recorded."

    return "\n\n".join(sections)


def escape_qgis_string_literal(value: str) -> str:
    """Escape a string as a QGIS expression single-quoted literal."""
    return "'" + value.replace("'", "''") + "'"


def build_feature_id_case_expression(
    values_by_fid: Mapping[int, str],
    *,
    default: str = "",
) -> str:
    """Build a QGIS CASE expression mapping feature $id to per-area text."""
    if not values_by_fid:
        return escape_qgis_string_literal(default)

    clauses = [
        f"WHEN $id = {fid} THEN {escape_qgis_string_literal(text)}"
        for fid, text in values_by_fid.items()
    ]
    return f"CASE {' '.join(clauses)} ELSE {escape_qgis_string_literal(default)} END"
