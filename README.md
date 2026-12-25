# Door Schedule Reader

Turns a photo or poor scan of a door schedule into a clean table, and hands anything it is not sure about to a person.

A door schedule is the table in a building project that lists every door: its size, location, fire rating, glazing and hardware. They often arrive as scans or photos, sometimes with changes written on by hand. Retyping them is slow, and a wrong value can go unnoticed.

![A schedule with a change written on by hand](samples/pen.jpg)

## How it works

1. **Straighten.** Find the table, correct the tilt and perspective (OpenCV).
2. **Read more than once.** Each cell is read at least twice in different ways (Tesseract), and a third time if only one reading made sense. Sizes are read a third time even when the first two agree.
3. **Accept or ask.** A value is accepted only if two readings agree, no third reading disagrees and it is allowed in that column. Cells changed in coloured pen always go to a person.
4. **Check.** Simple rules point out repeated door references, ratings below the project specification and unlikely sizes.

The table can be downloaded only once every uncertain cell has been checked.

## Results

**Version 3, on 30 schedules (1,841 cells) it had never seen**, run once:

| | |
|---|---|
| Accepted automatically | 81.9% |
| Sent to a person | 18.1% |
| Wrong values accepted | **2** |
| Handwritten changes sent to a person | 8 of 8 |
| Planted mistakes flagged straight away | 32 of 41 |
| Planted mistakes in cells waiting for a person | the other 9 |

Both wrong values were door references on one page (L01 read as L61, L03 as L63). Nothing catches those yet. Reading each cell only once would have let through 15 wrong values.

### How each version changed

| Version | Change | First set: accepted | First set: wrong | New set for that version: before and after |
|---|---|---|---|---|
| 1 | Two readings must agree | 79.1% | 5 | |
| 2 | Sizes are read again without the digits-only hint | 77.3% | 2 | wrong 0 to 0, accepted 87.5% to 86.0% |
| 3 | Letters in hardware codes are no longer guessed to be digits | 76.0% | 1 | wrong 2 to 2, accepted 83.5% to 81.9% |

- Versions 2 and 3 were designed using errors in the first set, so the fall from 5 to 1 is **not independent proof**. The new sets show what the changes cost (about 1.5% more cells to check each time) but not yet a benefit. I kept them because a wrong value costs more than an extra check.
- The error left in the first set is a width of 1126 read as 126, which the size rule flags.
- Tesseract on the whole table, without splitting it into cells, got only 1% to 3% right, mainly because it reads the ruled lines as letters.
- Poor scans mostly go to a person.

Full output is in `data/results_test.json` (version 1), `data/results_test2.json` (version 2) and `data/results_test3.json` (version 3). Reading takes about 6 to 7 seconds a page on two CPU cores.

## Limits

- Every schedule is **generated and fictional**. It has not been tested on real ones, which will be harder.
- It needs a table with ruled lines and headings it recognises, one page at a time.
- It notices coloured pen, but not changes made in black or pencil, and it does not read handwriting.
- The product codes, sizes and specification are invented. **This is not fire safety advice** and it never approves a door.

## Run it

Needs Python 3.11+ and [Tesseract](https://tesseract-ocr.github.io/).

```
pip install -r requirements.txt
uvicorn app:app                      # then open http://localhost:8000
pytest
python -m reader.evaluate dev        # measure it on the practice set
```

## Next

- Use the numbering of door references to spot one that does not fit, such as L61 between L02 and L03
- Read more of the poor scans, then measure on a new test set
- Try it on real, openly published schedules
