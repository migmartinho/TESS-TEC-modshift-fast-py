"""
Create a sample of S14-S86 for testing the port.
Sample size: 1000 TCEs
Sample 250 TCEs from each Tier (1-3) and flux triage.
"""

#%% imports

import pandas as pd
from pathlib import Path
import re
from datetime import datetime

#%%

def get_sector_id_from_srun_name(sector_run_dir: Path) -> str:

    # get sector id
    singlesector_re_search = re.search('Sector_[0-9]*', sector_run_dir.name)
    singlesector_re_search_nounderscore = re.search('Sector[0-9]*', sector_run_dir.name)

    # multisector_re_search = re.search('MultiSector_[0-9]*_[0-9]*', sector_run_dir.name)
    multisector_re_search2 = re.search('Sector_[0-9]*_[0-9]+', sector_run_dir.name)
    multisector_re_search3 = re.search(r"Sector(\d+)[-_](\d+)", sector_run_dir.name)
    multisector_re_search4 = re.search(r"s(\d+)-(\d+)", sector_run_dir.name)

    if singlesector_re_search and not multisector_re_search2:  #  and not multisector_re_search2:
        sector_run_id = str(int(singlesector_re_search.group().split('_')[-1]))
    elif singlesector_re_search_nounderscore and not multisector_re_search2 and not multisector_re_search3:
        sector_run_id = str(int(singlesector_re_search_nounderscore.group()[6:]))
    elif multisector_re_search2:
        sector_run_id = '-'.join([str(int(el)) for el in multisector_re_search2.group().split('_')[1:]])
    elif multisector_re_search3:
        sector_run_id = f'{int(multisector_re_search3.group(1))}-{int(multisector_re_search3.group(2))}'
    elif multisector_re_search4:
        sector_run_id = sector_run_dir.name[1:]
    else:
        raise ValueError(f'No matching pattern found for sector run in {sector_run_dir.name}')

    return sector_run_id

def read_parse_process_tec_tbl(tbl_fp: Path, sector_run_id: str, columns_in_tbl: list[str], sep: str) -> pd.DataFrame:

    t_tbl = pd.read_csv(tbl_fp, names=columns_in_tbl, sep=sep)

    # add sector id
    t_tbl['sector_run'] = sector_run_id

    # set unique id
    t_tbl['uid'] = t_tbl[['target_id', 'tce_plnt_num', 'sector_run']].apply(lambda x: f'{x["target_id"]}-{x["tce_plnt_num"]}-S{x["sector_run"]}', axis=1)

    return t_tbl

#%% read and parse tables

rnd_seed = 42
save_fp = Path('/Users/msaragoc/Projects/TESS-ExoClass/data/tess-spoc-2min-tces_sample-1k_uniform-sampling-250-per-set_11-3-2026_1517.csv')
tec_srun_dir = Path('/Users/msaragoc/Projects/exoplanet_transit_classification/data/ephemeris_tables/tess/tec/tec_spoc_2min/sector_run_results/s14-86')

flux_triage_cols = ['target_id', 'tce_plnt_num', 'tec_fluxtriage_pass', 'tec_fluxtriage_comment']
tier2_cols = ['target_id', 'tce_plnt_num', 'priority_rank', 'known_flag', 'fail_flags_bits', 'fail_flags_descr']
tier1_cols = ['target_id', 'tce_plnt_num', 'priority_rank', 'known_flag']

# get sector run ID
sector_run_id = get_sector_id_from_srun_name(tec_srun_dir)
print(f'Sector run ID: {sector_run_id}')

ft_tbl_fp = tec_srun_dir / 'spoc_fluxtriage_sector-14-86_20250520.txt'
t2_tbl_fp = tec_srun_dir / 'spoc_ranking_Tier2_sector-14-86_20250520.txt'
t1_tbl_fp = tec_srun_dir / 'spoc_ranking_Tier1_sector-14-86_20250520.txt'

# read and parse Tier 2 table
t2_tbl = read_parse_process_tec_tbl(t2_tbl_fp, sector_run_id, tier2_cols, ' ')

