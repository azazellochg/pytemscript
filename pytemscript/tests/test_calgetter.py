#!/usr/bin/env python3

import comtypes.client

from pytemscript.utils.constants import CALGETTER
from pytemscript.utils.enums import ModeTypes, BasicTransformTypes, LensSeriesTypes
from pytemscript.plugins.calgetter import CalGetterPlugin
from pytemscript.microscope import Microscope


def main():
    """ Get existing calibrations from CalGetter for the cameras, mode,
    magnification and voltage currently used on the microscope. """
    try:
        comtypes.CoInitialize()
        obj = comtypes.client.CreateObject(CALGETTER)
    except:
        raise RuntimeError("Could not connect to %s interface" % CALGETTER)

    cg = CalGetterPlugin(obj)
    assert cg.is_connected()

    microscope = Microscope()
    cameras = list(microscope.acquisition.cameras)
    kv = int(round(microscope.gun.voltage))
    mode = ModeTypes[microscope.optics.illumination.mode]
    mag = microscope.optics.projection.magnification
    magindex = microscope.optics.projection.magnification_index
    print("Cameras: %s, %d kV, %s, mag %d (index %d)" % (cameras, kv, mode.name, mag, magindex))

    try:
        print("Reference camera =", cg.get_reference_camera())
    except NotImplementedError as e:
        print(e)

    print("Beam tilt log to phys", cg.basic_transform(BasicTransformTypes.BEAMTILT_LOG_TO_PHYS,
                                                      x=0.1, y=0.1))

    for camera in cameras:
        print(camera)
        print("Pixel size = ", cg.get_camera_pixel_size(camera))
        print("Camera rotation = ", cg.get_camera_rotation(camera))
        print("Image pixel size = ", cg.get_image_pixel_size(camera, mode=mode, magindex=magindex,
                                                             mag=mag, kv=kv))
        print("Image rotation = ", cg.get_image_rotation(camera, mode=mode, magindex=magindex,
                                                         mag=mag, kv=kv))
        print("TEM mags:", cg.get_magnifications(camera, mode=mode, kv=kv))
        print("EFTEM mags:", cg.get_magnifications(camera, mode=mode,
                                                   series=LensSeriesTypes.EFTEM, kv=kv))
        print("\n")


if __name__ == '__main__':
    print("Testing CalGetter methods...")
    main()
