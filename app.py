import csv
import re
from base64 import b64encode
from colorsys import hsv_to_rgb
from functools import partial
from html import escape
from io import BytesIO, StringIO
from itertools import chain, count, zip_longest
from math import hypot, isfinite, log10
from pathlib import Path

import streamlit as st
from PIL import Image, ImageDraw

import project_file

# A running Streamlit session can retain the helper from before GIF/TIFF support.
if not hasattr(project_file, "PLOT_IMAGE_EXTENSIONS"):
    from importlib import reload

    reload(project_file)

from project_file import (
    DEFAULT_AXIS_LABELS, PLOT_IMAGE_EXTENSIONS, decode_project, encode_project, open_plot_image,
)

DEFAULT_DATASET = "Dataset 1"
AXIS_SCALES = ("Linear", "Log")
CALIBRATION_KEYS = ("calibration_point_1", "calibration_point_2", "calibration_point_3")
CALIBRATION_WIDGET_KEYS = (
    "calibration_point_count", "x_scale", "y_scale", "x_axis_label", "y_axis_label",
    *(f"{key}_{axis}" for key in CALIBRATION_KEYS for axis in ("x", "y")),
)
DATASET_PALETTE = ("#2563eb", "#c026d3", "#059669", "#dc2626", "#0891b2", "#a16207", "#7c3aed", "#ea580c")

magnified_plot = st.components.v2.component(
    "magnified_plot",
    html="""
        <div class="plot">
            <img alt="Uploaded plot" draggable="false">
            <canvas class="lens" width="128" height="128" aria-hidden="true" hidden></canvas>
            <form class="entry" hidden>
                <strong></strong>
                <label>X <input name="x" type="number" step="any" required></label>
                <label>Y <input name="y" type="number" step="any" required></label>
                <button type="submit" aria-label="Save calibration point">Save</button>
            </form>
        </div>
    """,
    css="""
        .plot { position: relative; width: fit-content; max-width: 100%; }
        .plot img { display: block; max-width: 100%; height: auto; cursor: crosshair; }
        .entry:not([hidden]) { display: flex; align-items: center; flex-wrap: wrap; gap: 6px; }
        .entry { position: absolute; z-index: 2; box-sizing: border-box; max-width: 100%;
            padding: 6px; border: 1px solid #64748b; border-radius: 6px;
            background: Canvas; color: CanvasText; font: 13px system-ui; }
        .entry input { width: 6ch; font-size: 16px; }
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
            const entry = parentElement.querySelector(".entry");
            if (data.mode !== "Calibrate" || entry.dataset.target !== data.calibration_target) {
                entry.hidden = true;
            }
            const context = lens.getContext("2d");
            const events = new AbortController();
            const options = { signal: events.signal };
            const size = lens.width;
            const center = size / 2;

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
                const inset = Math.min(8, bounds.width * 0.04, bounds.height * 0.04);
                const lensSize = Math.min(size, (bounds.width - 2 * inset) * 0.45, bounds.height - 2 * inset);
                const radius = lensSize / 2;
                const left = inset;
                const right = bounds.width - inset - lensSize;
                let onLeft = lens.dataset.corner === "left";
                const cornerX = (onLeft ? left : right) + radius;
                if (Math.hypot(x - cornerX, y - inset - radius) <= radius + inset / 2) {
                    onLeft = !onLeft;
                }
                lens.dataset.corner = onLeft ? "left" : "right";
                lens.style.left = (onLeft ? left : right) + "px";
                lens.style.top = inset + "px";
                lens.style.width = lensSize + "px";
                lens.style.height = lensSize + "px";

                const zoom = 3 * size / lensSize;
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

            image.addEventListener("pointerleave", () => {
                lens.hidden = true;
            }, options);

            image.addEventListener("click", (event) => {
                const point = plotPosition(event);
                if (!point) return;
                const click = {
                    id: crypto.randomUUID(),
                    mode: data.mode,
                    dataset: data.dataset,
                    move_point: data.move_point,
                    x: point.x * image.naturalWidth / point.bounds.width,
                    y: point.y * image.naturalHeight / point.bounds.height,
                };
                if (data.mode === "Calibrate") {
                    entry.dataset.target = data.calibration_target;
                    entry.dataset.click = JSON.stringify(click);
                    entry.querySelector("strong").textContent = "Point " + data.calibration_target.split("_").pop();
                    entry.elements.x.value = data.entry_values[0];
                    entry.elements.y.value = data.entry_values[1];
                    entry.hidden = false;
                    const { bounds, x, y } = point;
                    const place = (pos, size, limit) => Math.max(0,
                        pos + size + 10 <= limit ? pos + 10 : pos - size - 10);
                    entry.style.left = place(x, entry.offsetWidth, bounds.width) + "px";
                    entry.style.top = place(y, entry.offsetHeight, bounds.height) + "px";
                    entry.elements.x.focus({ preventScroll: true });
                    entry.elements.x.select();
                }
                setStateValue("click", click);
            }, options);

            entry.addEventListener("submit", (event) => {
                event.preventDefault();
                if (entry.hidden) return;
                entry.hidden = true;
                setStateValue("click", {
                    ...JSON.parse(entry.dataset.click), id: crypto.randomUUID(),
                    target: entry.dataset.target,
                    values: [entry.elements.x.valueAsNumber, entry.elements.y.valueAsNumber],
                });
            }, options);
            entry.addEventListener("keydown", (event) => {
                if (event.key === "Escape") entry.hidden = true;
            }, options);

            return () => events.abort();
        }
    """,
)


