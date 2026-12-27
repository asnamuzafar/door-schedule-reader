# Door Schedule Reader

Turns a photo or poor scan of a door schedule into a clean table, and hands anything it is not sure about to a person.

A door schedule is the table in a building project that lists every door: its size, location, fire rating, glazing and hardware. They often arrive as scans or photos, sometimes with changes written on by hand. Retyping them is slow, and a wrong value can go unnoticed.

![The reader on an invented schedule with a real-world layout](docs/screenshot.png)

**[Try it in your browser](https://asnamuzafar.github.io/door-schedule-reader/)** (four saved samples, nothing to install)

## How it works

1. **Straighten.** Find the table and correct the tilt and perspective (OpenCV).
2. **Find the columns.** Match headings such as "S/O Width", "Structural Opening" or "Door Tag Number", even when the heading is drawn as a separate box, is repeated part-way down, or there are no lines between rows.
3. **Read more than once.** Each cell is read at least twice in different ways (Tesseract). Sizes and references are read a third time.
4. **Accept or ask.** A value is accepted only if two readings agree, no third reading disagrees and it makes sense in that column. "To match existing" is not a size, so a person decides. Coloured pen always goes to a person.
5. **Check.** Simple rules point out repeated references, references that do not fit the pattern, ratings below the project specification and unlikely sizes.

The table can be downloaded only once every uncertain cell has been checked.

## Results on real schedules

Versions 1 to 3 were built only on invented schedules. Tried on real ones from UK planning applications, **version 3 could not read any of the first seven**. Version 4 was rebuilt around them.

| 12 real schedules, 437 values | |
|---|---|
| Accepted, and correct | 372 (85%) |
| Sent to a person | 65 (15%) |
| Accepted, but wrong | 0 |

**Read that with care.** All 12 have now been used to improve the reader. The fairer number is what happened the *first* time it met five it had never seen: it could use only **one** of them properly, found part of another and missed three. It accepted 55 values and all were correct. So a new layout may well not be found, but it tends to stop rather than guess.

Each table was cropped from the drawing on screen, so these are clean images, not photos. The drawings are not included because they belong to their architects; links and scores are in `data/real_schedules.json`.

## Results on invented poor scans

30 new invented schedules (1,764 cells) with blur, tilt, shadows and handwriting, drawn for this version:

| | Accepted | Wrong values accepted |
|---|---|---|
| Version 3 | 73.1% | 3 |
| Version 4 | 70.9% | 10 |

**Version 4 is slightly worse here.** Real room names can be anything, so it no longer corrects them towards a fixed list, and "Corridor" can now come out as "Comidor". Three of the 10 are only a missing space or capital letter. I accepted that trade because version 3 did not work on real schedules at all. All 12 handwritten changes were sent to a person.

Earlier results are in `data/results_test.json` to `data/results_test4.json`, one for each version.

## Limits

- One table per picture. Crop it first if the drawing has several.
- It has not been tested on photos or poor scans of real schedules.
- Very small print and italic references often go to a person.
- It notices coloured pen, but not changes made in black or pencil, and it does not read handwriting.
- The specification used by the rules is invented. **This is not fire safety advice** and it never approves a door.

## Run it

Needs Python 3.11+ and [Tesseract](https://tesseract-ocr.github.io/).

```
pip install -r requirements.txt
uvicorn app:app                      # then open http://localhost:8000
pytest
python -m reader.evaluate dev        # measure it on the practice set
python build_demo.py                 # rebuild the browser version in docs/
```

## Next

- More real layouts, each scored on its first run before anything is changed
- Real photos and scans, not only clean drawings
- Suggest a spelling when a room name looks misread, without changing it silently
