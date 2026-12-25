<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="logo/ThePeoplesChartsLogoWhite.png" />
    <img src="logo/ThePeoplesChartsLogo.png" alt="The People's Charts logo" width="320" />
  </picture>
</p>

<h1 align="center">The People's Charts</h1>

Combine many ranked lists into one chart, keep it clean of duplicates, and follow it over time. For songs, albums, games, films, books or anything else that can be ranked. Runs on your own computer with Python, Flask and a SQLite file.

Prefer the terminal? See [The People's Charts CLI](ThePeoplesCharts-CLI/).

## Screenshots

![Weekly chart with positions, cover art, peak, run, list count and score](screenshots/Screenshot%202026-12-08%20161347.png)

| Adding lists | Reviewing duplicates |
| :---: | :---: |
| ![Lists page with seven imported lists and the form for adding more](screenshots/Screenshot%202026-12-08%20161224.png) | ![Review queue of possible duplicates with confidence scores](screenshots/Screenshot%202026-12-08%20161232.png) |
| **History** | **Item page** |
| ![History table of every item's position](screenshots/Screenshot%202026-12-08%20161315.png) | ![Item page with display name, spellings and history](screenshots/Screenshot%202026-12-08%20161401.png) |
| **Settings** | **Overview** |
| ![Settings for scoring, chart length, pictures, theme and layout](screenshots/Screenshot%202026-12-08%20161256.png) | ![Overview page for creating a chart or restoring a backup](screenshots/Screenshot%202026-12-08%20161112.png) |

## Install and run

Needs [Python 3.10 or newer](https://www.python.org/downloads/) and a current browser (2024 or later). The first start needs an internet connection to install Flask.

### Get the files

- **Packaged ZIP:** if you have `ThePeoplesCharts.zip`, extract it and open the `ThePeoplesCharts` folder.
- **From GitHub:** press **Code**, then **Download ZIP**, extract it and open the folder. Or clone the project.

Extract the ZIP before starting: the scripts do not work from inside it.

### Windows: `start.bat`

Double-click `start.bat`. If Windows shows a security warning for the downloaded file, choose to run it (**More info**, then **Run anyway**). When installing Python, tick **Add python.exe to PATH**.

### macOS and Linux: `start.sh`

Open a terminal in the folder and run:

```bash
bash start.sh
```

On Debian or Ubuntu you may first need `sudo apt install python3-venv`.

The first start creates a `.venv` folder and installs what is needed; later starts are quicker. Your browser opens at <http://127.0.0.1:5000>. Keep the window open while you use the app, and press Ctrl+C to stop it.

Options work with both scripts, for example `start.bat --port 5001` or `bash start.sh --port 5001`. The others are `--data <folder>` and `--no-browser`.

### By hand

```bash
python -m venv .venv
# Windows:        .venv\Scriptsctivate
# macOS / Linux:  source .venv/bin/activate
pip install -r requirements.txt
python run.py
```

## Updates

On start, the app asks GitHub whether there is a newer release. If there is, a popup offers **Install** or **Later** (Later hides it for a day). You can also press **Check for updates** in a chart's **Settings**, or **Show example popup** to see what it looks like.

Installing downloads the release ZIP, checks it against GitHub's checksum and replaces the program files. Your `data` folder is not touched. Close the app and start it again to finish.

Start with `--no-update-check` to stop the automatic check. A git checkout is not updated this way: use `git pull`.

## Use it

| Page | What you do there |
| --- | --- |
| **Lists** | Paste lists or import text, CSV, TSV or JSON files. Add editions (weeks, months, seasons). |
| **Chart** | The combined ranking with movement, last position, peak and run. Export it. |
| **Duplicates** | Review pairs that may be the same thing. |
| **Items** | Search everything, merge by hand, split spellings, set the display name. |
| **History** | Every item's position in every edition. |
| **Settings** | Scoring, chart length, pictures, light or dark theme, left or centered layout, backup. |

## Deduplication

Each real thing is one **item**; each way of writing it is a **spelling** attached to that item.

**Merged automatically**

- Differences in case, accents, punctuation, "&" and "and", or a leading "The"
- Featured-artist and release notes such as "(feat. X)" or "(Remastered)"
- A shorter and a longer credit for the same title ("A" and "A, B")
- Entries sharing an ISRC, ISBN, UPC or EAN code

**Queued for you to decide**, with a confidence score: close spellings, spacing or word-order differences, swapped title and creator, possible other versions (remix, live) and the same title with a different creator. "Merge all 90%+" handles the obvious ones.

Your decisions are remembered for future imports. Merges can be undone, spellings can be split off, and pairs marked "Different" are not asked about again.

## Scoring

- **Balanced** (default): #1 on a list earns 1 point, #2 earns 1/2, #3 earns 1/3, and so on.
- **Points:** last place earns 1 point and each place higher earns 1 more, counted from the longest list.

Ties go to the item on more lists, then the best single position.

## File format

Plain text is one item per line, best first, optionally `Title - Creator`.

CSV and JSON can use `title`, `creator` (or `artist`, `author`), `rank`, `list` (or `platform`), `edition` (or `week`) and `isrc`, `isbn`, `upc` or `ean`:

```json
[{ "list": "Sam", "week": "2026-W01", "rank": 1, "title": "Example", "artist": "Someone" }]
```

Importing a list with the same name into the same edition replaces it.

## Your data

Everything is in `data/charts.db`. Copy that file to back up all charts, or download one chart from its Export menu.

Pictures are off by default. If you turn them on and press **Find pictures**, item names are sent to iTunes, Open Library or Wikipedia.

## Security

There are no user accounts, so the server only listens on your own computer. **Do not expose it to the internet** (for example through a reverse proxy or port forwarding): anyone who reached it could change everything. To publish a chart, export it as a web page and host that file.

## Develop

```bash
python -m unittest discover tests
```

| File | What it does |
| --- | --- |
| `peoples_charts/textparse.py` | Reading lists and files |
| `peoples_charts/matching.py` | Comparing names |
| `peoples_charts/dedupe.py` | Items, spellings, review queue, merge and split |
| `peoples_charts/ranking.py` | Scoring and history |
| `peoples_charts/store.py` | Imports and backups |
| `peoples_charts/views.py` | Web pages |
| `peoples_charts/updater.py` | Checking for and installing updates |

### Publish a release

1. Set `__version__` in `peoples_charts/__init__.py` (and in `ThePeoplesCharts-CLI/peopleschart/__init__.py` if the CLI changed).
2. Run `python make_release.py`.
3. On GitHub, create a release tagged `v` plus the app version (for example `v1.1`) and attach both ZIPs from `dist/`.

The updater looks for the attached `ThePeoplesCharts.zip`, so keep that name. The release description is shown in the popup.


Security problems: see [SECURITY.md](SECURITY.md).

## License

[MIT](LICENSE)