def axis_value(value, scale):
    if scale == "Log":
        try:
            value = 10.0 ** value
        except OverflowError:
            return None
        if value == 0:
            return None
    return value if isfinite(value) else None


def display_coordinate(value):
    return "out of range" if value is None else f"{value:.6g}"


def csv_text(rows):
    output = StringIO(newline="")
    writer = csv.writer(output)
    writer.writerows(rows)
    return output.getvalue()


def all_datasets_csv(datasets, axis_labels, convert):
    names = tuple(chain.from_iterable((name, "") for name in datasets))
    headers = (names, axis_labels * len(datasets))
    dataset_rows = ((convert(x, y) for x, y in points) for points in datasets.values())
    rows = (chain.from_iterable(row) for row in zip_longest(*dataset_rows, fillvalue=(None, None)))
    return csv_text(chain(headers, rows))


def download_name(name, extension):
    stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .") or "plot"
    return f"{stem}.{extension}"


def reset_plot():
    for key in (
        "saved_points", "datasets", "active_dataset", "dataset_selector", "new_dataset_name",
        "dataset_error", "last_plot_click", "plot_mode", "restored_image", "project_error",
        "point_to_move", "dataset_colors", "last_calibration_slot", *CALIBRATION_WIDGET_KEYS,
    ):
        st.session_state.pop(key, None)
    for key in CALIBRATION_KEYS:
        st.session_state.pop(key, None)


def open_project():
    uploaded = st.session_state.get("project_upload")
    if uploaded is None:
        st.session_state["project_error"] = "Choose a project file to open."
        return
    try:
        project = decode_project(uploaded.getvalue())
    except (KeyError, TypeError, ValueError, OSError, OverflowError, RecursionError, Image.DecompressionBombError):
        st.session_state["project_error"] = "Couldn’t open this file. Choose a project saved by the Plot Digitizer."
        return

    reset_plot()
    st.session_state["project_revision"] = st.session_state.get("project_revision", 0) + 1
    st.session_state["restored_image"] = (project["image"], project["image_name"])
    st.session_state["datasets"] = project["datasets"]
    st.session_state["dataset_colors"] = project["dataset_colors"]
    st.session_state["active_dataset"] = project["active_dataset"]
    st.session_state["plot_mode"] = project["mode"]
    st.session_state["calibration_point_count"] = len(project["calibration"])
    st.session_state["x_scale"], st.session_state["y_scale"] = project["scales"]
    st.session_state["x_axis_label"], st.session_state["y_axis_label"] = project["axis_labels"]
    for key, point in zip(CALIBRATION_KEYS, project["calibration"]):
        if point is not None:
            st.session_state[key] = point
            st.session_state[f"{key}_x"], st.session_state[f"{key}_y"] = point[2:]


