# nz-grocery

Making grocery shopping cheaper for Kiwis: price collection, feature discovery and basket pricing.
See `ARCHITECTURE.md` for how the pieces fit together.

## Folder structure

```
nz-grocery/
├── src/nzgrocery/          the core library: all the logic
│   ├── config.py           settings and folder layout
│   ├── sources/grocer.py   the only code that knows grocer.nz's files
│   ├── collect/            daily snapshots, the daily robot, and the locker hand-over
│   ├── quality/            data checks
│   ├── features/           pack sizes, unit prices, tags, brands
│   ├── discovery/          exploring what's in the data
│   ├── pricing/            basket rules shared by every app
│   ├── analysis/           day-to-day changes, staples, price changes table, special reality check
│   ├── api/                (later) web API for phone apps
│   └── utils/              downloads and file helpers
├── notebooks/              thin notebooks that call the library
│   ├── 01_daily_snapshot.ipynb
│   ├── 02_feature_discovery.ipynb
│   ├── 03_basket_demo.ipynb
│   ├── 04_pull_from_robot.ipynb
│   ├── 05_compare_days.ipynb
│   ├── 06_staples_history.ipynb   build: staples, history, price changes, special check (skips what's done)
│   ├── 07_my_basket.ipynb         my list at my stores, with and without loyalty cards
│   └── 08_staples_stories.ipynb   stories: reads what 06 built, runs in seconds
├── apps/
│   ├── gradio_app/         (later) the web app
│   └── mobile/             (later) notes for the phone app
├── docs/data_dictionary.md what every table and column means
├── docs/decision_log.md    every decision that shapes the numbers, and why
├── tests/                  automatic checks: run `pytest`
├── pyproject.toml
└── ARCHITECTURE.md
```

## How a day of prices gets collected

```
6:30am   grocer.nz updates its files
8:17am   the robot (GitHub Actions, in a private repo) runs `python -m nzgrocery.collect.robot`:
         downloads every store's prices, checks them, and saves the day in a private
         Hugging Face dataset (the "locker") as days/YYYY-MM-DD.tar
10:17am  a back-up run, which does nothing if the day is already saved
any time notebook 04 in Colab copies new days from the locker into Google Drive,
         checking every file against the day's manifest
```
If the robot misses a day, notebook 01 collects it straight into Drive instead.

## Using it in Google Colab

1. Open a notebook from `notebooks/` (File → Open notebook → GitHub, or from Drive).
2. Run the first cell. It connects Drive, installs a few packages and installs this code from GitHub,
   the same version the robot runs.
3. Trying out an edit? Set `CODE_FROM = "drive"` in that cell to use the copy at
   `MyDrive/grocery_project/code/nz-grocery` instead, then commit the change to GitHub once it works.

## Running the tests (on any computer with Python 3.10+)

```bash
pip install -e ".[dev]"
pytest
```
The tests use a small fake copy of grocer.nz's files, so they never touch the real site.

## Keep private
Tokens live in GitHub Secrets and Colab Secrets, never in code or notebooks.
Raw grocer.nz data lives in Google Drive and a private Hugging Face dataset. It never goes into this repository: see `.gitignore`.

*Data: grocer.nz public datasets, used with permission. Provided as-is, without warranty.*
