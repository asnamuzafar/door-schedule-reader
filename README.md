# Door Schedule Reader

Turns a photo or poor scan of a door schedule into a clean table, and hands anything it is not sure about to a person.

A door schedule is the table in a building project that lists every door: its size, location, fire rating, glazing and hardware. They often arrive as scans or photos, sometimes with changes written on by hand. Retyping them is slow, and a wrong value can go unnoticed.

![A schedule with a change written on by hand](samples/pen.jpg)

## How it works

1. **Straighten.** Find the table, correct the tilt and perspective (OpenCV).
2. **Read more than once.** Each cell is read at least twice in different ways (Tesseract), and a third time if only one reading made sense.
3. **Accept or ask.** A value is accepted only if two readings agree and it is allowed in that column. Cells changed in coloured pen always go to a person.
4. **Check.** Simple rules point out repeated door references, ratings below the project specification and unlikely sizes.

The table can be downloaded only once every uncertain cell has been checked.

## Results

30 test schedules (1,820 cells), including typefaces not used while building it. The settings were fixed first and the test was run once.

| | Read correctly without help | Wrong values let through | Left blank or sent to a person |
|---|---|---|---|
| This reader | 78.8% | 5 | 20.9% |
| Reading each cell once | 78.7% | 13 | 20.6% |
| Tesseract on the whole table | 3.0% | 27 | 95.5% |

- The gain over reading each cell once is **fewer wrong values, not less checking**.
- Three of the five wrong values were impossible sizes that the rules flagged. **Two would have passed unnoticed**: a width of 1126 read as 1260, and hardware set H4 read as H5.
- All 14 handwritten changes were sent to a person.
- Of 49 planted mistakes, 38 were flagged straight away and the other 11 sat in cells already waiting for a person.
- Tesseract scores so low on the whole table mainly because it reads the ruled lines as letters.
- The worst scan had only 8% of its cells accepted. Poor scans mostly go to a person.
- About 6.5 seconds a page on two CPU cores.

Full output is in `data/results_test.json`. Any later change to the reader needs a new test set, because this one has now been seen.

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

- Send unlikely sizes back for another look before accepting them
- Read more of the poor scans, then measure on a new test set
- Try it on real, openly published schedules