def save_digitized_click(click, mode, calibrated, datasets):
    if click is None or click.get("id") == st.session_state.get("last_plot_click"):
        return False

    st.session_state["last_plot_click"] = click["id"]
    if not calibrated or mode != "Digitize" or click["mode"] != "Digitize":
        return False

    dataset = click.get("dataset")
    if dataset not in datasets:
        return False
    points = datasets[dataset]
    position = (click["x"], click["y"])
    move_index = click.get("move_point")
    if move_index is None:
        points.append(position)
    elif (dataset, move_index) == st.session_state.get("point_to_move") and 0 <= move_index < len(points):
        points[move_index] = position
        cancel_point_move()
    else:
        return False
    return True


def start_point_move(dataset, index):
    st.session_state["point_to_move"] = (dataset, index)


def cancel_point_move():
    st.session_state.pop("point_to_move", None)


def delete_point(dataset, index):
    points = st.session_state["datasets"][dataset]
    if 0 <= index < len(points):
        cancel_point_move()
        points.pop(index)


def undo_last_point(dataset):
    points = st.session_state["datasets"][dataset]
    if points:
        delete_point(dataset, len(points) - 1)


def select_dataset():
    cancel_point_move()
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
    cancel_point_move()
    datasets[name] = []
    st.session_state["active_dataset"] = name
    st.session_state["dataset_selector"] = name
    st.session_state["new_dataset_name"] = ""
    st.session_state.pop("dataset_error", None)


def next_dataset_color(colors):
    used = set(colors.values())
    for color in DATASET_PALETTE:
        if color not in used:
            return color
    for index in count():
        rgb = hsv_to_rgb((index * 0.61803398875) % 1, 0.75, 0.8)
        color = "#" + "".join(f"{round(channel * 255):02x}" for channel in rgb)
        if color not in used:
            return color


def delete_dataset(name):
    datasets = st.session_state["datasets"]
    if name not in datasets:
        return
    cancel_point_move()
    del datasets[name]
    st.session_state["dataset_colors"].pop(name, None)
    if not datasets:
        datasets[DEFAULT_DATASET] = []
    active_dataset = next(iter(datasets))
    st.session_state["active_dataset"] = active_dataset
    st.session_state["dataset_selector"] = active_dataset


def plot_preview(image_bytes):
    with open_plot_image(image_bytes) as image:
        # Animated GIFs and multipage TIFFs open at their first frame or page.
        if image.format == "TIFF" and (image.mode.startswith("I;16") or image.mode in ("I", "F")):
            grayscale = image.convert("F")
            low, high = grayscale.getextrema()
            if isfinite(low) and isfinite(high) and low < high:
                scale = 255 / (high - low)
                return grayscale.point(lambda pixel: (pixel - low) * scale).convert("RGBA")
        return image.convert("RGBA")


