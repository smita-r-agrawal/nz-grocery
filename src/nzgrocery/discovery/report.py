"""Collects findings into report.md and feature_catalogue.csv."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd


def to_markdown(df: pd.DataFrame, n: int = 40) -> str:
    try:
        return df.head(n).to_markdown(index=False)
    except Exception:  # tabulate not installed
        return "```\n" + df.head(n).to_string(index=False) + "\n```"


@dataclass
class Report:
    title: str = "grocer.nz feature discovery report"
    sections: list[str] = field(default_factory=list)
    catalogue: list[dict] = field(default_factory=list)
    echo: bool = True

    def note(self, heading: str, df: pd.DataFrame | None = None, text: str | None = None) -> None:
        block = [f"## {heading}\n"]
        if text:
            block.append(text + "\n")
        if df is not None:
            block.append(to_markdown(df) + "\n")
        self.sections.append("\n".join(block))
        if self.echo:
            print("\n".join(block))

    def feature(self, name: str, built_from: str, coverage: float | None, status: str, notes: str = "") -> None:
        self.catalogue.append({"feature": name, "built_from": built_from,
                               "coverage_pct": None if coverage is None else round(100 * float(coverage), 1),
                               "status": status, "notes": notes})

    def save(self, out_dir: Path) -> dict[str, Path]:
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        cat = pd.DataFrame(self.catalogue)
        paths = {"report": out_dir / "report.md", "catalogue": out_dir / "feature_catalogue.csv"}
        cat.to_csv(paths["catalogue"], index=False)
        body = "\n".join(self.sections) + "\n## Feature catalogue\n\n" + (to_markdown(cat, 200) if len(cat) else "")
        paths["report"].write_text(f"# {self.title}\n\n{body}\n", encoding="utf-8")
        return paths
