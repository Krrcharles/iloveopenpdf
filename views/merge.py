import streamlit as st
from streamlit_extras.add_vertical_space import add_vertical_space
from utils.pdf_processing import merge_pdfs

def show_merge_page():
    st.header("Fusionner des PDFs")
    st.markdown("Combinez plusieurs fichiers PDF en un seul document ordonné.")
    
    add_vertical_space(1)
    
    # Upload des fichiers
    uploaded_files = st.file_uploader(
        "Déposez vos fichiers PDF ici", 
        type="pdf", 
        accept_multiple_files=True,
        help="Vous pouvez sélectionner plusieurs fichiers à la fois."
    )

    if uploaded_files:
        st.info(f"{len(uploaded_files)} fichiers chargés prêts à être fusionnés.")
        
        # Bouton d'action
        if st.button("Fusionner les PDF", type="primary"):
            try:
                with st.spinner("Fusion en cours..."):
                    # Appel de la logique métier
                    merged_pdf = merge_pdfs(uploaded_files)
                    
                    st.success("Fusion terminée avec succès !")
                    
                    # Bouton de téléchargement
                    st.download_button(
                        label="Télécharger le PDF fusionné",
                        data=merged_pdf,
                        file_name="fusion_document.pdf",
                        mime="application/pdf"
                    )
            except Exception as e:
                st.error(f"Une erreur est survenue lors de la fusion : {str(e)}")