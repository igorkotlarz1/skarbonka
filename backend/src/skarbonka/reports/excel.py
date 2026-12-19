"""The Excel file in the old notebook's layout (M10).

Columns Data, Sklep, Kategoria, Kwota; the list; an empty row; per-category sums; SUMA.
Every amount is written as a value (no formulas), so any viewer shows it without a
recalculation engine. Charts sit to the right of the table, as in the notebook.
"""

import io

import xlsxwriter

from skarbonka.reports.model import Report

MONEY = '#,##0.00 "zł"'
HEADER = ("Data", "Sklep", "Kategoria", "Kwota")


def render_xlsx(report: Report) -> bytes:
    buffer = io.BytesIO()
    book = xlsxwriter.Workbook(buffer, {"in_memory": True})
    sheet = book.add_worksheet("Rozliczenie")
    bold = book.add_format({"bold": True})
    date = book.add_format({"num_format": "dd.mm.yyyy"})
    money = book.add_format({"num_format": MONEY})
    money_bold = book.add_format({"num_format": MONEY, "bold": True, "top": 1})
    label_bold = book.add_format({"bold": True, "top": 1})

    sheet.write_row(0, 0, HEADER, bold)
    for r, line in enumerate(report.lines, start=1):
        sheet.write_datetime(r, 0, line.day, date)
        sheet.write_string(r, 1, line.shop + (" (zaksięgowana później)" if line.late else ""))
        sheet.write_string(r, 2, line.category)
        sheet.write_number(r, 3, float(line.amount), money)  # Excel stores IEEE doubles

    first = len(report.lines) + 2  # one empty row after the list
    for offset, c in enumerate(report.categories):
        sheet.write_string(first + offset, 2, c.name)
        sheet.write_number(first + offset, 3, float(c.total), money)
    last = first + len(report.categories) - 1
    sheet.write_string(last + 1, 2, "SUMA", label_bold)
    sheet.write_number(last + 1, 3, float(report.total), money_bold)

    sheet.set_column(0, 0, 12)
    sheet.set_column(1, 1, 34)
    sheet.set_column(2, 2, 28)
    sheet.set_column(3, 3, 14)
    sheet.freeze_panes(1, 0)

    if report.categories:
        names = ["Rozliczenie", first, 2, last, 2]
        values = ["Rozliczenie", first, 3, last, 3]
        pie = book.add_chart({"type": "pie"})
        pie.add_series({"name": "Udział kategorii", "categories": names, "values": values,
                        "data_labels": {"percentage": True}})  # fmt: skip
        pie.set_title({"name": "Udział kategorii"})
        sheet.insert_chart(1, 5, pie)
        bar = book.add_chart({"type": "bar"})
        bar.add_series({"name": "Kwota", "categories": names, "values": values})
        bar.set_title({"name": "Kwoty według kategorii"})
        bar.set_legend({"none": True})
        bar.set_x_axis({"num_format": MONEY})
        sheet.insert_chart(17, 5, bar)

    book.close()
    return buffer.getvalue()
