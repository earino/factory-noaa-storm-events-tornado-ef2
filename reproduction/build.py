import pathlib
import re
from urllib.parse import urljoin, unquote

import pandas as pd
from bs4 import BeautifulSoup

from source_io import fetch

DIR_URL = 'https://www.ncei.noaa.gov/pub/data/swdi/stormevents/csvfiles/'
ARCHIVE_RE = re.compile(r'^StormEvents_details-ftp_v1[.]0_d([0-9]{4})_c([0-9]{8})[.]csv[.]gz$', re.I)
YEARS = list(range(2007, 2026))
REQUIRED = ['EVENT_TYPE', 'TOR_F_SCALE', 'EVENT_ID', 'STATE', 'CZ_NAME', 'CZ_TYPE', 'WFO', 'BEGIN_DATE_TIME', 'MONTH_NAME', 'BEGIN_LAT', 'BEGIN_LON', 'SOURCE']
VALID_SCALES = {'EF0', 'EF1', 'EF2', 'EF3', 'EF4', 'EF5'}
POSITIVE_SCALES = {'EF2', 'EF3', 'EF4', 'EF5'}
FEATURES = ['STATE', 'CZ_NAME', 'CZ_TYPE', 'WFO', 'BEGIN_DATE_TIME', 'MONTH_NAME', 'BEGIN_LAT', 'BEGIN_LON', 'SOURCE']
TARGET = 'ef2_plus'
OUTPUT_COLUMNS = ['event_id', 'BEGIN_DATE_TIME'] + [c for c in FEATURES if c != 'BEGIN_DATE_TIME'] + [TARGET]
STATE_NAMES = {'ALABAMA', 'ALASKA', 'ARIZONA', 'ARKANSAS', 'CALIFORNIA', 'COLORADO', 'CONNECTICUT', 'DELAWARE', 'DISTRICT OF COLUMBIA', 'FLORIDA', 'GEORGIA', 'HAWAII', 'IDAHO', 'ILLINOIS', 'INDIANA', 'IOWA', 'KANSAS', 'KENTUCKY', 'LOUISIANA', 'MAINE', 'MARYLAND', 'MASSACHUSETTS', 'MICHIGAN', 'MINNESOTA', 'MISSISSIPPI', 'MISSOURI', 'MONTANA', 'NEBRASKA', 'NEVADA', 'NEW HAMPSHIRE', 'NEW JERSEY', 'NEW MEXICO', 'NEW YORK', 'NORTH CAROLINA', 'NORTH DAKOTA', 'OHIO', 'OKLAHOMA', 'OREGON', 'PENNSYLVANIA', 'RHODE ISLAND', 'SOUTH CAROLINA', 'SOUTH DAKOTA', 'TENNESSEE', 'TEXAS', 'UTAH', 'VERMONT', 'VIRGINIA', 'WASHINGTON', 'WEST VIRGINIA', 'WISCONSIN', 'WYOMING', 'AMERICAN SAMOA', 'GUAM', 'NORTHERN MARIANA ISLANDS', 'PUERTO RICO', 'VIRGIN ISLANDS', 'U.S. VIRGIN ISLANDS', 'UNITED STATES VIRGIN ISLANDS'}
STATE_ABBRS = {'AL', 'AK', 'AZ', 'AR', 'CA', 'CO', 'CT', 'DE', 'DC', 'FL', 'GA', 'HI', 'ID', 'IL', 'IN', 'IA', 'KS', 'KY', 'LA', 'ME', 'MD', 'MA', 'MI', 'MN', 'MS', 'MO', 'MT', 'NE', 'NV', 'NH', 'NJ', 'NM', 'NY', 'NC', 'ND', 'OH', 'OK', 'OR', 'PA', 'RI', 'SC', 'SD', 'TN', 'TX', 'UT', 'VT', 'VA', 'WA', 'WV', 'WI', 'WY', 'PR', 'VI', 'GU', 'AS', 'MP'}
US_STATE_VALUES = STATE_NAMES | STATE_ABBRS


def _bounded(value, limit=4000):
    text = str(value)
    if len(text) <= limit:
        return text
    return text[:limit] + '...[truncated]'


def _as_path(result):
    if isinstance(result, (tuple, list)) and result:
        result = result[0]
    return pathlib.Path(result)


def _parse_event_dt(series):
    out = pd.to_datetime(series, format='%d-%b-%y %H:%M:%S', errors='coerce')
    if out.isna().any():
        alt = pd.to_datetime(series, errors='coerce')
        out = out.where(out.notna(), alt)
    return out


