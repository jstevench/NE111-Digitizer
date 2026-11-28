from base64 import b64encode
from io import BytesIO

import streamlit as st
from PIL import Image, ImageDraw
magnified_plot = st.components.v2.component(
    "magnified_plot",
    html="""
        <div class="plot">
            <img alt="Uploaded plot" draggable="false">
            <canvas class="lens" width="128" height="128" aria-hidden="true" hidden></canvas>
        </div>
    """,
    css="""
        .plot { position: relative; width: fit-content; max-width: 100%; }
        .plot img { display: block; max-width: 100%; height: auto; cursor: crosshair; }
        .lens {
            position: absolute;
            pointer-events: none;
            z-index: 1;
            box-sizing: border-box;
            border: 2px solid #64748b;
            border-radius: 50%;
            box-shadow: 0 3px 12px #0005;
        }
    """,
    js="""
        export default function({ parentElement, data, setStateValue }) {
            const image = parentElement.querySelector("img");
            const lens = parentElement.querySelector("canvas");
            const context = lens.getContext("2d");
            const events = new AbortController();
            const options = { signal: events.signal };
            const size = lens.width;
            const center = size / 2;
            const zoom = 3;

            if (image.getAttribute("src") !== data.src) image.src = data.src;

            function plotPosition(event) {
                const bounds = image.getBoundingClientRect();
                if (!image.complete || !image.naturalWidth || !bounds.width || !bounds.height) {
                    return null;
                }
                return { x: event.clientX - bounds.left, y: event.clientY - bounds.top, bounds };
            }

            image.addEventListener("pointermove", (event) => {
                if (event.pointerType === "touch") return;
                const point = plotPosition(event);
                if (!point) return;

                const { x, y, bounds } = point;
                const gap = 12;
                const lensX = x + gap + size <= bounds.width ? x + gap : x - size - gap;
                lens.style.left = Math.max(0, lensX) + "px";
                lens.style.top = (y >= size + gap ? y - size - gap : y + gap) + "px";
                context.fillStyle = "#fff";
                context.fillRect(0, 0, size, size);
                context.imageSmoothingEnabled = false;
                context.drawImage(
                    image,
                    center - x * zoom,
                    center - y * zoom,
                    bounds.width * zoom,
                    bounds.height * zoom
                );
                for (const [color, width] of [["#fff", 3], ["#111827", 1]]) {
                    context.strokeStyle = color;
                    context.lineWidth = width;
                    context.beginPath();
                    context.moveTo(center - 9, center);
                    context.lineTo(center + 9, center);
                    context.moveTo(center, center - 9);
                    context.lineTo(center, center + 9);
                    context.stroke();
                }
                lens.hidden = false;
            }, options);

            image.addEventListener("pointerleave", () => { lens.hidden = true; }, options);

            image.addEventListener("click", (event) => {
                const point = plotPosition(event);
                if (!point) return;
                setStateValue("click", {
                    id: crypto.randomUUID(),
                    mode: data.mode,
                    x: point.x * image.naturalWidth / point.bounds.width,
                    y: point.y * image.naturalHeight / point.bounds.height,
                });
            }, options);

            return () => events.abort();
        }
    """,
)


def pixel_to_value(pixel, pixel_a, pixel_b, value_a, value_b):
    fraction = (pixel - pixel_a) / (pixel_b - pixel_a)
    return value_a + fraction * (value_b - value_a)


def reset_plot():
    st.session_state.pop("saved_points", None)
    st.session_state.pop("last_plot_click", None)
    st.session_state.pop("plot_mode", None)
    for key in ("first_tick", "second_tick", "first_y_tick", "second_y_tick"):
        st.session_state.pop(key, None)
        st.session_state.pop(f"{key}_value", None)


def save_digitized_click(click, mode, calibrated):
    if click is None or click.get("id") == st.session_state.get("last_plot_click"):
        return False

    st.session_state["last_plot_click"] = click["id"]
    if not calibrated or mode != "Digitize" or click["mode"] != "Digitize":
        return False

    st.session_state.setdefault("saved_points", []).append((click["x"], click["y"]))
    return True


def undo_last_point():
    st.session_state["saved_points"].pop()


