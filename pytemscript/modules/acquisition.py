from typing import Optional, Dict
import math
import time
import logging
from datetime import datetime
from functools import lru_cache

from ..utils.misc import RequestBody, convert_image
from ..utils.enums import (AcqImageSize, AcqShutterMode, AcqExposureMode,
                           PlateLabelDateFormat, ScreenPosition)
from .extras import Image, SpecialObj


class AcquisitionObj(SpecialObj):
    """ Wrapper around cameras COM object with specific acquisition methods. """
    def __init__(self, com_object):
        super().__init__(com_object)
        self.current_camera = None

    def show_film_settings(self) -> Dict:
        """ Returns a dict with film settings. """
        film = self.com_object
        return {
            "stock": film.Stock,  # Int
            "exposure_time": film.ManualExposureTime,
            "film_text": film.FilmText,
            "exposure_number": film.ExposureNumber,
            "user_code": film.Usercode,  # 3 digits
            "screen_current": film.ScreenCurrent * 1e9
        }

    def acquire_film(self,
                     film_text: str,
                     exp_time: float) -> None:
        """ Expose a film. """
        film = self.com_object
        film.PlateLabelDateType = PlateLabelDateFormat.DDMMYY
        exp_num = film.ExposureNumber
        film.ExposureNumber = exp_num + 1
        film.MainScreen = ScreenPosition.UP
        film.ScreenDim = True
        film.FilmText = film_text.strip()[:96]
        film.ManualExposure = True
        film.ManualExposureTime = exp_time
        film.TakeExposure()

    def show_stem_detectors(self) -> Dict:
        """ Returns a dict with STEM detectors parameters. """
        stem_detectors = dict()
        for d in self.com_object:
            info = d.Info
            name = info.Name
            stem_detectors[name] = {"binnings": [int(b) for b in info.Binnings]}
        return stem_detectors

    def show_cameras(self) -> Dict:
        """ Returns a dict with parameters for all TEM cameras. """
        tem_cameras = dict()
        for cam in self.com_object:
            info = cam.Info
            param = cam.AcqParams
            name = info.Name
            tem_cameras[name] = {
                "supports_csa": False,
                "supports_cca": False,
                "height": info.Height,
                "width": info.Width,
                "pixel_size(um)": (info.PixelSize.X / 1e-6, info.PixelSize.Y / 1e-6),
                "binnings": [int(b) for b in info.Binnings],
                "shutter_modes": [AcqShutterMode(x).name for x in info.ShutterModes],
                "pre_exposure_limits(s)": (param.MinPreExposureTime, param.MaxPreExposureTime),
                "pre_exposure_pause_limits(s)": (param.MinPreExposurePauseTime,
                                                 param.MaxPreExposurePauseTime)
            }

        return tem_cameras

    def show_cameras_csa(self) -> Dict:
        """ Returns a dict with parameters for all TEM cameras that support CSA. """
        csa_cameras = dict()
        for cam in self.com_object.SupportedCameras:
            self.com_object.Camera = cam
            param = self.com_object.CameraSettings.Capabilities
            csa_cameras[cam.Name] = {
                "supports_csa": True,
                "supports_cca": False,
                "height": cam.Height,
                "width": cam.Width,
                "pixel_size(um)": (cam.PixelSize.Width / 1e-6, cam.PixelSize.Height / 1e-6),
                "binnings": [int(b.Width) for b in param.SupportedBinnings],
                "exposure_time_range(s)": (param.ExposureTimeRange.Begin,
                                           param.ExposureTimeRange.End),
                "supports_dose_fractions": param.SupportsDoseFractions,
                "max_number_of_fractions": param.MaximumNumberOfDoseFractions,
                "supports_drift_correction": param.SupportsDriftCorrection,
                "supports_electron_counting": param.SupportsElectronCounting,
                "supports_eer": getattr(param, 'SupportsEER', False)
            }

        return csa_cameras

    def show_cameras_cca(self, tem_cameras: Dict) -> Dict:
        """ Update input dict with parameters for all TEM cameras that support CCA. """
        for cam in self.com_object.SupportedCameras:
            if cam.Name in tem_cameras:
                self.com_object.Camera = cam
                param = self.com_object.CameraSettings.Capabilities
                tem_cameras[cam.Name].update({
                    "supports_cca": True,
                    "supports_recording": getattr(param, 'SupportsRecording', False)
                })

        return tem_cameras

    def acquire(self, cameraName: str, **kwargs) -> Image:
        """ Perform actual acquisition. Camera settings should be set beforehand.

        :param str cameraName: Camera name
        :returns: Image object
        """
        acq = self.com_object
        acq.RemoveAllAcqDevices()
        acq.AddAcqDeviceByName(cameraName)
        t0 = time.time()
        imgs = acq.AcquireImages()
        t1 = time.time()
        image = convert_image(imgs[0], name=cameraName, **kwargs)
        t2 = time.time()
        logging.debug("\tAcquisition took %f s" % (t1 - t0))
        logging.debug("\tConverting image took %f s" %(t2 - t1))

        return image

    def acquire_advanced(self,
                         cameraName: str,
                         recording: bool = False,
                         **kwargs) -> Optional[Image]:
        """ Perform actual acquisition with advanced scripting. """
        if recording:
            self.com_object.CameraContinuousAcquisition.Start()
            #self.com_object.CameraContinuousAcquisition.Wait()
            return None
        else:
            from comtypes import COMError
            csa = self.com_object.CameraSingleAcquisition
            t0 = time.time()
            try:
                img = csa.Acquire()
            except COMError as e:
                # E_INVALIDARG: CalculateNumberOfFrames can be wrong until the camera
                # corrects exposure time and frames, then the acquisition may be retried
                if e.hresult != -2147024809 or not kwargs.get('save_frames'):
                    raise
                logging.warning("Camera adjusted acquisition parameters, retrying")
                self.set_dose_fractions(csa.CameraSettings, cameraName, **kwargs)
                img = csa.Acquire()
            t1 = time.time()
            #self.com_object.CameraSingleAcquisition.Wait()
            image = convert_image(img, name=cameraName, advanced=True, **kwargs)
            t2 = time.time()
            if image.metadata.get('AlignIntegratedImage') == 'FALSE':
                # without alignment the camera repeats the drift values of its last aligned image
                for key in [k for k in image.metadata if k.startswith('DriftCorrect')]:
                    del image.metadata[key]
                # the camera silently skips alignment if there are too few frames
                if kwargs.get('align_image'):
                    logging.warning("Camera did not align the image, the exposure may be too short "
                                    "(e.g. Falcon 3EC needs at least 190 frames)")
            logging.debug("\tAcquisition took %f s" % (t1 - t0))
            logging.debug("\tConverting image took %f s" % (t2 - t1))
            return image

    def is_active(self) -> bool:
        """ CSA/CCA IsActive raises until a camera has been assigned. """
        from comtypes import COMError
        try:
            return self.com_object.IsActive
        except COMError:
            return False

    def move_camera(self, cameraName: str, insert: bool) -> None:
        """ Insert or retract an advanced camera, returns when the move is complete. """
        for cam in self.com_object:
            if cam.Name == cameraName:
                if insert and not cam.IsInserted:
                    cam.Insert()
                elif not insert and cam.IsInserted:
                    cam.Retract()
                return
        raise KeyError("No advanced camera with name %s" % cameraName)

    def restore_shutter(self,
                        cameraName: str,
                        prev_shutter_mode: int) -> None:
        """ Restore global shutter mode after exposure. """
        camera = None
        for cam in self.com_object:
            if cam.Info.Name == cameraName:
                camera = cam
                break
        if camera is None:
            raise KeyError("No camera with name %s. If using standard scripting the "
                           "camera must be selected in the microscope user interface" % cameraName)

        camera.Info.ShutterMode = prev_shutter_mode

    def set_tem_presets(self,
                        cameraName: str,
                        size: AcqImageSize = AcqImageSize.FULL,
                        exp_time: float = 1.0,
                        binning: int = 1,
                        **kwargs) -> Optional[int]:

        for cam in self.com_object:
            if cam.Info.Name == cameraName:
                self.current_camera = cam
                break

        if self.current_camera is None:
            raise KeyError("No camera with name %s. If using standard scripting the "
                           "camera must be selected in the microscope user interface" % cameraName)

        info = self.current_camera.Info
        settings = self.current_camera.AcqParams
        settings.ImageSize = size

        settings.Binning = binning
        prev_shutter_mode = None

        if 'correction' in kwargs:
            settings.ImageCorrection = kwargs['correction']
        if 'exposure_mode' in kwargs:
            settings.ExposureMode = kwargs['exposure_mode']
        if 'shutter_mode' in kwargs:
            # Save previous global shutter mode
            prev_shutter_mode = info.ShutterMode
            info.ShutterMode = kwargs['shutter_mode']
        if 'pre_exp_time' in kwargs or 'pre_exp_pause_time' in kwargs:
            self.__set_pre_exposure(info, settings, **kwargs)

        # Set exposure after binning, since it adjusted automatically when binning is set
        settings.ExposureTime = exp_time

        return prev_shutter_mode

    @staticmethod
    def __set_pre_exposure(info, settings, **kwargs) -> None:
        """ Pre-exposure times only take effect in a pre-exposure ExposureMode. """
        if info.ShutterMode != AcqShutterMode.BOTH:
            raise RuntimeError("Pre-exposures can only be done "
                               "when the shutter mode is set to BOTH")
        if 'pre_exp_time' not in kwargs:
            raise ValueError("pre_exp_pause_time requires pre_exp_time")

        use_pause = 'pre_exp_pause_time' in kwargs
        mode = AcqExposureMode.PRE_EXPOSURE_PAUSE if use_pause else AcqExposureMode.PRE_EXPOSURE
        if 'exposure_mode' in kwargs and kwargs['exposure_mode'] != mode:
            raise ValueError("exposure_mode must be %s when using %s" % (
                mode.name, "pre_exp_pause_time" if use_pause else "pre_exp_time"))

        limits = [("pre_exp_time", "PreExposureTime",
                   settings.MinPreExposureTime, settings.MaxPreExposureTime)]
        if use_pause:
            limits.append(("pre_exp_pause_time", "PreExposurePauseTime",
                           settings.MinPreExposurePauseTime, settings.MaxPreExposurePauseTime))
        for kw, attr, vmin, vmax in limits:
            if not (vmin <= kwargs[kw] <= vmax):
                raise ValueError("%s=%s is outside of range %s-%s s" % (kw, kwargs[kw], vmin, vmax))

        settings.ExposureMode = mode
        for kw, attr, _, _ in limits:
            setattr(settings, attr, float(kwargs[kw]))

    def set_tem_presets_advanced(self,
                                 cameraName: str,
                                 size: AcqImageSize = AcqImageSize.FULL,
                                 exp_time: float = 1.0,
                                 binning: int = 1,
                                 **kwargs) -> None:
        eer = kwargs.get("eer")
        if 'recording' in kwargs:
            for cam in self.com_object.CameraContinuousAcquisition.SupportedCameras:
                if cam.Name == cameraName:
                    self.current_camera = cam
                    break
        else: # CSA
            for cam in self.com_object.CameraSingleAcquisition.SupportedCameras:
                if cam.Name == cameraName:
                    self.current_camera = cam
                    break

        if self.current_camera is None:
            raise KeyError("No camera with name %s. If using standard scripting the "
                           "camera must be selected in the microscope user interface" % cameraName)

        if not self.current_camera.IsInserted:
            self.current_camera.Insert()

        if 'recording' in kwargs:
            self.com_object.CameraContinuousAcquisition.Camera = self.current_camera
            settings = self.com_object.CameraContinuousAcquisition.CameraSettings
            capabilities = settings.Capabilities
            if hasattr(capabilities, 'SupportsRecording') and capabilities.SupportsRecording:
                settings.RecordingDuration = kwargs['recording']
            else:
                raise NotImplementedError("This camera does not support continuous acquisition")

        else:
            self.com_object.CameraSingleAcquisition.Camera = self.current_camera
            settings = self.com_object.CameraSingleAcquisition.CameraSettings
            capabilities = settings.Capabilities

        # Unfortunately, settings.Binning is an interface, not a simple int
        for b in capabilities.SupportedBinnings:
            if int(b.Width) == int(binning):
                settings.Binning = b

        settings.ReadoutArea = size
        # Set exposure after binning, since it adjusted automatically when binning is set
        settings.ExposureTime = exp_time

        # settings persist per camera between acquisitions, so always set them
        align_image = bool(kwargs.get('align_image', False))
        if capabilities.SupportsDriftCorrection:
            settings.AlignImage = align_image
        elif align_image:
            raise NotImplementedError("This camera does not support drift correction")

        counting = bool(kwargs.get('electron_counting', False))
        if capabilities.SupportsElectronCounting:
            settings.ElectronCounting = counting
        elif counting:
            raise NotImplementedError("This camera does not support electron counting")

        # EER saving is supported in TEM server 7.6 (Titan 3.6 / Talos 2.6)
        if hasattr(capabilities, 'SupportsEER'):
            eer_is_supported = capabilities.SupportsEER
            if eer and eer_is_supported:
                settings.EER = eer
            elif eer and not eer_is_supported:
                raise NotImplementedError("This camera does not support EER")
            elif not eer and eer_is_supported:
                # EER param is persistent throughout camera COM object lifetime,
                # if not using EER we need to set it to False
                settings.EER = False

            if eer and not settings.ElectronCounting:
                raise RuntimeError("Electron counting should be enabled when using EER")
            if eer and 'group_frames' in kwargs:
                raise RuntimeError("No frame grouping allowed when using EER")

        self.set_dose_fractions(settings, cameraName, **kwargs)

    def set_dose_fractions(self, settings, cameraName: str, **kwargs) -> None:
        """ Define dose fractions for saving movie frames. """
        capabilities = settings.Capabilities
        eer = kwargs.get("eer")

        if capabilities.SupportsDoseFractions:
            dfd = settings.DoseFractionsDefinition
            dfd.Clear()

        if kwargs.get('save_frames'):
            if not capabilities.SupportsDoseFractions:
                raise NotImplementedError("This camera does not support dose fractions")

            total = settings.CalculateNumberOfFrames()
            now = datetime.now()
            settings.SubPathPattern = cameraName + "_" + now.strftime("%d%m%Y_%H%M%S")
            output = settings.PathToImageStorage + settings.SubPathPattern

            if eer in [False, None]:
                group = kwargs.get('group_frames', 1)
                if group < 1:
                    raise ValueError("Frame group size must be at least 1")
                if group > total:
                    raise ValueError("Frame group size cannot exceed maximum possible "
                                     "number of frames: %d. Change exposure time." % total)

                # End is exclusive (last frame + 1)
                frame_ranges = [(i, min(i + group, total)) for i in range(0, total, group)]
                max_fractions = capabilities.MaximumNumberOfDoseFractions
                if len(frame_ranges) > max_fractions:
                    raise ValueError("%d fractions exceed the camera maximum of %d, use "
                                     "group_frames >= %d" % (len(frame_ranges), max_fractions,
                                                             math.ceil(total / max_fractions)))
                logging.debug("Using frame ranges: %s", frame_ranges)
                for begin, end in frame_ranges:
                    dfd.AddRange(begin, end)

                logging.info("Movie of %d fractions (%d frames, group=%d) "
                             "will be saved to: %s.mrc",
                             len(frame_ranges), total, group, output)
                logging.info("MRC format can only contain images of up to "
                             "16-bits per pixel, to get true CameraCounts "
                             "multiply pixels by PixelValueToCameraCounts "
                             "factor found in the metadata")
            else:
                logging.info("Movie of %d frames will be saved to: %s.eer",
                             total, output)

    def set_stem_presets(self,
                         cameraName: str,
                         size: AcqImageSize = AcqImageSize.FULL,
                         dwell_time: float = 1e-5,
                         binning: int = 1,
                         **kwargs) -> None:

        for stem in self.com_object:
            if stem.Info.Name == cameraName:
                self.current_camera = stem
                break
        if self.current_camera is None:
            raise KeyError("No STEM detector with name %s" % cameraName)

        if 'brightness' in kwargs:
            self.current_camera.Info.Brightness = kwargs['brightness']
        if 'contrast' in kwargs:
            self.current_camera.Info.Contrast = kwargs['contrast']

        settings = self.com_object.AcqParams  # StemAcqParams
        settings.ImageSize = size
        settings.Binning = binning
        settings.DwellTime = dwell_time


