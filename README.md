# NFL Matchup Board

Weekly football-pool comparison board. It puts one join per game in front of you: nflverse team form, injury reports, weekly roster status, depth charts and snap counts, PFR pressure, Next Gen Stats, nfelo (or the moneyline), and outdoor weather. Numbers are context, not predicted scores, and there is no paid odds API.

## Pages and game details

The hub has eight tabs:

- **Matchups** — click anywhere on a desktop game row or tap a phone/tablet card to open its breakdown; there are no selection checkboxes. Rows have a faint hover highlight without changing the cursor. Desktop column headers sort the table and explain each number on hover; home-win probability bars remain visible. Phone and tablet widths (up to 820px) use responsive cards with kickoff, scores, odds, conditions, adjusted net, and a **View breakdown** link. Game links preserve season, week, and theme. Missing scores are labeled “Not available,” not inferred as final or live.
- **Power ratings** — latest published current nfelo snapshot and comparisons (source weeks can vary by team; not strict historical/pregame ratings).
- **Team stats** — season-to-date team form and league comparisons, including a regular offense-versus-defense EPA graph with the same logo-scatter treatment as Adjusted EPA.
- **Adjusted EPA** — opponent-adjusted offense, defense, and net views, with a Special teams subview. The phone view uses a near-square plot area so identical X/Y EPA ranges retain comparable visual scale.
- **nflverse** — nflverse team aggregate tables.
- **Next Gen** — Next Gen Stats team aggregate views.
- **Injury report** — weekly game/practice status plus the selected week's IR, PUP, NFI, and suspension roster designations. Before a team's next report is published, the upcoming matchup week shows that team's latest available report and labels its source week. Game/practice statuses and roster lists are independent multi-select filters, so IR and PUP can be toggled together; each roster option shows its current player count.
- **The Bracket** — a data-driven NFC/AFC playoff field using ESPN's published seeds and records: “If the playoffs started today,” not a prediction. The four division leaders occupy seeds 1–4, seed 1 gets a bye, and Wild Card matchups are 2–7, 3–6, and 4–5. Later rounds remain undecided; NFL reseeding means the lowest remaining seed faces seed 1 in the Divisional round. Standings update automatically through the shared background cache, with no weekly graphic edits. This shows the latest regular-season standings for the selected **season**; the **week** selector does not reconstruct historical seedings. Narrow screens can scroll the bracket within its own panel.

The **game detail** view has a matchup hero (clubs, market and nfelo numbers), the reason the game stands out, availability, and side-by-side bars for passing, rushing, trenches, scoring, and special teams. Its compact phone layout keeps game-detail metrics and panels readable without removing any values. The **Injuries** section combines the full game injury report with reserve-roster designations. The game detail view includes the metric glossary.

On phones, injuries also appear as compact cards containing team, player, position, game/practice status, roster designation, starter state, injury, practice, first status week, latest source week, and (in game detail) game information; the desktop full tables remain unchanged. No rows or fields are discarded at any width. Reference tables and the glossary retain all content in contained internal scrolling regions. Theme/Season/Week controls and section tabs use touch-friendly targets, Adjusted EPA uses a proportional phone-specific plot height, other charts resize responsively, and wider screens retain the sortable grid. Source links are tucked under **Sources**, and desktop grid instructions are omitted on smaller screens. Mobile cards follow schedule order; use the desktop grid for column sorting.

## Local setup

Python 3.14 is the supported runtime. From PowerShell:

```powershell
cd nfl-matchup-board
py -3.14 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

From Unix (including Omarchy):

```bash
cd nfl-matchup-board
python3.14 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

On **Windows**, double-click **NFL Board** on the Desktop (or Start Menu). It starts the local server if needed and opens the board in your browser. The installer is:

```powershell
powershell -ExecutionPolicy Bypass -File packaging/install-windows-app.ps1
```

