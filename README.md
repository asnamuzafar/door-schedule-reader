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

**Version 2, on 30 new schedules (1,638 cells)** drawn after the change was finished, and run once per version:

| | Accepted | Sent to a person | Wrong values accepted |
|---|---|---|---|
| Version 1 | 87.5% | 12.5% | 0 |
| Version 2 | 86.0% | 14.0% | 0 |

- All 9 handwritten changes were sent to a person.
- Of 44 planted mistakes, 38 were flagged straight away and the other 6 sat in cells already waiting for a person.
- Reading each cell only once got 86.8% right and 2 wrong.

### What changed in version 2, and what it cost

Version 1 accepted 5 wrong values on its first test set, 4 of them sizes such as 926 read as 9260. Both readings were told to expect only digits, so they could make the same mistake. Version 2 reads sizes once more without that hint.

| First test set (1,820 cells) | Accepted | Wrong values accepted |
|---|---|---|
| Version 1 | 79.1% | 5 |
| Version 2 | 77.3% | 2 |

The change was designed using this first set, so the drop from 5 to 2 is **not independent proof**. The new schedules turned out easier: neither version accepted a wrong value, so they show the cost of the change (1.5% more cells to check) but not its benefit. I kept it because a wrong size costs more than an extra check.

Two known errors remain on the first set: a width of 1126 read as 126, which the size rule flags, and hardware set H4 read as H5, which nothing catches.

Tesseract on the whole table, without splitting it into cells, got only 1.5% to 3% right, mainly because it reads the ruled lines as letters. Poor scans mostly go to a person: on the worst one in the first set, version 1 accepted only 8% of cells.

Full output is in `data/results_test.json` (version 1, first set) and `data/results_test2.json` (version 2, new set). Reading takes about 7 seconds a page on two CPU cores.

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

- Catch hardware codes that are misread, such as H4 as H5
- Read more of the poor scans, then measure on a new test set
- Try it on real, openly published schedules