def build(output: pathlib.Path, cache: pathlib.Path):
    output = pathlib.Path(output)
    cache = pathlib.Path(cache)
    public_dir = output / 'public'
    private_dir = output / 'private'
    public_dir.mkdir(parents=True, exist_ok=True)
    private_dir.mkdir(parents=True, exist_ok=True)

    checks = []

    def add_check(check, observed, expected, passed, kind=None):
        item = {'check': check, 'observed': str(observed), 'expected': str(expected), 'passed': bool(passed)}
        if kind is not None:
            item['kind'] = kind
        checks.append(item)
        return item

    index_path = _as_path(fetch(DIR_URL, cache, 'stormevents_csvfiles_index.html'))
    index_text = index_path.read_text(encoding='utf-8', errors='replace')
    soup = BeautifulSoup(index_text, 'lxml')
    details = {}
    link_names = []
    for a in soup.find_all('a', href=True):
        href = a['href']
        name = unquote(href.split('?')[0].split('#')[0].rstrip('/').split('/')[-1])
        if not name:
            continue
        link_names.append(name)
        match = ARCHIVE_RE.match(name)
        if match:
            year = int(match.group(1))
            stamp = match.group(2)
            if year not in details or stamp > details[year][0]:
                details[year] = (stamp, name)
    missing_years = [y for y in YEARS if y not in details]
    add_check('Directory listing has one details archive for each frozen data year', 'years found: ' + str(sorted(details.keys())) + '; missing: ' + str(missing_years), 'details archives for every year 2007 through 2025', len(missing_years) == 0)
    if missing_years:
        raise AssertionError(_bounded('Missing details archives for years ' + str(missing_years) + '; directory links include ' + str(link_names[:80])))

    selected = {y: details[y][1] for y in YEARS}
    selected_ok = all(ARCHIVE_RE.match(selected[y]) is not None for y in YEARS)
    add_check('Selected the latest creation stamp in the listing for each data year', '; '.join(str(y) + ':' + selected[y] for y in YEARS), 'latest cYYYYMMDD details archive per data year in the current listing', selected_ok)

    headers_by_year = {}
    frames = []
    n_tornado = 0
    n_unknown_scale = 0
    n_non_us_state = 0
    n_bad_time = 0
    n_bad_location = 0
    tornado_by_year = {}
    kept_by_year = {}

    for year in YEARS:
        filename = selected[year]
        url = urljoin(DIR_URL, filename)
        path = _as_path(fetch(url, cache, filename))
        header = list(pd.read_csv(path, compression='gzip', nrows=0).columns)
        headers_by_year[year] = header
        missing_columns = [c for c in REQUIRED if c not in header]
        if missing_columns:
            raise AssertionError(_bounded('Selected archive member ' + filename + ' is missing required columns ' + str(missing_columns) + '; observed headers ' + str(header)))

        year_tornado = 0
        year_kept = 0
        reader = pd.read_csv(path, compression='gzip', usecols=REQUIRED, dtype=str, keep_default_na=False, chunksize=200000)
        for chunk in reader:
            evt = chunk['EVENT_TYPE'].str.strip().str.casefold()
            tornado = chunk.loc[evt.eq('tornado')].copy()
            year_tornado += len(tornado)
            if tornado.empty:
                continue
            dt = _parse_event_dt(tornado['BEGIN_DATE_TIME'])
            scale = tornado['TOR_F_SCALE'].str.strip().str.upper()
            state = tornado['STATE'].str.strip().str.upper()
            lat = pd.to_numeric(tornado['BEGIN_LAT'], errors='coerce')
            lon = pd.to_numeric(tornado['BEGIN_LON'], errors='coerce')
            valid_scale = scale.isin(VALID_SCALES)
            state_ok = state.isin(US_STATE_VALUES)
            time_ok = dt.notna()
            loc_ok = lat.notna() & lon.notna() & (lat >= -90) & (lat <= 90) & (lon >= -180) & (lon <= 180)
            n_unknown_scale += int((~valid_scale).sum())
            n_non_us_state += int((~state_ok).sum())
            n_bad_time += int((~time_ok).sum())
            n_bad_location += int((~loc_ok).sum())
            keep = valid_scale & state_ok & time_ok & loc_ok
            kept = tornado.loc[keep].copy()
            if kept.empty:
                continue
            eid = kept['EVENT_ID'].str.strip()
            if eid.eq('').any():
                raise AssertionError(_bounded('Selected archive member ' + filename + ' has blank EVENT_ID for included tornado rows; observed headers ' + str(header)))
            kept_dt = dt.loc[keep]
            frame = pd.DataFrame({
                'event_id': 'd' + str(year) + '-' + eid.astype(str),
                'BEGIN_DATE_TIME': kept_dt.dt.strftime('%Y-%m-%dT%H:%M:%S'),
                'STATE': kept['STATE'].str.strip().str.upper(),
                'CZ_NAME': kept['CZ_NAME'].str.strip(),
                'CZ_TYPE': kept['CZ_TYPE'].str.strip().str.upper(),
                'WFO': kept['WFO'].str.strip().str.upper(),
                'MONTH_NAME': kept['MONTH_NAME'].str.strip(),
                'BEGIN_LAT': lat.loc[keep].astype(float),
                'BEGIN_LON': lon.loc[keep].astype(float),
                'SOURCE': kept['SOURCE'].str.strip(),
                TARGET: scale.loc[keep].isin(POSITIVE_SCALES).astype(int),
            })
            frames.append(frame[OUTPUT_COLUMNS])
            year_kept += len(frame)
        tornado_by_year[year] = year_tornado
        kept_by_year[year] = year_kept
        n_tornado += year_tornado

    add_check('Selected archive members contain every required publisher field', 'checked ' + str(len(headers_by_year)) + ' files; all required columns present', 'required columns ' + str(REQUIRED), len(headers_by_year) == len(YEARS))
    add_check('Tornado rows found in selected archives', 'total ' + str(n_tornado) + '; by year ' + str(tornado_by_year), 'at least one tornado row in each data year', all(v > 0 for v in tornado_by_year.values()))
    if not frames:
        raise AssertionError('No rows survived the frozen tornado population filters')
    combined = pd.concat(frames, ignore_index=True)
    add_check('Rows retained after frozen population filters', 'total ' + str(len(combined)) + '; by year ' + str(kept_by_year), 'at least one retained row in each data year', all(v > 0 for v in kept_by_year.values()))

    actual_columns = list(combined.columns)
    add_check('Constructed columns exactly match declared IDs, time, features, and target', str(actual_columns), str(OUTPUT_COLUMNS), actual_columns == OUTPUT_COLUMNS)

    label_values = sorted(int(v) for v in combined[TARGET].unique().tolist())
    add_check('Target column contains binary 0/1 labels', str(label_values) + '; unknown or blank TOR_F_SCALE excluded ' + str(n_unknown_scale), '[0, 1] with both classes present', label_values == [0, 1])

    dup_ids = combined.loc[combined['event_id'].duplicated(), 'event_id'].tolist()
    add_check('Stable event_id values are unique across the full population', str(len(dup_ids)) + ' duplicates; sample ' + str(dup_ids[:10]), '0 duplicate event_id values', len(dup_ids) == 0)

    nonempty = {c: int(combined[c].astype(str).str.strip().ne('').sum()) for c in FEATURES}
    missing = {c: int(combined[c].astype(str).str.strip().eq('').sum()) for c in FEATURES}
    empty_features = [c for c in FEATURES if nonempty[c] == 0]
    add_check('Declared feature columns are populated from source fields', 'nonempty counts ' + str(nonempty) + '; missing counts ' + str(missing), 'every declared feature has at least one nonempty value; missingness is retained, not imputed as zero', len(empty_features) == 0)
    if empty_features:
        raise AssertionError(_bounded('Declared feature columns have no nonempty source values: ' + str(empty_features) + '; selected archive members ' + str(selected) + '; observed headers ' + str(headers_by_year)))

    included_states = sorted(combined['STATE'].unique().tolist())
    add_check('Included STATE values are U.S. state or territory values', 'distinct ' + str(len(included_states)) + ': ' + str(included_states[:60]) + '; non-U.S. tornado rows excluded ' + str(n_non_us_state), 'subset of frozen U.S. state/territory names or postal abbreviations', set(included_states).issubset(US_STATE_VALUES))

    add_check('Included rows have parsed BEGIN_DATE_TIME', 'included ' + str(len(combined)) + '; excluded parse failures among tornado rows ' + str(n_bad_time), 'every included row has a nonempty parsed local event time', combined['BEGIN_DATE_TIME'].str.len().gt(0).all())

    lat_min = float(combined['BEGIN_LAT'].min())
    lat_max = float(combined['BEGIN_LAT'].max())
    lon_min = float(combined['BEGIN_LON'].min())
    lon_max = float(combined['BEGIN_LON'].max())
    add_check('BEGIN_LAT and BEGIN_LON are decimal degrees within valid global ranges', 'lat [' + str(lat_min) + ', ' + str(lat_max) + ']; lon [' + str(lon_min) + ', ' + str(lon_max) + ']; excluded bad or missing coordinate rows ' + str(n_bad_location), 'degrees within [-90, 90] and [-180, 180]', (lat_min >= -90 and lat_max <= 90 and lon_min >= -180 and lon_max <= 180), kind='unit')

    dt_all = pd.to_datetime(combined['BEGIN_DATE_TIME'], errors='coerce')
    train_mask = (dt_all >= pd.Timestamp('2007-01-01')) & (dt_all < pd.Timestamp('2019-01-01'))
    eval_mask = (dt_all >= pd.Timestamp('2019-01-08')) & (dt_all < pd.Timestamp('2022-01-01'))
    holdout_mask = (dt_all >= pd.Timestamp('2022-01-08')) & (dt_all < pd.Timestamp('2026-01-01'))
    embargo_eval = int(((dt_all >= pd.Timestamp('2019-01-01')) & (dt_all < pd.Timestamp('2019-01-08'))).sum())
    embargo_holdout = int(((dt_all >= pd.Timestamp('2022-01-01')) & (dt_all < pd.Timestamp('2022-01-08'))).sum())
    covered = int((train_mask | eval_mask | holdout_mask | ((dt_all >= pd.Timestamp('2019-01-01')) & (dt_all < pd.Timestamp('2019-01-08'))) | ((dt_all >= pd.Timestamp('2022-01-01')) & (dt_all < pd.Timestamp('2022-01-08')))).sum())
    add_check('All retained rows fall into a fixed split or the declared embargo', 'split rows ' + str(int(train_mask.sum()) + int(eval_mask.sum()) + int(holdout_mask.sum())) + '; embargo eval ' + str(embargo_eval) + '; embargo holdout ' + str(embargo_holdout) + '; retained total ' + str(len(combined)), 'no retained row outside the fixed windows', covered == len(combined))

    train = combined.loc[train_mask].copy()
    eval_df = combined.loc[eval_mask].copy()
    holdout = combined.loc[holdout_mask].copy()

    train_max = train['BEGIN_DATE_TIME'].max() if len(train) else ''
    eval_min = eval_df['BEGIN_DATE_TIME'].min() if len(eval_df) else ''
    eval_max = eval_df['BEGIN_DATE_TIME'].max() if len(eval_df) else ''
    holdout_min = holdout['BEGIN_DATE_TIME'].min() if len(holdout) else ''
    bounds_ok = (len(train) > 0 and len(eval_df) > 0 and len(holdout) > 0 and train_max < '2019-01-01T00:00:00' and eval_min >= '2019-01-08T00:00:00' and eval_max < '2022-01-01T00:00:00' and holdout_min >= '2022-01-08T00:00:00')
    add_check('Fixed half-open split windows are nonempty and honor 7-day embargoes', 'train ' + str(len(train)) + ' max ' + str(train_max) + '; eval ' + str(len(eval_df)) + ' min ' + str(eval_min) + ' max ' + str(eval_max) + '; holdout ' + str(len(holdout)) + ' min ' + str(holdout_min) + '; dropped embargo rows eval ' + str(embargo_eval) + ' holdout ' + str(embargo_holdout), 'nonempty train, eval and holdout; train before 2019; eval from 2019-01-08 to before 2022; holdout from 2022-01-08 onward', bounds_ok)

    pos_counts = {'train': int(train[TARGET].sum()), 'eval': int(eval_df[TARGET].sum()), 'holdout': int(holdout[TARGET].sum())}
    total_counts = {'train': len(train), 'eval': len(eval_df), 'holdout': len(holdout)}
    add_check('Every split has positive and negative labels', 'positive counts ' + str(pos_counts) + ' of ' + str(total_counts), 'positive count greater than zero and negative count greater than zero in each split', all(0 < pos_counts[k] < total_counts[k] for k in pos_counts))

    for frame in (train, eval_df, holdout):
        frame.sort_values(['BEGIN_DATE_TIME', 'event_id'], kind='mergesort', inplace=True)
        frame.reset_index(drop=True, inplace=True)
    sort_ok = all(frame['BEGIN_DATE_TIME'].is_monotonic_increasing for frame in (train, eval_df, holdout))
    id_unique = all(frame['event_id'].is_unique for frame in (train, eval_df, holdout))
    add_check('Each split is sorted deterministically by event time and event_id', 'time monotonic ' + str(sort_ok) + '; ids unique ' + str(id_unique), 'ascending BEGIN_DATE_TIME then event_id', sort_ok and id_unique)

    train.to_csv(public_dir / 'train.csv', index=False, columns=OUTPUT_COLUMNS)
    eval_df.to_csv(public_dir / 'eval.csv', index=False, columns=OUTPUT_COLUMNS)
    holdout.to_csv(private_dir / 'holdout.csv', index=False, columns=OUTPUT_COLUMNS)

    written = [str(public_dir / 'train.csv'), str(public_dir / 'eval.csv'), str(private_dir / 'holdout.csv')]
    add_check('Three declared CSV paths are written', '; '.join(written), 'public/train.csv, public/eval.csv, private/holdout.csv', all(pathlib.Path(p).exists() for p in written))

    failures = [c for c in checks if not c['passed']]
    if failures:
        raise AssertionError(_bounded('; '.join(c['check'] + ': observed ' + c['observed'] + '; expected ' + c['expected'] for c in failures)))
    return checks