On **Omarchy**, Super+Space → **NFL Board** starts the local server and opens it as a web app (`scripts/nfl-board`).

There is no static build: this is a Streamlit WebSocket server. For a production-like local check, run `python -m compileall -q app.py data tests`, `python -m unittest discover -s tests -v`, and `python -m pip check`, then start the headless server:

```bash
python -m streamlit run app.py --server.headless true
```

`NFL_BOARD_PORT` is an optional local-launcher port override. For a server command, use Streamlit's `--server.port` and `--server.address` options (or `STREAMLIT_SERVER_PORT` and `STREAMLIT_SERVER_ADDRESS`).

### Local opponent media (49ers)

The local working copy at `D:/NFL-Matchup-Board` is not the deployed app. Own media is optional and is read from this checkout's `assets/opponents` directory (or from the deployed repository when you intentionally include those files).

### Preview before upload

Preview runs the **actual Streamlit site**, not a mockup, with the same responsive side-media renderer as the public board. On Windows, double-click **`scripts/media-preview.cmd`**. On other systems, run `python -m streamlit run scripts/media-preview.py --server.address 127.0.0.1 --server.port 8502`. Open **Local media preview** at the bottom right and choose your file. Still pictures remain pictures; MP4/WebM files are displayed directly. GIFs are converted with the same settings used for publishing, so the preview includes the converted result. GIF conversion requires `ffmpeg` and `ffprobe` on PATH (the local Windows tool installation in `.cache/tools/ffmpeg` is also detected). Files stay on your computer, temporary conversion files are removed, and nothing is written to the manifest or published. Use the normal site controls and resize the browser to inspect the real layout. Reset removes the preview override. The public board has no file picker, preview button, or preview route.

### Automatic GIF uploads

