# Test fixtures: source and terms

The JSON files in this folder are answers of three PxWeb services, recorded
on 11 December 2026 and used only by the offline test suite. They are not
part of the published package (the sdist and wheel leave `tests/` out) and
are not covered by the package's MIT License.

| File | Request |
|---|---|
| `scb_config.json` | `GET https://statistikdatabasen.scb.se/api/v2/config` |
| `scb_tables_cpi.json` | `GET .../api/v2/tables?lang=en&query=consumer price index&pageSize=3` |
| `scb_metadata_TAB6596.json` | `GET .../api/v2/tables/TAB6596/metadata?lang=en` |
| `scb_data_TAB6596.json` | `POST .../api/v2/tables/TAB6596/data?lang=en&outputFormat=json-stat2` (two contents, 2026M09-2026M11) |
| `statfin_config.json` | `GET https://pxdata.stat.fi/PxWeb/api/v1/en/?config` |
| `statfin_level_khi.json` | `GET .../api/v1/en/StatFin/khi/` |
| `statfin_search_consumer.json` | `GET .../api/v1/en/StatFin?query=consumer` |
| `statfin_metadata_11xs.json` | `GET .../api/v1/en/StatFin/khi/11xs.px` |
| `statfin_data_11xs.json` | `POST .../api/v1/en/StatFin/khi/11xs.px` (json-stat2, 2026M08-2026M10) |
| `hagstofa_databases.json` | `GET https://px.hagstofa.is/pxen/api/v1/en/` |
| `hagstofa_metadata_vis01000.json` | `GET .../api/v1/en/Efnahagur/visitolur/1_vnv/1_vnv/VIS01000.px` |
| `hagstofa_data_vis01000.json` | `POST` to the same table (json-stat2, the last two months) |

Changes: the files were re-indented. The long lists were cut: the table
search and the StatFin level and search listings to their first three items,
and the time variable of each metadata file to its last six periods (the
SCB metadata's `category.index`, `label` and `size` renumbered to match).
The `contact` block was removed from the SCB answers. The data were not
otherwise altered.

Sources and terms:

- **Statistics Sweden (SCB).** Source: Statistics Sweden. SCB applies CC0 to
  the data of its Statistical Database and API
  (<https://www.scb.se/en/About-us/about-the-website-and-terms-of-use/open-data-api/>,
  read 11 December 2026).
- **Statistics Finland.** Source: Statistics Finland, consumer price index.
  Licensed under CC BY 4.0
  (<https://stat.fi/en/about-us/get-to-know-statistics-finland/legislation/terms-of-use>).
- **Statistics Iceland.** Source: Statistics Iceland. Published statistics are
  open data under CC BY 4.0
  (<https://statice.is/publications/open-data-access>).

No fixture comes from ÅSUB or Statistics Greenland, whose data licences could
not be confirmed; the tests that need such services build small made-up
answers in code. Not affiliated with or endorsed by any of these offices.
