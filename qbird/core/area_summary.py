from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

RECENT_WINDOW_DAYS = 7
COUNT_WEEK_OFFSET_DAYS = 3


@dataclass(frozen=True)
class HotspotSummaryItem:
    loc_id: str
    name: str
    species_count: int | None
    count_area: str | None


@dataclass(frozen=True)
class ObservationSummaryItem:
    species: str
    obs_date: str | None
    count_area: str | None


@dataclass(frozen=True)
class AreaSummary:
    area_name: str
    hotspots: tuple[HotspotSummaryItem, ...]
    recent_species: tuple[str, ...]
    notable_species: tuple[str, ...]
    count_week_species: tuple[str, ...] | None


def parse_obs_date(obs_dt: str | None) -> date | None:
    """Parse an eBird observation timestamp ('YYYY-MM-DD' or 'YYYY-MM-DD HH:MM') into a date."""
    if not obs_dt:
        return None
    date_part = obs_dt.strip().split(" ", 1)[0].split("T", 1)[0]
    try:
        return date.fromisoformat(date_part)
    except ValueError:
        return None


def count_week_range(count_date: date) -> tuple[date, date]:
    """Return inclusive (start_date, end_date) for CBC count week (count day ± 3 days)."""
    delta = timedelta(days=COUNT_WEEK_OFFSET_DAYS)
    return (count_date - delta, count_date + delta)


def is_in_recent_window(
    obs_dt: str | None,
    reference_date: date,
    *,
    days: int = RECENT_WINDOW_DAYS,
) -> bool:
    """Return True if obs_dt falls within [reference_date - days, reference_date]."""
    parsed = parse_obs_date(obs_dt)
    if parsed is None:
        return False
    start = reference_date - timedelta(days=days)
    return start <= parsed <= reference_date


def is_in_count_week(obs_dt: str | None, count_date: date) -> bool:
    """Return True if obs_dt falls within count week for count_date."""
    parsed = parse_obs_date(obs_dt)
    if parsed is None:
        return False
    start, end = count_week_range(count_date)
    return start <= parsed <= end


def rank_hotspots(hotspots: Sequence[HotspotSummaryItem]) -> tuple[HotspotSummaryItem, ...]:
    """Sort hotspots by all-time species count descending (unknown counts last), then name."""
    return tuple(
        sorted(
            hotspots,
            key=lambda h: (
                -(h.species_count if h.species_count is not None else -1),
                h.name.casefold(),
                h.loc_id,
            ),
        )
    )


def format_hotspots_cell(hotspots: Sequence[HotspotSummaryItem]) -> str:
    """Format ranked hotspots for display in a table cell."""
    if not hotspots:
        return "—"
    parts: list[str] = []
    for hotspot in hotspots:
        if hotspot.species_count is not None:
            parts.append(f"{hotspot.name} ({hotspot.species_count})")
        else:
            parts.append(hotspot.name)
    return ", ".join(parts)


def format_species_cell(species: Sequence[str] | None) -> str:
    """Format a species list for display in a table cell."""
    if not species:
        return "—"
    return ", ".join(species)


def _unique_sorted_species(observations: Sequence[ObservationSummaryItem]) -> tuple[str, ...]:
    seen: dict[str, str] = {}
    for obs in observations:
        name = obs.species.strip()
        if not name:
            continue
        key = name.casefold()
        if key not in seen:
            seen[key] = name
    return tuple(sorted(seen.values(), key=str.casefold))


def build_area_summaries(
    area_names: Sequence[str],
    *,
    hotspots: Sequence[HotspotSummaryItem] = (),
    recent_observations: Sequence[ObservationSummaryItem] = (),
    notable_observations: Sequence[ObservationSummaryItem] = (),
    count_date: date | None = None,
    reference_date: date | None = None,
) -> list[AreaSummary]:
    """Aggregate hotspots and observations into one AreaSummary per unique count area."""
    ref_date = reference_date if reference_date is not None else datetime.now(timezone.utc).date()

    unique_areas: list[str] = []
    seen_areas: set[str] = set()
    for name in area_names:
        if name not in seen_areas:
            seen_areas.add(name)
            unique_areas.append(name)

    hotspots_by_area: dict[str, list[HotspotSummaryItem]] = {a: [] for a in unique_areas}
    for hotspot in hotspots:
        if hotspot.count_area in hotspots_by_area:
            hotspots_by_area[hotspot.count_area].append(hotspot)

    recent_by_area: dict[str, list[ObservationSummaryItem]] = {a: [] for a in unique_areas}
    count_week_by_area: dict[str, list[ObservationSummaryItem]] = {a: [] for a in unique_areas}
    for obs in recent_observations:
        if obs.count_area not in recent_by_area:
            continue
        if is_in_recent_window(obs.obs_date, ref_date):
            recent_by_area[obs.count_area].append(obs)
        if count_date is not None and is_in_count_week(obs.obs_date, count_date):
            count_week_by_area[obs.count_area].append(obs)

    notable_by_area: dict[str, list[ObservationSummaryItem]] = {a: [] for a in unique_areas}
    for obs in notable_observations:
        if obs.count_area not in notable_by_area:
            continue
        notable_by_area[obs.count_area].append(obs)
        if count_date is not None and is_in_count_week(obs.obs_date, count_date):
            count_week_by_area[obs.count_area].append(obs)

    summaries: list[AreaSummary] = []
    for area_name in unique_areas:
        cw_species: tuple[str, ...] | None = (
            _unique_sorted_species(count_week_by_area[area_name])
            if count_date is not None
            else None
        )
        summaries.append(
            AreaSummary(
                area_name=area_name,
                hotspots=rank_hotspots(hotspots_by_area[area_name]),
                recent_species=_unique_sorted_species(recent_by_area[area_name]),
                notable_species=_unique_sorted_species(notable_by_area[area_name]),
                count_week_species=cw_species,
            )
        )
    return summaries