1. Preview your GIF, then rename it to the opponent's abbreviation: **SEA.gif**, **DAL.gif**, **LA.gif** (Rams), etc. The abbreviations are listed in `assets/opponent-media.toml`. Lowercase names and `.GIF` also work; keep only one GIF per opponent.
2. Open [the upload folder on GitHub](https://github.com/BrandanMahaffey/nfl-matchup-board/tree/main/assets/opponents), choose **Add file → Upload files**, upload your GIF, and commit it to **main**.
3. Open **Actions → Convert opponent GIFs** to see progress. GitHub creates `assets/opponents/SEA.mp4` and assigns it to Seattle automatically. The deployed board uses that MP4 when the selected week's 49ers opponent is Seattle.

Conversion runs on GitHub; your computer can be off. Output is silent, at most 720px wide and 8 seconds long, and capped at 8 MiB. The original GIF stays in the repository but is not sent to board visitors. Inputs must be no larger than 25 MiB. Transparent GIFs become opaque MP4s.

To replace an opponent's animation, upload a replacement with the same name. Its generated `TEAM.mp4` will be overwritten after successful conversion. Other opponents' manual assignments are preserved. Invalid names or failed conversions produce a red Action run and do not publish a replacement. Fix the file and upload again, or use **Actions → Convert opponent GIFs → Run workflow** to convert all existing GIFs. If simultaneous uploads cause a Git conflict, rerun the workflow after uploads finish; it never force-pushes. Removing a GIF does not remove its published MP4; clear the opponent's manifest entry to stop displaying it.

### Manual still image / video uploads

The editable manifest is `assets/opponent-media.toml`. It lists the 49ers' 31 non-San Francisco opponents; blank entries mean no media. Copy your `.png`, `.jpg`, `.jpeg`, `.webp`, `.mp4`, or `.webm` file (at most 8 MiB) into `assets/opponents`, then set that opponent's filename in the manifest, for example:

```toml
[opponents]
SEA = "my-seahawks.mp4"
```

The 49ers are always the favorite-team anchor; home versus away does not change the assigned media. The default is the opponent for the current regular-season week. A manually selected season/week follows the view. Media is optional decoration on the **Matchups front page only**, using the empty left viewport margin plus the board's unused padding. It does not appear on other tabs or game breakdowns; the local preview follows the same rule. It is hidden below 1820px viewport width so it never narrows the board. On wider screens, it keeps a safety gap, preserves its aspect ratio, and never enlarges beyond its native dimensions. Still pictures remain pictures; animations loop silently with no player controls or timestamps. A bye or absent, missing, or invalid media produces no caption, placeholder, or reserved space. Manifest changes are picked up by the UI fragment reload (about 15 seconds); restarting the server is not required.

Convert photos, GIFs, or videos offline with the bundled CLI. It requires the already-installed `ffmpeg` and `ffprobe`, strips audio, and defaults to a short 720px, 8-second output no larger than 8 MiB. MP4 output uses faststart; MP4 and WebM are supported:

```powershell
.\.venv\Scripts\python.exe scripts\convert-media.py "C:\path with spaces\seahawks.gif" --format mp4
.\.venv\Scripts\python.exe scripts\convert-media.py "C:\path with spaces\clip.mov" --format webm --output assets\opponents\my-seahawks.webm
```

The command prints the output file path. Quote source and output paths, especially when they contain spaces.

### Snapshots and refresh

Opening the board queues snapshots for **all tabs and the Special teams subview** for the selected season/week, not just the tab you click. Provider work runs in the shared background coordinator, never in the UI thread. Once the app process starts, the coordinator checks the default season's schedule every minute and keeps its current week's views refreshing about every 45 minutes, even with no connected browsers. It follows week changes automatically. Other selected season/week views refresh while recently used; failed refreshes retry after 60 seconds. The main board can render while reference feeds are still warming. Snapshots whose actual provider-fetch timestamp is at least one hour old remain rejected; optional source failures remain warnings or missing values.

The board scores use this same freshness budget; live scores are not an uncached exception, and no provider's accuracy or timeliness is guaranteed. Set `NFL_BOARD_SNAPSHOT_DIR` to place durable snapshots on another disk:

```powershell
$env:NFL_BOARD_SNAPSHOT_DIR = "D:\nfl-board-snapshots"
```

For a scheduled prewarm (for example, every 30 minutes in Task Scheduler or cron), run with the repository's virtual-environment Python:

```powershell
.\.venv\Scripts\python.exe scripts\refresh-data.py --season 2026
.\.venv\Scripts\python.exe scripts\refresh-data.py --season 2026 --week 10 --all-views
```

The first form follows the current regular week; `--week` selects one explicitly and `--all-views` also prewarms reference tabs. Schedule this job before launching the app if you want a warm local start. Cloud services may sleep and have ephemeral filesystems; a guaranteed always-warm production setup needs an external scheduler and durable shared snapshot storage. This is not a distributed cache provided by the app.

## Streamlit Community Cloud

This is a Streamlit server application with server-side data fetches and WebSockets; static hosting and SPA fallback configuration are not supported.

Deployment requires GitHub access to the repository and a Streamlit Community Cloud account. Commit and push the complete application—not only `app.py`—including `data/`, `assets/`, `requirements.txt`, `runtime.txt`, and `.streamlit/config.toml`.

1. Push the reviewed repository to GitHub: `BrandanMahaffey/nfl-matchup-board`, branch `main`.
2. In Community Cloud, choose **New app**, that repository/branch, and entrypoint `app.py`.
3. In **Advanced settings**, select **Python 3.14**. `runtime.txt` remains runtime metadata for local or other hosted use; it does not select the Community Cloud interpreter. If Python 3.14 is unavailable in the selector, choose a supported version offered by the platform, run the local production check with it, and redeploy after selecting the final version.
4. No secrets or API keys are required. Current providers are public feeds fetched by the server; browsers receive no provider credentials. Future credentials belong in Cloud Secrets as `st.secrets`; locally use ignored `.streamlit/secrets.toml`. Never put secrets in client code or URLs.
5. Choose public or private sharing deliberately. For a private app, configure allowed viewers/invites in sharing settings.
6. Share the resulting `streamlit.app` URL. Existing query parameters such as `?season=2025&week=10&game=...` can be shared as deep links.

Cloud can sleep and cold-start time is variable, and public feeds can be unavailable, rate-limited, or change schema. Do not promise a fixed wake-up time.

### Optional free Community Cloud keep-warm

For the deployed app, `https://nfl-board.streamlit.app/`, `.github/workflows/keep-warm.yml` runs `scripts/keep-warm.mjs` on a public GitHub Actions runner every 30 minutes (at minute 17 and 47), with `workflow_dispatch` for a manual run. GitHub Actions is free for this public repository, subject to GitHub's platform limits. The workflow must be on the repository's default branch with Actions enabled.

The script makes a real browser visit rather than a basic HTTP ping. It keeps the session open until **every required tab snapshot is fresh and ready**; seeing only the header no longer counts as success. This is best effort, not a guarantee that Streamlit will not sleep or restart: Community Cloud's documented hibernation policy sleeps apps after 12 hours without traffic. Scheduled workflows can also be delayed, and GitHub may disable scheduled workflows in public repositories after 60 days of repository inactivity. See [Streamlit app management and hibernation](https://docs.streamlit.io/deploy/streamlit-community-cloud/manage-your-app) and [GitHub scheduled workflows](https://docs.github.com/en/actions/using-workflows/events-that-trigger-workflows#schedule).

Normal tab switching reads the prepared, server-side snapshots shared across visitors. GitHub visits help keep the app awake; the server's background coordinator keeps the default current week refreshed between visits, including when scheduled Actions are delayed. A deployment, cold server, newly selected nondefault season/week, or provider outage can still require an initial warm-up; no expired data is substituted to conceal it. The UI polls about every 15 seconds. No external durable snapshot store is implemented, and the `D:\NFL-Matchup-Board` development copy is not a visitor dependency.


## Data, coverage, and operational limits

- Public feeds can be slow, unavailable, rate-limited, or change schema. Snapshot loading keeps provider work out of the Streamlit request thread; expired snapshots are never returned, even during an outage.
- External ESPN logos can fail independently of the board.
- Play-by-play data can use substantial memory. Supported seasons are hardcoded to **2024–2026**, with a regular-season selector. Statistics through the prior week are available; week 1 has blank prior-week comparisons.
- nfelo is a latest published current snapshot, not a historical archive: the board preserves each team's published source week and may show a mixed source-week range. No future or cross-season ratings are implied, and ratings are not strict historical/pregame values.
- Historical 2024 depth weekly charts have coarse timestamps; newer charts use a timestamp cutoff. Injury-report snapshots are reconstructed from nflverse's week-by-week reports. Each team's latest game/practice report carries into the upcoming matchup week until that team files a newer report; players absent from that newer team report then expire. IR/PUP/NFI/suspension status comes from the latest nflverse weekly roster snapshot at or before the selected week; only players present in that complete snapshot are shown. **Pressure %** is the team pressure rate, volume-weighted across quarterbacks within each week and across weeks, not the most-pressured-QB rate.
- Mandatory schedule failures stop with an error. Optional source failures show a warning or missing values rather than silently presenting healthy-looking zeros.


## Maintenance priorities

1. **Highest value / medium risk:** archive point-in-time feeds with coverage metadata, so historical views can be reproduced.
2. **Medium value / low-to-medium risk:** project play-by-play and other heavy data behind measured, lazy-loaded tabs to reduce memory.
3. **Low value / higher churn:** split the large app only if growth requires it. Avoid speculative redesign.

Primary references: [Streamlit Community Cloud deployment](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy) and the [nfelo README](https://github.com/greerreNFL/nfelo).
