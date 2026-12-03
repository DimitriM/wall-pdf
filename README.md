# wall-pdf

Generates a PDF report of the charging sessions on a Wallbox charger, priced at the
[CREG home charging rate](https://www.creg.be/nl/consumenten/prijzen-en-tarieven/tarief-voor-terugbetaling-thuisladen-bedrijfswagens)
for reimbursing home charging of company cars.

For the chosen month (or several consecutive months), the report:

- fetches all sessions of the first charger on your Wallbox account
- prices each session at the CREG rate for your region in the quarter the session started
- lists each session (start, end, charging time, energy, cost) with the total cost at the bottom
- saves it as `Laad rapport YYYY-MM.pdf`, or `Laad rapport YYYY-MM tot YYYY-MM.pdf` for several months

## Usage with Docker (recommended)

Requires [Docker](https://docs.docker.com/get-docker/).

1. Optionally adjust the default month and region at the top of [run-report.sh](run-report.sh).

2. Generate the report, giving your Wallbox account email on the command line:

   ```sh
   WALLBOX_USER=you@example.com ./run-report.sh             # settings from the script
   WALLBOX_USER=you@example.com ./run-report.sh 10          # October
   WALLBOX_USER=you@example.com ./run-report.sh 12 2025     # December 2025
   WALLBOX_USER=you@example.com ./run-report.sh 10 2026 3   # one report on October to December 2026
   ```

   The script asks for your Wallbox password, without showing what you type. To skip the question, set
   `WALLBOX_PASSWORD` as well. To avoid typing your email every time, export it once in your shell:

   ```sh
   export WALLBOX_USER=you@example.com
   ./run-report.sh 11
   ```

   The arguments are month, year and number of months, and override the values in the script.

The PDF is saved to `./reports`. Set `OUTPUT_DIR` to save it elsewhere:

```sh
OUTPUT_DIR=~/Documents/laadrapporten WALLBOX_USER=you@example.com ./run-report.sh 11
```

The script builds the Docker image the first time, and rebuilds it automatically when the code changes.

### Prebuilt image

Every push to `main` publishes the image to GitHub Container Registry, for both Intel/AMD and ARM machines:

```sh
docker pull ghcr.io/dimitrim/wall-pdf:latest

# Web page
docker run --rm -p 127.0.0.1:8888:8888 -e WALLBOX_USER -e WALLBOX_PASSWORD ghcr.io/dimitrim/wall-pdf

# One report, saved to ./reports
docker run --rm -e WALLBOX_USER -e WALLBOX_PASSWORD -e REPORT_MONTH=11 \
  --user "$(id -u):$(id -g)" -v "$PWD/reports:/reports" ghcr.io/dimitrim/wall-pdf python /app/main.py
```

`-e WALLBOX_USER -e WALLBOX_PASSWORD` passes the values from your shell, so export them first. Tags: `latest`
(the main branch), the short commit hash (e.g. `sha-4d3b29d`), and `1.2.3` / `1.2` for Git tags like `v1.2.3`.

## Settings

| Variable           | Required | Default        | Description                                  |
|--------------------|----------|----------------|----------------------------------------------|
| `WALLBOX_USER`     | yes      |                | Wallbox account email                        |
| `WALLBOX_PASSWORD` | yes      |                | Wallbox account password                     |
| `REPORT_MONTH`     | yes      |                | (First) month to report on, `1`–`12`         |
| `REPORT_YEAR`      | no       | current year   | Year of `REPORT_MONTH`                       |
| `REPORT_MONTH_COUNT` | no     | `1`            | Number of consecutive months in one report, starting at `REPORT_MONTH`. Can run into the next year: `REPORT_MONTH=11` with `REPORT_MONTH_COUNT=3` covers November to January |
| `REPORT_REGION`    | no       | `Vlaanderen`   | CREG region: `Vlaanderen`, `Brussel` or `Wallonië` |

With `run-report.sh`, the Wallbox login comes from the command line or your shell (see above), and the
other settings from the top of the script.

## Usage without Docker

Requires [uv](https://docs.astral.sh/uv/).

```sh
uv sync
export WALLBOX_USER=you@example.com WALLBOX_PASSWORD=your-password
REPORT_MONTH=11 uv run python main.py
```

The PDF is saved to the current folder.

## Web page

`web.py` serves a small page where you pick the month, year and number of months, and click
**Apply** to download the PDF. The Wallbox login and `REPORT_REGION` come from the environment, as above.

Without Docker:

```sh
export WALLBOX_USER=you@example.com WALLBOX_PASSWORD=your-password
uv run python web.py
```

With Docker:

```sh
docker build -t wall-pdf .
docker run --rm -p 127.0.0.1:8888:8888 \
  -e WALLBOX_USER=you@example.com -e WALLBOX_PASSWORD=your-password \
  wall-pdf
```

The web page is the image's default command. `run-report.sh` runs `python /app/main.py` in the same image
instead. The container runs as an unprivileged user, and Docker's health check reports whether the page
responds (`docker ps` shows `healthy`).

Then open <http://localhost:8888>.

| Variable   | Default     | Description |
|------------|-------------|-------------|
| `WEB_HOST` | `127.0.0.1` (`0.0.0.0` in Docker) | Address to listen on |
| `WEB_PORT` | `8888`      | Port to listen on |

The page has no login: anyone who can open it can download reports with your Wallbox account. Keep it
on localhost (as in the commands above) unless it's only reachable from a network you trust.

## Notes

- **CREG rates:** the CREG page only shows the last eight quarters. Reports that include older months stop
  with an error listing the quarters that are available.
- **Charger:** only the first charger on the Wallbox account is included.
- **Times** are shown in Belgian time (Europe/Brussels).

## Development

```sh
uv sync                # installs dev tools too (ruff)
uv run ruff check .
```
