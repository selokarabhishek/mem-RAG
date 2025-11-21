"""
Enhanced Streamlit UI with voice input support for Multimodal RAG system.
Provides document upload, chat interface, and voice input.
"""
import streamlit as st
import requests
import os
from pathlib import Path
from typing import List, Dict, Any
import uuid
import io

# Configure page
st.set_page_config(
    page_title="Multimodal RAG System",
    page_icon="🔍",
    layout="wide",
    initial_sidebar_state="expanded",
)

# API configuration
API_URL = os.getenv("API_URL", "http://localhost:8000")
API_KEY = os.getenv("API_KEY", "demo-key-123")


def initialize_session_state():
    """Initialize session state variables."""
    if "session_id" not in st.session_state:
        st.session_state.session_id = str(uuid.uuid4())

    if "messages" not in st.session_state:
        st.session_state.messages = []

    if "uploaded_docs" not in st.session_state:
        st.session_state.uploaded_docs = []

    if "voice_mode" not in st.session_state:
        st.session_state.voice_mode = False


def upload_document(file) -> Dict[str, Any]:
    """Upload document to API."""
    try:
        files = {"file": (file.name, file.getvalue(), file.type)}
        headers = {"X-API-Key": API_KEY}

        response = requests.post(
            f"{API_URL}/documents/upload",
            files=files,
            headers=headers,
        )

        response.raise_for_status()
        return response.json()

    except Exception as e:
        return {"error": str(e)}


def transcribe_audio(audio_bytes, filename="audio.webm") -> Dict[str, Any]:
    """
    Transcribe audio to text using the API.

    Args:
        audio_bytes: Audio file bytes
        filename: Filename for the audio

    Returns:
        Transcription result dictionary
    """
    try:
        files = {"file": (filename, audio_bytes, "audio/webm")}
        headers = {"X-API-Key": API_KEY}

        response = requests.post(
            f"{API_URL}/transcribe",
            files=files,
            headers=headers,
        )

        response.raise_for_status()
        return response.json()

    except Exception as e:
        return {"error": str(e)}


def search_documents(query: str, top_k: int = 10) -> Dict[str, Any]:
    """Search documents."""
    try:
        headers = {"X-API-Key": API_KEY}
        payload = {
            "query": query,
            "top_k": top_k,
        }

        response = requests.post(
            f"{API_URL}/search",
            json=payload,
            headers=headers,
        )

        response.raise_for_status()
        return response.json()

    except Exception as e:
        return {"error": str(e)}


def chat(
    query: str,
    user_id: str = "default_user",
    session_id: str = None,
    top_k: int = 10,
    use_memory: bool = True,
    use_reranking: bool = True,
) -> Dict[str, Any]:
    """Send chat query to API."""
    try:
        headers = {"X-API-Key": API_KEY}
        payload = {
            "query": query,
            "user_id": user_id,
            "session_id": session_id,
            "top_k": top_k,
            "use_memory": use_memory,
            "use_reranking": use_reranking,
        }

        response = requests.post(
            f"{API_URL}/chat",
            json=payload,
            headers=headers,
        )

        response.raise_for_status()
        return response.json()

    except Exception as e:
        return {"error": str(e)}


def render_sidebar():
    """Render sidebar with settings and document upload."""
    with st.sidebar:
        st.title("⚙️ Settings")

        # User ID
        user_id = st.text_input(
            "User ID",
            value="default_user",
            help="Identifier for tracking conversations",
        )

        st.divider()

        # Voice mode toggle
        st.subheader("🎤 Voice Input")
        voice_enabled = st.toggle(
            "Enable Voice Mode",
            value=st.session_state.voice_mode,
            help="Use microphone for voice input"
        )
        st.session_state.voice_mode = voice_enabled

        if voice_enabled:
            st.info("🎤 Voice mode enabled! Use the microphone button in the chat to speak your questions.")

        st.divider()

        # Upload section
        st.subheader("📁 Upload Documents")

        uploaded_files = st.file_uploader(
            "Choose files",
            accept_multiple_files=True,
            type=["pdf", "txt", "md", "png", "jpg", "jpeg", "mp3", "wav", "mp4"],
            help="Upload PDFs, images, audio, video, or text files",
        )

        if uploaded_files:
            if st.button("Process Documents", type="primary"):
                with st.spinner("Processing documents..."):
                    results = []
                    for file in uploaded_files:
                        result = upload_document(file)
                        results.append(result)

                    # Display results
                    for result in results:
                        if "error" in result:
                            st.error(f"Error: {result['error']}")
                        else:
                            st.success(
                                f"✅ {result['filename']} - "
                                f"{result['num_chunks']} chunks indexed"
                            )
                            st.session_state.uploaded_docs.append(result)

        st.divider()

        # Advanced settings
        st.subheader("🔧 Advanced Settings")

        use_memory = st.checkbox(
            "Use Conversation Memory",
            value=True,
            help="Remember conversation history",
        )

        use_reranking = st.checkbox(
            "Use Reranking",
            value=True,
            help="Apply cross-encoder reranking for better results",
        )

        top_k = st.slider(
            "Number of Results",
            min_value=1,
            max_value=20,
            value=10,
            help="Number of documents to retrieve",
        )

        st.divider()

        # Uploaded documents
        if st.session_state.uploaded_docs:
            st.subheader("📄 Uploaded Documents")
            for doc in st.session_state.uploaded_docs[-5:]:
                st.text(f"• {doc['filename']}")

        return user_id, use_memory, use_reranking, top_k


