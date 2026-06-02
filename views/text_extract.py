import json

import streamlit as st
from streamlit_extras.add_vertical_space import add_vertical_space

from utils.pdf_processing import (
    READING_ORDER_AUTO,
    READING_ORDER_COLUMNS,
    READING_ORDER_PDF,
    extract_structured_text,
    structured_text_to_markdown,
)


def show_text_extract_page():
    st.header("Extraire le texte structuré")
    st.markdown(
        "Récupérez le texte déjà présent dans un PDF, organisé par pages, colonnes, blocs et lignes. "
        "Aucun OCR n'est lancé : les pages scannées sans couche texte resteront vides."
    )

    add_vertical_space(1)

    uploaded_file = st.file_uploader("Choisissez un fichier PDF", type="pdf")
    reading_order_options = {
        "Auto — préserver l'ordre PDF si cohérent": READING_ORDER_AUTO,
        "Forcer l'ordre interne du PDF": READING_ORDER_PDF,
        "Forcer la lecture par colonnes": READING_ORDER_COLUMNS,
    }
    selected_reading_order = st.selectbox(
        "Ordre de lecture",
        list(reading_order_options.keys()),
        help=(
            "Auto détecte les colonnes, mais garde l'ordre interne du PDF quand il est déjà "
            "cohérent pour éviter de recasser un document bien encodé."
        ),
    )
    export_format = st.radio(
        "Format d'export",
        ["Markdown", "JSON"],
        horizontal=True,
        help="Markdown pour une lecture simple, JSON pour conserver pages, blocs, lignes et coordonnées.",
    )

    if uploaded_file and st.button("Extraire le texte", type="primary"):
        try:
            with st.spinner("Extraction de la couche texte en cours..."):
                structured_text = extract_structured_text(
                    uploaded_file,
                    reading_order=reading_order_options[selected_reading_order],
                )

            if not structured_text["text"].strip():
                st.warning(
                    "Aucun texte exploitable n'a été trouvé. Le PDF contient peut-être uniquement des images "
                    "ou des scans, et cette fonctionnalité n'effectue pas d'OCR."
                )
                return

            applied_orders = ", ".join(page["reading_order"] for page in structured_text["pages"])
            st.success("Extraction terminée !")
            st.caption(
                f"{structured_text['metadata']['pages']} page(s) analysée(s) depuis la couche texte du PDF. "
                f"Ordre appliqué : {applied_orders}."
            )

            if export_format == "Markdown":
                exported_text = structured_text_to_markdown(structured_text)
                file_name = "texte_structure.md"
                mime = "text/markdown"
            else:
                exported_text = json.dumps(structured_text, ensure_ascii=False, indent=2)
                file_name = "texte_structure.json"
                mime = "application/json"

            st.text_area("Aperçu", exported_text, height=320)
            st.download_button(
                label=f"Télécharger le {export_format}",
                data=exported_text.encode("utf-8"),
                file_name=file_name,
                mime=mime,
            )
        except Exception as e:
            st.error(f"Erreur : {str(e)}")
