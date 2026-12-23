# Data licences and credits

The MIT licence in `LICENSE` covers the code only. The data below belongs to its owners and keeps its own licence. The git
repository holds none of it; the release zip does, in `data/`. Every licence allows that, on the conditions shown.
Terms checked on the official pages on 22 December 2026. This is a summary, not legal advice.

| Dataset | Files in the zip (`data/raw/open/`) | Licence | May we share it? |
|---|---|---|---|
| Copernicus DEM GLO-30, tile N11 E076 | `Copernicus_DSM_10_N11_00_E076_00_DEM.tif` | [Copernicus WorldDEM-30 licence](https://docs.sentinel-hub.com/api/latest/static/files/data/dem/resources/license/License-COPDEM-30.pdf) (full, free and open) | Yes, with the two notices and the liability sentence below |
| ESA WorldCover 10 m 2021 v200, tile N09 E075 | `ESA_WorldCover_10m_2021_v200_N09E075_Map.tif` | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) ([terms](https://esa-worldcover.org/en/data-access)) | Yes, with credit |
| OpenStreetMap, box A + 1 km, 21 Dec 2026 | `osm.json` | [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/) ([terms](https://www.openstreetmap.org/copyright)) | Yes, with credit; databases made from it must stay under the ODbL |
| Open-Meteo historical weather, 2012 to 2026 | `openmeteo_hourly.csv` | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) ([terms](https://open-meteo.com/en/licence)) | Yes, with credit, a link and a note of changes |
| NASA FIRMS VIIRS 375 m active fires, 2012 to 2026 | `firms_viirs.csv` | No restriction: NASA mission data is CC0 unless marked otherwise ([terms](https://www.earthdata.nasa.gov/engage/open-data-services-software-policies/data-use-guidance)) | Yes; NASA asks for credit, and for its guidelines to be passed on with near-real-time data |
| Copernicus Sentinel-2 photo, 22 Jan 2026 | `satellite_box.jpg`, `satellite_around.jpg` | [Copernicus Sentinel data legal notice](https://sentinels.copernicus.eu/documents/247904/690755/Sentinel_Data_Legal_Notice) (free, full and open) | Yes, with the notice below |

## Credits

**Copernicus DEM.** Original tile: © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under
COPERNICUS by the European Union and ESA; all rights reserved.
Heights, slopes and pictures made from it: produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014 and © Airbus Defence
and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved.
The organisations in charge of the Copernicus programme by law or by delegation do not incur any liability for any use of
the Copernicus WorldDEM-30. Anyone who passes this data on must pass on these notices too.
Downloaded through OpenTopography, https://doi.org/10.5069/G9028PQB. Dataset: https://doi.org/10.5270/ESA-c5d3d65.

**ESA WorldCover.** © ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data (2021) processed by ESA
WorldCover consortium. Zanaga, D., Van De Kerchove, R., Daems, D., De Keersmaecker, W., Brockmann, C., Kirches, G.,
Wevers, J., Cartus, O., Santoro, M., Fritz, S., Lesiv, M., Herold, M., Tsendbazar, N.E., Xu, P., Ramoino, F., Arino, O.,
2022. ESA WorldCover 10 m 2021 v200. https://doi.org/10.5281/zenodo.7254221

**OpenStreetMap.** © OpenStreetMap contributors, https://www.openstreetmap.org/copyright. Contains information from
OpenStreetMap, which is made available under the Open Database License (ODbL).
These files in the zip are made partly from it (roads, water, buildings, villages) and are therefore **also offered under
the ODbL 1.0**: `data/raw/open_core/vegetation.csv`, `settlement.npy` and `villages.json`, and
`data/processed/nilgiris/grid_stack.npz`. The fire-risk model in `models/` was trained with distance to OpenStreetMap roads as one
of its inputs.

**Open-Meteo.** [Weather data by Open-Meteo.com](https://open-meteo.com/), CC BY 4.0, from the ERA5 and ERA5-Land
reanalyses of the Copernicus Climate Change Service (ECMWF): https://doi.org/10.24381/cds.adbb2d47 and
https://doi.org/10.24381/cds.e2161bac. Changes: turned into daily values and 10-minute steps.

**NASA FIRMS.** We acknowledge the use of data from the NASA LANCE FIRMS (https://earthdata.nasa.gov/firms), part of the
NASA Earth Science Data and Information System (ESDIS). The data is provided "as is" and users bear all responsibility and
liability for their use of it; see the LANCE disclaimer, https://www.earthdata.nasa.gov/data/projects/lance. 1,252 of the
11,124 rows are near-real-time (`version` 2.0NRT). Changes: merged from three satellites, other heat sources removed.
NASA does not endorse this project.

**Sentinel-2.** Contains modified Copernicus Sentinel data 2026 (scene S2B_43PFN_20260122_0_L2A, through Earth Search on
AWS). Used for drawing only.

**Pictures in `docs/EmberMind_slides.pptx`** are drawn from the Nilgiris map, so the Copernicus DEM, WorldCover, OpenStreetMap and Sentinel-2
credits above apply to them. They contain nothing from the organisers' files; the deck does quote result numbers.

None of these organisations endorses this project. Fuel moisture, fuel and unit parameters are ASSUMED (see
`docs/methodology.md`). The organisers' datasets came without a licence: they, and every
file built from them, are not included here and must not be shared without the organisers' permission.

## Software

Stored in the project: photos and tree models from Poly Haven, CC0, for the realistic look (`static/look/`, list in its `CREDITS.md`).
Stored in the project: three.js 0.159.0 (`fireline/scene3d/three.min.js`), MIT, text in `three.LICENSE.txt` beside it.

Installed by `pip install -r requirements.txt`, not included here. All of them can be used with MIT code:

| Licence | Packages |
|---|---|
| MIT | plotly, pytest, kaleido, truststore |
| BSD | numpy, scipy, pandas, scikit-learn, rasterio, imageio, imageio-ffmpeg |
| Apache 2.0 | streamlit, requests |

The packages these install in turn are MIT, BSD, Apache 2.0, PSF, MIT-CMU or MPL 2.0 (certifi). `imageio-ffmpeg` comes with a ready-made
ffmpeg program that has its own GPL licence. Only `scripts/make_video.py` uses it, as a separate program, and we don't share it.