def render_chat_interface(user_id: str, use_memory: bool, use_reranking: bool, top_k: int):
    """Render main chat interface with voice input support."""
    st.title("🔍 Multimodal RAG System")
    st.markdown("Ask questions about your documents using **text or voice** 🎤")

    # Display chat messages
    for message in st.session_state.messages:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])

            # Display citations if available
            if message["role"] == "assistant" and "citations" in message:
                with st.expander("📚 Sources"):
                    for citation in message["citations"]:
                        st.markdown(
                            f"**[{citation['index']}]** {citation['source']} "
                            f"{f'(Page {citation[\"page\"]})' if citation['page'] else ''}"
                        )
                        st.caption(citation["content_preview"])

            # Display voice indicator if it was a voice message
            if message.get("is_voice", False):
                st.caption("🎤 Transcribed from voice")

    # Voice input section
    if st.session_state.voice_mode:
        st.markdown("---")
        col1, col2 = st.columns([3, 1])

        with col1:
            st.markdown("**🎤 Voice Input**")

        with col2:
            if st.button("🎙️ Record", type="primary"):
                st.info("Click the microphone icon below to record audio")

        # Audio recorder widget
        audio_bytes = st.audio_input("Speak your question")

        if audio_bytes:
            with st.spinner("Transcribing audio..."):
                # Transcribe audio
                transcription = transcribe_audio(audio_bytes.getvalue())

                if "error" in transcription:
                    st.error(f"Transcription error: {transcription['error']}")
                else:
                    # Get transcribed text
                    transcribed_text = transcription["text"]

                    st.success(f"Transcribed: {transcribed_text}")

                    # Add user message
                    st.session_state.messages.append({
                        "role": "user",
                        "content": transcribed_text,
                        "is_voice": True
                    })

                    with st.chat_message("user"):
                        st.markdown(transcribed_text)
                        st.caption("🎤 Transcribed from voice")

                    # Get response
                    with st.chat_message("assistant"):
                        with st.spinner("Thinking..."):
                            response = chat(
                                query=transcribed_text,
                                user_id=user_id,
                                session_id=st.session_state.session_id,
                                top_k=top_k,
                                use_memory=use_memory,
                                use_reranking=use_reranking,
                            )

                            if "error" in response:
                                st.error(f"Error: {response['error']}")
                                answer = f"I encountered an error: {response['error']}"
                                citations = []
                            else:
                                answer = response["answer"]
                                citations = response.get("citations", [])

                                st.markdown(answer)

                                if citations:
                                    with st.expander("📚 Sources"):
                                        for citation in citations:
                                            st.markdown(
                                                f"**[{citation['index']}]** {citation['source']} "
                                                f"{f'(Page {citation[\"page\"]})' if citation['page'] else ''}"
                                            )
                                            st.caption(citation["content_preview"])

                    # Add assistant message
                    st.session_state.messages.append({
                        "role": "assistant",
                        "content": answer,
                        "citations": citations,
                    })

                    st.rerun()

        st.markdown("---")

    # Text chat input
    if prompt := st.chat_input("Ask a question about your documents..."):
        # Add user message
        st.session_state.messages.append({"role": "user", "content": prompt})

        with st.chat_message("user"):
            st.markdown(prompt)

        # Get response
        with st.chat_message("assistant"):
            with st.spinner("Thinking..."):
                response = chat(
                    query=prompt,
                    user_id=user_id,
                    session_id=st.session_state.session_id,
                    top_k=top_k,
                    use_memory=use_memory,
                    use_reranking=use_reranking,
                )

                if "error" in response:
                    st.error(f"Error: {response['error']}")
                    answer = f"I encountered an error: {response['error']}"
                    citations = []
                else:
                    answer = response["answer"]
                    citations = response.get("citations", [])

                    st.markdown(answer)

                    if citations:
                        with st.expander("📚 Sources"):
                            for citation in citations:
                                st.markdown(
                                    f"**[{citation['index']}]** {citation['source']} "
                                    f"{f'(Page {citation[\"page\"]})' if citation['page'] else ''}"
                                )
                                st.caption(citation["content_preview"])

                    if "metadata" in response:
                        with st.expander("ℹ️ Info"):
                            st.json(response["metadata"])

        # Add assistant message
        st.session_state.messages.append({
            "role": "assistant",
            "content": answer,
            "citations": citations,
        })


def render_search_tab():
    """Render search tab for document search."""
    st.header("🔎 Document Search")

    search_query = st.text_input(
        "Search Query",
        placeholder="Enter keywords to search...",
    )

    col1, col2 = st.columns([1, 4])
    with col1:
        search_top_k = st.number_input(
            "Results",
            min_value=1,
            max_value=50,
            value=10,
        )

    if st.button("Search", type="primary"):
        if search_query:
            with st.spinner("Searching..."):
                results = search_documents(search_query, top_k=search_top_k)

                if "error" in results:
                    st.error(f"Error: {results['error']}")
                else:
                    st.success(f"Found {results['num_results']} results")

                    for i, result in enumerate(results["results"]):
                        with st.expander(
                            f"Result {i+1} - Score: {result['score']:.3f}"
                        ):
                            st.markdown(f"**Content:**\n{result['content'][:500]}...")

                            st.markdown("**Metadata:**")
                            st.json(result["metadata"])

                            st.markdown("**Method Scores:**")
                            st.json(result["method_scores"])
        else:
            st.warning("Please enter a search query")


def main():
    """Main application."""
    initialize_session_state()

    # Sidebar
    user_id, use_memory, use_reranking, top_k = render_sidebar()

    # Main content tabs
    tab1, tab2 = st.tabs(["💬 Chat", "🔎 Search"])

    with tab1:
        render_chat_interface(user_id, use_memory, use_reranking, top_k)

    with tab2:
        render_search_tab()

    # Footer
    st.divider()
    st.caption(
        "Multimodal RAG System with Voice Input 🎤 - Powered by BGE-M3, Milvus, and Whisper"
    )


if __name__ == "__main__":
    main()
