import json
import re
from base64 import b64decode, b64encode
from io import BytesIO
from math import isfinite

from PIL import Image


PROJECT_VERSION = 2
DEFAULT_AXIS_LABELS = ("X", "Y")
PLOT_IMAGE_EXTENSIONS = ("png", "jpg", "jpeg", "gif", "tif", "tiff")
PLOT_IMAGE_FORMATS = ("PNG", "JPEG", "GIF", "TIFF")


def open_plot_image(image_bytes):
    return Image.open(BytesIO(image_bytes), formats=PLOT_IMAGE_FORMATS)


def encode_project(
    image, image_name, calibration, datasets, active_dataset, mode, scales, axis_labels, dataset_colors
):
    return json.dumps(
        {
            "version": PROJECT_VERSION,
            "image": b64encode(image).decode("ascii"),
            "image_name": image_name,
            "calibration": calibration,
            "scales": scales,
            "axis_labels": axis_labels,
            "datasets": datasets,
            "dataset_colors": dataset_colors,
            "active_dataset": active_dataset,
            "mode": mode,
        },
        allow_nan=False,
        ensure_ascii=False,
    ).encode("utf-8")


def read_point(point, length, image_size):
    if not isinstance(point, list) or len(point) != length:
        raise ValueError("Invalid point")
    if any(type(value) not in (int, float) or not isfinite(value) for value in point):
        raise ValueError("Invalid coordinate")
    x, y = point[:2]
    width, height = image_size
    if not (0 <= x <= width and 0 <= y <= height):
        raise ValueError("Point outside the plot image")
    return tuple(float(value) for value in point)


def decode_project(data):
    project = json.loads(data)
    if not isinstance(project, dict) or project.get("version") not in (1, PROJECT_VERSION):
        raise ValueError("Unsupported project version")

    if not isinstance(project["image_name"], str) or not project["image_name"]:
        raise ValueError("Invalid image name")
    project["image"] = b64decode(project["image"], validate=True)
    with open_plot_image(project["image"]) as image:
        image.load()
        image_size = image.size

    calibration = project["calibration"]
    supported_counts = (2,) if project["version"] == 1 else (2, 3)
    if not isinstance(calibration, list) or len(calibration) not in supported_counts:
        raise ValueError("Invalid calibration")
    project["calibration"] = [
        None if point is None else read_point(point, 4, image_size)
        for point in calibration
    ]
    scales = ["Linear", "Linear"] if project["version"] == 1 else project["scales"]
    if not isinstance(scales, list) or len(scales) != 2 or any(
        scale not in ("Linear", "Log") for scale in scales
    ):
        raise ValueError("Invalid axis scales")
    project["scales"] = scales

    axis_labels = project.get("axis_labels", list(DEFAULT_AXIS_LABELS))
    if not isinstance(axis_labels, list) or len(axis_labels) != 2 or any(
        not isinstance(label, str) or not label.strip() for label in axis_labels
    ):
        raise ValueError("Invalid axis labels")
    project["axis_labels"] = axis_labels

    datasets = project["datasets"]
    if not isinstance(datasets, dict) or not datasets:
        raise ValueError("Invalid datasets")
    for name, points in datasets.items():
        if not name.strip() or not isinstance(points, list):
            raise ValueError("Invalid dataset")
        datasets[name] = [read_point(point, 2, image_size) for point in points]

    colors = project.get("dataset_colors", {})
    if not isinstance(colors, dict) or any(
        name not in datasets or not isinstance(color, str) or not re.fullmatch(r"#[0-9a-f]{6}", color)
        for name, color in colors.items()
    ) or len(set(colors.values())) != len(colors):
        raise ValueError("Invalid dataset colors")
    project["dataset_colors"] = colors

    active_dataset = project["active_dataset"]
    if not isinstance(active_dataset, str) or active_dataset not in datasets:
        raise ValueError("Invalid active dataset")
    if project["mode"] not in ("Calibrate", "Digitize"):
        raise ValueError("Invalid plot mode")
    return project
