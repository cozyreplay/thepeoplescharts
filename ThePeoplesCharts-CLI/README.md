<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="logo/ThePeoplesChartsLogoWhite.png" />
    <img src="logo/ThePeoplesChartsLogo.png" alt="The People's Charts logo" width="320" />
  </picture>
</p>

<h1 align="center">The People's Charts CLI</h1>

Version 2.0. Combine many ranked lists into one chart, without duplicates, right in your terminal. Install it as the `peopleschart` command on Windows, macOS or Linux, or run it as a script without installing anything.

## Screenshots

| Choose how to add lists | Point it at your chart files |
| :---: | :---: |
| ![Start screen offering chart files or typed text](screenshots/Screenshot%202026-12-08%20162402.png) | ![Prompts asking how many chart files there are and where the first one is](screenshots/Screenshot%202026-12-08%20162414.png) |

## Get it

Needs [Python 3.10 or newer](https://www.python.org/downloads/). Download `ThePeoplesCharts-CLI.zip` from the [latest release](https://github.com/cozyreplay/thepeoplescharts/releases/latest) (under **Assets**), extract it and open the `ThePeoplesCharts-CLI` folder.

### Install it (recommended)

**Windows:** double-click `install.cmd`.

**macOS and Linux:** open a terminal in the folder and run:

```bash
bash install.sh
```

Then open a new terminal and type, from any folder:

```bash
peopleschart
```

The installer only changes your own user account: no administrator rights needed. You can delete the downloaded folder afterwards.

- **Update:** download the newer ZIP and run the installer again.
- **Check the version:** `peopleschart --version`
- **Remove:** `install.cmd -Uninstall` on Windows, `bash install.sh --uninstall` elsewhere.

### Or run it without installing

```bash
# Windows
python charts.py
# macOS / Linux
python3 charts.py
```

## How it goes

1. **Add lists.** Choose chart files (say how many, then give each location; a folder works too) or type and paste text. When typing, press Enter on an empty line twice to finish a list.
2. **Review duplicates.** Safe matches are combined automatically. For each doubtful pair:

   | Key | Does |
   | --- | --- |
   | `1` or `2` | Same thing, keep that name |
   | `d` | Different things |
   | Enter | Skip for now |
   | `a` | Merge every pair rated 90% or higher |
   | `u` | Undo |
   | `q` | Stop reviewing |

   You can then check what was combined and split any spelling off.
3. **Read the chart.** Switch edition or scoring, change its length, or save it as CSV, JSON or text.

## Lists

Plain text is one item per line, best first, optionally `Title - Creator`:

```text
1. BULLY - Ye
2. gnx - Kendrick Lamar
3. Thriller
```

CSV and JSON can use `title`, `creator` (or `artist`, `author`), `rank`, `list` (or `platform`), `edition` (or `week`) and `isrc`, `isbn`, `upc` or `ean`. When files name weeks or editions, the chart also shows movement, peak and run.

## Deduplication

**Merged automatically:** differences in case, accents or punctuation, "&" and "and", featured-artist and remaster notes, shorter and longer credits for the same title, and entries sharing an ISRC, ISBN, UPC or EAN code.

**Asked about:** close spellings, spacing or word order, swapped title and creator, possible other versions, and the same title with a different creator.

## Scoring

- **Balanced** (default): #1 on a list earns 1 point, #2 earns 1/2, #3 earns 1/3, and so on.
- **Points:** last place earns 1 point and each place higher earns 1 more, counted from the longest list.

## What is saved

Only your duplicate decisions, in `decisions.json` in the folder you run it from, so you are not asked twice. Use `--decisions <file>` to keep them elsewhere, for example one file per chart. Delete the file to start over.

## Develop

```bash
python -m unittest discover tests
```

## License

[MIT](LICENSE)
