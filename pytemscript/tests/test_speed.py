import time

from pytemscript.microscope import Microscope
from pytemscript.utils.enums import AcqImageSize


def acquire_image(microscope: Microscope, camera: str, **kwargs) -> float:
    """ Acquire an image, save it to the current folder and return the acquisition time. """
    t = time.time()
    image = microscope.acquisition.acquire_tem_image(camera,
                                                     size=AcqImageSize.FULL,
                                                     exp_time=1.0,
                                                     binning=1,
                                                     **kwargs)
    elapsed = time.time() - t
    method = "tecnaiccd" if kwargs.get("use_tecnaiccd") else ("asfile" if kwargs.get("use_asfile") else "safearray")
    image.save("test_speed_%s_%s.mrc" % (camera, method), overwrite=True)
    return elapsed


def main() -> None:
    """ Compare acquisition speed of AsSafeArray, AsFile and TecnaiCCD
    for all cameras found on the microscope. """
    try:
        microscope = Microscope(useTecnaiCCD=True)
        has_tecnaiccd = True
    except RuntimeError:
        microscope = Microscope()
        has_tecnaiccd = False

    print("Starting acquisition speed test, TecnaiCCD plugin: %s" % has_tecnaiccd)

    for camera in microscope.acquisition.cameras:
        print(camera)
        # start timing once the camera is inserted (advanced cameras only)
        try:
            microscope.acquisition.insert_camera(camera)
        except (NotImplementedError, KeyError):
            pass
        print("\tAsSafeArray: %.2f s" % acquire_image(microscope, camera))
        # This should be ~3x faster than AsSafeArray
        print("\tAsFile: %.2f s" % acquire_image(microscope, camera, use_asfile=True))

        if has_tecnaiccd:
            # Only works for Gatan cameras, usually faster than std scripting
            try:
                print("\tTecnaiCCD: %.2f s" % acquire_image(microscope, camera, use_tecnaiccd=True))
            except Exception as e:
                print("\tTecnaiCCD: %s: %s" % (type(e).__name__, e))


if __name__ == '__main__':
    main()
