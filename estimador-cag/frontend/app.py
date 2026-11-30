"""Streamlit front end for the estimation service.

Run from estimador-cag/ with: uv run --group ui streamlit run frontend/app.py
"""

from __future__ import annotations

import streamlit as st

from frontend.client import ApiError, StreamSession, api_base_url, estimate_json
from frontend.presentation import (
    DEFAULT_MODE,
    MODES,
    is_complete,
    metadata_text,
    new_metrics,
    record_estimation,
)

st.set_page_config(page_title="Estimador CAG", page_icon="", layout="wide")
st.title("Estimador de software")
st.caption("Cada envío es una petición nueva; el historial no se envía al modelo.")

if "mode" not in st.session_state:
    st.session_state.mode = DEFAULT_MODE
if "messages" not in st.session_state:
    st.session_state.messages = []
if "metrics" not in st.session_state:
    st.session_state.metrics = new_metrics()
if "last_transcription" not in st.session_state:
    st.session_state.last_transcription = None
if "draft" not in st.session_state:
    st.session_state.draft = ""

st.sidebar.header("Ajustes")
st.session_state.mode = st.sidebar.radio(
    "Modo de petición", MODES, index=MODES.index(st.session_state.mode)
)
st.sidebar.caption("SSE muestra el texto progresivamente; JSON espera la respuesta.")
st.sidebar.caption("URL base: " + api_base_url())
st.sidebar.caption("El historial visible no se envía al servicio.")

metrics = st.session_state.metrics
st.sidebar.metric("Peticiones", metrics["requests"])
st.sidebar.metric("Aciertos de caché", metrics["hits"])
st.sidebar.metric("Tokens entrada/salida", f"{metrics['input_tokens']}/{metrics['output_tokens']}")
st.sidebar.metric("Coste acumulado (USD)", f"{metrics['cost_usd']:.6f}")

for message in st.session_state.messages:
    with st.chat_message("assistant"):
        st.markdown(message["text"])
        st.caption(message["metadata"])

st.text_area(
    "Transcripción de la reunión",
    key="draft",
    height=130,
    help="Entre 50 y 50.000 caracteres; el servicio ignora el historial.",
)
send = st.button("Enviar", type="primary")
replay = st.button(
    "Repetir idéntica", disabled=not st.session_state.last_transcription
)

transcription: str | None = None
if send:
    transcription = st.session_state.draft
elif replay:
    transcription = st.session_state.last_transcription

if transcription:
    with st.chat_message("user"):
        st.markdown(transcription)

    text: str | None = None
    caption = ""
    cache_hit = False
    usage = {}
    session: StreamSession | None = None

    if st.session_state.mode == "SSE":
        session = StreamSession(transcription=transcription)
        with st.chat_message("assistant"):
            try:
                text = st.write_stream(session.chunks())
            except ApiError as exc:
                st.error(
                    f"{exc.detail} (request_id: {exc.request_id or 'desconocido'})"
                )
                text = None

            if text is not None:
                if session.error is not None:
                    st.warning(
                        f"Incompleto: {session.error.detail} "
                        f"({session.error.code})"
                    )
                else:
                    cache_hit = (
                        session.meta.cache_hit if session.meta is not None else False
                    )
                    usage = session.done.usage if session.done is not None else {}
                    model = session.done.model if session.done is not None else "?"
                    provider = session.done.provider if session.done is not None else "?"
                    caption = metadata_text(
                        cache_hit=cache_hit,
                        model=model,
                        provider=provider,
                        usage=usage,
                        request_id=session.request_id,
                    )
                    st.caption(caption)
    else:
        with st.chat_message("assistant"):
            try:
                body, request_id = estimate_json(transcription)
            except ApiError as exc:
                st.error(
                    f"{exc.detail} (request_id: {exc.request_id or 'desconocido'})"
                )
                body = None
                request_id = None

            if body is not None:
                text = body["estimation"]
                st.markdown(text)
                caption = metadata_text(
                    cache_hit=body.get("cache_hit", False),
                    model=body["model"],
                    provider=body["provider"],
                    usage=body["usage"],
                    request_id=request_id,
                )
                st.caption(caption)

    if text:
        with st.expander("Ver y copiar markdown"):
            st.code(text, language="markdown")
        st.download_button(
            "Descargar .md",
            data=text.encode("utf-8"),
            file_name="estimacion.md",
            mime="text/markdown",
        )
        if is_complete(
            session is not None and session.done is not None,
            session is not None and session.error is not None,
        ):
            st.session_state.messages.append({"text": text, "metadata": caption})
            st.session_state.metrics = record_estimation(
                st.session_state.metrics,
                cache_hit=cache_hit,
                usage=usage,
            )
            st.session_state.last_transcription = transcription
elif send:
    st.warning("Escribe una transcripción antes de enviar.")
