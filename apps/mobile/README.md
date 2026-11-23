# Phone app (later)

Plan: one codebase for Android and iPhone (for example React Native with Expo, or Flutter), calling the web API in `src/nzgrocery/api/`.
The app never holds pricing rules or raw data. It sends a shopping list, gets back store quotes as JSON, and shows them.
See ARCHITECTURE.md, "The path to a phone app".
