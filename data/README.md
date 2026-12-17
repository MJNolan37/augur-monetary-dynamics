# data/

Nothing in this folder is committed except this README, `cache/.gitkeep` and `external/README.md`.

| Folder | Contents | Created by |
|---|---|---|
| `cache/` | FRED/ALFRED downloads as parquet + `manifest.json` (fetch time, source, range) | `augur refresh` |
| `external/` | Series you download yourself (not on FRED) | you |

Synthetic demo data is **not** stored here: it is generated in memory by `augur.data.synthetic` and
used only in `--demo` mode and by the tests.
