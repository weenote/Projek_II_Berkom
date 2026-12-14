"""Station minigame modals package for water_lab_game."""

from modals.microbio_modal import make_microbio_modal_class
from modals.optic_modal import make_optic_modal_class
from modals.sensor_modal import make_sensor_modal_class
from modals.spectro_modal import make_spectro_modal_class
from modals.titration_modal import make_titration_modal_class

__all__ = [
    "make_microbio_modal_class",
    "make_optic_modal_class",
    "make_sensor_modal_class",
    "make_spectro_modal_class",
    "make_titration_modal_class",
]
