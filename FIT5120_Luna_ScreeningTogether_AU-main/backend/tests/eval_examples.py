"""Read the evaluation examples from eval_examples.xlsx, which has one sheet per dataset."""

from pathlib import Path

from openpyxl import load_workbook

EXAMPLES_FILE = Path(__file__).with_name("eval_examples.xlsx")


def read_rows(sheet: str) -> list[tuple[str, dict]]:
    """Return each filled row as (where it is, {column: text or None}). Row 1 holds the column names."""
    header, *rows = load_workbook(EXAMPLES_FILE, data_only=True)[sheet].iter_rows(values_only=True)
    filled = []
    for number, row in enumerate(rows, start=2):
        cells = [None if cell is None else str(cell).strip() or None for cell in row]
        if any(cells):
            filled.append((f"{EXAMPLES_FILE.name}, sheet {sheet}, row {number}", dict(zip(header, cells))))
    return filled
