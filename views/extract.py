import streamlit as st
from streamlit_extras.add_vertical_space import add_vertical_space
from utils.pdf_processing import extract_pages

def show_extract_page():
    st.header("Extraire des pages")
    st.markdown("Créez un nouveau document contenant uniquement les pages que vous souhaitez.")
    
    add_vertical_space(1)
    
    uploaded_file = st.file_uploader("Choisissez un fichier PDF", type="pdf")

    if uploaded_file:
        # Instruction utilisateur
        st.markdown("Quelles pages voulez-vous extraire ?")
        st.caption("Exemples : '1', '1,3,5' ou '1-5, 8'")
        
        page_selection = st.text_input("Numéros de pages", placeholder="Ex: 1-3, 5")
        
        if st.button("Extraire les pages", type="primary"):
            if not page_selection:
                st.warning("Veuillez entrer des numéros de pages.")
            else:
                try:
                    with st.spinner("Extraction en cours..."):
                        extracted_pdf = extract_pages(uploaded_file, page_selection)
                        
                        st.success("Extraction terminée !")
                        
                        st.download_button(
                            label="Télécharger le PDF extrait",
                            data=extracted_pdf,
                            file_name="pages_extraites.pdf",
                            mime="application/pdf"
                        )
                except ValueError:
                    st.error("Format de page invalide. Veuillez utiliser des chiffres et des virgules/tirets.")
                except Exception as e:
                    st.error(f"Erreur : {str(e)}")