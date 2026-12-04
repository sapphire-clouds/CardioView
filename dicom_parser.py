import pydicom
from pydicom import dcmread
from pydicom.errors import InvalidDicomError
from pydicom.uid import UID
from pydicom.multival import MultiValue

DICOM_MAGIC = b"DICM"
DICOM_MAGIC_OFFSET = 128

# ─── VALUE SERIALIZATION ──────────────────────────────────────────────────────

def uid_name(uid_str):
    try:
        name = UID(uid_str).name
        if name and name != uid_str:
            return name
    except Exception:
        pass
    return None


def safe_str(val):
    if val is None:
        return ""
    if isinstance(val, bytes):
        try:
            return val.decode("latin-1").strip("\x00").strip()
        except Exception:
            return val.hex()
    if isinstance(val, (MultiValue, list, tuple)):
        return " \\ ".join(safe_str(v) for v in val)
    if isinstance(val, pydicom.valuerep.PersonName):
        return str(val).replace("^", " ").strip()
    if isinstance(val, pydicom.uid.UID):
        s = str(val)
        name = uid_name(s)
        return f"{s}  [{name}]" if name else s
    try:
        return str(val).strip("\x00").strip()
    except Exception:
        return repr(val)


def serialize_element(elem, depth=0):
    MAX_DEPTH = 12
    result = {
        "tag":      str(elem.tag),
        "keyword":  elem.keyword or "",
        "name":     elem.name or str(elem.tag),
        "vr":       elem.VR,
        "value":    "",
        "children": []
    }
    try:
        vr = elem.VR

        if elem.tag == (0x7FE0, 0x0010):
            try:
                result["value"] = f"[Pixel Data — {len(elem.value):,} bytes]"
            except Exception:
                result["value"] = "[Pixel Data]"
            return result

        if vr in ("OB", "OW", "OD", "OF", "OL", "OV", "UN", "OB or OW"):
            try:
                result["value"] = f"[Binary — {len(elem.value):,} bytes]"
            except Exception:
                result["value"] = "[Binary data]"
            return result

        if vr == "SQ":
            seq = elem.value
            result["value"] = f"{len(seq)} item(s)"
            if depth < MAX_DEPTH:
                for i, item in enumerate(seq):
                    item_node = {
                        "tag":      f"Item {i + 1}",
                        "keyword":  "",
                        "name":     f"Item {i + 1}",
                        "vr":       "ITEM",
                        "value":    "",
                        "children": []
                    }
                    for child in item:
                        item_node["children"].append(serialize_element(child, depth + 1))
                    result["children"].append(item_node)
            return result

        if vr == "AT":
            val = elem.value
            if isinstance(val, MultiValue):
                result["value"] = ", ".join(str(v) for v in val)
            else:
                result["value"] = str(val)
            return result

        result["value"] = safe_str(elem.value)

    except Exception as e:
        result["value"] = f"[Error: {e}]"

    return result


# ─── GROUP CLASSIFICATION ─────────────────────────────────────────────────────

