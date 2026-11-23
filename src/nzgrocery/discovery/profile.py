"""Profile every column of a table or file: type, fill rate, distinct values, examples."""
from __future__ import annotations

import pandas as pd


def profile_relation(con, label: str, relation: str, examples: int = 4) -> pd.DataFrame:
    """relation: a quoted table name or any SQL snippet usable after FROM."""
    n = con.execute(f"select count(*) from {relation}").fetchone()[0]
    rows = []
    desc = con.execute(f"describe select * from {relation}").df()
    for c, t in desc[["column_name", "column_type"]].itertuples(index=False):
        qc = '"' + c.replace('"', '""') + '"'
        nn, nd = con.execute(f"select count({qc}), count(distinct {qc}) from {relation}").fetchone()
        top = con.execute(f"select {qc}::varchar, count(*) from {relation} where {qc} is not null "
                          f"group by 1 order by 2 desc limit {examples}").fetchall()
        rows.append({"table": label, "column": c, "type": t, "rows": n,
                     "filled_pct": round(100 * nn / n, 1) if n else 0.0, "distinct": nd,
                     "examples": " | ".join(f"{str(v)[:30]} ({k})" for v, k in top)})
    return pd.DataFrame(rows)


def profile_tables(con, table_names) -> pd.DataFrame:
    frames = [profile_relation(con, t, f'"{t}"') for t in sorted(table_names)]
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
