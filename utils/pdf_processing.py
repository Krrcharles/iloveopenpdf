import io
import re
from typing import Any, Dict, List

from pypdf import PdfReader, PdfWriter


READING_ORDER_AUTO = "auto"
READING_ORDER_PDF = "pdf"
READING_ORDER_COLUMNS = "columns"
SUPPORTED_READING_ORDERS = {READING_ORDER_AUTO, READING_ORDER_PDF, READING_ORDER_COLUMNS}


def merge_pdfs(files: List[io.BytesIO]) -> io.BytesIO:
    """
    Fusionne une liste de fichiers PDF ouverts en un seul fichier PDF.

    Args:
        files (List[io.BytesIO]): Liste des fichiers PDF en mémoire.

    Returns:
        io.BytesIO: Le fichier PDF fusionné en mémoire.
    """
    merger = PdfWriter()

    for pdf_file in files:
        merger.append(pdf_file)

    output_buffer = io.BytesIO()
    merger.write(output_buffer)
    merger.close()

    # Remettre le curseur au début du fichier pour la lecture
    output_buffer.seek(0)
    return output_buffer


def extract_pages(file: io.BytesIO, page_range_str: str) -> io.BytesIO:
    """
    Extrait des pages spécifiques d'un PDF basé sur une chaîne de caractères (ex: "1,3,5-7").

    Args:
        file (io.BytesIO): Le fichier source.
        page_range_str (str): Les pages à extraire (format humain, commence à 1).

    Returns:
        io.BytesIO: Le nouveau fichier PDF contenant les pages extraites.
    """
    reader = PdfReader(file)
    writer = PdfWriter()
    total_pages = len(reader.pages)

    # Parse la chaîne de sélection (ex: "1-3, 5")
    selected_indices = set()
    parts = page_range_str.split(',')

    for part in parts:
        part = part.strip()
        if '-' in part:
            start, end = map(int, part.split('-'))
            # Ajouter la plage (ajuster pour l'index 0 de Python)
            for i in range(start - 1, end):
                if 0 <= i < total_pages:
                    selected_indices.add(i)
        else:
            if part.isdigit():
                idx = int(part) - 1
                if 0 <= idx < total_pages:
                    selected_indices.add(idx)

    # Trier les pages pour garder l'ordre
    for idx in sorted(list(selected_indices)):
        writer.add_page(reader.pages[idx])

    output_buffer = io.BytesIO()
    writer.write(output_buffer)
    writer.close()
    output_buffer.seek(0)

    return output_buffer


def extract_structured_text(file: io.BytesIO, reading_order: str = READING_ORDER_AUTO) -> Dict[str, Any]:
    """
    Extrait le texte textuel d'un PDF en conservant une structure par page, bloc et ligne.

    Cette extraction n'effectue pas d'OCR : seuls les textes déjà présents dans le PDF sont lus.
    Par défaut, l'ordre interne du PDF est respecté quand il est déjà cohérent. Si des colonnes
    sont détectées et que l'ordre interne alterne entre elles ligne par ligne, les lignes sont
    relues colonne par colonne pour éviter de mélanger les colonnes.

    Args:
        file (io.BytesIO): Le fichier PDF source.
        reading_order (str): "auto", "pdf" ou "columns".

    Returns:
        Dict[str, Any]: Un document structuré avec le texte complet, les pages, blocs et lignes.
    """
    if reading_order not in SUPPORTED_READING_ORDERS:
        raise ValueError("reading_order doit être 'auto', 'pdf' ou 'columns'.")

    reader = PdfReader(file)
    pages = []

    for page_number, page in enumerate(reader.pages, start=1):
        fragments = []

        def collect_fragment(text, _current_matrix, text_matrix, _font_dict, font_size):
            cleaned_text = text.replace("\x00", "")
            if not cleaned_text.strip():
                return

            fragments.append(
                {
                    "text": cleaned_text,
                    "x": round(float(text_matrix[4]), 2),
                    "y": round(float(text_matrix[5]), 2),
                    "font_size": round(float(font_size or 0), 2),
                    "order": len(fragments),
                }
            )

        page.extract_text(visitor_text=collect_fragment)
        page_width = round(float(page.mediabox.width), 2)
        page_height = round(float(page.mediabox.height), 2)
        pdf_order_lines = _group_fragments_in_pdf_order(fragments, page_width)
        columns = _detect_columns(pdf_order_lines, page_width)
        layout_columns = _extract_layout_columns(
            page.extract_text(extraction_mode="layout"),
            page_width,
        )
        ordered_lines, applied_reading_order, columns = _resolve_reading_order(
            pdf_order_lines,
            columns,
            layout_columns,
            reading_order,
        )
        blocks = _group_lines_into_blocks(ordered_lines)
        page_text = "\n\n".join(block["text"] for block in blocks if block["text"])

        pages.append(
            {
                "page_number": page_number,
                "width": page_width,
                "height": page_height,
                "reading_order": applied_reading_order,
                "column_count": len(columns),
                "columns": columns,
                "text": page_text,
                "blocks": blocks,
            }
        )

    return {
        "metadata": {
            "pages": len(pages),
            "ocr": False,
            "source": "text-layer",
            "requested_reading_order": reading_order,
        },
        "text": "\n\n".join(page["text"] for page in pages if page["text"]),
        "pages": pages,
    }


