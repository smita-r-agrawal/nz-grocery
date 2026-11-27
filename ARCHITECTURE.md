# Architecture

The goal is simple: **write each rule once, use it everywhere.** The same basket-pricing code serves my Colab analysis, the Gradio app today, and a phone app later.

## The layers

```
             ┌──────────────────────────────────────────────────────────┐
  Apps       │  Colab notebooks   Gradio app (now)   Phone app (later)  │  only show things
             └───────┬──────────────────┬────────────────────┬──────────┘
                     │ import           │ import             │ HTTPS + JSON
                     │                  │            ┌───────▼──────────┐
                     │                  │            │  API (later)      │  thin: no rules
                     │                  │            │  src/.../api      │
                     ▼                  ▼            └───────┬──────────┘
             ┌──────────────────────────────────────────────▼──────────┐
  Core       │  nzgrocery package (src/nzgrocery)                        │
  library    │   pricing    basket rules, offers, store comparison        │  all the rules live here
             │   features   pack sizes, unit prices, tags, brands         │
             │   analysis   comparisons and trends across saved days      │
             │   discovery  exploring what's in the data                  │
             │   quality    checks on files and values                    │
             │   collect    daily snapshots                               │
             │   sources    the ONLY code that knows grocer.nz's layout    │
             └───────────────────────────┬──────────────────────────────┘
                                         ▼
  Data       raw/ (exact copies, never edited) → processed/ (tidy daily files) → features → small app database
```

## Rules that keep it tidy

1. **No user interface in `src/nzgrocery`.** No Gradio, no printing tables for people, no Colab-only code. Apps import the package; the package never imports an app.
2. **Only `sources/grocer.py` knows grocer.nz's file names and columns.** If grocer.nz changes its layout, that's the one file to fix.
3. **Money is whole cents (integers).** Convert to dollars only when showing it.
4. **Times are New Zealand time** (`config.NZ_TZ`) wherever days matter.
5. **Raw files are never edited.** Every later step can be rebuilt from them.
6. **Every rule has a test** in `tests/`. Before changing a rule, run `pytest`.
7. **Notebooks stay thin:** set options, call a function, look at the result. If a cell grows past ~10 lines of logic, move it into a module.
8. **Plain data in, plain data out.** Pricing functions take and return simple dataclasses that turn into JSON easily. That's what makes a phone app possible later.

## Where new work goes

| I want to… | Put it in |
|---|---|
| Read a new grocer.nz file | `sources/grocer.py` |
| Add a data check | `quality/checks.py` |
| Answer a question across saved days (changes, trends, specials cycles) | `analysis/<topic>.py`, plus a test |
| Add a new table | its builder in `analysis/` or `collect/`, plus its columns in `docs/data_dictionary.md` |
| Engineer a new feature | `features/<topic>.py`, plus a test |
| Change how a basket is priced | `pricing/basket.py`, plus a test |
| Add a model (product sorter, sale guesser) | a new `models/` package: training code, saved versions, and a `predict()` function |
| Build a screen in the Gradio app | `apps/gradio_app/` (it calls the package) |
| Serve data to a phone app | `src/nzgrocery/api/` (thin endpoints that call the package) |

## The path to a phone app

1. **Now:** the Gradio app imports `nzgrocery` directly.
2. **Next:** add a small web API (for example FastAPI) with a few endpoints: stores near a suburb, product search, and quote a basket. Each endpoint is a few lines that call `nzgrocery.pricing`.
3. **Then:** a phone app (for example React Native with Expo, or Flutter) calls that API. One codebase can produce both Android and iPhone apps.
4. **The app's data:** a small, read-only database built each morning from the processed files (today's prices, stores, products). The phone app never touches raw grocer.nz files.
5. **Privacy stays the same:** shopping lists live on the phone; the API prices them and keeps nothing.
