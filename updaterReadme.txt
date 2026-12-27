# Clinic list updater

Merges the latest SAMHSA opioid treatment program export into `clinics.csv`.
It needs Python 3

## 1. Set up
1. Make a new folder on your desktop.
2. Copy these three files into it:
   - `updater.py`
   - `clinics.csv` (the current list)
   - the new SAMHSA export, renamed to `samhsa.csv` https://www.samhsa.gov/find-help/locators/opioid-treatment-program-directory (export all so should be like 2,000+)
3. Open a terminal in that folder.

## 2. Run the merge

py updater.py --old clinics.csv --new samhsa.csv --out clinics_updated.csv

//
It prints a summary and creates these files:
- `clinics_updated.csv`: the merged list
- `needs_geocode.csv`: clinics with no coordinates yet
- `report_changed.csv`: fields that SAMHSA changed (old -> new)
- `report_added.csv`: new clinics
- `report_missing_from_samhsa.csv`: old clinics SAMHSA no longer lists. Rows marked `deleted` were removed, and rows marked `kept-missing` were kept because they have promoted, Services, Hours or Languages data (or are city-only rows). Review those by hand.
- `report_duplicates_in_new.csv`: duplicate rows in the SAMHSA file

Add `--keep-missing` to keep every old clinic that SAMHSA dropped.
//

## 3. Add coordinates
1. Upload `needs_geocode.csv` at https://geocod.io/upload. It's free for the first 2,500 lookups a day, with no signup.
2. Download the result and save it as `geocoded.csv` in the same folder.
3. Run:

py updater.py --import-geocodio geocoded.csv --out clinics_updated.csv

It prints how many rows still have no coordinates. Repeat steps 1-3 on later days until it reaches 0. (due to the limits).


make sure the report csvs all check out OK (the other generated csvs in the folder that show errors and other info). 

*copy the new clinics_updated's data into the dosego official clinics.csv and update the "last checked" date via html.


TEST
   DONE

 OK to delete local folder after pushing confidently updated clinics.csv