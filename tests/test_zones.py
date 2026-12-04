import numpy as np
import pytest

from app.config import ZoneConfig
from app.zones import bottom_center, draw_zones, point_in_polygon, zones_for_box

SQUARE = [(0.2, 0.2), (0.6, 0.2), (0.6, 0.6), (0.2, 0.6)]
# concave "L" shape
L_SHAPE = [(0.0, 0.0), (0.5, 0.0), (0.5, 0.5), (1.0, 0.5), (1.0, 1.0), (0.0, 1.0)]


@pytest.mark.parametrize("pt,expected", [
    ((0.4, 0.4), True), ((0.1, 0.4), False), ((0.7, 0.4), False), ((0.4, 0.1), False), ((0.4, 0.7), False),
    ((0.2, 0.4), True),  # on the left edge
    ((0.6, 0.6), True),  # on a corner
])
def test_point_in_square(pt, expected):
    assert point_in_polygon(pt, SQUARE) is expected


def test_point_in_concave_polygon():
    assert point_in_polygon((0.25, 0.25), L_SHAPE)
    assert point_in_polygon((0.75, 0.75), L_SHAPE)
    assert not point_in_polygon((0.75, 0.25), L_SHAPE)  # the notch


def test_degenerate_polygon():
    assert not point_in_polygon((0.1, 0.1), [(0, 0), (1, 1)])


def test_bottom_center():
    assert bottom_center((10, 20, 30, 100)) == (20.0, 100)


def test_zones_for_box_uses_bottom_center():
    zones = [ZoneConfig(name="darvaza", points=[(0, 0.5), (0.5, 0.5), (0.5, 1), (0, 1)]),
             ZoneConfig(name="həyət", points=[(0.5, 0), (1, 0), (1, 1), (0.5, 1)])]
    w, h = 1000, 500
    # box mostly in the top half but feet (bottom-centre x=200,y=300) in "darvaza"
    assert zones_for_box((150, 0, 250, 300), w, h, zones) == ["darvaza"]
    # head in darvaza area but feet at y=200 -> outside every zone on the left
    assert zones_for_box((150, 0, 250, 200), w, h, zones) == []
    assert zones_for_box((600, 100, 800, 400), w, h, zones) == ["həyət"]


def test_draw_zones_modifies_frame_and_returns_labels():
    frame = np.zeros((100, 200, 3), np.uint8)
    labels = draw_zones(frame, [ZoneConfig(name="z", points=SQUARE, color="#ff0000")])
    assert labels and labels[0][0] == "z"
    # inside the zone the frame is tinted red (BGR channel 2)
    assert frame[40, 80, 2] > 0 and frame[40, 80, 0] == 0
    assert frame[5, 5].sum() == 0
