"""Streamlit front end for the estimation service.

Run from estimador-cag/ with: uv run --group ui streamlit run streamlit_app.py
The old entry point, frontend/app.py, remains valid and calls the same render().
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import streamlit as st

from frontend.client import (
    ApiError,
    StreamSession,
    api_base_url,
    estimate_json,
    fetch_context,
)
from frontend.presentation import (
    DEFAULT_MODE,
    MODES,
    cache_entries,
    cache_entry_text,
    is_complete,
    last_call_text,
    metadata_text,
    new_metrics,
    record_estimation,
    replay_badge,
)

_PANEL_CSS = """
<style>
div.st-key-cache_panel {
  animation: cache-panel-slide 200ms ease-out;
}
@keyframes cache-panel-slide {
  from { opacity: 0; transform: translateX(12px); }
  to { opacity: 1; transform: translateX(0); }
}
</style>
"""


@st.cache_data(show_spinner=False, ttl=3600)
def _cached_context(base_url: str) -> dict[str, Any]:
    """Fetch the static CAG context once per service URL."""
    return fetch_context(base_url)


def _init_state() -> None:
    """Create the per-session state once, before any widget is instantiated."""
    st.session_state.setdefault("mode", DEFAULT_MODE)
    st.session_state.setdefault("messages", [])
    st.session_state.setdefault("metrics", new_metrics())
    st.session_state.setdefault("last_transcription", None)
    st.session_state.setdefault("last_call", None)
    st.session_state.setdefault("cache_panel_open", False)


def _render_context() -> None:
    """Show the active prompt and the static examples, both read-only."""
    with st.sidebar.expander("Contexto CAG (solo lectura)"):
        try:
            context = _cached_context(api_base_url())
        except ApiError as exc:
            st.caption(f"Contexto no disponible: {exc.detail}")
            return
        except Exception:
            st.caption("Contexto no disponible: el servicio no respondió")
            return
        st.caption("System prompt activo")
        st.code(context["system_prompt"], language=None)
        for index, example in enumerate(context["examples"], start=1):
            with st.expander(f"Ejemplo {index}"):
                st.caption(example["meeting_summary"])
                st.markdown(example["estimation"])


def _render_sidebar() -> bool:
    """Render controls, metrics and context; report whether replay was clicked."""
    st.sidebar.header("Ajustes")
    st.sidebar.radio(
        "Modo de petición",
        MODES,
        index=MODES.index(st.session_state.mode),
        key="mode",
    )
    st.sidebar.caption("SSE muestra el texto progresivamente; JSON espera la respuesta.")
    st.sidebar.caption("URL base: " + api_base_url())
    st.sidebar.caption("El historial visible no se envía al servicio.")

    metrics = st.session_state.metrics
    st.sidebar.metric("Peticiones", metrics["requests"])
    st.sidebar.metric("Aciertos de caché", metrics["hits"])
    st.sidebar.metric(
        "Tokens entrada/salida", f"{metrics['input_tokens']}/{metrics['output_tokens']}"
    )
    st.sidebar.metric("Coste acumulado (USD)", f"{metrics['cost_usd']:.6f}")

    st.sidebar.divider()
    st.sidebar.subheader("Última llamada")
    st.sidebar.caption(last_call_text(st.session_state.last_call))

    replay = st.sidebar.button(
        "Repetir idéntica",
        key="replay",
        disabled=not st.session_state.last_transcription,
    )
    _render_context()
    return replay


def _render_history() -> None:
    """Keep every user turn and completed estimation visible across reruns."""
    for message in st.session_state.messages:
        with st.chat_message(message.get("role", "assistant")):
            st.markdown(message["text"])
            if message.get("metadata"):
                st.caption(message["metadata"])


def _render_cache_panel() -> None:
    """List reusable estimations from this browser session only."""
    with st.container(border=True, key="cache_panel"):
        st.subheader("Entradas en caché")
        st.caption("Historial de esta sesión; no consulta la caché del servidor.")
        entries = cache_entries(st.session_state.messages)
        if not entries:
            st.caption("Aún no hay estimaciones en caché")
            return
        for position, entry in enumerate(entries):
            with st.container(border=True):
                st.markdown(f"**{entry['title']}**")
                st.caption(cache_entry_text(entry))
                if st.button(
                    "Regenerar",
                    key=f"cache_replay_{position}_{entry['id']}",
                    icon=":material/play_arrow:",
                    width="stretch",
                ):
                    st.session_state.pending_replay = entry["transcription"]


def _estimate(transcription: str, *, from_replay: bool = False) -> dict[str, Any]:
    """Send one independent request and return the visible result and its metadata."""
    text: str | None = None
    caption = ""
    usage: dict[str, Any] = {}
    model = "?"
    provider = "?"
    cache_hit = False
    duration_ms: float | None = None
    complete = False
    session: StreamSession | None = None
    badge = replay_badge(cache_hit) if from_replay else None

    if st.session_state.mode == "SSE":
        session = StreamSession(transcription=transcription)
        with st.chat_message("assistant"):
            try:
                text = st.write_stream(session.chunks())
            except ApiError as exc:
                st.error(f"{exc.detail} (request_id: {exc.request_id or 'desconocido'})")
                text = None

            if text is not None:
                if session.error is not None:
                    st.warning(
                        f"Incompleto: {session.error.detail} ({session.error.code})"
                    )
                else:
                    cache_hit = (
                        session.meta.cache_hit if session.meta is not None else False
                    )
                    badge = replay_badge(cache_hit) if from_replay else None
                    usage = session.done.usage if session.done is not None else {}
                    model = session.done.model if session.done is not None else "?"
                    provider = session.done.provider if session.done is not None else "?"
                    duration_ms = (
                        session.done.duration_ms if session.done is not None else None
                    )
                    caption = metadata_text(
                        cache_hit=cache_hit,
                        model=model,
                        provider=provider,
                        usage=usage,
                        request_id=session.request_id,
                        badge=badge,
                    )
                    st.caption(caption)
                    complete = is_complete(
                        session.done is not None, session.error is not None
                    )
    else:
        with st.chat_message("assistant"):
            try:
                body, request_id = estimate_json(transcription)
            except ApiError as exc:
                st.error(f"{exc.detail} (request_id: {exc.request_id or 'desconocido'})")
                body = None
                request_id = None

            if body is not None:
                text = body["estimation"]
                st.markdown(text)
                usage = body.get("usage", {})
                model = body["model"]
                provider = body["provider"]
                cache_hit = body.get("cache_hit", False)
                badge = replay_badge(cache_hit) if from_replay else None
                duration_ms = body.get("duration_ms")
                caption = metadata_text(
                    cache_hit=cache_hit,
                    model=model,
                    provider=provider,
                    usage=usage,
                    request_id=request_id,
                    badge=badge,
                )
                st.caption(caption)
                complete = True

    if from_replay and text is not None and not cache_hit:
        st.warning("La entrada ya no estaba en caché; se generó de nuevo.")

    if text:
        with st.expander("Ver y copiar markdown"):
            st.code(text, language="markdown")
        st.download_button(
            "Descargar .md",
            data=text.encode("utf-8"),
            file_name="estimacion.md",
            mime="text/markdown",
        )

    return {
        "text": text,
        "caption": caption,
        "usage": usage,
        "model": model,
        "provider": provider,
        "cache_hit": cache_hit,
        "duration_ms": duration_ms,
        "complete": complete,
    }


def render() -> None:
    """Render the chat UI; both entry points delegate to this function."""
    st.set_page_config(page_title="Estimador CAG", page_icon="", layout="wide")
    _init_state()

    st.title("Estimador de software")
    st.caption("Cada envío es una petición nueva; el historial no se envía al modelo.")

    replay = _render_sidebar()
    st.html(_PANEL_CSS)

    _, toggle_column = st.columns([1, 0.08], gap="small")
    with toggle_column:
        if st.button(
            "Panel de caché",
            key="cache_panel_toggle",
            icon=(
                ":material/list_alt:"
                if not st.session_state.cache_panel_open
                else ":material/close:"
            ),
            help="Mostrar u ocultar el panel de entradas de la sesión",
        ):
            st.session_state.cache_panel_open = not st.session_state.cache_panel_open

    panel_open = st.session_state.cache_panel_open
    if panel_open:
        chat_column, panel_column = st.columns([4, 1.2], gap="small")
        with panel_column:
            _render_cache_panel()
    else:
        chat_column = st.container()

    with chat_column:
        _render_history()
        prompt = st.chat_input(
            "Pega aquí la transcripción de la reunión",
            key="chat_input",
            submit_mode="disable",
        )

        pending = st.session_state.get("pending_replay")
        if pending is not None:
            del st.session_state["pending_replay"]
            transcription: str | None = pending
            from_replay = True
        else:
            from_replay = False
            transcription = None
            if prompt is not None:
                if prompt.strip():
                    transcription = prompt
                    st.session_state.messages.append({"role": "user", "text": prompt})
                    with st.chat_message("user"):
                        st.markdown(prompt)
                else:
                    st.warning("Escribe una transcripción antes de enviar.")
            elif replay and st.session_state.last_transcription:
                transcription = st.session_state.last_transcription
                st.session_state.messages.append(
                    {"role": "user", "text": transcription}
                )
                with st.chat_message("user"):
                    st.markdown(transcription)

        if pending is not None and transcription is not None:
            st.session_state.messages.append({"role": "user", "text": transcription})
            with st.chat_message("user"):
                st.markdown(transcription)

        if transcription:
            result = _estimate(transcription, from_replay=from_replay)
            if result["text"] and result["complete"]:
                st.session_state.messages.append(
                    {
                        "role": "assistant",
                        "text": result["text"],
                        "metadata": result["caption"],
                        "usage": result["usage"],
                        "created_at": datetime.now().astimezone().isoformat(
                            timespec="seconds"
                        ),
                        "complete": True,
                    }
                )
                st.session_state.metrics = record_estimation(
                    st.session_state.metrics,
                    cache_hit=result["cache_hit"],
                    usage=result["usage"],
                )
                st.session_state.last_transcription = transcription
                st.session_state.last_call = {
                    "model": result["model"],
                    "provider": result["provider"],
                    "usage": result["usage"],
                    "duration_ms": result["duration_ms"],
                }


if __name__ == "__main__":
    render()
