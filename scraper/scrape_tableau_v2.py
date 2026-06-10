#!/usr/bin/env python3
"""
Scraper for UBC Grade Distribution Tableau Dashboard v2.

Uses the tableauscraper library to interact with the Tableau REST API and
extract grade distribution data. Outputs CSV files matching the existing
format in tableau-dashboard-v2/.

Requirements:
    pip install TableauScraper pandas tqdm

Usage:
    # Discovery mode — print worksheets, filters, parameters:
    python scrape_tableau_v2.py --discover

    # Scrape all campuses and year-sessions:
    python scrape_tableau_v2.py

    # Scrape specific campus/year-session:
    python scrape_tableau_v2.py --campus UBCV --year-session 2025W

    # Scrape a single subject:
    python scrape_tableau_v2.py --campus UBCV --year-session 2025W --subject CPSC

NOTE: This script must be run from a machine with access to UBC's internal
network (e.g., on-campus or via VPN). The Tableau server resolves to private
IPs (10.x.x.x).
"""

import argparse
import csv
import json
import logging
import os
import sys
import time
from pathlib import Path

import pandas as pd
from tqdm import tqdm
from tableauscraper import TableauScraper as TS

TABLEAU_URL = (
    "https://reports.im.it.ubc.ca/t/Learner/views/"
    "GradeDistributionReport/GradeDistributionReport"
)

# CSV columns for Tableau Dashboard v2 format
CSV_COLUMNS = [
    "Campus", "Year", "Session", "Subject", "Course", "Detail", "Section",
    "Title", "Professor", "Reported", "Avg", "Median", "Percentile (25)",
    "Percentile (75)", "High", "Low",
    "<50", "50-54", "55-59", "60-63", "64-67", "68-71",
    "72-75", "76-79", "80-84", "85-89", "90-100",
]

# Mapping from Tableau column names to our CSV column names.
# Adjust these if discovery mode reveals different names.
COLUMN_MAP = {
    "Campus": "Campus",
    "Year": "Year",
    "Session": "Session",
    "Subject": "Subject",
    "Course": "Course",
    "Detail": "Detail",
    "Section": "Section",
    "Title": "Title",
    "Course Title": "Title",
    "Professor": "Professor",
    "Instructor": "Professor",
    "Reported": "Reported",
    "Enrolled": "Reported",
    "Avg": "Avg",
    "Average": "Avg",
    "Median": "Median",
    "Percentile (25)": "Percentile (25)",
    "25th Percentile": "Percentile (25)",
    "Percentile (75)": "Percentile (75)",
    "75th Percentile": "Percentile (75)",
    "High": "High",
    "Low": "Low",
    "<50": "<50",
    "50-54": "50-54",
    "55-59": "55-59",
    "60-63": "60-63",
    "64-67": "64-67",
    "68-71": "68-71",
    "72-75": "72-75",
    "76-79": "76-79",
    "80-84": "80-84",
    "85-89": "85-89",
    "90-100": "90-100",
}


def get_output_dir():
    """Return the path to tableau-dashboard-v2/ relative to this script."""
    return Path(__file__).resolve().parent.parent / "tableau-dashboard-v2"


def load_subjects(campus: str) -> list[str]:
    """Load subject codes from the extra/ JSON files."""
    extra_dir = Path(__file__).resolve().parent.parent / "extra"
    filename = f"{campus}_subjects.json"
    path = extra_dir / filename
    if not path.exists():
        print(f"Warning: {path} not found, returning empty subject list")
        return []
    with open(path) as f:
        subjects = json.load(f)
    return [s["code"] for s in subjects]


def create_scraper(log_level=logging.WARNING) -> TS.TableauScraper:
    """Create and return a TableauScraper instance."""
    ts = TS.TableauScraper(logLevel=log_level)
    return ts


def load_dashboard(ts: TS.TableauScraper):
    """Load the Tableau dashboard and return the workbook."""
    print("Loading Tableau dashboard...")
    ts.loads(TABLEAU_URL)
    wb = ts.getWorkbook()
    print(f"Dashboard loaded. Found {len(wb.worksheets)} worksheet(s).")
    return wb


