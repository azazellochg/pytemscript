#!/usr/bin/env python3
""" Dump enumerations, structs and interface members from the registered
type libraries of TEM COM servers. Does not connect to the microscope. """
import os
import winreg
from comtypes import GUID
from comtypes import typeinfo as ti

from pytemscript.utils.constants import *

EXCLUDED_METHODS = [
    "QueryInterface",
    "AddRef",
    "Release",
    "GetTypeInfo",
    "GetTypeInfoCount",
    "GetIDsOfNames",
    "Invoke",
    "_NewEnum"
]

VT_NAMES = {
    2: "short", 3: "long", 4: "float", 5: "double", 6: "currency",
    7: "date", 8: "BSTR", 9: "IDispatch", 10: "SCODE", 11: "bool",
    12: "VARIANT", 13: "IUnknown", 14: "decimal", 16: "char", 17: "byte",
    18: "ushort", 19: "ulong", 20: "int64", 21: "uint64", 22: "int",
    23: "uint", 24: "void", 25: "HRESULT", 30: "LPSTR", 31: "LPWSTR"
}
VT_PTR, VT_SAFEARRAY, VT_CARRAY, VT_USERDEFINED = 26, 27, 28, 29

INVKIND_NAMES = {
    ti.INVOKE_FUNC: "method",
    ti.INVOKE_PROPERTYGET: "get",
    ti.INVOKE_PROPERTYPUT: "put",
    ti.INVOKE_PROPERTYPUTREF: "putref"
}

PARAMFLAG_FIN, PARAMFLAG_FOUT, PARAMFLAG_FRETVAL, PARAMFLAG_FOPT = 1, 2, 8, 16
VAR_CONST, VARFLAG_FREADONLY = 2, 1


def type_name(tinfo, tdesc) -> str:
    vt = tdesc.vt
    if vt == VT_PTR:
        return type_name(tinfo, tdesc._.lptdesc[0]) + "*"
    if vt == VT_SAFEARRAY:
        return "SAFEARRAY(%s)" % type_name(tinfo, tdesc._.lptdesc[0])
    if vt == VT_CARRAY:
        return "%s[]" % type_name(tinfo, tdesc._.lpadesc[0].tdescElem)
    if vt == VT_USERDEFINED:
        return tinfo.GetRefTypeInfo(tdesc._.hreftype).GetDocumentation(-1)[0]
    return VT_NAMES.get(vt, "vt%d" % vt)


REG_VIEWS = (0, winreg.KEY_WOW64_32KEY, winreg.KEY_WOW64_64KEY)


def read_reg_default(subkey: str) -> str:
    """ Read a default value from HKCR, trying both 32- and 64-bit views. """
    for view in REG_VIEWS:
        try:
            with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, subkey, 0,
                                winreg.KEY_READ | view) as key:
                return winreg.QueryValue(key, None)
        except OSError:
            continue
    raise OSError("Registry key not found: HKCR\\%s" % subkey)


def server_path(clsid: str) -> str:
    """ Path of the COM server binary, without quotes and command-line args. """
    for server in ("InprocServer32", "LocalServer32"):
        try:
            value = os.path.expandvars(read_reg_default(r"CLSID\%s\%s" % (clsid, server)))
        except OSError:
            continue
        value = value.strip()
        if value.startswith('"'):
            return value[1:].split('"', 1)[0]
        if os.path.exists(value):
            return value
        lower = value.lower()
        for ext in (".exe", ".dll", ".ocx", ".tlb"):
            idx = lower.find(ext)
            if idx != -1:
                return value[:idx + len(ext)]
    raise OSError("No server path registered for %s" % clsid)


def load_typelib(prog_id: str):
    """ ProgID -> CLSID -> registered type library, else the typelib
    embedded in the server DLL/EXE. """
    clsid = str(GUID.from_progid(prog_id))
    try:
        return load_registered_typelib(clsid)
    except Exception as e:
        path = server_path(clsid)
        print("no registered typelib (%s), loading %s..." % (e, path), end="")
        return ti.LoadTypeLibEx(path)


def load_registered_typelib(clsid: str):
    """ Highest registered version of the typelib referenced by the CLSID. """
    libid = read_reg_default(r"CLSID\%s\TypeLib" % clsid)

    versions = []
    with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, r"TypeLib\%s" % libid) as key:
        for i in range(winreg.QueryInfoKey(key)[0]):
            try:
                major, minor = winreg.EnumKey(key, i).split(".")
                versions.append((int(major, 16), int(minor, 16)))
            except ValueError:
                continue
    if not versions:
        raise RuntimeError("No registered versions for typelib %s" % libid)

    major, minor = max(versions)
    return ti.LoadRegTypeLib(GUID(libid), major, minor)


