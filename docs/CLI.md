# Index commands and consumer migration

The source launcher now serves Index maintainers. Install the exact [dependencies](../README.md#development) first. Use `python -I -B tools/run_isolated.py index` in place of `./license-index` on any platform. With an installed adapter, `license-data --root PATH_TO_CHECKOUT` selects the governed checkout.

| Command | Output and requirements |
| --- | --- |
| `show ID` | One discovery record. Add `--qualified --policy PATH` to look up an active canonical entity. |
| `coverage` | Coverage and gaps. Add `--policy PATH` to include verified selection counts. |
| `validate --base BASE --policy PATH --schema` | Current data, historical controls and domain schemas. The [maintenance guide](MAINTENANCE.md) describes source and rights replay. |
| `export` | JSON discovery records. Add `--qualified --policy PATH` for canonical entities and selected claims. |
| `review-plan [ID ...]` | A proposed research plan. Add `--admission` to plan entity admission. |
| `knowledge OUTPUT.zip --policy PATH` | A code-free dataset for Commons Engine. Add `--also-development DEV.zip` to reuse this run's validated inputs. |
| `bundle DEV.zip --policy PATH` | A development archive for inspection with the separately installed interpreter. |

Use new output paths outside the source checkout. Global `--json` returns structured results. Exit codes are 0 for success, 1 for rejected data or I/O, and 2 for invalid arguments.

## Consumer commands

Install [License Tools](https://github.com/software-commons/license-tools) for `choose`, `compare`, `generate`, `list`, `search`, `sources`, `explain`, `expression`, `text` and `add`. That distribution also accepts the maintenance commands. Its `license-index` alias preserves earlier command names. Use an explicit data source with installed commands.

```sh
license-tools --root PATH_TO_INDEX compare MIT Apache-2.0 --policy PATH_TO_POLICY
license-tools --dataset PATH_TO_KNOWLEDGE.zip interpret
license-tools --dataset PATH_TO_KNOWLEDGE.zip bundle PATH_TO_PORTABLE.zip
```

Only a full source checkout with current evidence validation can support a live recommendation or authorize a draft. Previously extracted packages retain their original launchers. For the original syntax and limitations, see the [frozen CLI manual](https://github.com/software-commons/license-index/blob/3c6b6f3dabee56d0333a47b8e7c81a08fcd6d2cd/docs/CLI.md).