# read and parse Tier 1 table
t1_tbl = read_parse_process_tec_tbl(t1_tbl_fp, sector_run_id, tier1_cols, ' ')

# readand parse flux triage table
ft_tbl = read_parse_process_tec_tbl(ft_tbl_fp, sector_run_id, flux_triage_cols, r'\s+')

#%% get Tier 3 by exclusion

tce_uid_pass_ft =  ft_tbl[ft_tbl['tec_fluxtriage_pass'] == 1]['uid'].to_list()
print(f'Number of TCEs passing flux triage: {len(tce_uid_pass_ft)}')
print(f'Number of TCEs that did not pass flux triage: {len(ft_tbl) - len(tce_uid_pass_ft)}')

tce_uid_tier2 = t2_tbl['uid'].to_list()
print(f'Number of TCEs in Tier 2: {len(tce_uid_tier2)}')

tce_uid_tier1 = t1_tbl['uid'].to_list()
print(f'Number of TCEs in Tier 1: {len(tce_uid_tier1)}')

tce_uid_tier3 = list(set(tce_uid_pass_ft) - set(tce_uid_tier1) - set(tce_uid_tier2))
print(f'Number of TCEs in Tier 3: {len(tce_uid_tier3)}')

#%% sample TCEs per tier

n_tce_per_set = 250

assert len(tce_uid_tier3) >= n_tce_per_set, f'Number of TCEs in Tier 3 is less than {n_tce_per_set}'
assert len(tce_uid_tier2) >= n_tce_per_set, f'Number of TCEs in Tier 2 is less than {n_tce_per_set}'
assert len(tce_uid_tier1) >= n_tce_per_set, f'Number of TCEs in Tier 1 is less than {n_tce_per_set}'

t1_tbl_sample = t1_tbl.sample(n_tce_per_set, random_state=rnd_seed, replace=False)
t2_tbl_sample = t2_tbl.sample(n_tce_per_set, random_state=rnd_seed, replace=False)
t3_tbl_sample = ft_tbl[ft_tbl['uid'].isin(tce_uid_tier3)].sample(n_tce_per_set, random_state=rnd_seed, replace=False)
ft_tbl_nopass_sample = ft_tbl[~ft_tbl['uid'].isin(tce_uid_pass_ft)].sample(n_tce_per_set, random_state=rnd_seed, replace=False)

t1_tbl_sample['sampled_set'] = 'Tier 1'
t2_tbl_sample['sampled_set'] = 'Tier 2'
t3_tbl_sample['sampled_set'] = 'Tier 3'
ft_tbl_nopass_sample['sampled_set'] = 'Flux Triage (no pass)'

#%% combine samples into one table

sample_tbl =  pd.concat([t1_tbl_sample, t2_tbl_sample, t3_tbl_sample, ft_tbl_nopass_sample], ignore_index=True)
sample_tbl.set_index('uid', inplace=True)

# add data collection mode
sample_tbl['mode'] = '2min'

# add metadata to table
with open(save_fp, 'w') as f:
    f.write(f'# Generated by {Path(__file__).name}\n')
    f.write(f'# Timestamp: {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}\n')
    f.write(f'# Goal: Create a sample of {n_tce_per_set} TCEs per set from the TESS SPOC 2-min TCEs to evalute modshift port vs TEC results.\n')
    f.write(f'# Source data directory: {tec_srun_dir}\n')
    f.write(f'# Random seed: {rnd_seed}\n')
    f.write(f'# Sector run ID: {sector_run_id}\n')
    f.write(f'# Requested number of TCEs per set: {n_tce_per_set}\n')
    f.write(f'# Number of TCEs in Tier 1: {len(tce_uid_tier1)}\n')
    f.write(f'# Number of TCEs in Tier 2: {len(tce_uid_tier2)}\n')
    f.write(f'# Number of TCEs in Tier 3: {len(tce_uid_tier3)}\n')

    sample_tbl.to_csv(f, index=True)