def parse_enum(tinfo, attr) -> dict:
    values = {}
    for j in range(attr.cVars):
        vd = tinfo.GetVarDesc(j)
        if vd.varkind == VAR_CONST:
            values[tinfo.GetNames(vd.memid)[0]] = vd._.lpvarValue[0].value
    return values


def parse_record(tinfo, attr) -> list:
    return ["%s: %s" % (tinfo.GetNames(vd.memid)[0], type_name(tinfo, vd.elemdescVar.tdesc))
            for vd in (tinfo.GetVarDesc(j) for j in range(attr.cVars))]


def parse_interface(tinfo, attr) -> list:
    members = []
    seen = set()

    # pure dispinterfaces may expose properties as variables
    for j in range(attr.cVars):
        vd = tinfo.GetVarDesc(j)
        name = tinfo.GetNames(vd.memid)[0]
        access = "get" if vd.wVarFlags & VARFLAG_FREADONLY else "get/put"
        members.append("%-32s %-7s -> %s" % (name, access, type_name(tinfo, vd.elemdescVar.tdesc)))

    for j in range(attr.cFuncs):
        fd = tinfo.GetFuncDesc(j)
        names = tinfo.GetNames(fd.memid, fd.cParams + 1)
        name = names[0]
        kind = INVKIND_NAMES.get(fd.invkind, str(fd.invkind))
        if name in EXCLUDED_METHODS or (name, kind) in seen:
            continue
        seen.add((name, kind))

        ret = type_name(tinfo, fd.elemdescFunc.tdesc)
        params = []
        for k in range(fd.cParams):
            elem = fd.lprgelemdescParam[k]
            flags = elem._.paramdesc.wParamFlags
            ptype = type_name(tinfo, elem.tdesc)
            if flags & PARAMFLAG_FRETVAL:
                ret = ptype[:-1] if ptype.endswith("*") else ptype
                continue
            pname = names[k + 1] if k + 1 < len(names) else "value"
            if flags & PARAMFLAG_FOUT:
                prefix = "[in, out] " if flags & PARAMFLAG_FIN else "[out] "
            else:
                prefix = ""
            suffix = "=opt" if flags & PARAMFLAG_FOPT else ""
            params.append("%s%s %s%s" % (prefix, ptype, pname, suffix))

        members.append("%-32s %-7s (%s) -> %s" % (name, kind, ", ".join(params), ret))

    return members


def list_typelib_details(prog_id: str):
    """ Parse COM enumerations, structs and interface members. """
    try:
        typelib = load_typelib(prog_id)
        print("OK")
    except Exception as e:
        print("FAIL: %s" % e)
        return None, None, None, None

    lib_attr = typelib.GetLibAttr()
    typelib_version = "%d.%d" % (lib_attr.wMajorVerNum, lib_attr.wMinorVerNum)

    enums, records, interfaces = {}, {}, {}
    for i in range(typelib.GetTypeInfoCount()):
        tinfo = typelib.GetTypeInfo(i)
        attr = tinfo.GetTypeAttr()
        name = tinfo.GetDocumentation(-1)[0]

        if attr.typekind == ti.TKIND_ENUM:
            enums[name] = parse_enum(tinfo, attr)
        elif attr.typekind == ti.TKIND_RECORD:
            records[name] = parse_record(tinfo, attr)
        elif attr.typekind in (ti.TKIND_INTERFACE, ti.TKIND_DISPATCH):
            interfaces[name] = parse_interface(tinfo, attr)

    return enums, records, interfaces, typelib_version


def create_output():
    """ Save output into txt. """
    for prog_id in [
        SCRIPTING_STD,
        SCRIPTING_TECNAI,
        SCRIPTING_ADV,
        SCRIPTING_LOWDOSE,
        SCRIPTING_TIA,
        SCRIPTING_TECNAI_CCD2,
        SCRIPTING_TECNAI_CCD,
        FEG_REGISTERS,
        CALGETTER
    ]:
        print("Querying %s..." % prog_id, end="")
        enums, records, interfaces, version = list_typelib_details(prog_id)
        if enums is not None:
            with open("%s_version%s.txt" % (prog_id, version), "w") as f:
                f.write("========== Enumerations =========\n")
                for enum, values in enums.items():
                    f.write("- %s\n" % enum)
                    for name, value in values.items():
                        f.write("\t%s = %s\n" % (name, value))

                f.write("\n========== Structs ==============\n")
                for record, fields in records.items():
                    f.write("- %s\n" % record)
                    for field in fields:
                        f.write("\t%s\n" % field)

                f.write("\n========== Interfaces ===========\n")
                for interface, members in interfaces.items():
                    f.write("- %s\n" % interface)
                    for member in members:
                        f.write("\t%s\n" % member)


if __name__ == '__main__':
    create_output()
