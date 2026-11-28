import streamlit as st
from PIL import Image
from streamlit_image_coordinates import streamlit_image_coordinates


def pixel_to_value(pixel, pixel_a, pixel_b, value_a, value_b):
    fraction = (pixel - pixel_a) / (pixel_b - pixel_a)
    return value_a + fraction * (value_b - value_a)


def reset_ticks():
    for key in ("first_tick", "second_tick", "first_y_tick", "second_y_tick"):
        st.session_state.pop(key, None)
        st.session_state.pop(f"{key}_value", None)


def calibrate_axis(axis, click, first_key, second_key):
    st.markdown(f"**{axis.upper()} axis**")
    tick_columns = st.columns(2)

    for number, (column, key) in enumerate(
        zip(tick_columns, (first_key, second_key)), start=1
    ):
        with column:
            value = st.number_input(f"Tick {number} value", key=f"{key}_value")
            if st.button(f"Save tick {number}", key=f"{key}_save", disabled=click is None):
                st.session_state[key] = (click[axis], value)

            saved_tick = st.session_state.get(key)
            if saved_tick is not None:
                st.caption(f"Saved {saved_tick[1]:g}")

    first_tick = st.session_state.get(first_key)
    second_tick = st.session_state.get(second_key)
    if click is None or first_tick is None or second_tick is None:
        return None

    pixel_a, value_a = first_tick
    pixel_b, value_b = second_tick
    if pixel_a == pixel_b or value_a == value_b:
        st.warning(f"Choose two different ticks on the {axis.upper()} axis.")
        return None

    return pixel_to_value(click[axis], pixel_a, pixel_b, value_a, value_b)


st.set_page_config(page_title="NE111 Plot Digitizer", layout="wide")
with st.container(horizontal=True, horizontal_alignment="center"):
    with st.container(width=1180):
        st.title("NE111 Plot Digitizer")

        plot_panel, controls = st.columns([3, 2], gap="medium")

        with controls:
            uploaded_image = st.file_uploader(
                "Upload a plot",
                type=["png", "jpg", "jpeg"],
                on_change=reset_ticks,
            )

        if uploaded_image is not None:
            with plot_panel:
                image = Image.open(uploaded_image)
                click = streamlit_image_coordinates(
                    image, width="content", key=f"plot_{uploaded_image.file_id}"
                )
                readout = st.empty()

            with controls:
                st.subheader("Calibrate axes")
                st.caption("Click a labeled tick on the plot, enter its value, then save it.")
                graph_x = calibrate_axis("x", click, "first_tick", "second_tick")
                graph_y = calibrate_axis("y", click, "first_y_tick", "second_y_tick")

            if click is not None:
                x_text = f"{graph_x:.2f}" if graph_x is not None else "—"
                y_text = f"{graph_y:.2f}" if graph_y is not None else "—"
                readout.markdown(f"**Graph x:** {x_text}  **Graph y:** {y_text}")
                plot_panel.caption(f"Clicked pixel: ({click['x']}, {click['y']})")
