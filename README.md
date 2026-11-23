# nz-grocery

Making grocery shopping cheaper for Kiwis: price collection, feature discovery and basket pricing.
See `ARCHITECTURE.md` for how the pieces fit together.

## Folder structure

```
nz-grocery/
├── src/nzgrocery/          the core library: all the logic
│   ├── config.py           settings and folder layout
│   ├── sources/grocer.py   the only code that knows grocer.nz's files
│   ├── collect/            daily snapshots
│   ├── quality/            data checks
│   ├── features/           pack sizes, unit prices, tags, brands
│   ├── discovery/          exploring what's in the data
│   ├── pricing/            basket rules shared by every app
│   ├── api/                (later) web API for phone apps
│   └── utils/              downloads and file helpers
├── notebooks/              thin notebooks that call the library
│   ├── 01_daily_snapshot.ipynb
│   ├── 02_feature_discovery.ipynb
│   └── 03_basket_demo.ipynb
├── apps/
│   ├── gradio_app/         (later) the web app
│   └── mobile/             (later) notes for the phone app
├── tests/                  automatic checks: run `pytest`
├── pyproject.toml
└── ARCHITECTURE.md
```

## Using it in Google Colab

1. Upload this whole `nz-grocery` folder to Google Drive at `MyDrive/grocery_project/code/nz-grocery`.
2. In Colab, open a notebook from `notebooks/` (File → Open notebook → Google Drive).
3. Run the first cell. It connects Drive, installs a few packages and loads the code.
4. Edit any `.py` file in Drive and re-run a cell: changes are picked up automatically.

Later, when the code is on GitHub, swap the setup line for
`%pip install git+https://github.com/<your-username>/nz-grocery.git`.

## Running the tests (on any computer with Python 3.10+)

```bash
pip install -e ".[dev]"
pytest
```
The tests use a small fake copy of grocer.nz's files, so they never touch the real site.

## Keep private
Raw grocer.nz data lives in Google Drive (and later a private Hugging Face dataset). It never goes into this repository: see `.gitignore`.

*Data: grocer.nz public datasets, used with permission. Provided as-is, without warranty.*
