# TZHist Research Platform

Local browser workspace for historical timezone research on top of the repository's preprocessed `tzhist_*.txt` files.

## What it does

- indexes the current world, USA, and Canada zone source files
- searches zones by name, AZN, and source set
- shows interval histories and source excerpts for each zone
- surfaces the current high-risk states listed in the repository README
- includes a seeded Michigan/Kalamazoo case study and browser-local research notes

## Run it

```bash
python -m research_platform.app --port 8765
```

Then open `http://127.0.0.1:8765`.
