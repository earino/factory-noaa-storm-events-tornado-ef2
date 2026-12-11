---
license: other
license_name: upstream-terms-preserved
license_link: LICENSE.md
task_categories:
- tabular-classification
configs:
- config_name: default
  data_files:
  - split: train
    path: extract/public/train.csv
  - split: validation
    path: extract/public/eval.csv
  - split: test
    path: extract/private/holdout.csv
---

<!-- dataset-factory:links -->
**Dataset Factory · v-ad2053fc8667430c**

[Dataset website](https://earino.github.io/factory-noaa-storm-events-tornado-ef2/versions/v-ad2053fc8667430c/) · [GitHub release](https://github.com/earino/factory-noaa-storm-events-tornado-ef2/releases/tag/v-ad2053fc8667430c) · [Hugging Face](https://huggingface.co/datasets/earino/factory-noaa-storm-events-tornado-ef2/tree/v-ad2053fc8667430c) · [Catalogue](https://earino.github.io/dataset-factory-site/)

Artifact: f3829a9bc32f47f205540b15ff914aaf86b74582df9ade380fc4bde38e5276ca
<!-- /dataset-factory:links -->

# Will a reported U.S. tornado be rated EF2 or stronger? Forward intensity prediction from Storm Events at first report

At the moment a U.S. tornado is first reported, will the post-event damage survey assign it an EF2 or stronger rating?

Derived from NOAA National Centers for Environmental Information (NCEI). This is not its official product.

Prediction time: BEGIN_DATE_TIME in local time, used as the first-report decision proxy because the publisher does not record a separate first-report timestamp; only fields reported at or before that instant are intended inputs.

Evaluation scope: `retrospective_research`. Public validation is development data. The downloadable labeled holdout is public; it is not cryptographically sealed. No final holdout benchmark score is claimed.

## Measured baseline

The existing runner was used unchanged on public validation. See `evaluation.json` for rows, controls, per-year results and limitations.

```json
{
  "full_model": {
    "auc": 0.6810770064513153,
    "brier": 0.10586899213534648
  },
  "majority_prior": {
    "auc": 0.5,
    "brier": 0.1091743416660266
  },
  "calendar_identity": {
    "auc": 0.593992032423769,
    "brier": 0.11896721950619919
  }
}
```

## Limitations

- The database does not record the first-report timestamp; BEGIN_DATE_TIME is used as a proxy, and some reports may have arrived after the event began.
- SOURCE is the reporting source recorded in Storm Data and may have been updated after the event; it is not guaranteed to be known at the exact start.
- Tornadoes in the same outbreak are correlated; the 7-day embargo reduces but does not eliminate cross-split dependence.
- EF ratings depend on damage surveys and on population/damage indicators; rural tornadoes may be underrated.
- Storm Data includes only events meeting reporting criteria, so the population is a selected sample of all tornadoes.
- Some Storm Data narratives incorporate third-party reports; this task uses only structured event fields and excludes narratives.
- The database is updated; pin a fixed cYYYYMMDD creation stamp for reproducibility.
- Pre-2007 F-scale events are excluded to avoid mixing scales.
- This is a current-vintage retrospective compilation, not a historical operational feed; it does not prove what was operationally available at the time.
- The current-vintage archive does not prove which fields were available at the historical first-report instant; feature timing is assumed from published field semantics.
- No separate first-report timestamp is published; BEGIN_DATE_TIME is an event-start proxy and some reports may have arrived later.
- SOURCE is the recorded reporting source and may have been updated after the event.
- EF ratings are post-survey and depend on damage surveys and population/damage indicators; rural tornadoes may be underrated.
- Storm Events includes only events meeting reporting criteria, so the population is a selected sample of all tornadoes.
- Tornadoes in the same outbreak are correlated; 7-day embargoes reduce but do not eliminate cross-split dependence.
- Archive creation stamps are current-vintage; selecting the latest cYYYYMMDD per data year is reproducible only for the listing used at build time.
- No persistence reference applies because tornado events are not repeated entities.
- Rows with blank or unknown TOR_F_SCALE are excluded rather than treated as negative labels.
- No uncertainty interval; observed differences do not establish universal headroom

## Loading and reproduction

Verify all downloaded files with `verify_dataset.py`. CSV splits live under `extract/`; `meta.json` declares the target and identifiers. `MANIFEST.json` binds data, source snapshot, code and measured evidence.

To reconstruct without network source drift, extract `source-snapshot.tar.gz` into a new cache directory, install `reproduction/requirements.txt` in an isolated Python environment, then run `python reproduction/dataset_run.py --output NEW_EMPTY_DIRECTORY --source-cache CACHE_DIRECTORY`. Compare the qualification artifact digest with this manifest. This performs full validation and baseline evaluation and may need worker resources.

See `LICENSE.md` for source terms and preserved attribution.
