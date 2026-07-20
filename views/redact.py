import streamlit as st
from streamlit_extras.add_vertical_space import add_vertical_space

from utils.pdf_processing import detect_text_zones, redact_text_zones, render_page_with_text_zones


def show_redact_page():
    st.header("Supprimer des zones de texte")
    st.markdown(
        "Repérez visuellement les blocs de texte détectés dans la couche texte du PDF, "
        "sélectionnez ceux à supprimer, puis téléchargez une version expurgée. "
        "Cette fonctionnalité ne fait pas d'OCR : les textes scannés comme images ne seront pas détectés."
    )

    add_vertical_space(1)

    uploaded_file = st.file_uploader("Choisissez un fichier PDF", type="pdf")
    if not uploaded_file:
        return

    try:
        with st.spinner("Détection des zones de texte..."):
            text_zones = detect_text_zones(uploaded_file)
    except Exception as e:
        st.error(f"Impossible d'analyser ce PDF : {str(e)}")
        return

    zones = text_zones["zones"]
    if not zones:
        st.warning(
            "Aucune zone de texte exploitable n'a été trouvée. Le PDF contient peut-être uniquement "
            "des images ou des scans."
        )
        return

    st.success(f"{len(zones)} zone(s) de texte détectée(s) sur {text_zones['metadata']['pages']} page(s).")
    st.caption("Les rectangles rouges seront supprimés. Les rectangles bleus sont uniquement indicatifs.")

    option_by_label = {
        f"Page {zone['page_number']} · Zone {zone['zone_number']} — {zone['preview']}": zone["id"]
        for zone in zones
    }
    selected_labels = st.multiselect(
        "Zones à supprimer",
        list(option_by_label.keys()),
        help="Sélectionnez un ou plusieurs blocs. L'aperçu ci-dessous met les zones choisies en rouge.",
    )
    selected_zone_ids = [option_by_label[label] for label in selected_labels]

    page_options = [page["page_number"] for page in text_zones["pages"]]
    preview_page_number = st.selectbox("Page à prévisualiser", page_options)
    preview_page = next(page for page in text_zones["pages"] if page["page_number"] == preview_page_number)

    try:
        preview_image = render_page_with_text_zones(
            uploaded_file,
            preview_page_number,
            preview_page["zones"],
            selected_zone_ids,
        )
        st.image(preview_image, caption=f"Aperçu de la page {preview_page_number}", use_container_width=True)
    except Exception as e:
        st.warning(f"Aperçu indisponible : {str(e)}")

    if st.button("Supprimer les zones sélectionnées", type="primary"):
        if not selected_zone_ids:
            st.warning("Veuillez sélectionner au moins une zone à supprimer.")
            return

        try:
            with st.spinner("Suppression des zones sélectionnées..."):
                redacted_pdf = redact_text_zones(uploaded_file, zones, selected_zone_ids)

            st.success("Suppression terminée !")
            st.download_button(
                label="Télécharger le PDF expurgé",
                data=redacted_pdf,
                file_name="pdf_zones_supprimees.pdf",
                mime="application/pdf",
            )
        except Exception as e:
            st.error(f"Erreur pendant la suppression : {str(e)}")