GROUP_KEYWORD_MAP = {
    "Patient": [
        "PatientName","PatientID","PatientBirthDate","PatientSex","PatientAge",
        "PatientWeight","PatientSize","PatientAddress","PatientComments",
        "EthnicGroup","Occupation","SmokingStatus","PregnancyStatus",
        "LastMenstrualDate","PatientState","OtherPatientIDs","OtherPatientNames",
        "OtherPatientIDsSequence","ResponsiblePerson","ResponsibleOrganization",
        "MilitaryRank","BranchOfService","MedicalRecordLocator","IssuerOfPatientID",
    ],
    "Study": [
        "StudyInstanceUID","StudyDate","StudyTime","StudyDescription","StudyID",
        "AccessionNumber","ReferringPhysicianName","ConsultingPhysicianName",
        "StudyStatusID","StudyPriorityID","StudyComments","ReasonForStudy",
        "RequestedProcedureDescription","RequestingPhysician","ReasonForTheRequestedProcedure",
        "RequestedProcedureID","PlacerOrderNumberImagingServiceRequest",
        "FillerOrderNumberImagingServiceRequest",
    ],
    "Series": [
        "SeriesInstanceUID","SeriesDate","SeriesTime","SeriesDescription","SeriesNumber",
        "Modality","BodyPartExamined","PatientPosition","ProtocolName","OperatorsName",
        "PerformingPhysicianName","PerformedProcedureStepDescription","Laterality",
        "SmallestImagePixelValue","LargestImagePixelValue","AnatomicRegionSequence",
        "RequestAttributesSequence","PerformedProcedureStepID",
    ],
    "Equipment": [
        "InstitutionName","InstitutionAddress","InstitutionalDepartmentName",
        "Manufacturer","ManufacturerModelName","DeviceSerialNumber","SoftwareVersions",
        "StationName","DetectorID","PlateID","CassetteID","GantryID",
        "InstitutionCodeSequence","DeviceUID","EntityLabelingType",
    ],
    "Image": [
        "Rows","Columns","NumberOfFrames","SamplesPerPixel","PlanarConfiguration",
        "PhotometricInterpretation","BitsAllocated","BitsStored","HighBit",
        "PixelRepresentation","PixelSpacing","ImagerPixelSpacing","NominalScannedPixelSpacing",
        "SliceThickness","SliceLocation","SpacingBetweenSlices",
        "ImageOrientationPatient","ImagePositionPatient","FrameOfReferenceUID",
        "PositionReferenceIndicator","PixelAspectRatio","LossyImageCompression",
        "LossyImageCompressionRatio","LossyImageCompressionMethod",
        "RecommendedDisplayFrameRate","FrameIncrementPointer","PixelDataProviderURL",
    ],
    "LUT & Windowing": [
        "RescaleIntercept","RescaleSlope","RescaleType","WindowCenter","WindowWidth",
        "WindowCenterWidthExplanation","VOILUTFunction","VOILUTSequence",
        "ModalityLUTSequence","PresentationLUTShape","PresentationLUTSequence",
        "PixelIntensityRelationship","PixelIntensityRelationshipSign",
        "RedPaletteColorLookupTableDescriptor","GreenPaletteColorLookupTableDescriptor",
        "BluePaletteColorLookupTableDescriptor","LargestMonochromePixelValue",
        "SmallestMonochromePixelValue",
    ],
    "Acquisition": [
        "AcquisitionDate","AcquisitionTime","AcquisitionNumber","AcquisitionDuration",
        "AcquisitionMatrix","ContentDate","ContentTime","InstanceCreationDate",
        "InstanceCreationTime","InstanceCreatorUID","ImageType","InstanceNumber",
        "TemporalPositionIdentifier","NumberOfTemporalPositions","TemporalResolution",
        "TriggerTime","FrameReferenceTime","FrameTime","FrameTimeVector",
        "ActualFrameDuration","FrameDelay","NumberOfAverages","ImagingFrequency",
        "ImagedNucleus","EchoTime","EchoNumbers","MagneticFieldStrength",
        "NumberOfPhaseEncodingSteps","PercentSampling","PercentPhaseFieldOfView",
        "PixelBandwidth","FlipAngle","VariableFlipAngleFlag","SAR","dBdt",
        "TriggerSourceOrType","TriggerDelayTime",
    ],
    "Cardiac": [
        "HeartRate","NominalInterval","LowRRValue","HighRRValue",
        "IntervalsAcquired","IntervalsRejected","PVCRejection","SkipBeats",
        "HeartRateVariability","CardiacCycleLength","TriggerWindow",
        "NominalCardiacTriggerDelayTime","ActualCardiacTriggerDelayTime",
        "NominalCardiacTriggerTimePriorToRPeak","ActualCardiacTriggerTimePriorToRPeak",
        "RRIntervalTimeNominal","CardiovascularAngiographicSequence",
    ],
    "Contrast": [
        "ContrastBolusAgent","ContrastBolusAgentSequence","ContrastBolusStartTime",
        "ContrastBolusStopTime","ContrastBolusVolume","ContrastBolusTotalDose",
        "ContrastBolusIngredient","ContrastBolusIngredientConcentration",
        "ContrastBolusRoute","ContrastBolusFlowRate","ContrastBolusFlowDuration",
        "ContrastBolusAdministrationRouteSequence",
    ],
    "CT": [
        "KVP","XRayTubeCurrent","Exposure","ExposureTime","FocalSpots",
        "ConvolutionKernel","ReconstructionDiameter","DistanceSourceToDetector",
        "DistanceSourceToPatient","GantryDetectorTilt","TableHeight",
        "RotationDirection","ExposureModulationType","EstimatedDoseSaving",
        "CTDIvol","SingleCollimationWidth","TotalCollimationWidth",
        "TableFeedPerRotation","SpiralPitchFactor","DataCollectionDiameter",
        "FilterType","GeneratorPower","ExposureInuAs",
        "TableSpeed","RevolutionTime","CTDIPhantomTypeCodeSequence",
    ],
    "MR": [
        "ScanningSequence","SequenceVariant","ScanOptions","MRAcquisitionType",
        "SequenceName","RepetitionTime","InversionTime","ReceiveCoilName",
        "TransmitCoilName","InPlanePhaseEncodingDirection","EchoTrainLength",
        "ParallelReductionFactorInPlane","AcquisitionContrast","EffectiveEchoTime",
        "ParallelAcquisitionTechnique","PartialFourierDirection",
        "DiffusionBValue","DiffusionGradientOrientation","VelocityEncodingDirection",
    ],
    "NM / PET": [
        "RadiopharmaceuticalInformationSequence","Radiopharmaceutical",
        "RadionuclideCodeSequence","RadiopharmaceuticalStartTime",
        "RadiopharmaceuticalStopTime","RadionuclideTotalDose","RadiopharmaceuticalVolume",
        "RadiopharmaceuticalRoute","RadiopharmaceuticalCodeSequence",
        "EstimatedRadiographicMagnificationFactor","GateInformationSequence",
        "EnergyWindowInformationSequence","DetectorInformationSequence",
        "RotationInformationSequence","NumberOfSlices","SliceVector",
        "AngularStep","ZoomFactor","ScanArc","ActualFrameDuration",
    ],
    "SOP / Meta": [],
    "Other": [],
}

