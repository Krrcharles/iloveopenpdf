import io
import re
from typing import Any, Dict, List, Sequence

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


def detect_text_zones(file: io.BytesIO) -> Dict[str, Any]:
    """
    Détecte les blocs de texte natifs d'un PDF avec leurs coordonnées.

    Cette fonction ne fait pas d'OCR : elle liste uniquement les zones de texte déjà présentes
    dans la couche texte du PDF, afin de pouvoir les sélectionner visuellement avant suppression.
    """
    fitz = _load_pymupdf()
    document = fitz.open(stream=file.getvalue(), filetype="pdf")
    pages = []

    for page_index, page in enumerate(document, start=1):
        page_zones = []
        text_page = page.get_text("dict")

        for block in text_page.get("blocks", []):
            if block.get("type") != 0:
                continue

            lines = []
            snippets = []
            for line_index, line in enumerate(block.get("lines", []), start=1):
                line_text = "".join(span.get("text", "") for span in line.get("spans", []))
                line_text = " ".join(line_text.split())
                if not line_text:
                    continue

                lines.append(
                    {
                        "line_number": line_index,
                        "text": line_text,
                        "bbox": _round_bbox(line.get("bbox", block["bbox"])),
                    }
                )
                snippets.append(line_text)

            text = "\n".join(snippets).strip()
            if not text:
                continue

            page_zones.append(
                {
                    "id": _zone_id(page_index, len(page_zones) + 1),
                    "page_number": page_index,
                    "zone_number": len(page_zones) + 1,
                    "text": text,
                    "preview": _truncate_text(text),
                    "bbox": _round_bbox(block["bbox"]),
                    "lines": lines,
                }
            )

        pages.append(
            {
                "page_number": page_index,
                "width": round(page.rect.width, 2),
                "height": round(page.rect.height, 2),
                "zones": page_zones,
            }
        )

    document.close()
    return {
        "metadata": {"pages": len(pages), "ocr": False, "source": "text-layer"},
        "pages": pages,
        "zones": [zone for page in pages for zone in page["zones"]],
    }


def render_page_with_text_zones(
    file: io.BytesIO,
    page_number: int,
    zones: Sequence[Dict[str, Any]],
    selected_zone_ids: Sequence[str] | None = None,
    zoom: float = 1.35,
) -> bytes:
    """Retourne une image PNG d'une page avec les zones de texte encadrées."""
    fitz = _load_pymupdf()
    selected_zone_ids = set(selected_zone_ids or [])
    document = fitz.open(stream=file.getvalue(), filetype="pdf")
    page = document[page_number - 1]

    for zone in zones:
        rect = fitz.Rect(zone["bbox"])
        is_selected = zone["id"] in selected_zone_ids
        color = (0.95, 0.1, 0.1) if is_selected else (0.1, 0.45, 0.95)
        fill = (1, 0.8, 0.8) if is_selected else None
        page.draw_rect(rect, color=color, fill=fill, fill_opacity=0.22 if is_selected else 0, width=1.4)
        page.insert_text(
            fitz.Point(rect.x0 + 2, max(rect.y0 - 3, 8)),
            str(zone["zone_number"]),
            fontsize=8,
            color=color,
        )

    pixmap = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
    image = pixmap.tobytes("png")
    document.close()
    return image


def redact_text_zones(
    file: io.BytesIO,
    zones: Sequence[Dict[str, Any]],
    selected_zone_ids: Sequence[str],
    replacement_color: tuple[float, float, float] = (1, 1, 1),
) -> io.BytesIO:
    """
    Supprime réellement les zones de texte sélectionnées en appliquant des annotations de rédaction.

    Les zones sélectionnées sont effacées du contenu PDF et remplacées par un rectangle blanc.
    """
    fitz = _load_pymupdf()
    selected_zone_ids = set(selected_zone_ids)
    if not selected_zone_ids:
        raise ValueError("Aucune zone sélectionnée.")

    document = fitz.open(stream=file.getvalue(), filetype="pdf")
    zones_by_page: Dict[int, List[Dict[str, Any]]] = {}
    for zone in zones:
        if zone["id"] in selected_zone_ids:
            zones_by_page.setdefault(zone["page_number"], []).append(zone)

    for page_number, page_zones in zones_by_page.items():
        page = document[page_number - 1]
        for zone in page_zones:
            page.add_redact_annot(fitz.Rect(zone["bbox"]), fill=replacement_color)
        page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_NONE)

    output = io.BytesIO(document.tobytes(garbage=4, deflate=True))
    document.close()
    output.seek(0)
    return output


def _zone_id(page_number: int, zone_number: int) -> str:
    return f"p{page_number}-z{zone_number}"


def _round_bbox(bbox: Sequence[float]) -> List[float]:
    return [round(float(value), 2) for value in bbox]


def _truncate_text(text: str, limit: int = 120) -> str:
    compact_text = " ".join(text.split())
    if len(compact_text) <= limit:
        return compact_text
    return f"{compact_text[: limit - 1]}…"


def _load_pymupdf():
    try:
        import fitz
    except ModuleNotFoundError as exc:
        raise RuntimeError(
            "La dépendance PyMuPDF est requise pour supprimer visuellement des zones de texte. "
            "Installez les dépendances avec `pip install -r requirements.txt`."
        ) from exc

    return fitz
