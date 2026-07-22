# Light Our Sky — WordPress Upload Guide

This guide walks through publishing the **Light Our Sky** constellation page
(`LYG-website-main/Light Our Sky`) to the live WordPress site, and how to
refresh the donor data later. It's written step-by-step because this page is
more complex than the others — but the actual upload is still just one paste.

---

## What the page is made of

Unlike a normal page, everything lives in **one Custom HTML block**:

| Piece | Where it lives |
|---|---|
| Page layout, styles, animations | Inline `<style>` + `<script>` in the page file |
| Donor constellation data | Embedded JSON inside the page (between `/* LYS-DATA-START */` and `/* LYS-DATA-END */` markers) |
| Givebutter widget | The shortcode `[givebutter-widget id="prWxRG"]`, processed by the Givebutter WordPress plugin already installed on the site |
| Canonical data copy | `data/light-our-sky/constellation-data.json` in this repo |
| Data builder | `scripts/build_constellation_data.py` in this repo |

Because the donor data is embedded in the page, there is **nothing else to
upload** — no separate JSON file on the server, no media library uploads, no
plugin settings.

## Publishing the page (first time)

1. In the WordPress admin, go to **Pages → Add New**.
2. Title the page **Light Our Sky** (slug: `light-our-sky`).
3. In the block editor, add a single **Custom HTML** block
   (type `/html` and pick "Custom HTML").
4. Open the file `LYG-website-main/Light Our Sky` from this repo in a text
   editor, **Select All → Copy** (it's large — about 220 KB — that's normal;
   most of it is the 1,800+ donor records).
5. Paste the whole thing into the Custom HTML block.
   - The file starts with `<!-- wp:html -->` and ends with `<!-- /wp:html -->`.
     If you paste while in the **Code Editor** view (⌘⇧⌥M / Ctrl+Shift+Alt+M),
     WordPress will recognize it as a ready-made block automatically — this is
     the smoothest route.
6. If your theme adds a page title/header you don't want, set the page
   template to **Full Width** (or your theme's equivalent) in the page
   settings sidebar, like the Pasta Dinner page uses.
7. **Preview** the page. You should see:
   - the dark sky hero with "Light Our Sky" and live star counts,
   - the interactive constellation sky (hover a star → donor tooltip),
   - the Star Roll lists,
   - the Givebutter donation widget rendered where the shortcode sits.
8. Publish.

### If the Givebutter widget shows as literal text

If you see `[givebutter-widget id="prWxRG"]` printed on the page instead of
the donation form, the shortcode isn't being processed inside the HTML block
on your theme. Fix: delete that one line from the Custom HTML block, and add a
separate **Shortcode block** directly after the HTML block containing:

```
[givebutter-widget id="prWxRG"]
```

(The Donate page on the site already uses this pattern, so it's proven to work.)

## Refreshing donor data later

When you have a newer giving export from Little Green Light:

```bash
python3 scripts/build_constellation_data.py path/to/new_export.xlsx \
    --inject "LYG-website-main/Light Our Sky"
```

This rewrites `data/light-our-sky/constellation-data.json` **and** refreshes
the embedded data inside the page file. Then re-paste the page file into the
Custom HTML block (replacing the old content) and update the page.

The script expects the same columns as the current export: `LGL Constituent
ID`, `First Name`, `Last Name`, `Anonymous?`, `Employer/Organization`,
`Giving Summary (all time)`, `TG Amount`, `Gift date`,
`Consecutive Years of Giving`.

## What the data build does (so you can trust it)

- **Excludes** contacts with no giving history ($0 all-time) and test accounts.
- **Merges duplicate records**: the export contains the same person split
  across multiple constituent records (one donor appeared 7 times); records
  with an identical name are merged and their giving summed before tier
  placement. Anonymous donors are never merged.
- **Tiers by all-time giving** into 8 constellations:
  North Star Circle ($10k+), Andromeda ($2.5k+), Cassiopeia ($1k+),
  Ursa Major ($500+), Cygnus ($250+), Aquila ($100+), Lyra ($50+),
  Phoenix (up to $49).
- **The top donors of each tier form the constellation's actual line
  pattern** — the shapes in the sky are drawn donor-to-donor.
- **Privacy**: exact dollar amounts are never published — only the tier band,
  like a printed donor wall. Donors flagged (or named) Anonymous appear as
  "Anonymous Friend". Internal LGL IDs are replaced with one-way hashes.
- Star positions are deterministic: the same donor keeps the same spot in the
  sky across data refreshes.