_KW_TO_GROUP = {}
for _g, _kws in GROUP_KEYWORD_MAP.items():
    for _kw in _kws:
        _KW_TO_GROUP[_kw] = _g

GROUP_ORDER = [
    "Patient","Study","Series","Equipment","Image","LUT & Windowing",
    "Acquisition","Cardiac","Contrast","CT","MR","NM / PET","SOP / Meta","Other"
]


def classify(elem):
    if elem.keyword in _KW_TO_GROUP:
        return _KW_TO_GROUP[elem.keyword]
    g = elem.tag.group
    if g == 0x0002: return "SOP / Meta"
    if g == 0x0008: return "Study"
    if g == 0x0010: return "Patient"
    if g == 0x0018: return "Acquisition"
    if g == 0x0020: return "Image"
    if g == 0x0028: return "LUT & Windowing"
    if g in (0x0032, 0x0040): return "Study"
    if g == 0x0054: return "NM / PET"
    return "Other"


def parse_dataset(ds):
    groups = {g: [] for g in GROUP_ORDER}

    for elem in ds:
        try:
            serialized = serialize_element(elem)
            grp = classify(elem)
            groups[grp].append(serialized)
        except Exception as e:
            groups["Other"].append({
                "tag": str(elem.tag),
                "keyword": getattr(elem, "keyword", ""),
                "name": getattr(elem, "name", str(elem.tag)),
                "vr": getattr(elem, "VR", "??"),
                "value": f"[Error: {e}]",
                "children": []
            })

    result = {}
    for g in GROUP_ORDER:
        if groups[g]:
            result[g] = groups[g]

    total = sum(len(v) for v in result.values())
    return result, total


