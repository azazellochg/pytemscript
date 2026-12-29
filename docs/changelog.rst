Changelog
=========

Version 3.0.2
^^^^^^^^^^^^^

* New: ``is_acquiring``, ``wait_for_frames()``, ``stop_recording()``, ``insert_camera()``, ``retract_camera()`` and a ``wait`` option for advanced camera acquisitions
* New: ``gun.is_cold_feg``; beam current and flashing now only work on a cold FEG
* New: piezo stage ``go_to()`` and jogging
* Movies: the last fraction is no longer dropped, the number of fractions is checked, and the acquisition is retried when the camera adjusts the number of frames
* Advanced cameras: counting and frame alignment are applied on every acquisition; a warning is shown when the camera skips alignment, and stale drift metadata is removed
* Saved images: negative pixels are clipped instead of wrapping around, MRC files store the pixel size, thumbnails have proper contrast, TIFF/PNG are 16-bit with old and new Pillow, JPEG requires a thumbnail
* ``use_asfile`` no longer needs imageio
* Low Dose state changes wait until the switch is complete
* Unlicensed or missing features (user door, temperature control, autoloader, energy filter, user buttons) are reported as unavailable instead of raising COM errors
* Fixed possible hangs in the stage wait and HT voltage setter; relative stage moves work on holders without beta
* CCD pre-exposure settings are validated and the shutter mode is restored after errors
* TecnaiCCD: fixed camera selection and size, clear error with an old Digital Micrograph
* CalGetter: fixed ``basic_transform`` on newer servers, clear error on old versions
* Vacuum gauges are refreshed before reading; gauges that are not fitted are reported as invalid
* The magnification table scan restores the previous microscope state
* Fixed film camera date format and manual exposure
* Remote client accepts ``useLD`` and ``useTecnaiCCD``
* Removed the Falcon blanker warning
* Tests are now part of the package and use the microscope's own cameras
* Many smaller fixes of checks and error messages

Version 3.0
^^^^^^^^^^^

* Fork renamed to pytemscript. New changes are distributed under GPLv3+
* Complete detailed documentation
* Complete re-write using comtypes library
* Standard scripting interface updated to v1.9
* Added Advanced scripting interface v1.2
* Unified client interface for both local or remote connections
* Initial support for remote execution (socket-based server and client)
* New utility object: Vector
* Validation of returned data types
* Added button events handling
* Development and testing are performed on:

    - Tecnai Spirit (WinXP, Python 3.4)
    - Tecnai F20 (Win7, Python 3.8)
    - Tecnai F30 Polara (WinXP, Python 3.4)
    - Glacios (Win10, Python 3.8)
    - Tundra (Win10, Python 3.11)
    - Titan Krios G1 (Win7, Python 3.6), G2, G3i (Win10, Python 3.8), G4 (Win10, Python 3.8)

Version 2.0.0
^^^^^^^^^^^^^

* C++ adapter removed, COM interface now directly accessed using ``ctypes``
* Raised required minimum Python version to 3.4 (dropped support of Python 2.X)
* More extensive documentation of the high level interfaces and the pytemscript server
* Documentation of known issues of the original scripting interface
* Support of the fluorescent screen
* Separation of STEM detectors and CCD cameras in high level interface
* Deprecation of the methods 'get_detectors', 'get_detector_param', 'set_detector_params', and 'get_optics_state' of 'Microscope' and related classes. See docs for further details.
* Deprecation of the property 'AcqParams' of 'STEMDetector'. See docs for further details.
* Deprecation of the use of 'speed' and 'method' keywords in position dictionary of the 'set_stage_position' method.
* Abstract base class for high level interface
* Test scripts
* More illumination related functions
* TEM/STEM mode control
* Several small improvements and fixes

Version 1.0.10
^^^^^^^^^^^^^^

* Speed keyword added Stage.Goto / Microscope.set_stage_position
* A lot of properties added to Microscope API (DiffShift, ObjStig, CondStig, Projection Mode / SubMode, Magnification, Normalization)
* More properties returned by Microscope.get_optics_state
* Timeout for RemoteMicroscope
* Lots of fixes

Version 1.0.9
^^^^^^^^^^^^^

* Normalization methods in new interface.
* Projective system settings in new interface.

Version 1.0.7
^^^^^^^^^^^^^

Started new interface (with client/server support).

Version 1.0.5
^^^^^^^^^^^^^

* Small fixes
* Clarified license: 3-clause BSD
* Compatibility to Py3K and anaconda distribution

Version 1.0.3
^^^^^^^^^^^^^

* Fixed some small things

Version 1.0.2
^^^^^^^^^^^^^

* Renamed project to temscript.
* Created documentation.

Version 1.0.1
^^^^^^^^^^^^^

* Fixed memory leak related to safearray handling

Version 1.0.0
^^^^^^^^^^^^^

* Initial release
