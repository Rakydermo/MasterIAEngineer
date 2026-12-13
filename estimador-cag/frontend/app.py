"""Streamlit front end for the typed estimation service.

Run from estimador-cag/ with: uv run --group ui streamlit run streamlit_app.py
The old entry point, frontend/app.py, remains valid and calls the same render().
"""

from __future__ import annotations

import streamlit as st

from frontend.client import ApiError, estimate_json
from frontend.presentation import (
    DETAIL_LEVELS,
    OUTPUT_FORMATS,
    PROJECT_TYPES,
    error_text,
    is_out_of_scope_result,
    phase_rows,
    request_payload,
    result_caption,
    result_from_response,
    summary_text,
    value_from_label,
)


def render() -> None:
    """Render the typed form and the last estimation, if any."""
    st.set_page_config(page_title="Estimador CAG", page_icon="", layout="wide")

    st.title("Estimador de software")
    st.caption(
        "El formulario captura parámetros, no el prompt. Cada envío es una petición "
        "nueva y no se envía historial al modelo."
    )

    with st.form("estimation_form"):
        description = st.text_area(
            "Descripción del proyecto (entre 20 y 2000 caracteres)",
            height=160,
            key="description",
        )
        project_label = st.selectbox(
            "Tipo de proyecto",
            [label for _, label in PROJECT_TYPES],
            key="project_type",
        )
        detail_label = st.selectbox(
            "Nivel de detalle",
            [label for _, label in DETAIL_LEVELS],
            key="detail_level",
        )
        output_label = st.selectbox(
            "Formato de salida",
            [label for _, label in OUTPUT_FORMATS],
            key="output_format",
        )
        submitted = st.form_submit_button("Generar estimación")

    if not submitted:
        return

    payload = request_payload(
        description,
        value_from_label(PROJECT_TYPES, project_label),
        value_from_label(DETAIL_LEVELS, detail_label),
        value_from_label(OUTPUT_FORMATS, output_label),
    )
    try:
        body, request_id = estimate_json(payload)
    except ApiError as exc:
        st.error(error_text(exc.detail, exc.request_id))
        return

    result, prompt_version = result_from_response(body)
    if not result:
        st.warning("El servicio devolvió una respuesta sin estimación.")
        return

    if is_out_of_scope_result(result):
        st.markdown(summary_text(result))
        st.caption(
            "El servicio indicó que el proyecto está fuera de alcance; "
            "no hay fases que tabular."
        )
        st.caption(result_caption(prompt_version))
        if request_id:
            st.caption(f"request_id `{request_id}`")
        return

    output_format = value_from_label(OUTPUT_FORMATS, output_label)
    rows = phase_rows(result) if output_format == "phases_table" else []

    if output_format == "phases_table" and not rows:
        st.markdown(summary_text(result))
        st.caption("El resultado no incluye fases que tabular.")
    elif rows:
        st.dataframe(rows, width="stretch")
    else:
        st.markdown(summary_text(result))

    st.caption(result_caption(prompt_version))
    if request_id:
        st.caption(f"request_id `{request_id}`")


if __name__ == "__main__":
    render()