# ─── SUMMARY ─────────────────────────────────────────────────────────────────

def ga(ds, *kws):
    for kw in kws:
        try:
            v = getattr(ds, kw, None)
            if v is not None:
                s = safe_str(v)
                if s:
                    return s
        except Exception:
            pass
    return "—"


def fmt_date(d):
    d = d.strip()
    if len(d) == 8 and d.isdigit():
        return f"{d[:4]}-{d[4:6]}-{d[6:]}"
    return d


def get_window_presets(ds):
    """Extract all window center/width pairs and their explanations."""
    presets = []
    try:
        wc_raw = getattr(ds, "WindowCenter", None)
        ww_raw = getattr(ds, "WindowWidth", None)
        exp_raw = getattr(ds, "WindowCenterWidthExplanation", None)

        if wc_raw is None or ww_raw is None:
            return presets

        wcs = list(wc_raw) if isinstance(wc_raw, (MultiValue, list)) else [wc_raw]
        wws = list(ww_raw) if isinstance(ww_raw, (MultiValue, list)) else [ww_raw]
        exps = list(exp_raw) if isinstance(exp_raw, (MultiValue, list)) else ([exp_raw] if exp_raw else [])

        for i, (wc, ww) in enumerate(zip(wcs, wws)):
            label = str(exps[i]).strip() if i < len(exps) else f"Preset {i+1}"
            if not label or label == "—":
                label = f"Preset {i+1}"
            presets.append({
                "label": label,
                "wc": float(wc),
                "ww": float(ww),
            })
    except Exception:
        pass
    return presets


def build_summary(ds):
    bd = ga(ds, "PatientBirthDate")
    sd = ga(ds, "StudyDate")
    return {
        "patientName":  ga(ds, "PatientName"),
        "patientID":    ga(ds, "PatientID"),
        "patientDOB":   fmt_date(bd) if bd != "—" else "—",
        "patientSex":   ga(ds, "PatientSex"),
        "patientAge":   ga(ds, "PatientAge"),
        "modality":     ga(ds, "Modality"),
        "studyDate":    fmt_date(sd) if sd != "—" else "—",
        "studyDesc":    ga(ds, "StudyDescription"),
        "seriesDesc":   ga(ds, "SeriesDescription"),
        "institution":  ga(ds, "InstitutionName"),
        "rows":         ga(ds, "Rows"),
        "columns":      ga(ds, "Columns"),
        "frames":       ga(ds, "NumberOfFrames"),
        "sliceThick":   ga(ds, "SliceThickness"),
        "bodyPart":     ga(ds, "BodyPartExamined"),
        "manufacturer": ga(ds, "Manufacturer"),
        "model":        ga(ds, "ManufacturerModelName"),
        "heartRate":    ga(ds, "HeartRate"),
        "kvp":          ga(ds, "KVP"),
        "wc":           ga(ds, "WindowCenter"),
        "ww":           ga(ds, "WindowWidth"),
        "transferSyntax": ga(ds, "TransferSyntaxUID"),
        "windowPresets":  get_window_presets(ds),
    }


def has_dicom_magic(path):
    """True if the file has the standard 128-byte preamble plus 'DICM'."""
    with open(path, "rb") as fh:
        fh.seek(DICOM_MAGIC_OFFSET)
        return fh.read(4) == DICOM_MAGIC


def load_dicom(path):
    """
    Read a DICOM file with force=False.

    Most DICOM files start with 128 preamble bytes and the ASCII letters DICM
    at offset 128. Some older/valid files omit that preamble; those are kept
    only if a strict dcmread still accepts them.
    """
    try:
        magic = has_dicom_magic(path)
    except OSError as exc:
        raise InvalidDicomError("Cannot read file") from exc

    try:
        return dcmread(path, force=False)
    except Exception:
        if not magic:
            raise InvalidDicomError("Not a valid DICOM file")
        raise
