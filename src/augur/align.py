"""Date alignment that does not depend on pandas' index-union fast paths (v0.2.8; review finding R6-01).

Every place where Augur puts two or more dated series side by side goes through `union` or `outer`.

Why: pandas' own alignment (``pd.concat(axis=1)``, ``Index.union``) takes freq-dependent shortcuts that lose
dates in some released versions. Under pandas 3.0.5, when two regular monthly or quarterly indexes are aligned
and the first is a strict subset of the second, the dates after the first series ends can be dropped (a monthly
X from 2000 inside a Y from 1995 to 2020 loses all of 2020). pandas 2.2.3 collapses unions of daily
microsecond-unit indexes to a few rows. Both depend on the inputs' ``freq`` attribute and argument order,
not on the values, so they are silent.

How: the union is computed by numpy on integer nanosecond timestamps (sorted, de-duplicated), which involves no
pandas index fast path, and each series is then placed on that index by exact-date ``reindex``. The result
holds every date of every input, whatever the order, ``freq`` or datetime resolution of the inputs.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

import numpy as np
import pandas as pd


def _ns(ix) -> pd.DatetimeIndex:
    """A naive, nanosecond-unit DatetimeIndex with the same instants (UTC wall time for zone-aware input)."""
    ix = pd.DatetimeIndex(ix)
    if ix.tz is not None:
        ix = ix.tz_convert("UTC").tz_localize(None)
    return ix.as_unit("ns")


def union(*indexes) -> pd.DatetimeIndex:
    """Sorted union of the dates in `indexes` (None entries ignored). Never drops a date; no ``freq`` is set."""
    zones = {str(pd.DatetimeIndex(ix).tz) for ix in indexes if ix is not None}
    if len(zones) > 1:
        raise ValueError(f"cannot align dates from different time zones: {sorted(zones)}")
    parts = [_ns(ix).asi8 for ix in indexes if ix is not None]
    stamps = np.unique(np.concatenate(parts)) if parts else np.array([], dtype="int64")
    out = pd.DatetimeIndex(stamps.view("datetime64[ns]"))
    zone = zones.pop() if zones else "None"
    if zone != "None":
        out = out.tz_localize("UTC").tz_convert(zone)
    names = {getattr(ix, "name", None) for ix in indexes if ix is not None}
    if len(names) == 1:
        out = out.rename(names.pop())
    return out


def outer(parts: Mapping[object, pd.Series] | Iterable[pd.Series | pd.DataFrame]) -> pd.DataFrame:
    """Columns side by side on the union of their dates: ``pd.concat(parts, axis=1, sort=True)`` without its defects.

    `parts` is a mapping {column name: Series} or a sequence of Series and DataFrames. As with ``pd.concat``,
    a Series contributes one column named by its key (mapping) or its name (sequence; position if unnamed),
    and a DataFrame contributes all of its columns. Missing dates are NaN.
    """
    if isinstance(parts, Mapping):
        items = []
        for key, s in parts.items():
            if not isinstance(s, pd.Series):
                raise TypeError("outer() mapping values must be Series")
            items.append((key, s))
    else:
        items = [(p.name if isinstance(p, pd.Series) and p.name is not None else i, p) for i, p in enumerate(parts)]
    idx = union(*(p.index for _, p in items))
    names, arrays = [], []
    for key, p in items:
        placed = p.set_axis(_ns(p.index)).reindex(_ns(idx))
        if isinstance(placed, pd.DataFrame):
            for j in range(placed.shape[1]):  # by position: repeated column names stay separate columns
                names.append(placed.columns[j])
                arrays.append(placed.iloc[:, j].array)
        else:
            names.append(key)
            arrays.append(placed.array)
    # Built from arrays by position, so the constructor performs no further index alignment.
    df = pd.DataFrame(dict(enumerate(arrays)), index=idx)
    df.columns = pd.Index(names)
    return df