def mark_saved_points(image, datasets, colors, active_dataset, move_index):
    marked_image = image.copy()
    draw = ImageDraw.Draw(marked_image)
    radius = max(4, round(max(image.size) / 125))
    for name in chain((name for name in datasets if name != active_dataset), (active_dataset,)):
        for x, y in datasets[name]:
            draw.ellipse(
                (x - radius, y - radius, x + radius, y + radius),
                fill=colors[name],
                outline="white",
                width=max(1, radius // 4),
            )
    if move_index is not None:
        x, y = datasets[active_dataset][move_index]
        radius += 3
        draw.ellipse(
            (x - radius, y - radius, x + radius, y + radius),
            outline="#d97706",
            width=2,
        )
    return marked_image


def edit_points(dataset, rows, move_index):
    if move_index is not None:
        st.button("Cancel move", on_click=cancel_point_move)
        return

    point_column, move_column, delete_column = st.columns(
        [3, 2, 2], gap="small", vertical_alignment="bottom"
    )
    index = point_column.selectbox(
        "Point to edit",
        range(len(rows)),
        index=None,
        placeholder="Select a point",
        format_func=lambda i: (
            f"Point {i + 1} ({display_coordinate(rows[i][0])}, {display_coordinate(rows[i][1])})"
        ),
        key=f"edit_point_{dataset}_{len(rows)}",
    )
    move_column.button(
        "Move point", disabled=index is None, on_click=start_point_move, args=(dataset, index)
    )
    delete_column.button(
        "Delete point", disabled=index is None, on_click=delete_point, args=(dataset, index)
    )


def calibration_from_points(points, scales):
    if any(point is None for point in points):
        return None

    if len(points) == 2:
        # Two diagonal points define three corners when the image axes are aligned.
        first, (px_b, py_b, x_b, y_b) = points
        px_a, py_a, x_a, y_a = first
        if px_a == px_b or py_a == py_b or x_a == x_b or y_a == y_b:
            raise ValueError("Choose two points with different X and Y values and pixel positions.")
        points = (first, (px_b, py_a, x_b, y_a), (px_a, py_b, x_a, y_b))

    (px, py), (px_x, py_x), (px_y, py_y) = [point[:2] for point in points]
    ux, uy = px_x - px, py_x - py
    vx, vy = px_y - px, py_y - py
    determinant = ux * vy - uy * vx
    if abs(determinant) <= 0.01 * hypot(ux, uy) * hypot(vx, vy):
        raise ValueError("Choose three points that are well separated and form a triangle on the image.")

    x_scale, y_scale = scales
    xs, ys = ([point[i] for point in points] for i in (2, 3))
    if x_scale == "Log":
        if min(xs) <= 0:
            raise ValueError("All calibration X values must be positive for a log X axis.")
        xs = [log10(x) for x in xs]
    if y_scale == "Log":
        if min(ys) <= 0:
            raise ValueError("All calibration Y values must be positive for a log Y axis.")
        ys = [log10(y) for y in ys]

    x0, x1, x2 = xs
    y0, y1, y2 = ys
    dx1, dx2 = x1 - x0, x2 - x0
    dy1, dy2 = y1 - y0, y2 - y0
    x_span = max(abs(dx1), abs(dx2))
    y_span = max(abs(dy1), abs(dy2))
    if not (0 < x_span < float("inf") and 0 < y_span < float("inf")) or (
        (dx1 / x_span) * (dy2 / y_span) == (dx2 / x_span) * (dy1 / y_span)
    ):
        raise ValueError("The three entered coordinates must form a triangle in graph units.")

    def convert(pixel_x, pixel_y):
        # Express the click as a combination of the two directions from the first point.
        offset_x, offset_y = pixel_x - px, pixel_y - py
        along_u = (offset_x * vy - offset_y * vx) / determinant
        along_v = (ux * offset_y - uy * offset_x) / determinant
        return (
            axis_value(x0 + dx1 * along_u + dx2 * along_v, x_scale),
            axis_value(y0 + dy1 * along_u + dy2 * along_v, y_scale),
        )

    return convert


def calibrate_points(click, plot_panel):
    can_save = click is not None and click["mode"] == "Calibrate"
    count = st.radio(
        "Calibration points", (3, 2), format_func=lambda n: f"{n} points",
        key="calibration_point_count", horizontal=True,
        help="Use 2 points when the axes line up with the screen. Use 3 points for a tilted plot.",
    )
    x_column, y_column = st.columns(2)
    x_column.selectbox("X scale", AXIS_SCALES, key="x_scale")
    y_column.selectbox("Y scale", AXIS_SCALES, key="y_scale")
    if count == 3:
        st.caption(
            "Start at a grid intersection you can read. For Point 2, follow the X direction "
            "and keep the same Y value. For Point 3, start again at Point 1, follow the Y "
            "direction and keep the same X value."
        )
    else:
        st.caption("Choose two known grid intersections far apart diagonally, such as the "
                   "bottom left and top right. Both X and Y must change between the points.")
    st.caption("Check each axis separately. Equally spaced ticks like 0, 5, 10 use Linear. "
               "Equally spaced ticks like 1, 10, 100 use Log. Log values must be positive.")

    with plot_panel.container(key="calibration_points"):
        point_columns = st.columns(count, gap="small")
    for number, column in enumerate(point_columns, start=1):
        key = CALIBRATION_KEYS[number - 1]
        with column.form(f"{key}_form", border=False, enter_to_submit=True):
            st.markdown(f"**Point {number}**")
            x_column, y_column = st.columns(2, gap="small")
            x_column.number_input("X", key=f"{key}_x")
            y_column.number_input("Y", key=f"{key}_y")
            st.form_submit_button(
                "Save", key=f"{key}_save", disabled=not can_save,
                on_click=save_calibration_point, args=(key, click) if can_save else None,
            )

        point = st.session_state.get(key)
        if point is not None:
            column.caption(f"Saved ({point[2]:g}, {point[3]:g})")

    default_x, default_y = DEFAULT_AXIS_LABELS
    x_column, y_column = st.columns(2)
    x_column.text_input("X-axis label", key="x_axis_label", placeholder=default_x)
    y_column.text_input("Y-axis label", key="y_axis_label", placeholder=default_y)


def save_calibration_point(key, click):
    st.session_state["last_calibration_slot"] = CALIBRATION_KEYS.index(key)
    st.session_state[key] = (
        click["x"], click["y"], st.session_state[f"{key}_x"], st.session_state[f"{key}_y"],
    )


st.set_page_config(page_title="NE111 Plot Digitizer", layout="wide")
if "image_pixel_coordinates" not in st.session_state:
    # Earlier sessions stored coordinates relative to the displayed image size.
    reset_plot()
    st.session_state["image_pixel_coordinates"] = True
with st.container(horizontal=True, horizontal_alignment="center"):
    with st.container(width=1180):
        st.title("NE111 Plot Digitizer")

        plot_panel, controls = st.columns([3, 2], gap="medium")

        project_revision = st.session_state.get("project_revision", 0)
        with controls:
            uploaded_image = st.file_uploader(
                "Upload a plot",
                type=PLOT_IMAGE_EXTENSIONS,
                help="For animated GIFs and multipage TIFFs, the app uses the first frame or page.",
                key=f"plot_upload_{project_revision}" if project_revision else None,
                on_change=reset_plot,
            )
            with st.expander("Save or open a project"):
                st.caption("Download a JSON project to keep your image, calibration and datasets. "
                           "To resume, choose the JSON file below and click Open project.")
                project_download = st.empty()
                with st.form("open_project", border=False):
                    st.file_uploader(
                        "Project file", type="json", key="project_upload", max_upload_size=300
                    )
                    st.caption("Opening a project replaces the current plot and datasets.")
                    st.form_submit_button("Open project", on_click=open_project)
                if error := st.session_state.get("project_error"):
                    st.error(error)

        image_data = st.session_state.get("restored_image")
        image_id = f"project_{project_revision}"
        if uploaded_image is not None:
            image_data = (uploaded_image.getvalue(), uploaded_image.name)
            image_id = uploaded_image.file_id

        if image_data is None:
            plot_panel.info("Start by uploading an image of your graph. You'll mark known grid "
                            "intersections to set the axes, then click along a curve to collect "
                            "its X and Y values. To continue earlier work, open a saved project.")
        if image_data is not None:
            image_bytes, image_name = image_data
            try:
                plot_image = plot_preview(image_bytes)
            except (OSError, ValueError, Image.DecompressionBombError):
                controls.error("Couldn’t open this image. Choose a valid PNG, JPEG, GIF, or TIFF file.")
                st.stop()
            # Keep widget values when their controls are hidden in Digitize mode.
            for key in CALIBRATION_WIDGET_KEYS:
                if key in st.session_state:
                    st.session_state[key] = st.session_state[key]
            point_count = st.session_state.setdefault(
                "calibration_point_count", 2 if any(key in st.session_state for key in CALIBRATION_KEYS[:2]) else 3
            )
            calibration = [st.session_state.get(key) for key in CALIBRATION_KEYS[:point_count]]
            scales = tuple(st.session_state.get(key, "Linear") for key in ("x_scale", "y_scale"))
            axis_labels = tuple(
                st.session_state.get(key, "").strip() or default
                for key, default in zip(("x_axis_label", "y_axis_label"), DEFAULT_AXIS_LABELS)
            )
            calibration_error = None
            try:
                convert = calibration_from_points(calibration, scales)
            except ValueError as error:
                calibration_error = str(error)
                convert = None
            calibrated = convert is not None
            if not calibrated and st.session_state.get("plot_mode") == "Digitize":
                st.session_state["plot_mode"] = "Calibrate"
            mode = st.session_state.get("plot_mode", "Calibrate")
            digitizing = mode == "Digitize"
            if "datasets" not in st.session_state:
                st.session_state["datasets"] = {
                    DEFAULT_DATASET: st.session_state.pop("saved_points", []),
                }
            datasets = st.session_state["datasets"]
            colors = st.session_state.setdefault("dataset_colors", {})
            for name in datasets:
                if name not in colors:
                    colors[name] = next_dataset_color(colors)
            active_dataset = st.session_state.setdefault("active_dataset", DEFAULT_DATASET)
            active_points = datasets[active_dataset]
            move_dataset, move_index = st.session_state.get("point_to_move", (None, None))
            if move_dataset != active_dataset:
                move_index = None
            with plot_panel:
                if digitizing:
                    plot_image = mark_saved_points(plot_image, datasets, colors, active_dataset, move_index)
                with BytesIO() as image_buffer:
                    plot_image.save(image_buffer, format="PNG")
                    image_source = "data:image/png;base64," + b64encode(
                        image_buffer.getvalue()
                    ).decode("ascii")
                calibration_target = next(
                    (key for key in CALIBRATION_KEYS[:point_count] if key not in st.session_state),
                    CALIBRATION_KEYS[(st.session_state.get("last_calibration_slot", -1) + 1) % point_count],
                )
                if not digitizing:
                    if calibrated:
                        st.success("Calibration ready. Select Digitize to start collecting points.")
                    else:
                        number = CALIBRATION_KEYS.index(calibration_target) + 1
                        st.info(f"Point {number} of {point_count}: click a known grid intersection. "
                                "Type its X value beside the cursor, press Tab, type Y, then press "
                                "Enter to save. Esc cancels the entry.")
                plot_event = magnified_plot(
                    data={
                        "src": image_source,
                        "mode": mode,
                        "dataset": active_dataset,
                        "move_point": move_index,
                        "calibration_target": calibration_target,
                        "entry_values": [st.session_state.get(f"{calibration_target}_{axis}", 0.0)
                                         for axis in ("x", "y")],
                    },
                    key=f"magnified_plot_{image_id}",
                    on_click_change=lambda: None,
                )
                click = plot_event.click
                if (
                    not digitizing and click and click.get("target") == calibration_target
                    and click["id"] != st.session_state.get("last_plot_click")
                ):
                    x, y = click["values"]
                    if isfinite(x) and isfinite(y):
                        st.session_state[f"{calibration_target}_x"] = float(x)
                        st.session_state[f"{calibration_target}_y"] = float(y)
                        save_calibration_point(calibration_target, click)
                        st.session_state["last_plot_click"] = click["id"]
                        st.rerun()
                readout = st.empty()

            with controls:
                st.radio(
                    "Plot mode",
                    ("Calibrate", "Digitize"),
                    key="plot_mode",
                    horizontal=True,
                    disabled=not calibrated,
                    on_change=cancel_point_move,
                )
                if digitizing:
                    st.subheader("Datasets")
                    st.caption("Use one dataset per curve. Select a dataset before clicking its points.")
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
                    with st.popover("Delete dataset", disabled=len(datasets) == 1 and not active_points):
                        st.caption("This removes the active dataset and all its points.")
                        st.button("Confirm delete", on_click=delete_dataset, args=(active_dataset,))
                else:
                    with st.container(key="plot_calibration"):
                        st.html("""
                            <style>
                            .st-key-calibration_points [data-testid="stNumberInputStepDown"],
                            .st-key-calibration_points [data-testid="stNumberInputStepUp"] {
                                display: none;
                            }
                            </style>
                        """)
                        st.subheader("Calibrate plot")
                        calibrate_points(click, plot_panel)
                        if calibration_error:
                            st.warning(calibration_error)

            if save_digitized_click(click, mode, calibrated, datasets):
                st.rerun()

            dataset_snapshot = {name: tuple(points) for name, points in datasets.items()}
            plot_name = Path(image_name).stem
            project_download.download_button(
                "Download project",
                data=partial(
                    encode_project,
                    image_bytes,
                    image_name,
                    calibration,
                    dataset_snapshot,
                    active_dataset,
                    mode,
                    scales,
                    axis_labels,
                    dict(colors),
                ),
                file_name=download_name(plot_name, "json"),
                mime="application/json",
                on_click="ignore",
            )

            if digitizing and click is not None and click["mode"] == "Digitize":
                pixel_x, pixel_y = click["x"], click["y"]
                x, y = convert(pixel_x, pixel_y)
                x_text, y_text = display_coordinate(x), display_coordinate(y)

                readout.markdown(f"**Graph x:** {x_text}  **Graph y:** {y_text}")
                plot_panel.caption(f"Clicked pixel: ({pixel_x}, {pixel_y})")

            if digitizing:
                with plot_panel:
                    if move_index is None:
                        st.text(f"Click along the curve to add points to {active_dataset}.")
                    else:
                        st.info(f"Click the new location for Point {move_index + 1} on the plot.")
                    legend = "".join(
                        f'<span style="white-space:nowrap"><span aria-hidden="true" '
                        f'style="color:{colors[name]}">&#9679;</span> {escape(name)}</span>'
                        for name in datasets
                    )
                    st.html(f'<div style="display:flex; flex-wrap:wrap; gap:0.35rem 1rem">{legend}</div>')
                    st.button(
                        "Undo last point",
                        on_click=undo_last_point,
                        args=(active_dataset,),
                        disabled=not active_points,
                    )

                    if active_points:
                        rows = [convert(x, y) for x, y in active_points]
                        edit_points(active_dataset, rows, move_index)
                        st.table([
                            {
                                "Point": number,
                                "X": float(display_coordinate(x)) if x is not None else None,
                                "Y": float(display_coordinate(y)) if y is not None else None,
                            }
                            for number, (x, y) in enumerate(rows, start=1)
                        ])
                        st.download_button(
                            "Download active dataset (CSV)",
                            data=csv_text(chain((axis_labels,), rows)),
                            file_name=download_name(active_dataset, "csv"),
                            mime="text/csv",
                            on_click="ignore",
                        )
                    if any(dataset_snapshot.values()):
                        st.download_button(
                            "Export all datasets (CSV)",
                            data=partial(all_datasets_csv, dataset_snapshot, axis_labels, convert),
                            file_name=download_name(f"{plot_name}-datasets", "csv"),
                            mime="text/csv",
                            on_click="ignore",
                        )