def structured_text_to_markdown(structured_text: Dict[str, Any]) -> str:
    """Convertit le résultat de l'extraction structurée en Markdown lisible."""
    markdown_pages = []

    for page in structured_text["pages"]:
        content = page["text"].strip() or "_Aucun texte exploitable sur cette page._"
        markdown_pages.append(f"## Page {page['page_number']}\n\n{content}")

    return "\n\n---\n\n".join(markdown_pages)


def _group_fragments_in_pdf_order(
    fragments: List[Dict[str, Any]],
    page_width: float,
    y_tolerance: float = 3.0,
) -> List[Dict[str, Any]]:
    """
    Construit des lignes en conservant d'abord l'ordre de contenu du PDF.

    Contrairement à un tri global par position, cela évite de casser les PDF dont le flux texte
    est déjà dans le bon ordre de lecture, notamment les documents multi-colonnes encodés colonne
    par colonne.
    """
    if not fragments:
        return []

    max_inline_gap = max(page_width * 0.12, 45)
    lines = []
    current_fragments = [fragments[0]]

    for fragment in fragments[1:]:
        previous_fragment = current_fragments[-1]
        same_baseline = abs(fragment["y"] - previous_fragment["y"]) <= y_tolerance
        moves_forward = fragment["x"] >= previous_fragment["x"] - 2
        inline_gap = fragment["x"] - previous_fragment["x"]

        if same_baseline and moves_forward and inline_gap <= max_inline_gap:
            current_fragments.append(fragment)
        else:
            lines.append(_build_line(current_fragments))
            current_fragments = [fragment]

    lines.append(_build_line(current_fragments))
    return lines


def _build_line(fragments: List[Dict[str, Any]]) -> Dict[str, Any]:
    ordered_fragments = sorted(fragments, key=lambda fragment: fragment["x"])
    line_text = "".join(fragment["text"] for fragment in ordered_fragments)
    line_text = " ".join(line_text.split())

    return {
        "text": line_text,
        "x": min(fragment["x"] for fragment in ordered_fragments),
        "y": round(sum(fragment["y"] for fragment in ordered_fragments) / len(ordered_fragments), 2),
        "font_size": max(fragment["font_size"] for fragment in ordered_fragments),
        "order": min(fragment["order"] for fragment in ordered_fragments),
        "fragment_count": len(ordered_fragments),
    }


def _detect_columns(lines: List[Dict[str, Any]], page_width: float) -> List[Dict[str, Any]]:
    """Détecte des groupes horizontaux simples correspondant à des colonnes probables."""
    non_empty_lines = [line for line in lines if line["text"]]
    if not non_empty_lines:
        return []

    sorted_lines = sorted(non_empty_lines, key=lambda line: line["x"])
    min_column_gap = max(page_width * 0.18, 90)
    raw_columns = [[sorted_lines[0]]]

    for line in sorted_lines[1:]:
        previous_line = raw_columns[-1][-1]
        if line["x"] - previous_line["x"] > min_column_gap:
            raw_columns.append([line])
        else:
            raw_columns[-1].append(line)

    if len(raw_columns) == 1:
        return [{"column_number": 1, "x_min": min(line["x"] for line in non_empty_lines)}]

    columns = []
    for index, column_lines in enumerate(raw_columns, start=1):
        x_values = [line["x"] for line in column_lines]
        columns.append(
            {
                "column_number": index,
                "x_min": min(x_values),
                "x_max": max(x_values),
                "line_count": len(column_lines),
            }
        )

    return columns


def _resolve_reading_order(
    lines: List[Dict[str, Any]],
    columns: List[Dict[str, Any]],
    layout_columns: Dict[str, Any] | None,
    requested_reading_order: str,
) -> tuple[List[Dict[str, Any]], str, List[Dict[str, Any]]]:
    if not lines and not layout_columns:
        return [], READING_ORDER_PDF, []

    lines_with_columns = [_with_column_number(line, columns) for line in lines]

    if requested_reading_order == READING_ORDER_PDF:
        return lines_with_columns, READING_ORDER_PDF, columns

    if requested_reading_order == READING_ORDER_COLUMNS:
        if layout_columns:
            return layout_columns["lines"], READING_ORDER_COLUMNS, layout_columns["columns"]
        return _sort_lines_by_columns(lines_with_columns), READING_ORDER_COLUMNS, columns

    if layout_columns and _pdf_order_conflicts_with_layout_columns(lines, layout_columns):
        return layout_columns["lines"], READING_ORDER_COLUMNS, layout_columns["columns"]

    if len(columns) <= 1 or _is_pdf_order_column_major(lines_with_columns):
        return lines_with_columns, READING_ORDER_PDF, columns

    return _sort_lines_by_columns(lines_with_columns), READING_ORDER_COLUMNS, columns



