"""
Given a SPOC DV TCE table obtained from sources like the MAST (https://archive.stsci.edu/tess/bulk_downloads/bulk_downloads_tce.html),
creates an input TCE table for the modshift port ofpipeline.
"""

#%% imports

# 3rd party
import pandas as pd
from pathlib import Path
import re
from tqdm import tqdm

#%%

dv_spoc_tce_tbls = [
    (Path('/Users/msaragoc/Downloads/tess2019199201929-s0014-s0086_dvr-tcestats.csv'), {'mode': '2min'}),
    (Path('/Users/msaragoc/Downloads/tess2018206190142-s0001-s0096_dvr-tcestats.csv'), {'mode': '2min'}),
]

#%% create input tables from SPOC DV TCE tables

def get_metadata_from_spoc_dv_table_filename(filename: str) -> dict:
    """
        # Define the regex pattern with named groups
        # ^                 : Start of string
        # (?P<mission>...)  : Captures "tess"
        # (?P<timestamp>...): Captures the 13-digit timestamp/ID
        # -(?P<start>...)   : Captures the start sector (e.g., s0001)
        # -(?P<end>...)     : Captures the end sector (e.g., s0096)
        # _(?P<type>...)    : Captures the file type (e.g., dvr-tcestats)
        # \.(?P<ext>...)    : Captures the file extension (e.g., csv)
        # $                 : End of string
    """

    pattern = r"^(?P<mission>[a-zA-Z]+)(?P<timestamp>\d+)-(?P<start_sector>s\d+)-(?P<end_sector>s\d+)_(?P<type>[a-zA-Z0-9-]+)\.(?P<ext>[a-zA-Z0-9]+)$"

    match = re.match(pattern, filename)

    if match:
        # Extract all components as a dictionary
        components = match.groupdict()
        
        print("Full Dictionary:", components)
        print("-" * 30)
        print(f"Mission:      {components['mission']}")
        print(f"Timestamp:    {components['timestamp']}")
        print(f"Start Sector: {components['start_sector']}")
        print(f"End Sector:   {components['end_sector']}")
        print(f"File Type:    {components['type']}")
        print(f"Extension:    {components['ext']}")
    else:
        raise ValueError(f"Filename {filename} did not match the expected format.")

    return components

columns = ['ticid', 'tce_plnt_num']
for dv_spoc_tce_tbl, add_metadata in tqdm(dv_spoc_tce_tbls, desc='Iterating on SPOC DV table', total=len(dv_spoc_tce_tbls), unit='table'):

    # get sector run from filename
    filename_metadata = get_metadata_from_spoc_dv_table_filename(dv_spoc_tce_tbl.name)

    # read in the SPOC DV TCE table
    dv_spoc_tce_tbl_df = pd.read_csv(dv_spoc_tce_tbl, sep=',', comment='#', usecols=columns)

    dv_spoc_tce_tbl_df.rename(columns={'ticid': 'target_id'}, inplace=True)

    dv_spoc_tce_tbl_df['sector_run'] = f'{int(filename_metadata["start_sector"][1:])}-{int(filename_metadata["end_sector"][1:])}'
    dv_spoc_tce_tbl_df['mode'] = add_metadata['mode']

    dv_spoc_tce_tbl_df['uid'] = dv_spoc_tce_tbl_df.apply(lambda x: f'{x["target_id"]}-{x["tce_plnt_num"]}-S{x["sector_run"]}' , axis=1)

    dv_spoc_tce_tbl_df.drop(columns=['tce_plnt_num'], inplace=True)

    dv_spoc_tce_tbl_df.set_index('uid', inplace=True)

    new_fp = Path(dv_spoc_tce_tbl.parent, f'{dv_spoc_tce_tbl.stem}-input-tce-table.csv')
    dv_spoc_tce_tbl_df.to_csv(new_fp, index=True)
    print(f'Wrote {new_fp}')

