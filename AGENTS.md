
# AI Agent Instructions for TESS-ExoClass-Fast

## Project Overview
This project was created with the goal of porting part of the TESS-ExoClass (TEC) pipeline by Christopher Burke that is responsible for producting the modshift summary page for a TESS SPOC TCE. 

## Scientific Context & Key Metrics
When writing logic or evaluating signals, prioritize the following:
- Compare the results produced by our pipeline statistical tests to the statistics produced by the TEC pipeline. This is always the ground truth.
- The statistical tests of interest are: "Pri", "Sec", "Ter", "Pos", "FA1", "FA2", "FRed", "Pri-Ter", "Pri-Pos", "Sec-Ter", "Sec-Pos", "Odd-Evn", "DMM", "Shape", "TAT"
- Table summarizing what these tests are: `inhouse/docs/stat_tests.md`.
- If you think you found a bug in the TEC pipeline, report before changing anything. We have to explore deeper these potential bugs.

## System Architecture & Deployment
- **Local Dev:** macOS Apple Silicon (M2 Max) with 96GB memory and using local LLMs.
- **Remote Compute:** Grace Hopper node with 240GB memory and using local (i.e., in the remote server) LLMs.

## Coding Standards
- Python environment: Handled via `uv/.venv`.
- Git Workflow: Feature branches must be used. Direct pushes to `main` are disallowed. Once you are done with a feature/issue/bug for which the branch was created, merge the branch to `main` but do not delete the branch.
- Keep a historical record of all changes in a `CHANGELOG.md` file. Detail major changes and milestones and their associated issues/commits.
- Place your test scripts under directories in `tests/agent`.
- Follow PEP 8 standards for Python code. Include docstrings (also module-level docstrings) and type hints for function arguments and return values. 

## Current Project Status & TODOs
- **Current Goal:** We are getting close, but still both plots and statistics are not matching the TEC pipeline.
- **Known Issues:** Sometimes the chi-square fit to secondary, tertiary, and positive data are not matching the TEC pipeline. We are working on this; sometimes it looks like the transit model fit that TEC applies is different; also the 2nd-row plot (i.e., the convolved signal) is not matching the TEC pipeline. We are working on this.

## Directory Structure
- `code/` - Contains TEC's pipeline code.
- `doc/` - Contains TEC's pipeline documentation.
- `inhouse/` - Contains our code and documentation.
- `inhouse/docs/` - Useful documentation. `inhouse/docs/running_tec_pipeline.md` explains how to run the TEC pipeline; `inhouse/docs/modshift_page.md` explains the modshift page that our code produces; `inhouse/docs/tec_page_wrapper.md` explains how to run the TEC pipeline wrapper code that we have written. We should probably name our code differently.
- `scripts/` - Shell scripts needed for environment installation, along with miscellaneous scripts. 
- `tests/` - Contains test scripts. `tests/agent` contains scripts created by AI agent.
- `runs/` - Output from running the code.
- `data/` - Contains inputs used to run either the TEC pipeline or our code (e.g., light curve files, CSV TCE tables, DV TCE FITS files). In `data/tec_run_inputs_10-15-2026_1056.csv` there is a set of TCEs to compare outputs/results from running our code vs running the TEC pipeline.