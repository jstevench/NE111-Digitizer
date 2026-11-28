from base64 import b64encode
from io import BytesIO

import streamlit as st
from PIL import Image, ImageDraw

DEFAULT_DATASET = "Dataset 1"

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
        .plot img.magnifying { cursor: none; }
        .lens {
            position: absolute;
            transform: translate(-50%, -50%);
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
                lens.style.left = x + "px";
                lens.style.top = y + "px";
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
                image.classList.add("magnifying");
            }, options);

            image.addEventListener("pointerleave", () => {
                lens.hidden = true;
                image.classList.remove("magnifying");
            }, options);

            image.addEventListener("click", (event) => {
                const point = plotPosition(event);
                if (!point) return;
                setStateValue("click", {
                    id: crypto.randomUUID(),
                    mode: data.mode,
                    dataset: data.dataset,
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
    for key in (
        "saved_points", "datasets", "active_dataset", "dataset_selector", "new_dataset_name",
        "dataset_error", "last_plot_click", "plot_mode",
    ):
        st.session_state.pop(key, None)
    for key in ("calibration_point_1", "calibration_point_2"):
        st.session_state.pop(key, None)
        st.session_state.pop(f"{key}_x", None)
        st.session_state.pop(f"{key}_y", None)


def save_digitized_click(click, mode, calibrated, datasets):
    if click is None or click.get("id") == st.session_state.get("last_plot_click"):
        return False

    st.session_state["last_plot_click"] = click["id"]
    if not calibrated or mode != "Digitize" or click["mode"] != "Digitize":
        return False

    dataset = click.get("dataset")
    if dataset not in datasets:
        return False
    datasets[dataset].append((click["x"], click["y"]))
    return True


def undo_last_point(dataset):
    points = st.session_state["datasets"][dataset]
    if points:
        points.pop()


def select_dataset():
    st.session_state["active_dataset"] = st.session_state["dataset_selector"]


def add_dataset():
    name = st.session_state["new_dataset_name"].strip()
    datasets = st.session_state["datasets"]
    if not name:
        st.session_state["dataset_error"] = "Enter a dataset name."
        return
    if name in datasets:
        st.session_state["dataset_error"] = "A dataset with that name already exists."
        return
    datasets[name] = []
    st.session_state["active_dataset"] = name
    st.session_state["dataset_selector"] = name
    st.session_state["new_dataset_name"] = ""
    st.session_state.pop("dataset_error", None)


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


def calibration_from_points(first, second):
    if first is None or second is None:
        return None, None

    px_a, py_a, x_a, y_a = first
    px_b, py_b, x_b, y_b = second
    if px_a == px_b or py_a == py_b or x_a == x_b or y_a == y_b:
        return None, None

    return (px_a, px_b, x_a, x_b), (py_a, py_b, y_a, y_b)


def calibrate_points(click):
    digitizing = st.session_state.get("plot_mode") == "Digitize"
    can_save = click is not None and click["mode"] == "Calibrate" and not digitizing
    first_key = "calibration_point_1"
    second_key = "calibration_point_2"
    for number, key in enumerate((first_key, second_key), start=1):
        label_column, x_column, y_column, save_column = st.columns(
            [1.2, 1.25, 1.25, 1], gap="small", vertical_alignment="bottom"
        )
        label_column.markdown(f"**Point {number}**")
        x = x_column.number_input("X", key=f"{key}_x", disabled=digitizing)
        y = y_column.number_input("Y", key=f"{key}_y", disabled=digitizing)
        if save_column.button("Save", key=f"{key}_save", disabled=not can_save):
            st.session_state[key] = (click["x"], click["y"], x, y)

        point = st.session_state.get(key)
        if point is not None:
            st.caption(f"Saved ({point[2]:g}, {point[3]:g})")

    first = st.session_state.get(first_key)
    second = st.session_state.get(second_key)
    x_calibration, y_calibration = calibration_from_points(first, second)
    if first is not None and second is not None and x_calibration is None:
        st.warning("Pick two grid intersections with different X and Y values.")

    return x_calibration, y_calibration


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
            if "calibration_point_2" not in st.session_state:
                st.session_state.pop("plot_mode", None)
            if "datasets" not in st.session_state:
                st.session_state["datasets"] = {
                    DEFAULT_DATASET: st.session_state.pop("saved_points", []),
                }
            datasets = st.session_state["datasets"]
            active_dataset = st.session_state.setdefault("active_dataset", DEFAULT_DATASET)
            active_points = datasets[active_dataset]
            with plot_panel:
                with Image.open(uploaded_image) as image:
                    plot_image = mark_saved_points(image, active_points)
                with BytesIO() as image_buffer:
                    plot_image.save(image_buffer, format="PNG")
                    image_source = "data:image/png;base64," + b64encode(
                        image_buffer.getvalue()
                    ).decode("ascii")
                plot_event = magnified_plot(
                    data={
                        "src": image_source,
                        "mode": st.session_state.get("plot_mode", "Calibrate"),
                        "dataset": active_dataset,
                    },
                    key=f"magnified_plot_{uploaded_image.file_id}",
                    on_click_change=lambda: None,
                )
                click = plot_event.click
                readout = st.empty()

            with controls:
                mode_picker = st.empty()
                with st.container(key="plot_calibration"):
                    st.html("""
                        <style>
                        .st-key-plot_calibration [data-testid="stNumberInputStepDown"],
                        .st-key-plot_calibration [data-testid="stNumberInputStepUp"] {
                            display: none;
                        }
                        </style>
                    """)
                    st.subheader("Calibrate plot")
                    st.caption(
                        "Click a grid intersection, enter its X and Y values, and save it as Point 1. "
                        "Repeat for Point 2 at an intersection far away diagonally."
                    )
                    x_calibration, y_calibration = calibrate_points(click)
                calibrated = x_calibration is not None and y_calibration is not None
                if not calibrated:
                    st.session_state["plot_mode"] = "Calibrate"
                mode = mode_picker.radio(
                    "Plot mode",
                    ("Calibrate", "Digitize"),
                    key="plot_mode",
                    horizontal=True,
                    disabled=not calibrated,
                )
                if not calibrated:
                    st.caption("Save two calibration points to enable Digitize mode.")
                else:
                    st.subheader("Datasets")
                    st.session_state.setdefault("dataset_selector", active_dataset)
                    st.selectbox(
                        "Active dataset", list(datasets), key="dataset_selector", on_change=select_dataset
                    )
                    with st.form("add_dataset", border=False):
                        name_column, add_column = st.columns(
                            [3, 2], gap="small", vertical_alignment="bottom"
                        )
                        name_column.text_input("New dataset name", key="new_dataset_name")
                        add_column.form_submit_button("Add dataset", on_click=add_dataset)
                    if error := st.session_state.get("dataset_error"):
                        st.error(error)

            if save_digitized_click(click, mode, calibrated, datasets):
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

            if calibrated:
                with plot_panel:
                    if mode == "Digitize":
                        st.caption("Click the plot to add a point to the active dataset.")
                    st.button(
                        "Undo last point",
                        on_click=undo_last_point,
                        args=(active_dataset,),
                        disabled=not active_points,
                    )

                    if active_points:
                        st.table([
                            {
                                "X": round(pixel_to_value(x, *x_calibration), 2),
                                "Y": round(pixel_to_value(y, *y_calibration), 2),
                            }
                            for x, y in active_points
                        ])
