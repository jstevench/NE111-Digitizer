import streamlit as st
from PIL import Image
from streamlit_image_coordinates import streamlit_image_coordinates


def pixel_to_value(pixel, pixel_a, pixel_b, value_a, value_b):
    fraction = (pixel - pixel_a) / (pixel_b - pixel_a)
    return value_a + fraction * (value_b - value_a)


def reset_ticks():
    st.session_state.pop("first_tick", None)
    st.session_state.pop("second_tick", None)
    st.session_state.pop("first_y_tick", None)
    st.session_state.pop("second_y_tick", None)


st.title("NE111 Plot Digitizer")

uploaded_image = st.file_uploader(
    "Upload a plot",
    type=["png", "jpg", "jpeg"],
    on_change=reset_ticks,
)

if uploaded_image is not None:
    image = Image.open(uploaded_image)
    click = streamlit_image_coordinates(image)

    if click is not None:
        st.write(f"Clicked pixel: ({click['x']}, {click['y']})")

        first_value = st.number_input("Number printed on the first x-axis tick")
        if st.button("Save first tick"):
            st.session_state["first_tick"] = (click["x"], first_value)

        second_value = st.number_input("Number printed on the second x-axis tick")
        if st.button("Save second tick"):
            st.session_state["second_tick"] = (click["x"], second_value)

        first_tick = st.session_state.get("first_tick")
        second_tick = st.session_state.get("second_tick")

        if first_tick is not None:
            pixel_a, value_a = first_tick
            st.write(f"Saved first tick: pixel {pixel_a} → graph x = {value_a:g}")

        if second_tick is not None:
            pixel_b, value_b = second_tick
            st.write(f"Saved second tick: pixel {pixel_b} → graph x = {value_b:g}")

        if first_tick is not None and second_tick is not None:
            if pixel_a == pixel_b or value_a == value_b:
                st.warning("Choose two different x-axis ticks and enter their labels.")
            else:
                graph_x = pixel_to_value(click["x"], pixel_a, pixel_b, value_a, value_b)
                st.write(f"Graph x: {graph_x:.2f}")

        first_y_value = st.number_input("Number printed on the first y-axis tick")
        if st.button("Save first y tick"):
            st.session_state["first_y_tick"] = (click["y"], first_y_value)

        second_y_value = st.number_input("Number printed on the second y-axis tick")
        if st.button("Save second y tick"):
            st.session_state["second_y_tick"] = (click["y"], second_y_value)

        first_y_tick = st.session_state.get("first_y_tick")
        second_y_tick = st.session_state.get("second_y_tick")

        if first_y_tick is not None:
            pixel_y_a, value_y_a = first_y_tick
            st.write(f"Saved first y tick: pixel row {pixel_y_a} → graph y = {value_y_a:g}")

        if second_y_tick is not None:
            pixel_y_b, value_y_b = second_y_tick
            st.write(f"Saved second y tick: pixel row {pixel_y_b} → graph y = {value_y_b:g}")

        if first_y_tick is not None and second_y_tick is not None:
            if pixel_y_a == pixel_y_b or value_y_a == value_y_b:
                st.warning("Choose two different y-axis ticks and enter their labels.")
            else:
                graph_y = pixel_to_value(
                    click["y"], pixel_y_a, pixel_y_b, value_y_a, value_y_b
                )
                st.write(f"Graph y: {graph_y:.2f}")