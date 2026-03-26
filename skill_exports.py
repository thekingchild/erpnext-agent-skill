"""
Export helpers: export to CSV/XLSX and send files
"""
import csv
import json
from typing import List, Dict, Any
from xlsxwriter import Workbook


def json_list_to_csv(path: str, data: List[Dict[str, Any]]):
    if not data:
        with open(path, 'w', newline='', encoding='utf-8') as fh:
            fh.write('')
        return path
    keys = list({k for row in data for k in row.keys()})
    with open(path, 'w', newline='', encoding='utf-8') as fh:
        writer = csv.DictWriter(fh, fieldnames=keys)
        writer.writeheader()
        for row in data:
            writer.writerow({k: row.get(k, '') for k in keys})
    return path


def json_list_to_xlsx(path: str, data: List[Dict[str, Any]]):
    workbook = Workbook(path)
    ws = workbook.add_worksheet('data')
    if not data:
        workbook.close()
        return path
    keys = list({k for row in data for k in row.keys()})
    # write header
    for c, k in enumerate(keys):
        ws.write(0, c, k)
    for r, row in enumerate(data, start=1):
        for c, k in enumerate(keys):
            ws.write(r, c, row.get(k, ''))
    workbook.close()
    return path