class Acquisition:
    """ Image acquisition functions. """
    __slots__ = ("__client", "__id_adv")

    def __init__(self, client):
        self.__client = client
        self.__id_adv = "tem_adv.Acquisitions"

    @property
    @lru_cache(maxsize=1)
    def __has_cca(self) -> bool:
        """ CCA is supported by Ceta 2. """
        cca = RequestBody(attr=self.__id_adv + ".CameraContinuousAcquisition", validator=bool)

        return self.__client.has_advanced_iface and self.__client.call(method="has", body=cca)

    @property
    @lru_cache(maxsize=1)
    def __has_csa(self) -> bool:
        """ CSA is supported by Ceta 1, Ceta 2, Falcon 3, Falcon 4. """
        csa = RequestBody(attr=self.__id_adv + ".CameraSingleAcquisition", validator=bool)

        return self.__client.has_advanced_iface and self.__client.call(method="has", body=csa)

    @property
    @lru_cache(maxsize=1)
    def __has_film(self) -> bool:
        body = RequestBody(attr="tem.Camera.Stock", validator=int)

        return self.__client.call(method="has", body=body)

    @staticmethod
    def __find_camera(cameraName: str,
                      cameras_dict: Dict,
                      binning: int) -> Dict:
        """ Check camera name and supported binning. """
        camera_dict = cameras_dict.get(cameraName)

        if camera_dict is None:
            raise KeyError("No camera with name %s. If using standard scripting the "
                           "camera must be selected in the microscope user interface" % cameraName)

        if binning not in camera_dict["binnings"]:
            raise ValueError("Unsupported binning value: %d" % binning)

        return camera_dict

    def __check_prerequisites(self) -> None:
        """ Check if buffer cycle or LN filling is
        running before acquisition call. """
        counter = 0
        while counter < 10:
            body = RequestBody(attr="tem.Vacuum.PVPRunning", validator=bool)
            if self.__client.call(method="get", body=body):
                logging.info("Buffer cycle in progress, waiting...\r")
                time.sleep(2)
                counter += 1
            else:
                logging.info("Checking buffer levels...")
                break

        body = RequestBody(attr="tem.TemperatureControl.TemperatureControlAvailable", validator=bool)
        if self.__client.call(method="has", body=body):
            counter = 0
            while counter < 40:
                body = RequestBody("tem.TemperatureControl.DewarsAreBusyFilling", validator=bool)
                if self.__client.call(method="get", body=body):
                    logging.info("Dewars are filling, waiting...\r")
                    time.sleep(30)
                    counter += 1
                else:
                    logging.info("Checking dewars levels...")
                    break

    def __acquire_with_tecnaiccd(self,
                                 cameraName: str,
                                 size: AcqImageSize,
                                 exp_time: float,
                                 binning: int,
                                 **kwargs) -> Image:
        if not self.__client.has_ccd_iface:
            raise RuntimeError("Tecnai CCD plugin not found, did you "
                               "pass useTecnaiCCD=True to the Microscope() ?")
        else:
            logging.info("Using TecnaiCCD plugin for Gatan camera")
            from ..plugins.tecnai_ccd import TecnaiCCDPlugin

            body = RequestBody(attr=None,
                               obj_cls=TecnaiCCDPlugin,
                               obj_method="acquire_image",
                               cameraName=cameraName,
                               size=size,
                               exp_time=exp_time,
                               binning=binning,
                               **kwargs)
            image = self.__client.call(method="exec_special", body=body)
            logging.info("TEM image acquired on %s", cameraName)

            return image

    def acquire_tem_image(self,
                          cameraName: str,
                          size: AcqImageSize = AcqImageSize.FULL,
                          exp_time: float = 1.0,
                          binning: int = 1,
                          **kwargs) -> Optional[Image]:
        """ Acquire a TEM image.

        :param str cameraName: Camera name
        :param AcqImageSize size: Image size
        :param float exp_time: Exposure time in seconds
        :param int binning: Binning factor
        :keyword AcqImageCorrection correction: Image correction
        :keyword AcqExposureMode exposure_mode: CCD exposure mode
        :keyword AcqShutterMode shutter_mode: CCD shutter mode
        :keyword float pre_exp_time: The pre-exposure time in seconds. Requires shutter_mode BOTH, sets exposure_mode to PRE_EXPOSURE.
        :keyword float pre_exp_pause_time: The time delay after pre-exposure and before the actual CCD exposure in seconds. Requires pre_exp_time, sets exposure_mode to PRE_EXPOSURE_PAUSE.
        :keyword bool align_image: Whether frame alignment (i.e. drift correction) is to be applied to the final image as well as the intermediate images. Default False. The camera skips it if there are too few frames, check AlignIntegratedImage in the image metadata. Advanced cameras only.
        :keyword bool electron_counting: Use counting mode. Default False. Advanced cameras only.
        :keyword bool eer: Use EER mode, requires electron_counting=True. Advanced cameras only.
        :keyword bool save_frames: Use to save movies. Advanced cameras only.
        :keyword int group_frames: Group frames into fractions of this size. The number of fractions cannot exceed the camera maximum. Advanced cameras only.
        :keyword float recording: minimum amount of time the acquisition will take, as it will take as much complete frames with the set exposure time as is needed to get to the set RecordingDuration. E.g. if the exposure time is 0.5 and the RecordingDuration is 2.3, there will be an acquisition of 2.5 (5 frames). Must be > 0. Advanced cameras only.
        :keyword bool use_tecnaiccd: Use Tecnai CCD plugin to acquire image via Digital Micrograph, only for Gatan cameras. Requires Microscope() initialized with useTecnaiCCD=True
        :keyword bool wait: Block until the recording ends and movie frames are offloaded (see wait_for_frames). Advanced cameras only. Default False
        :returns: Image object
        :rtype: Image

        Extra notes:

        - Keyword arguments correction, exposure_mode, shutter_mode, pre_exp_time, pre_exp_pause_time are only available for CCD cameras that use standard scripting.
        - Advanced cameras are Ceta 1, Ceta 2, Falcon 3, Falcon 4(i).
        - Counting mode and frame saving requires a separate license enabled in TEM software.
        - Continuous acquisition with recording is supported only by Ceta 2.
        - TecnaiCCD plugin is only available for Gatan CCD cameras.

        Usage:
            >>> microscope = Microscope()
            >>> acq = microscope.acquisition
            >>> img = acq.acquire_tem_image("BM-Falcon", AcqImageSize.FULL, exp_time=5.0, binning=1, electron_counting=True, align_image=True)
            >>> img.save("aligned_sum.mrc")
            >>> print(img.width)
            4096
        """
        wait = kwargs.pop("wait", False)
        if kwargs.get("use_tecnaiccd", False):
            return self.__acquire_with_tecnaiccd(cameraName, size, exp_time,
                                                 binning, **kwargs)

        camera_dict = self.__find_camera(cameraName, self.cameras, binning)

        if "recording" in kwargs:
            # RecordingDuration <= 0 means record until Stop(), and Wait() would raise
            if kwargs["recording"] is None or kwargs["recording"] <= 0:
                raise ValueError("Recording duration must be > 0 s")
        if "recording" in kwargs and not camera_dict.get("supports_recording", False):
            raise NotImplementedError("Recording / continuous acquisition is not available")

        if not camera_dict["supports_csa"]: # Use standard scripting
            body = RequestBody(attr="tem.Acquisition.Cameras",
                               obj_cls=AcquisitionObj,
                               obj_method="set_tem_presets",
                               cameraName=cameraName,
                               size=size,
                               exp_time=exp_time,
                               binning=binning,
                               **kwargs)
            prev_shutter_mode = self.__client.call(method="exec_special", body=body)

            try:
                self.__check_prerequisites()
                body = RequestBody(attr="tem.Acquisition",
                                   obj_cls=AcquisitionObj,
                                   obj_method="acquire",
                                   cameraName=cameraName,
                                   **kwargs)
                image = self.__client.call(method="exec_special", body=body)
                logging.info("TEM image acquired on %s", cameraName)
            finally:
                if prev_shutter_mode is not None:
                    body = RequestBody(attr="tem.Acquisition.Cameras",
                                       obj_cls=AcquisitionObj,
                                       obj_method="restore_shutter",
                                       cameraName=cameraName,
                                       prev_shutter_mode=prev_shutter_mode)
                    self.__client.call(method="exec_special", body=body)

            return image

        else: # CCA or CSA camera type, use advanced scripting
            body = RequestBody(attr=self.__id_adv,
                               obj_cls=AcquisitionObj,
                               obj_method="set_tem_presets_advanced",
                               cameraName=cameraName,
                               size=size,
                               exp_time=exp_time,
                               binning=binning,
                               **kwargs)
            self.__client.call(method="exec_special", body=body)

            if "recording" in kwargs:
                body = RequestBody(attr=self.__id_adv,
                                   obj_cls=AcquisitionObj,
                                   obj_method="acquire_advanced",
                                   cameraName=cameraName,
                                   **kwargs)
                self.__client.call(method="exec_special", body=body)
                logging.info("TEM image acquired on %s", cameraName)
                if wait:
                    self.wait_for_frames()
                return None
            else:
                body = RequestBody(attr=self.__id_adv,
                                   validator=Image,
                                   obj_cls=AcquisitionObj,
                                   obj_method="acquire_advanced",
                                   cameraName=cameraName,
                                   **kwargs)
                image = self.__client.call(method="exec_special", body=body)
                if wait:
                    self.wait_for_frames()
                return image

    def __is_active(self, acq: str) -> bool:
        body = RequestBody(attr=self.__id_adv + "." + acq,
                           validator=bool,
                           obj_cls=AcquisitionObj,
                           obj_method="is_active")
        return self.__client.call(method="exec_special", body=body)

    def __cca_is_active(self) -> bool:
        return self.__has_cca and self.__is_active("CameraContinuousAcquisition")

    @property
    def is_acquiring(self) -> bool:
        """ True while an advanced camera is still acquiring or offloading
        movie frames to the storage server. Advanced cameras only.
        On some cameras (e.g. Falcon 3EC) Acquire() returns only after offloading.
        """
        if not self.__has_csa:
            raise NotImplementedError("Advanced scripting acquisition is not available")

        return self.__is_active("CameraSingleAcquisition") or self.__cca_is_active()

    def wait_for_frames(self) -> None:
        """ Block until the last acquisitions and recordings have finished and
        their frames are offloaded to PathToImageStorage. Advanced cameras only.

        If offloading is asynchronous on your camera, for throughput you can
        take several acquisitions first and wait once at the end.
        """
        if not self.__has_csa:
            raise NotImplementedError("Advanced scripting acquisition is not available")

        # Wait() raises until a camera has been assigned
        if self.__is_active("CameraSingleAcquisition"):
            body = RequestBody(attr=self.__id_adv + ".CameraSingleAcquisition.Wait()")
            self.__client.call(method="exec", body=body)

        # CCA Wait() throws if no RecordingDuration was set, so only call it when active
        if self.__cca_is_active():
            body = RequestBody(attr=self.__id_adv + ".CameraContinuousAcquisition.Wait()")
            self.__client.call(method="exec", body=body)
        logging.info("Frames offloading completed")

    def stop_recording(self) -> None:
        """ Stop a continuous acquisition (recording) and wait until
        frames are offloaded. Ceta 2 only.
        """
        if not self.__has_cca:
            raise NotImplementedError("Continuous acquisition is not available")

        body = RequestBody(attr=self.__id_adv + ".CameraContinuousAcquisition.Stop()")
        self.__client.call(method="exec", body=body)
        logging.info("Recording stopped")

    def insert_camera(self, cameraName: str) -> None:
        """ Insert a camera, returns when it is fully inserted.
        Advanced cameras only (Ceta, Falcon).

        :param str cameraName: Camera name
        """
        self.__move_camera(cameraName, insert=True)

    def retract_camera(self, cameraName: str) -> None:
        """ Retract a camera, returns when it is fully retracted.
        Advanced cameras only (Ceta, Falcon).

        :param str cameraName: Camera name
        """
        self.__move_camera(cameraName, insert=False)

    def __move_camera(self, cameraName: str, insert: bool) -> None:
        if not self.__client.has_advanced_iface:
            raise NotImplementedError("Advanced scripting is not available")

        body = RequestBody(attr=self.__id_adv + ".Cameras",
                           obj_cls=AcquisitionObj,
                           obj_method="move_camera",
                           cameraName=cameraName,
                           insert=insert)
        self.__client.call(method="exec_special", body=body)
        logging.info("Camera %s %s", cameraName, "inserted" if insert else "retracted")

    def acquire_stem_image(self,
                           cameraName: str,
                           size: AcqImageSize = AcqImageSize.FULL,
                           dwell_time: float = 1e-5,
                           binning: int = 1,
                           **kwargs) -> Image:
        """ Acquire a STEM image.

        :param str cameraName: Camera name
        :param AcqImageSize size: Image size
        :param float dwell_time: Dwell time in seconds. The frame time equals the dwell time times the number of pixels plus some overhead (typically 20%, used for the line flyback)
        :param int binning: Binning factor. Technically speaking these are "pixel skipping" values, since in STEM we do not combine pixels as a CCD does.
        :keyword float brightness: Brightness setting (0.0-1.0)
        :keyword float contrast: Contrast setting (0.0-1.0)
        :returns: Image object
        :rtype: Image
        """
        _ = self.__find_camera(cameraName, self.stem_detectors, binning)

        body = RequestBody(attr="tem.Acquisition.Detectors",
                           obj_cls=AcquisitionObj,
                           obj_method="set_stem_presets",
                           cameraName=cameraName,
                           size=size,
                           dwell_time=dwell_time,
                           binning=binning,
                           **kwargs)
        self.__client.call(method="exec_special", body=body)

        self.__check_prerequisites()
        body = RequestBody(attr="tem.Acquisition",
                           validator=Image,
                           obj_cls=AcquisitionObj,
                           obj_method="acquire",
                           cameraName=cameraName,
                           **kwargs)
        image = self.__client.call(method="exec_special", body=body)
        logging.info("STEM image acquired on %s", cameraName)

        return image

    def acquire_film(self,
                     film_text: str,
                     exp_time: float) -> None:
        """ Expose a film.

        :param str film_text: Film text, 96 symbols
        :param float exp_time: Exposure time in seconds
        """
        stock = RequestBody(attr="tem.Camera.Stock", validator=int)

        if self.__has_film and self.__client.call(method="get", body=stock) > 0:
            body = RequestBody(attr="tem.Camera",
                               obj_cls=AcquisitionObj,
                               obj_method="acquire_film",
                               film_text=film_text,
                               exp_time=exp_time)
            self.__client.call(method="exec_special", body=body)
            logging.info("Film exposure completed")
        else:
            raise RuntimeError("Plate is not available or stock is empty!")

    @property
    def film_settings(self) -> Dict:
        """ Returns a dict with film settings.

        Note: The plate camera has become obsolete with Windows 7 so
        most of the existing functions are no longer supported.
        """
        if self.__has_film:
            body = RequestBody(attr="tem.Camera",
                               validator=dict,
                               obj_cls=AcquisitionObj,
                               obj_method="show_film_settings")
            return self.__client.call(method="exec_special", body=body)
        else:
            logging.error("No film/plate device detected.")
            return {}

    @property
    def screen_position(self) -> str:
        """ Fluorescent screen position, ScreenPosition enum. (read/write) """
        body = RequestBody(attr="tem.Camera.MainScreen", validator=int)
        result = self.__client.call(method="get", body=body)

        return ScreenPosition(result).name

    @screen_position.setter
    def screen_position(self, value: ScreenPosition) -> None:
        body = RequestBody(attr="tem.Camera.MainScreen", value=value)
        self.__client.call(method="set", body=body)

    @property
    @lru_cache(maxsize=1)
    def stem_detectors(self) -> Dict:
        """ Returns a dict with STEM detectors parameters. """
        body = RequestBody(attr="tem.Acquisition.Detectors",
                           validator=dict,
                           obj_cls=AcquisitionObj,
                           obj_method="show_stem_detectors")
        return self.__client.call(method="exec_special", body=body)

    @property
    @lru_cache(maxsize=1)
    def cameras(self) -> Dict:
        """ Returns a dict with parameters for all TEM cameras.

        supports_csa means single acquisition (Ceta 1, Ceta 2, Falcon 3, Falcon 4(i));
        supports_cca means continuous acquisition (Ceta 2 only)
        """
        body = RequestBody(attr="tem.Acquisition.Cameras",
                           validator=dict,
                           obj_cls=AcquisitionObj,
                           obj_method="show_cameras")
        tem_cameras = self.__client.call(method="exec_special", body=body)

        if not self.__client.has_advanced_iface:
            return tem_cameras

        # CSA is supported by Ceta 1, Ceta 2, Falcon 3, Falcon 4(i)
        body = RequestBody(attr=self.__id_adv + ".CameraSingleAcquisition",
                           validator=dict,
                           obj_cls=AcquisitionObj,
                           obj_method="show_cameras_csa")
        csa_cameras = self.__client.call(method="exec_special", body=body)
        tem_cameras.update(csa_cameras)

        # CCA is supported by Ceta 2
        if self.__has_cca:
            body = RequestBody(attr=self.__id_adv + ".CameraContinuousAcquisition",
                               validator=dict,
                               obj_cls=AcquisitionObj,
                               obj_method="show_cameras_cca",
                               tem_cameras=tem_cameras)
            tem_cameras =  self.__client.call(method="exec_special", body=body)

        return tem_cameras