def mark_saved_points(image, points):
    marked_image = image.convert("RGBA")
    draw = ImageDraw.Draw(marked_image)
    radius = max(4, round(max(image.size) / 125))
    for x, y in points:
        draw.ellipse(
            (x - radius, y - radius, x + radius, y + radius),
            fill="#2563eb",
            outline="white",
            width=max(1, radius // 4),
        )
    return marked_image


def calibrate_axis(axis, click, first_key, second_key):
    digitizing = st.session_state.get("plot_mode") == "Digitize"
    st.markdown(f"**{axis.upper()} axis**")
    tick_columns = st.columns(2)

    for number, (column, key) in enumerate(
        zip(tick_columns, (first_key, second_key)), start=1
    ):
        with column:
            value = st.number_input(
                f"Tick {number} value", key=f"{key}_value", disabled=digitizing
            )
            if st.button(
                f"Save tick {number}", key=f"{key}_save", disabled=click is None or digitizing
            ):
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

    return pixel_a, pixel_b, value_a, value_b


st.set_page_config(page_title="NE111 Plot Digitizer", layout="wide")
if "image_pixel_coordinates" not in st.session_state:
    # Earlier sessions stored coordinates relative to the displayed image size.
    reset_plot()
    st.session_state["image_pixel_coordinates"] = True
with st.container(horizontal=True, horizontal_alignment="center"):
    with st.container(width=1180):
        st.title("NE111 Plot Digitizer")

        plot_panel, controls = st.columns([3, 2], gap="medium")

        with controls:
            uploaded_image = st.file_uploader(
                "Upload a plot",
                type=["png", "jpg", "jpeg"],
                on_change=reset_plot,
            )

        if uploaded_image is not None:
            with plot_panel:
                saved_points = st.session_state.get("saved_points", [])
                with Image.open(uploaded_image) as image:
                    plot_image = mark_saved_points(image, saved_points)
                with BytesIO() as image_buffer:
                    plot_image.save(image_buffer, format="PNG")
                    image_source = "data:image/png;base64," + b64encode(
                        image_buffer.getvalue()
                    ).decode("ascii")
                plot_event = magnified_plot(
                    data={
                        "src": image_source,
                        "mode": st.session_state.get("plot_mode", "Calibrate"),
                    },
                    key=f"magnified_plot_{uploaded_image.file_id}",
                    on_click_change=lambda: None,
                )
                click = plot_event.click
                readout = st.empty()

            with controls:
                mode_picker = st.empty()
                st.subheader("Calibrate axes")
                st.caption("Click a labeled tick on the plot, enter its value, then save it.")
                x_calibration = calibrate_axis("x", click, "first_tick", "second_tick")
                y_calibration = calibrate_axis("y", click, "first_y_tick", "second_y_tick")
                calibrated = x_calibration is not None and y_calibration is not None
                mode = mode_picker.radio(
                    "Plot mode",
                    ("Calibrate", "Digitize"),
                    key="plot_mode",
                    horizontal=True,
                    disabled=not calibrated,
                )
                if not calibrated:
                    st.caption("Calibrate both axes to enable Digitize mode.")

            if save_digitized_click(click, mode, calibrated):
                st.rerun()

            if click is not None:
                pixel_x, pixel_y = click["x"], click["y"]
                x_text = "-"
                y_text = "-"
                if x_calibration is not None:
                    x_text = f"{pixel_to_value(pixel_x, *x_calibration):.2f}"
                if y_calibration is not None:
                    y_text = f"{pixel_to_value(pixel_y, *y_calibration):.2f}"

                readout.markdown(f"**Graph x:** {x_text}  **Graph y:** {y_text}")
                plot_panel.caption(f"Clicked pixel: ({pixel_x}, {pixel_y})")

                if x_calibration is not None and y_calibration is not None:
                    with plot_panel:
                        if mode == "Digitize":
                            st.caption("Click the plot to add a point.")
                        st.button(
                            "Undo last point", on_click=undo_last_point, disabled=not saved_points
                        )

                        if saved_points:
                            st.table([
                                {
                                    "X": round(pixel_to_value(x, *x_calibration), 2),
                                    "Y": round(pixel_to_value(y, *y_calibration), 2),
                                }
                                for x, y in saved_points
                            ])
