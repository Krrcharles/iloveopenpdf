import streamlit as st
from streamlit_extras.badges import badge
from streamlit_extras.app_logo import add_logo
from views.merge import show_merge_page
from views.extract import show_extract_page
from views.text_extract import show_text_extract_page
from views.redact import show_redact_page

# Configuration de la page (doit être la première commande Streamlit)
st.set_page_config(
    page_title="PDF ToolKit - Alternative Pro",
    page_icon="📄",
    layout="centered"
)


def main():
    # Sidebar de navigation
    with st.sidebar:
        st.title("ILoveOpenPDF")
        st.markdown("Une suite d'outils simple et sécurisée pour gérer vos documents.")
        
        # Menu de navigation
        choice = st.radio(
            "Outils disponibles :",
            ["Fusionner PDF", "Extraire Pages", "Extraire Texte", "Supprimer Texte"]
        )
        
        st.markdown("---")
        # Petit badge sympa via streamlit-extras
        badge(type="github", name="streamlit/streamlit")
        st.caption("Développé avec Python & Streamlit")

    # Routage vers les vues
    if choice == "Fusionner PDF":
        show_merge_page()
    elif choice == "Extraire Pages":
        show_extract_page()
    elif choice == "Extraire Texte":
        show_text_extract_page()
    elif choice == "Supprimer Texte":
        show_redact_page()

    # Footer discret
    st.markdown("---")
    st.markdown(
        "<div style='text-align: center; color: grey;'>Les fichiers sont traités en mémoire et ne sont pas conservés.</div>",
        unsafe_allow_html=True
    )


if __name__ == "__main__":
    main()