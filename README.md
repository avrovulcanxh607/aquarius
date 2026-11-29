# Aquarius

Playout controller for an OBS based TV channel. It plans the schedule ahead, keeps an EPG and switches OBS scenes.

## Requirements

- Python 3.10+, `pip install -r requirements.txt`
- OBS 28+ with obs-websocket enabled
- `ffprobe` (ffmpeg) for episode durations

## OBS setup

- Scenes: Media 1 (contains a media source named VT 1), Clock, Ident, Breakfiller, OS 1
- Scene and source names can be changed in the Settings tab

## Run

Two separate processes that share only the files in `data/`:

```
python -m aquarius play [--data data]
python -m aquarius web [--data data]
```

`play` runs the channel and plans missing days. `web` serves the UI (default http://127.0.0.1:8080/). Changing OBS or web settings needs a restart of the matching process.

## Data

- `settings.json`, `schedule.json`
- `programmes/<id>.json`
- `plan/YYYY-MM-DD.json`, `state.json`
- `epg.json` (path set by `epg_path`)

## Planning

The plan always covers today plus `plan_days` days (minimum 3). Every change in the UI replans from now: events that already started are kept, the rest is rebuilt. A schedule for a specific date replaces the weekday schedule for that day.
