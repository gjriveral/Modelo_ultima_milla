"""Log de ETL compartido: una fila por (archivo, hoja, motivo) mas _TOTAL."""

from __future__ import annotations

import csv
from pathlib import Path

LOG_FIELDS = [
    "archivo",
    "hoja",
    "schema",
    "filas_leidas",
    "filas_validas",
    "filas_descartadas",
    "motivo",
    "n",
]


def flatten_logs(logs: list[dict[str, object]]) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    seen_sheets: set[tuple[str, str]] = set()
    total_read = total_valid = total_discarded = total_motivo = 0

    for log in logs:
        archivo = str(log["archivo"])
        hoja = str(log["hoja"])
        key = (archivo, hoja)
        if key not in seen_sheets:
            seen_sheets.add(key)
            total_read += int(log["filas_leidas"])
            total_valid += int(log["filas_validas"])
            total_discarded += int(log["filas_descartadas"])

        if "motivos" not in log and log.get("motivo"):
            n_motivo = int(log.get("n_motivo", 1))
            total_motivo += n_motivo
            rows.append(
                {
                    "archivo": archivo,
                    "hoja": hoja,
                    "schema": log["schema"],
                    "filas_leidas": log["filas_leidas"],
                    "filas_validas": log["filas_validas"],
                    "filas_descartadas": log["filas_descartadas"],
                    "motivo": log["motivo"],
                    "n": n_motivo,
                }
            )
            continue

        motivos = log.get("motivos") or {}
        if not motivos:
            rows.append(
                {
                    "archivo": archivo,
                    "hoja": hoja,
                    "schema": log["schema"],
                    "filas_leidas": log["filas_leidas"],
                    "filas_validas": log["filas_validas"],
                    "filas_descartadas": log["filas_descartadas"],
                    "motivo": "sin_descartes",
                    "n": 0,
                }
            )
            continue

        for motivo, count in sorted(motivos.items()):
            total_motivo += int(count)
            rows.append(
                {
                    "archivo": archivo,
                    "hoja": hoja,
                    "schema": log["schema"],
                    "filas_leidas": log["filas_leidas"],
                    "filas_validas": log["filas_validas"],
                    "filas_descartadas": log["filas_descartadas"],
                    "motivo": motivo,
                    "n": int(count),
                }
            )

    rows.append(
        {
            "archivo": "_TOTAL",
            "hoja": "",
            "schema": "",
            "filas_leidas": total_read,
            "filas_validas": total_valid,
            "filas_descartadas": total_discarded,
            "motivo": "todas",
            "n": total_motivo,
        }
    )
    return rows


def write_log(logs: list[dict[str, object]], path: Path) -> None:
    rows = flatten_logs(logs)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=LOG_FIELDS)
        writer.writeheader()
        writer.writerows(rows)
