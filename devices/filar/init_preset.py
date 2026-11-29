"""Author FILAR's eight-voice init preset using the 6.1.3 preset structure."""
from devices.common.source_shell import obj, v


def document(project: dict, device_document: dict) -> dict:
    uuid = project["identity"]["uuid"]
    metadata = device_document["metadata"]
    atoms = device_document["body"]["fields"]["child_components#173"]["value"]
    # The device browser restores drawing state from the user default.
    drawings = (entry["Object"]["fields"] for entry in atoms if entry["Object"]["class_id"] == 5512)
    drawing_states = [obj(5516, "", {
        "identifier#697": v("String", drawing["preset_identifier#701"]["value"]),
        "#16331": v("String", drawing["#16316"]["value"]),
    }) for drawing in drawings]
    polyphony = obj(3476, "", {
        "identifier#697": v("String", "POLY"),
        "#10495": v("Byte", 8),
        "#10496": v("Byte", 1),
        "#10497": v("Bool", True),
        "#10498": v("Object", obj(133, "", {
            "identifier#697": v("String", "GLIDE_TIME"), "value#310": v("Double", 0.0),
        })),
        "#10499": v("Bool", False),
        "#10500": v("Bool", True),
        "#10501": v("Byte", 10),
        "#10502": v("Byte", 2),
        "#10503": v("Object", obj(764, "", {
            "identifier#697": v("String", "STACK_SPREAD"), "modulation_mappings#3616": v("ObjectList", []),
        })),
        "#16598": v("Byte", 0),
    })
    rolloff = obj(133, "", {
        "identifier#697": v("String", "ROLLOFF"), "value#310": v("Double", 0.5),
    })
    controls = obj(211, "", {
        "identifier#697": v("String", "CONTENTS"),
        "child_presets#524": v("ObjectList", [{"Object": child} for child in (polyphony, rolloff, *drawing_states)]),
        "fft_order#11182": v("Byte", 0),
        "analysis_fft_order#11183": v("Byte", 11),
        "analysis_fft_fall_speed#11184": v("Byte", 1),
    })
    device = obj(64, "", {
        "identifier#697": v("String", ""),
        "preset_name#4830": v("String", "FILAR Init"),
        "#154": v("String", project["name"]),
        "user_device_name#5465": v("String", ""),
        "#155": v("String", project["identity"]["creator"]),
        "device_category#156": v("String", "Synth"),
        "creator#158": v("String", project["identity"]["creator"]),
        "comment#159": v("String", ""),
        "preset_category#161": v("String", ""),
        "keywords#162": v("String", ""),
        "#163": v("Bool", True),
        "revision#13648": v("Byte", 1),
        "#157": v("Byte", 2),
        "#4990": v("Bool", True),
        "#6389": v("Object", obj(1887, "", {
            "identifier#697": v("String", "MODULATORS"), "auxiliary_devices#6726": v("ObjectList", []),
        })),
        "#6789": v("Object", obj(1917, "", {"#6782": v("ObjectList", [])})),
        "#7029": v("Object", obj(1969, "", {
            "#7026": v("String", ""), "#7027": v("Byte", 0),
            "#7028": v("Bool", False), "#14266": v("Byte", 255),
        })),
        "#14908": v("ObjectList", []),
        "#6093": v("NullObject"),
        "#6469": v("ObjectList", []),
        "#6796": v("Bool", True),
        "#6797": v("Bool", False),
        "#6825": v("Bool", True),
        "#3326": v("String", ""),
        "#153": v("Uuid", uuid),
        "#164": v("Object", controls),
    })
    fields = {key: metadata["fields"][key] for key in (
        "application_version_name", "branch", "comment", "creator", "device_category", "device_creator",
        "device_id", "device_name", "device_type", "revision_id", "revision_no", "tags",
    )}
    fields.update({
        "preset_category": v("String", ""),
        "referenced_device_ids": v("StringArray", [uuid]),
        "referenced_modulator_ids": v("StringArray", []),
        "referenced_module_ids": v("StringArray", []),
        "referenced_packaged_file_ids": v("StringArray", []),
        "type": v("String", "application/bitwig-preset"),
    })
    return {
        "header": {"format_version": 3, "serialization_format": 2, "document_version": 198,
                   "object_offset": 0, "resources_offset": 0, "flags": 0},
        "metadata": obj(4, "meta", fields),
        "body": obj(1377, "", {
            "#5155": v("Bool", False), "#5386": v("Bool", False),
            "#5153": v("Object", device), "#5154": v("ObjectList", []),
        }),
        "meta_nonce": "00" * 16,
        "body_nonce": "00" * 16,
    }
