from functools import lru_cache
from typing import Dict, Tuple
import logging

from ..utils.misc import RequestBody
from ..utils.enums import StageAxes
from .extras import StageObj, SpecialObj


class PiezoStageObj(SpecialObj):
    """ Wrapper around the piezo stage COM object for moves and jogging. """

    def go_to(self, axes: int, **kwargs) -> None:
        """ Move to a new position, x,y,z in meters. """
        current = self.com_object.CurrentPosition
        pos = self.com_object.CreatePosition
        for key in 'xyz':
            setattr(pos, key.upper(), float(kwargs.get(key, getattr(current, key.upper()))))
        self.com_object.Goto(pos, axes)

    def jog(self, axes: int, change: bool = False, **kwargs) -> None:
        """ Start jogging or change the jog velocity, x,y,z in m/s. """
        velocity = self.com_object.CreateVelocity
        for key in 'xyz':
            setattr(velocity, key.upper(), float(kwargs.get(key, 0.0)))
        if change:
            self.com_object.ChangeVelocity(velocity, axes)
        else:
            self.com_object.StartJog(velocity, axes)


class PiezoStage:
    """ Piezo stage functions. """
    __slots__ = ("__client", "__id", "__err_msg")

    def __init__(self, client):
        self.__client = client
        self.__id = "tem_adv.PiezoStage"
        self.__err_msg = "PiezoStage interface is not available."

    @property
    @lru_cache(maxsize=1)
    def __has_pstage(self) -> bool:
        body = RequestBody(attr=self.__id + ".HighResolution", validator=bool)

        return self.__client.call(method="has", body=body)

    @property
    @lru_cache(maxsize=1)
    def __available_axes(self) -> int:
        body = RequestBody(attr=self.__id + ".AvailableAxes", validator=int)

        return self.__client.call(method="get", body=body)

    def __axes_mask(self, axes) -> int:
        """ Same axis bits as the Stage (StageAxes), checked against AvailableAxes. """
        mask = 0
        for axis in axes:
            if axis not in ('x', 'y', 'z'):
                raise ValueError("Unexpected axis: %s" % axis)
            mask |= getattr(StageAxes, axis.upper())

        available = self.__available_axes
        if mask & ~available:
            raise ValueError("Axes %s not available on this piezo stage "
                             "(AvailableAxes=%d)" % (sorted(axes), available))
        return mask

    def go_to(self, relative: bool = False, **kwargs) -> None:
        """ Move the piezo stage to a new position.
        Keyword args can be x, y or z in um.

        :param bool relative: Use relative move instead of absolute position.
        """
        if not self.__has_pstage:
            raise NotImplementedError(self.__err_msg)
        if not kwargs:
            raise ValueError("No axes given")

        mask = self.__axes_mask(kwargs)
        if relative:
            current = self.position
            kwargs = {axis: value + current[axis] for axis, value in kwargs.items()}

        pos_min, pos_max = self.position_range
        for axis, value in kwargs.items():
            if not (pos_min[axis] <= value <= pos_max[axis]):
                raise ValueError("Piezo stage position %s=%s is out of range %s-%s um" % (
                    axis, value, pos_min[axis], pos_max[axis]))

        body = RequestBody(attr=self.__id, obj_cls=PiezoStageObj, obj_method="go_to",
                           axes=mask, **{k: v * 1e-6 for k, v in kwargs.items()})
        self.__client.call(method="exec_special", body=body)

    def start_jog(self, **kwargs) -> None:
        """ Start jogging the piezo stage. Keyword args can be x, y or z velocities in um/s.
        Jogging continues until stop_jog() is called.
        """
        self.__jog(change=False, **kwargs)

    def change_jog_velocity(self, **kwargs) -> None:
        """ Change the velocity of a running jog. Keyword args can be x, y or z in um/s. """
        self.__jog(change=True, **kwargs)

    def __jog(self, change: bool, **kwargs) -> None:
        if not self.__has_pstage:
            raise NotImplementedError(self.__err_msg)
        if not kwargs:
            raise ValueError("No axes given")

        mask = self.__axes_mask(kwargs)
        body = RequestBody(attr=self.__id, obj_cls=PiezoStageObj, obj_method="jog",
                           axes=mask, change=change,
                           **{k: v * 1e-6 for k, v in kwargs.items()})
        self.__client.call(method="exec_special", body=body)

    def stop_jog(self) -> None:
        """ Stop jogging on all axes. """
        if not self.__has_pstage:
            raise NotImplementedError(self.__err_msg)

        body = RequestBody(attr=self.__id + ".StopJog()", arg=self.__available_axes)
        self.__client.call(method="exec", body=body)
        logging.info("Piezo stage jogging stopped")

    @property
    def position(self) -> Dict:
        """ The current position of the piezo stage (x,y,z in um). """
        if not self.__has_pstage:
            raise NotImplementedError(self.__err_msg)
        else:
            body = RequestBody(attr=self.__id + ".CurrentPosition",
                               validator=dict,
                               obj_cls=StageObj, obj_method="get")
            return self.__client.call(method="exec_special", body=body)

    @property
    def position_range(self) -> Tuple[Dict, Dict]:
        """ Return min and max positions (x,y,z in um). """
        if not self.__has_pstage:
            raise NotImplementedError(self.__err_msg)
        else:
            body = RequestBody(attr=self.__id,
                               validator=tuple,
                               obj_cls=StageObj, obj_method="get_piezo_range")
            return self.__client.call(method="exec_special", body=body)

    @property
    def velocity(self) -> Dict:
        """ Returns a dict with stage velocities (x,y,z in um/s). """
        if not self.__has_pstage:
            raise NotImplementedError(self.__err_msg)
        else:
            body = RequestBody(attr=self.__id + ".CurrentJogVelocity",
                               validator=dict,
                               obj_cls=StageObj, obj_method="get")
            return self.__client.call(method="exec_special", body=body)
