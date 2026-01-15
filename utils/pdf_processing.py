import io
from typing import List, Union
from pypdf import PdfReader, PdfWriter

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