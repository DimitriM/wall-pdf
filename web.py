"""Small web page to generate and download the charging report.

Run with `uv run python web.py` and open http://localhost:8888.

Environment variables:
    WALLBOX_USER      Wallbox account email (required)
    WALLBOX_PASSWORD  Wallbox account password (required)
    REPORT_REGION     CREG region: Vlaanderen, Brussel or Wallonië (default: Vlaanderen)
    WEB_HOST          Address to listen on (default: 127.0.0.1, only this computer)
    WEB_PORT          Port to listen on (default: 8888)

The page has no login: anyone who can open it can download reports with your Wallbox account.
Keep WEB_HOST on 127.0.0.1 unless the page is only reachable from a network you trust.
"""

import asyncio
import calendar
import datetime
import logging
import os
import signal
from urllib.parse import quote

import tornado.web

from main import create_report

log = logging.getLogger("wall-pdf")

PAGE = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Charging report</title>
  <style>
    body { font-family: Helvetica, Arial, sans-serif; background: #f4f7f2; color: #222; margin: 0; }
    main { max-width: 22rem; margin: 4rem auto; background: #fff; padding: 2rem; border-radius: 8px;
           box-shadow: 0 1px 4px rgba(0, 0, 0, 0.12); }
    h1 { font-size: 1.4rem; margin: 0 0 1.5rem; }
    label { display: block; font-weight: bold; margin: 1rem 0 0.3rem; }
    select, input { width: 100%; box-sizing: border-box; padding: 0.5rem; font-size: 1rem;
                    border: 1px solid #bbb; border-radius: 4px; }
    button { margin-top: 1.5rem; width: 100%; padding: 0.7rem; font-size: 1rem; font-weight: bold;
             color: #fff; background: #70AD47; border: 0; border-radius: 4px; cursor: pointer; }
    button:disabled { background: #a9cc91; cursor: wait; }
    .message { margin-top: 1rem; padding: 0.7rem; border-radius: 4px; }
    .error { background: #fde8e8; color: #9b1c1c; }
    .success { background: #E2EFDA; color: #2d5a16; }
    .hint { color: #666; font-size: 0.85rem; margin-top: 0.3rem; }
  </style>
</head>
<body>
<main>
  <h1>Charging report</h1>
  <form id="report-form" action="/report" method="get">
    <label for="month">Month</label>
    <select id="month" name="month">
      {% for number, name in months %}
        <option value="{{ number }}" {{ "selected" if number == month else "" }}>{{ name }}</option>
      {% end %}
    </select>

    <label for="year">Year</label>
    <input id="year" name="year" type="number" min="2000" max="2100" value="{{ year }}" required>

    <label for="count">Number of months</label>
    <input id="count" name="count" type="number" min="1" max="24" value="1" required>
    <div class="hint">Consecutive months in one report, starting at the month above.</div>

    <button id="apply" type="submit">Apply</button>
  </form>
  <div id="message" class="message" hidden></div>
</main>

<script>
  const form = document.getElementById("report-form");
  const button = document.getElementById("apply");
  const message = document.getElementById("message");

  function showMessage(text, kind) {
    message.textContent = text;
    message.className = "message " + kind;
    message.hidden = false;
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    button.disabled = true;
    button.textContent = "Generating…";
    message.hidden = true;

    try {
      const response = await fetch("/report?" + new URLSearchParams(new FormData(form)));
      if (!response.ok) {
        throw new Error(await response.text());
      }
      const filename = decodeURIComponent(response.headers.get("X-Filename"));
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement("a");
      link.href = url;
      link.download = filename;
      link.click();
      URL.revokeObjectURL(url);
      showMessage("Downloaded " + filename + " (" + response.headers.get("X-Summary") + ")", "success");
    } catch (error) {
      showMessage(error.message, "error");
    } finally {
      button.disabled = false;
      button.textContent = "Apply";
    }
  });
</script>
</body>
</html>
"""


class FormHandler(tornado.web.RequestHandler):
    def get(self):
        # Default to last month, the usual report to make
        last_month = datetime.date.today().replace(day=1) - datetime.timedelta(days=1)
        months = [(number, calendar.month_name[number]) for number in range(1, 13)]
        self.write(
            tornado.template.Template(PAGE).generate(
                months=months, month=last_month.month, year=last_month.year
            )
        )


class ReportHandler(tornado.web.RequestHandler):
    async def get(self):
        try:
            month = int(self.get_argument("month"))
            year = int(self.get_argument("year"))
            month_count = int(self.get_argument("count", "1"))
        except ValueError:
            raise tornado.web.HTTPError(400, reason="Month, year and number of months must be numbers")

        settings = self.application.settings
        try:
            # Fetching from CREG and Wallbox blocks, so run it outside the web server's event loop
            report = await asyncio.to_thread(
                create_report,
                settings["wallbox_user"],
                settings["wallbox_password"],
                year,
                month,
                month_count,
                settings["region"],
            )
        except ValueError as error:
            self.send_error_text(400, str(error))
            return
        except Exception:
            log.exception("Creating the report failed")
            self.send_error_text(500, "Creating the report failed, see the server log for details")
            return

        filename = quote(report.filename)
        self.set_header("Content-Type", "application/pdf")
        self.set_header("Content-Disposition", f"attachment; filename*=UTF-8''{filename}")
        self.set_header("X-Filename", filename)
        self.set_header("X-Summary", report.summary())
        self.write(report.pdf)

    def send_error_text(self, status: int, text: str) -> None:
        self.set_status(status)
        self.set_header("Content-Type", "text/plain; charset=utf-8")
        self.write(text)

    def write_error(self, status_code, **kwargs):
        self.set_header("Content-Type", "text/plain; charset=utf-8")
        self.write(self._reason)


def make_app() -> tornado.web.Application:
    return tornado.web.Application(
        [
            (r"/", FormHandler),
            (r"/report", ReportHandler),
        ],
        wallbox_user=os.environ["WALLBOX_USER"],
        wallbox_password=os.environ["WALLBOX_PASSWORD"],
        region=os.environ.get("REPORT_REGION") or "Vlaanderen",
    )


async def main() -> None:
    logging.basicConfig(level=logging.INFO)
    host = os.environ.get("WEB_HOST") or "127.0.0.1"
    port = int(os.environ.get("WEB_PORT") or 8888)

    app = make_app()
    server = app.listen(port, address=host)
    log.info("Open http://localhost:%d in your browser", port)

    # Stop cleanly on Ctrl+C or `docker stop` (SIGTERM)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for signal_number in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(signal_number, stop.set)
    await stop.wait()

    log.info("Shutting down")
    server.stop()


if __name__ == "__main__":
    asyncio.run(main())
