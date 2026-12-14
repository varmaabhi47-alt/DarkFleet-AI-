# SAR training/evaluation data sources and licensing

This is an engineering diligence note, not legal advice. Re-check each dataset's current terms at download and before redistribution or commercial deployment.

## Candidate sources

| Source | What it provides | Current licensing/access assessment | Project decision |
|---|---|---|---|
| Copernicus Sentinel-1 GRD | Global SAR scenes and metadata; suitable imagery source for DarkFleet processing | Copernicus states Sentinel data are free, full and open, including use and redistribution subject to its Sentinel Data Legal Notice. CDSE portal content other than Sentinel data can have separate non-commercial restrictions. Registration is required for EO data access/download. | Preferred imagery source. Preserve attribution and the original product identifiers. Do not treat every CDSE portal asset or third-party layer as Sentinel data. |
| xView3 | Maritime SAR vessel detections and contextual labels, developed for dark-vessel/IUU research | The official challenge site describes a free/open large-scale dataset and says downloads require registration/login. The public overview inspected for this note does not establish a complete license grant for every image, label, derived product or model checkpoint. | High-priority research candidate, but do not assume commercial reuse, redistribution or model-weight rights until the actual download terms and accompanying notices are reviewed. |
| OSSDD / OpenSARShip-Ship-Detection-Dataset | Sentinel-1 GRD chips with vessel bounding-box annotations, metadata and a PyTorch dataset helper | The dataset card identifies CC-BY-NC-SA-4.0 for annotations, metadata and accompanying code. This is suitable for this project's stated non-commercial research prototype, subject to attribution and ShareAlike obligations; it is not commercial-use clearance. Underlying Sentinel imagery has separate Copernicus terms. The dataset includes VV/VH single-band chips, AABB/RBB pixel labels and official train/val/test splits. | Selected first labelled-SAR prototype dataset. Use only for non-commercial research; preserve attribution and ShareAlike obligations. No commercial use is intended or authorized by this project. |

## Important distinctions

- A license for Sentinel-1 source imagery does not automatically license annotations, derived datasets, pretrained weights, challenge submissions or third-party code.
- A repository's software license is not necessarily the dataset license.
- xView (the earlier overhead imagery challenge) is distinct from xView3 (the maritime SAR challenge). Do not transfer one challenge's terms to the other.
- Keep source URL, dataset release/version, download time, scene IDs, annotation provenance and exact license text with each dataset manifest.
- For each model, record its source-code license, pretrained checkpoint license, training-data license and any attribution/redistribution obligations independently.
- The `inspect-ossdd` command validates OSSDD chip/annotation files and emits pixel-space AABB manifests. It does not create WGS84 coordinates or feed the scene-level GeoJSON benchmark.

## Prototype dataset choice

OSSDD is the selected first labelled-SAR dataset for this non-commercial prototype. Its dataset card reports 15,197 Sentinel-1 amplitude patches and 55,759 ship annotations in VV/VH, with train/validation/test WebDataset shards and a ZIP archive. Start with a limited split or shard subset rather than downloading the entire corpus.

The new `inspect-ossdd` command validates the extracted folder layout and exports pixel-space AABB records. It intentionally does not convert pixels to WGS84: the published chip metadata does not provide a geographic affine transform per chip. The existing geospatial SAR benchmark remains a separate workflow.

## Links

- Copernicus Data Space terms: https://dataspace.copernicus.eu/terms-and-conditions
- Copernicus Sentinel-1 data documentation: https://documentation.dataspace.copernicus.eu/Data/SentinelMissions/Sentinel1.html
- Sentinel Data Legal Notice: https://sentinels.copernicus.eu/documents/247904/690755/Sentinel_Data_Legal_Notice
- xView3 challenge overview and dataset registration: https://iuu.xview.us/
- OSSDD dataset repository: https://huggingface.co/datasets/sylviaHoch/OpenSARShip-Ship-Detection-Dataset

## Operational recommendation

Use Sentinel-1 GRD for imagery acquisition. Prioritize xView3 as the first labelled maritime benchmark, but obtain and inspect its actual dataset terms before ingesting it. Keep OSSDD out of any commercial training/evaluation pipeline unless written permission or a compatible license is obtained. If xView3 terms cannot be established, use it only after legal review or build a separate annotation set from Sentinel-1 imagery under a documented annotation protocol.
