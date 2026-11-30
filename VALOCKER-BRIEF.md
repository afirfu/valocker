# VaLocker — briefing for a LinkedIn post

Use this as source material. Do not invent jobs, degrees, CGPA, or features that are not listed. Do not call the author a “hustler.” Prefer UI/UX and product feel over a tech dump.

## What it is

VaLocker is a personal web app: a **Valorant skin locker**. You pick one skin per gun and rarity slot, save the locker, search and label skins, preview a collection, and export to Word.

Live: https://valocker-eight.vercel.app  
GitHub: https://github.com/afirfu/valocker

## Why it exists

Built to own a product end to end — interface, behavior, persistence, and hosting — with a locker that stays readable and quiet, not noisy.

## What it does

- Locker table of guns × rarity columns (Ultra/Exclusive, Premium with/without finisher, Select/Deluxe). Melee is skipped.
- Skin lists come **live from valorant-api.com** (no hardcoded catalog). Sequel labels like (2.0) come from theme names and numbered asset waves.
- One collection family per gun (sudoku-style lock) so the same line does not fill two slots on one weapon.
- Account: username + password. Saves persist (SQLite locally, Supabase in production).
- Search across the locker. Label mode: pastel color pairs (XOR), slant, bold, underline. Filter and sort on the lists.
- Click a search hit to open a **showcase**: inspect (pan/zoom), chromas, official video, collection strip across guns including sequels.
- Label window grows from the selected cell (not a centered modal), four orientations toward the table middle, thin lines matching the locker.
- Themes: green, dark, light. Export locker to DOCX.

## Design intent (use this more than the feature list)

The work was mostly about how the product *feels*:

- Thin table lines, colors that complement, no chunky chrome.
- Selection shown by color or weight, not heavy boxes.
- Motion that belongs (ease, grow/fold from the cell) instead of pop-in.
- Empty or locked states stay clean (diagonal X, no clutter).
- Page stays still: no horizontal scrollbar, hidden slide bar, scroll locked while a window is open.

Point of view: a product can be correct and still tiring. Small UI choices decide trust and whether people stay.

## Stack (mention lightly)

Vanilla HTML/CSS/JS, Python (Flask on Vercel, local server), SQLite / Supabase, valorant-api.com, Word export.

## Author angle for the post

Personal project. Cares about UI/UX and how interface quality changes the whole product. Fast learner, likes solving the “it works but it feels wrong” problem. Looking for chances to build software that is clear and good to use.

## What to leave out

- No passwords, no private account names.
- No mobile version (not built).
- No claim of official Riot affiliation. Fan project using a public API.
- Do not over-list every control (dropdown padding, meta-bar heights, etc.).
