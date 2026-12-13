# Tube calendar: Central line works + strikes

A self-updating calendar feed for Google Calendar (or any calendar app).
It combines:

- **Engineering works and planned closures** on the Central line from the TfL API (next 60 days)
- **Strikes**, both from TfL's own notices and from `strikes.json` for strikes announced further ahead

GitHub Actions rebuilds it twice a day and publishes it to GitHub Pages.

## Subscribe

In Google Calendar: **Other calendars → + → From URL**, then paste:

```
https://<your-username>.github.io/tube-calendar/tube.ics
```

Google re-fetches subscribed calendars every few hours (up to about a day).

## Keeping strikes up to date

Edit `strikes.json` on GitHub (pencil icon) and commit. Times are London time.

- New strike: add a line with `start` and `end`.
- Strike called off: add `"called_off": true` to it (or delete it).

If TfL also lists a strike in its API, the manual entry is dropped automatically, so there are no duplicates.

## Summary page

`https://<your-username>.github.io/tube-calendar/` lists this month and next in date order. It is rebuilt with the calendar.

## Keeping the schedule running

GitHub pauses scheduled jobs in public repos after 60 days without commits.
`keepalive.yml` makes a one-line commit to `.keepalive` on the 1st of each month to prevent that.

## Other lines

Change `TUBE_LINES` in `.github/workflows/build.yml`, e.g. `central,elizabeth,district`.

## Optional: TfL API key

Works without one. If you hit rate limits, register free at https://api-portal.tfl.gov.uk
and add the key as a repo secret named `TFL_APP_KEY`.

## Run locally

```
python tubecal.py --out public/tube.ics
python -m unittest discover -s tests
```