def discover(ts: TS.TableauScraper, wb):
    """Print dashboard structure: worksheets, filters, parameters, sample data."""
    print("\n=== WORKSHEETS ===")
    for ws in wb.worksheets:
        print(f"\n  Worksheet: {ws.name}")
        print(f"  Columns: {list(ws.data.columns)}")
        print(f"  Rows: {len(ws.data)}")
        if len(ws.data) > 0:
            print(f"  Sample (first 3 rows):")
            print(ws.data.head(3).to_string(index=False))

        # Filters
        try:
            filters = ws.getFilters()
            if filters:
                print(f"\n  Filters:")
                for f in filters:
                    col = f.get("column", "?")
                    values = f.get("values", [])
                    print(f"    {col}: {len(values)} values")
                    if len(values) <= 20:
                        print(f"      {values}")
                    else:
                        print(f"      (first 10) {values[:10]} ...")
        except Exception as e:
            print(f"  Could not get filters: {e}")

    # Parameters
    print("\n=== PARAMETERS ===")
    try:
        params = wb.getParameters()
        if isinstance(params, pd.DataFrame) and not params.empty:
            print(params.to_string(index=False))
        else:
            print("  No parameters found.")
    except Exception as e:
        print(f"  Could not get parameters: {e}")


def normalize_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Rename Tableau columns to match our CSV format using COLUMN_MAP."""
    rename = {}
    for col in df.columns:
        stripped = col.strip()
        if stripped in COLUMN_MAP:
            rename[col] = COLUMN_MAP[stripped]
    df = df.rename(columns=rename)
    return df


def extract_grade_data(ws) -> pd.DataFrame:
    """Extract and normalize grade data from a worksheet."""
    df = ws.data.copy()
    if df.empty:
        return df
    df = normalize_columns(df)
    return df


def scrape_with_filters(ts, wb, campus, year, session, subject):
    """
    Attempt to scrape data by setting filters on the dashboard.

    The Tableau dashboard likely has filters for Campus, Year/Session, and Subject.
    This function tries common filter name patterns.

    Returns a DataFrame with the grade data, or None on failure.
    """
    # Try to find the main data worksheet
    data_ws = None
    for ws in wb.worksheets:
        if ws.data is not None and len(ws.data) > 0:
            data_ws = ws
            break

    if data_ws is None:
        print("  No worksheet with data found")
        return None

    # Try setting filters — common names for each filter
    campus_filter_names = ["Campus", "ATTR(Campus)", "campus"]
    session_filter_names = [
        "Session", "Year Session", "YearSession", "ATTR(Session)",
        "Year/Session", "session"
    ]
    subject_filter_names = [
        "Subject", "ATTR(Subject)", "Subject Code", "subject"
    ]
    year_filter_names = ["Year", "ATTR(Year)", "year"]

    year_session = f"{year}{session}"

    # Get available filters
    try:
        filters = data_ws.getFilters()
        filter_names = [f.get("column", "") for f in filters]
        print(f"  Available filters: {filter_names}")
    except Exception as e:
        print(f"  Could not get filters: {e}")
        filters = []
        filter_names = []

    # Set Campus filter
    for name in campus_filter_names:
        if name in filter_names:
            try:
                wb = data_ws.setFilter(name, campus)
                data_ws = wb.getWorksheet(data_ws.name)
                print(f"  Set filter {name}={campus}")
                break
            except Exception as e:
                print(f"  Failed to set {name}={campus}: {e}")

    # Set Year filter
    for name in year_filter_names:
        if name in filter_names:
            try:
                wb = data_ws.setFilter(name, str(year))
                data_ws = wb.getWorksheet(data_ws.name)
                print(f"  Set filter {name}={year}")
                break
            except Exception as e:
                print(f"  Failed to set {name}={year}: {e}")

    # Set Session filter
    for name in session_filter_names:
        if name in filter_names:
            try:
                wb = data_ws.setFilter(name, session)
                data_ws = wb.getWorksheet(data_ws.name)
                print(f"  Set filter {name}={session}")
                break
            except Exception as e:
                # Try year_session combined
                try:
                    wb = data_ws.setFilter(name, year_session)
                    data_ws = wb.getWorksheet(data_ws.name)
                    print(f"  Set filter {name}={year_session}")
                    break
                except Exception:
                    print(f"  Failed to set session filter: {e}")

    # Set Subject filter
    for name in subject_filter_names:
        if name in filter_names:
            try:
                wb = data_ws.setFilter(name, subject)
                data_ws = wb.getWorksheet(data_ws.name)
                print(f"  Set filter {name}={subject}")
                break
            except Exception as e:
                print(f"  Failed to set {name}={subject}: {e}")

    return extract_grade_data(data_ws)


def scrape_via_csv_download(ts, wb):
    """
    Alternative approach: use Tableau's CSV download feature if available.
    Some Tableau dashboards expose a download button.
    """
    for ws in wb.worksheets:
        try:
            csv_data = ws.getDownloadableData()
            if csv_data is not None:
                return csv_data
        except Exception:
            pass
    return None


def save_subject_csv(df: pd.DataFrame, campus: str, year: int, session: str,
                     subject: str, output_dir: Path):
    """Save grade data for one subject to CSV."""
    year_session = f"{year}{session}"
    campus_dir = output_dir / campus / year_session
    campus_dir.mkdir(parents=True, exist_ok=True)

    filename = f"{campus}-{year_session}-{subject}.csv"
    filepath = campus_dir / filename

    # Ensure correct column ordering
    out_df = pd.DataFrame(columns=CSV_COLUMNS)
    for col in CSV_COLUMNS:
        if col in df.columns:
            out_df[col] = df[col]
        else:
            out_df[col] = ""

    # Sort by Course, Detail, Section
    sort_cols = [c for c in ["Course", "Detail", "Section"] if c in out_df.columns]
    if sort_cols:
        out_df = out_df.sort_values(sort_cols, na_position="last")

    out_df.to_csv(filepath, index=False)
    return filepath


def scrape_subject(ts, campus: str, year: int, session: str, subject: str,
                   output_dir: Path, delay: float = 1.0):
    """Scrape grade data for a single subject and save to CSV."""
    try:
        wb = load_dashboard(ts)
        df = scrape_with_filters(ts, wb, campus, year, session, subject)

        if df is None or df.empty:
            print(f"  No data for {campus} {year}{session} {subject}")
            return None

        filepath = save_subject_csv(df, campus, year, session, subject, output_dir)
        print(f"  Saved {len(df)} rows to {filepath}")
        time.sleep(delay)
        return filepath

    except Exception as e:
        print(f"  Error scraping {campus} {year}{session} {subject}: {e}")
        return None


def scrape_year_session(ts, campus: str, year_session: str,
                        subjects: list[str] | None, output_dir: Path,
                        delay: float = 1.0):
    """Scrape all subjects for a given campus and year-session."""
    year = int(year_session[:-1])
    session = year_session[-1]

    if subjects is None:
        subjects = load_subjects(campus)

    print(f"\nScraping {campus} {year_session} ({len(subjects)} subjects)...")

    results = []
    for subject in tqdm(subjects, desc=f"{campus}-{year_session}"):
        result = scrape_subject(ts, campus, year, session, subject, output_dir, delay)
        results.append((subject, result))

    success = sum(1 for _, r in results if r is not None)
    print(f"Completed {campus} {year_session}: {success}/{len(subjects)} subjects scraped")
    return results


def main():
    parser = argparse.ArgumentParser(
        description="Scrape UBC Grade Distribution from Tableau Dashboard v2"
    )
    parser.add_argument(
        "--discover", action="store_true",
        help="Discovery mode: print worksheets, filters, parameters, and sample data"
    )
    parser.add_argument(
        "--campus", type=str, default=None,
        help="Campus code (UBCV or UBCO). Default: scrape both"
    )
    parser.add_argument(
        "--year-session", type=str, default=None,
        help="Year-session to scrape (e.g., 2025W). Default: prompt or scrape all"
    )
    parser.add_argument(
        "--subject", type=str, default=None,
        help="Single subject to scrape (e.g., CPSC)"
    )
    parser.add_argument(
        "--output-dir", type=str, default=None,
        help="Output directory. Default: tableau-dashboard-v2/"
    )
    parser.add_argument(
        "--delay", type=float, default=1.0,
        help="Delay in seconds between requests (default: 1.0)"
    )
    parser.add_argument(
        "--verbose", action="store_true",
        help="Enable verbose/debug logging"
    )

    args = parser.parse_args()

    log_level = logging.DEBUG if args.verbose else logging.WARNING
    output_dir = Path(args.output_dir) if args.output_dir else get_output_dir()

    ts = create_scraper(log_level)

    if args.discover:
        wb = load_dashboard(ts)
        discover(ts, wb)
        return

    campuses = [args.campus] if args.campus else ["UBCV", "UBCO"]

    if args.subject:
        subjects = [args.subject]
    else:
        subjects = None  # will be loaded from JSON

    if args.year_session:
        year_sessions = [args.year_session]
    else:
        # Default: scrape all available year-sessions
        # You can customize this list
        print("No --year-session specified. Please specify which year-sessions to scrape.")
        print("Example: python scrape_tableau_v2.py --year-session 2025W")
        sys.exit(1)

    for campus in campuses:
        campus_subjects = subjects if subjects else load_subjects(campus)
        for ys in year_sessions:
            scrape_year_session(ts, campus, ys, campus_subjects, output_dir, args.delay)

    print("\nDone!")


if __name__ == "__main__":
    main()
