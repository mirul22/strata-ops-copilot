from pathlib import Path

from pydantic import BaseModel

from ingest.models import SourceStats


class DataQualityReport(BaseModel):
    sources: list[SourceStats]


def to_markdown(report: DataQualityReport) -> str:
    lines = [
        "# Data quality report",
        "",
        "Synthetic data for Contoh Hartanah Sdn Bhd.",
        "",
        "## Rows by source",
        "",
        "| Source | Rows | Clean | Quarantined | Labels normalised | Dates reformatted "
        "| Duplicate groups | Duplicate rows |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for s in report.sources:
        lines.append(
            f"| {s.source} | {s.rows} | {s.clean} | {s.quarantined} "
            f"| {s.labels_normalised} | {s.dates_reformatted} "
            f"| {s.duplicate_groups} | {s.duplicate_rows} |"
        )
    lines += [
        "",
        "## Quarantine reasons",
        "",
        "| Source | Reason | Rows |",
        "|---|---|---|",
    ]
    for s in report.sources:
        lines += [f"| {s.source} | {r} | {n} |" for r, n in sorted(s.reasons.items())]
    lines += [
        "",
        "## Flagged rows, kept for the office to review",
        "",
        "| Source | Flag | Rows |",
        "|---|---|---|",
    ]
    for s in report.sources:
        lines += [f"| {s.source} | {f} | {n} |" for f, n in sorted(s.flags.items())]
    lines += [
        "",
        "## Personal data masked before saving",
        "",
        "| Source | IC numbers | Phone numbers |",
        "|---|---|---|",
    ]
    lines += [
        f"| {s.source} | {s.ic_redacted} | {s.phones_redacted} |"
        for s in report.sources
        if s.ic_redacted or s.phones_redacted
    ]
    lines += ["", "## Residents linked to more than one building", ""]
    for s in report.sources:
        lines += [f"- {rid}" for rid in s.multi_building_residents]
    return "\n".join(lines) + "\n"


def write_report(out_dir: Path, sources: list[SourceStats]) -> None:
    report = DataQualityReport(sources=sources)
    (out_dir / "data_quality.json").write_text(
        report.model_dump_json(indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    (out_dir / "data_quality.md").write_text(
        to_markdown(report), encoding="utf-8", newline="\n"
    )