def _extract_layout_columns(layout_text: str, page_width: float) -> Dict[str, Any] | None:
    """
    Extrait une représentation colonne par colonne depuis le mode layout de pypdf.

    Le mode layout garde de grands espacements entre colonnes. On s'en sert uniquement comme
    filet de sécurité quand le visitor pypdf a déjà fusionné plusieurs colonnes sur une même
    ligne visuelle, ou quand l'utilisateur force la lecture par colonnes.
    """
    rows = []
    for raw_line in layout_text.splitlines():
        if not raw_line.strip():
            continue

        parts = [part.strip() for part in re.split(r" {4,}", raw_line.rstrip()) if part.strip()]
        if parts:
            rows.append(parts)

    column_count = max((len(row) for row in rows), default=0)
    multi_column_rows = sum(1 for row in rows if len(row) > 1)

    if column_count <= 1 or multi_column_rows < 2:
        return None

    lines = []
    for column_index in range(column_count):
        for row_index, row in enumerate(rows):
            if column_index >= len(row):
                continue

            text = " ".join(row[column_index].split())
            if not text:
                continue

            lines.append(
                {
                    "text": text,
                    "x": round((page_width / column_count) * column_index, 2),
                    "y": float(-row_index),
                    "font_size": 12,
                    "order": (row_index * column_count) + column_index,
                    "fragment_count": 1,
                    "column_number": column_index + 1,
                }
            )

    columns = [
        {
            "column_number": column_index + 1,
            "x_min": round((page_width / column_count) * column_index, 2),
            "x_max": round((page_width / column_count) * (column_index + 1), 2),
            "line_count": sum(1 for line in lines if line["column_number"] == column_index + 1),
        }
        for column_index in range(column_count)
    ]

    return {
        "text": " ".join(line["text"] for line in lines),
        "lines": lines,
        "columns": columns,
    }


def _pdf_order_conflicts_with_layout_columns(
    lines: List[Dict[str, Any]],
    layout_columns: Dict[str, Any],
) -> bool:
    """Retourne True si l'ordre PDF ressemble à une lecture ligne par ligne multi-colonnes."""
    pdf_text = " ".join(line["text"] for line in lines)
    return _normalize_text(pdf_text) != _normalize_text(layout_columns["text"])


def _normalize_text(text: str) -> str:
    return " ".join(text.split()).casefold()


def _with_column_number(line: Dict[str, Any], columns: List[Dict[str, Any]]) -> Dict[str, Any]:
    if not columns:
        return {**line, "column_number": 1}

    closest_column = min(columns, key=lambda column: abs(line["x"] - column["x_min"]))
    return {**line, "column_number": closest_column["column_number"]}


def _is_pdf_order_column_major(lines: List[Dict[str, Any]]) -> bool:
    """Vérifie si l'ordre PDF parcourt déjà chaque colonne en un bloc continu."""
    column_sequence = [line["column_number"] for line in lines if line["text"]]
    if not column_sequence:
        return True

    transitions = sum(
        1
        for previous_column, current_column in zip(column_sequence, column_sequence[1:])
        if previous_column != current_column
    )
    distinct_columns = len(set(column_sequence))

    return transitions <= max(distinct_columns - 1, 0)


def _sort_lines_by_columns(lines: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return sorted(lines, key=lambda line: (line["column_number"], -line["y"], line["x"], line["order"]))


def _group_lines_into_blocks(lines: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Regroupe les lignes en blocs sans fusionner deux colonnes différentes."""
    if not lines:
        return []

    blocks = []
    current_block = [lines[0]]

    for previous_line, current_line in zip(lines, lines[1:]):
        vertical_gap = abs(previous_line["y"] - current_line["y"])
        expected_gap = max(previous_line["font_size"], current_line["font_size"], 12) * 1.8
        same_column = previous_line["column_number"] == current_line["column_number"]

        if not same_column or vertical_gap > expected_gap:
            blocks.append(_build_block(current_block))
            current_block = [current_line]
        else:
            current_block.append(current_line)

    blocks.append(_build_block(current_block))
    return blocks


def _build_block(lines: List[Dict[str, Any]]) -> Dict[str, Any]:
    text = "\n".join(line["text"] for line in lines)

    return {
        "text": text,
        "line_count": len(lines),
        "column_number": lines[0]["column_number"],
        "bbox": {
            "x": min(line["x"] for line in lines),
            "top_y": max(line["y"] for line in lines),
            "bottom_y": min(line["y"] for line in lines),
        },
        "lines": lines,
    }
