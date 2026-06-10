# UBC Grade Distribution Scraper

Scrapes grade distribution data from the [UBC Tableau Dashboard v2](https://reports.im.it.ubc.ca/t/Learner/views/GradeDistributionReport/GradeDistributionReport?%3Aembed=y&%3AisGuestRedirectFromVizportal=y) and outputs CSV files matching the format in `tableau-dashboard-v2/`.

## Prerequisites

- **Network access**: The Tableau server is on UBC's internal network (`10.x.x.x`). You must be on-campus or connected via VPN.
- **Python 3.10+**

## Setup

```bash
pip install -r scraper/requirements.txt
```

## Usage

### 1. Discovery mode

First run discovery to inspect the dashboard's worksheets, filters, and parameters:

```bash
python scraper/scrape_tableau_v2.py --discover
```

This prints the available worksheet names, columns, filter options, and sample data. Use this to verify the dashboard structure and adjust column mappings if needed.

### 2. Scrape a specific year-session

```bash
# Scrape all UBCV subjects for 2025W
python scraper/scrape_tableau_v2.py --campus UBCV --year-session 2025W

# Scrape a single subject
python scraper/scrape_tableau_v2.py --campus UBCV --year-session 2025W --subject CPSC

# Scrape both campuses
python scraper/scrape_tableau_v2.py --year-session 2025W
```

### 3. Options

| Flag | Description |
|------|-------------|
| `--discover` | Print dashboard structure (worksheets, filters, parameters) |
| `--campus` | Campus code: `UBCV` or `UBCO` (default: both) |
| `--year-session` | Year-session to scrape, e.g. `2025W` (required unless `--discover`) |
| `--subject` | Single subject code, e.g. `CPSC` (default: all subjects) |
| `--output-dir` | Output directory (default: `tableau-dashboard-v2/`) |
| `--delay` | Delay between requests in seconds (default: 1.0) |
| `--verbose` | Enable debug logging |

## Output format

CSVs are saved to `tableau-dashboard-v2/{CAMPUS}/{YEAR}{SESSION}/` with columns:

```
Campus,Year,Session,Subject,Course,Detail,Section,Title,Professor,Reported,
Avg,Median,Percentile (25),Percentile (75),High,Low,
<50,50-54,55-59,60-63,64-67,68-71,72-75,76-79,80-84,85-89,90-100
```

## Notes

- The `TableauScraper` library communicates with Tableau's internal REST API — it does **not** use a headless browser.
- Filter names may change if UBC updates the dashboard. Run `--discover` to check the current structure and update `COLUMN_MAP` in the script if needed.
- The script reloads the dashboard for each subject to avoid stale filter state. Adjust `--delay` to be polite to the server.
