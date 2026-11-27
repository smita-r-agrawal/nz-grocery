"""nzgrocery: NZ grocery price analysis.

Layers (see ARCHITECTURE.md):
    sources   -> where data comes from (grocer.nz files)
    collect   -> saving daily snapshots
    quality   -> checks that data is complete and as expected
    features  -> turning raw fields into useful features
    discovery -> exploring what's in the data
    pricing   -> basket and price rules shared by every app (Gradio now, mobile later)

Rule: nothing in this package draws a user interface. Apps import from here.
"""
__version__ = "0.1.0"
