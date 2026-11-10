
# AI Agent Instructions for TESS-TEC-modshift-fast-py

## Project Overview
This project was created with the goal of porting part of the TESS-ExoClass (TEC) pipeline by Christopher Burke that is responsible for producting the modshift summary page for a TESS SPOC TCE. 

## Scientific Context & Key Metrics
When writing logic or evaluating signals, prioritize the following:
- Compare the results produced by our pipeline statistical tests to the statistics produced by the TEC pipeline. This is always the ground truth (exception for bugs/issues).
- If you think you found a bug in the TEC pipeline, report before changing anything. We have to explore deeper these potential bugs.
- The statistical tests of interest are: "Pri", "Sec", "Ter", "Pos", "FA1", "FA2", "FRed", "Pri-Ter", "Pri-Pos", "Sec-Ter", "Sec-Pos", "Odd-Evn", "DMM", "Shape", "TAT"
- Table summarizing what these tests are: `inhouse/docs/stat_tests.md`.
- A Threshold Crossing Event (TCE) is the base unit of analysis of a pipeline run. It is a transit-like signal detected by the TESS SPOC pipeline for a target in a given sector run. It should always be identified using the format <tic_id>-<planet-number>-S<sector-run>, where sector run can be a single number when the TCE comes from a single sector run (e.g., '6' for S6) or two numbers separated by a dash for a multisector run TCE (e.g., '14-86').

## System Architecture & Deployment
- **Local Dev:** macOS Apple Silicon (M2 Max) with 96GB memory and using local LLMs.
- **Remote Compute:** Grace Hopper node with 240GB memory and using local (i.e., in the remote server) LLMs.

## Running jobs
- Never allocate all resources to jobs. Keep at least 10% of resources free in the system for other processes like Ollama.

## Coding Standards
- Python environment: Handled via `uv/.venv`. Any package installation should be done using `uv add`. `pyproject.toml` is the centralized configuration file for this project.
- Git Workflow: Feature branches must be used. Direct pushes to `main` are disallowed. Once you are done with a feature/issue/bug for which the branch was created, merge the branch to `main` but do not delete the branch.
- Keep a historical record of all changes in a `CHANGELOG.md` file. Detail major changes and milestones and their associated issues/commits.
- Place your test scripts under directories in `tests/agent`.
- Follow PEP 8 standards for Python code. Include docstrings (also module-level docstrings) and type hints for function arguments and return values. 

## Current Project Status & TODOs
- **Current Goal:** Working through differences in modshift statistics and vet flips between the port and TEC pipelines for a population of 1k SPOC TCEs from multisector run S14-S86. We are getting close, but still plots and statistics are not matching the TEC pipeline for some TCEs (excluding issues due to bugs in TEC code).
- **Known Issues:** Some modshift statistics, especially the ones related to TAT and the chi-square fit to secondary, tertiary, and positive data are not matching the TEC pipeline. We are working on this.

## Outputs
- When creating CSV files, always add a header with metadata like timestamp, which script generated the CSV file, parameters used, and column definitiions. All header rows should start with "#".

## Directory Structure
- `code/` - Contains TEC's pipeline code. Treat the `code/` and `doc/` directories as strictly READ-ONLY. Do not attempt to refactor or modify the ground-truth TEC pipeline UNLESS I SAY SO.
- `doc/` - Contains TEC's pipeline documentation.
- `inhouse/` - Contains our code and documentation.
- `inhouse/docs/` - Useful documentation. `inhouse/docs/running_tec_pipeline.md` explains how to run the TEC pipeline; `inhouse/docs/modshift_page.md` explains the modshift page that our code produces; `inhouse/docs/inhouse_page_wrapper.md` explains how to run the TEC pipeline wrapper code that we have written.
- `scripts/` - Shell scripts needed for environment installation, along with miscellaneous scripts. 
- `tests/` - Contains test scripts. `tests/agent` contains scripts created by AI agent. Organize the scripts into subfolders based on what they do. Only write scripts to `inhouse` if these are general scripts for the modshift port pipeline.
- `runs/` - Output from running the code. Results of runs for both inhouse pipeline and TEC should be stored here and not any temporary directory. Only intermediate files and data should go into a temporary directory.
- `data/` - Contains inputs used to run either the TEC pipeline or our code (e.g., light curve files, CSV TCE tables, DV TCE FITS files). In `data/tec_run_inputs_10-15-2026_1056.csv` there is a set of TCEs to compare outputs/results from running our code vs running the TEC pipeline.

## Data Handling Guardrails
- Do not attempt to read or print the entirety of large FITS or CSV files. Use tools like pandas.read_csv(..., nrows=5) or astropy.io.fits.info() to inspect file structures.