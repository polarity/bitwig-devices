"""Original Nitro AST build for Gesture Loop.

The readable ``gesture_loop.nitro`` file mirrors this structure for review, but
the reproducible binary build is authored through ``bitwig_nitro.nitro_builder``.
"""

from __future__ import annotations

from bitwig_nitro import nitro_builder as nb


def _var(type_node, name: str, initial, *, const: bool = False):
    specifiers = [nb.const_specifier()] if const else []
    return nb.variable_declaration(specifiers, type_node, name, initial)


def _id(name: str):
    return nb.id_(name)


def _int(value: int):
    return nb.int_lit(value)


def _float(value: float):
    return nb.float_lit(value)


def _bool(value: bool):
    return nb.bool_lit(value)


def _array(name: str, index):
    return nb.array_access_expression(_id(name), index)


def _assign(target, value):
    if isinstance(target, str):
        target = _id(target)
    return nb.assign_statement(target, value, False)


def _inc(name: str):
    # Standalone post-increment expressions crash Bitwig 6.1's audio-process
    # JIT. Emit the equivalent assignment form instead.
    return _assign(name, nb.add_expression(_id(name), _int(1)))


def _if(condition, then_statements, else_statements=None):
    if else_statements is None:
        otherwise = None
    elif isinstance(else_statements, list):
        otherwise = nb.block(else_statements)
    else:
        otherwise = else_statements
    return nb.if_statement(condition, nb.block(then_statements), otherwise)


def _cast(value, target_type):
    return nb.cast_expression(value, target_type, False)


def _f32(value):
    return _cast(value, nb.f32())


def _i32(value):
    return _cast(value, nb.i32())


def _samplerate():
    return nb.member_access_expression(_id("EC"), "samplerate")


def _sub_one(name: str):
    return nb.sub_expression(_id(name), _int(1))


def _record_event_body():
    return [_assign("record_requested", _bool(True))]


def _absolute_motion_delta(reference):
    return [
        _assign("motion_delta", nb.sub_expression(_id("control"), reference)),
        _if(
            nb.l_t_expression(_id("motion_delta"), _int(0)),
            [
                _assign(
                    "motion_delta",
                    nb.sub_expression(_int(0), _id("motion_delta")),
                )
            ],
        ),
    ]


def _finish_recording_body():
    return [
        _assign(
            "tail_frames",
            _i32(nb.mul_expression(_id("TRIM_TAIL_SECONDS"), _f32(_samplerate()))),
        ),
        _assign(
            "loop_frames",
            nb.add_expression(_id("last_motion_frame"), _id("tail_frames")),
        ),
        _if(
            nb.g_t_expression(_id("loop_frames"), _id("record_frames")),
            [_assign("loop_frames", _id("record_frames"))],
        ),
        _if(
            nb.l_t_expression(_id("loop_frames"), _int(1)),
            [_assign("loop_frames", _int(1))],
        ),
        _assign(
            "trim_point_count",
            nb.add_expression(_id("last_motion_point_count"), _id("TRIM_TAIL_POINTS")),
        ),
        _if(
            nb.g_t_expression(_id("trim_point_count"), _id("point_count")),
            [_assign("trim_point_count", _id("point_count"))],
        ),
        _assign("point_count", _id("trim_point_count")),
        _assign("play_frame", _int(0)),
        _assign("is_armed", _bool(False)),
        _assign("is_recording", _bool(False)),
        _assign("is_playing", nb.g_t_expression(_id("point_count"), _int(0))),
    ]


def _reset_capture_body():
    return [
        _assign("point_count", _int(0)),
        _assign("record_frames", _int(0)),
        _assign("loop_frames", _int(0)),
        _assign("play_frame", _int(0)),
        _assign("last_motion_point_count", _int(0)),
        _assign("last_motion_frame", _int(0)),
        _assign("capture_accumulator", _int(0)),
        _assign("is_armed", _bool(False)),
        _assign("is_recording", _bool(False)),
        _assign("is_playing", _bool(False)),
    ]


def _record_command_body():
    start_armed = [
        _assign("point_count", _int(0)),
        _assign("record_frames", _int(0)),
        _assign("loop_frames", _int(0)),
        _assign("play_frame", _int(0)),
        _assign("last_motion_point_count", _int(0)),
        _assign("last_motion_frame", _int(0)),
        _assign("capture_accumulator", _int(0)),
        _assign("arm_value", _id("control")),
        _assign("motion_value", _id("control")),
        _assign("is_armed", _bool(True)),
        _assign("is_recording", _bool(False)),
        _assign("is_playing", _bool(False)),
    ]
    return [
        _if(
            _id("is_armed"),
            _reset_capture_body(),
            _if(_id("is_recording"), _finish_recording_body(), start_armed),
        )
    ]


def _clear_event_body():
    return [_assign("clear_requested", _bool(True))]


def _command_process_body():
    clear_state = _reset_capture_body() + [
        _assign("record_requested", _bool(False)),
        _assign("clear_requested", _bool(False)),
    ]
    record_state = _record_command_body() + [_assign("record_requested", _bool(False))]
    return [
        _if(
            _id("clear_requested"),
            clear_state,
            _if(_id("record_requested"), record_state),
        )
    ]


def _armed_process_body():
    begin_recording = [
        _assign(_array("buffer", _int(0)), _id("arm_value")),
        _assign(_array("buffer", _int(1)), _id("control")),
        _assign("point_count", _int(2)),
        _assign("record_frames", _int(1)),
        _assign("last_motion_point_count", _int(2)),
        _assign("last_motion_frame", _int(1)),
        _assign("capture_accumulator", _int(0)),
        _assign("motion_value", _id("control")),
        _assign("is_armed", _bool(False)),
        _assign("is_recording", _bool(True)),
    ]
    return [
        _assign("out", _id("control")),
        *_absolute_motion_delta(_id("arm_value")),
        _if(
            nb.g_eq_expression(_id("motion_delta"), _id("MOTION_EPSILON")),
            begin_recording,
        ),
    ]


def _recording_process_body():
    capture_sample = [
        _assign(_array("buffer", _id("point_count")), _id("control")),
        _inc("point_count"),
        *_absolute_motion_delta(_id("motion_value")),
        _if(
            nb.g_eq_expression(_id("motion_delta"), _id("MOTION_EPSILON")),
            [
                _assign("motion_value", _id("control")),
                _assign("last_motion_point_count", _id("point_count")),
                _assign("last_motion_frame", _id("record_frames")),
            ],
        ),
    ]
    capture_tick = _if(
        nb.g_eq_expression(_id("capture_accumulator"), _f32(_samplerate())),
        [
            _assign(
                "capture_accumulator",
                nb.sub_expression(_id("capture_accumulator"), _f32(_samplerate())),
            ),
            _if(
                nb.l_t_expression(_id("point_count"), _id("MAX_SAMPLES")),
                capture_sample,
            ),
        ],
    )
    maximum_reached = _if(
        nb.g_eq_expression(
            _f32(_id("record_frames")),
            nb.mul_expression(_id("MAX_SECONDS"), _f32(_samplerate())),
        ),
        _finish_recording_body(),
    )
    return [
        _assign("out", _id("control")),
        _inc("record_frames"),
        _assign(
            "capture_accumulator",
            nb.add_expression(_id("capture_accumulator"), _f32(_id("BUFFER_HZ"))),
        ),
        capture_tick,
        maximum_reached,
    ]


def _playback_process_body():
    constant_loop = [_assign("out", _array("buffer", _int(0)))]

    calculate_position = _assign(
        "position",
        nb.div_expression(
            nb.mul_expression(_f32(_id("play_frame")), _f32(_sub_one("point_count"))),
            _f32(_sub_one("loop_frames")),
        ),
    )
    calculate_value = [
        calculate_position,
        _assign("index0", _i32(_id("position"))),
        _if(
            nb.g_eq_expression(_id("index0"), _id("point_count")),
            [_assign("index0", _sub_one("point_count"))],
        ),
        _assign("index1", nb.add_expression(_id("index0"), _int(1))),
        _if(
            nb.g_eq_expression(_id("index1"), _id("point_count")),
            [_assign("index1", _sub_one("point_count"))],
        ),
        _assign("fraction", nb.sub_expression(_id("position"), _f32(_id("index0")))),
        _assign(
            "value",
            nb.add_expression(
                _array("buffer", _id("index0")),
                nb.mul_expression(
                    nb.sub_expression(
                        _array("buffer", _id("index1")),
                        _array("buffer", _id("index0")),
                    ),
                    _id("fraction"),
                ),
            ),
        ),
        _assign(
            "crossfade_frames",
            nb.call_expression(
                _id("fmin"),
                [
                    nb.mul_expression(_float(0.010), _f32(_samplerate())),
                    nb.mul_expression(_f32(_id("loop_frames")), _float(0.5)),
                ],
            ),
        ),
    ]

    crossfade_condition = nb.and_and_expression(
        nb.g_t_expression(_id("crossfade_frames"), _int(0)),
        nb.g_eq_expression(
            _f32(_id("play_frame")),
            nb.sub_expression(_f32(_id("loop_frames")), _id("crossfade_frames")),
        ),
    )
    crossfade = _if(
        crossfade_condition,
        [
            _assign(
                "crossfade_offset",
                nb.sub_expression(
                    _f32(_id("play_frame")),
                    nb.sub_expression(_f32(_id("loop_frames")), _id("crossfade_frames")),
                ),
            ),
            _assign(
                "start_position",
                nb.div_expression(
                    nb.mul_expression(
                        _id("crossfade_offset"), _f32(_sub_one("point_count"))
                    ),
                    _f32(_sub_one("loop_frames")),
                ),
            ),
            _assign("start_index0", _i32(_id("start_position"))),
            _assign("start_index1", nb.add_expression(_id("start_index0"), _int(1))),
            _if(
                nb.g_eq_expression(_id("start_index1"), _id("point_count")),
                [_assign("start_index1", _sub_one("point_count"))],
            ),
            _assign(
                "start_fraction",
                nb.sub_expression(_id("start_position"), _f32(_id("start_index0"))),
            ),
            _assign(
                "start_value",
                nb.add_expression(
                    _array("buffer", _id("start_index0")),
                    nb.mul_expression(
                        nb.sub_expression(
                            _array("buffer", _id("start_index1")),
                            _array("buffer", _id("start_index0")),
                        ),
                        _id("start_fraction"),
                    ),
                ),
            ),
            _assign(
                "crossfade_mix",
                nb.div_expression(_id("crossfade_offset"), _id("crossfade_frames")),
            ),
            _assign(
                "value",
                nb.add_expression(
                    _id("value"),
                    nb.mul_expression(
                        nb.sub_expression(_id("start_value"), _id("value")),
                        _id("crossfade_mix"),
                    ),
                ),
            ),
        ],
    )
    interpolated_loop = calculate_value + [crossfade, _assign("out", _id("value"))]
    render_loop = _if(
        nb.or_or_expression(
            nb.l_eq_expression(_id("point_count"), _int(1)),
            nb.l_eq_expression(_id("loop_frames"), _int(1)),
        ),
        constant_loop,
        interpolated_loop,
    )
    return [
        render_loop,
        _inc("play_frame"),
        _if(
            nb.g_eq_expression(_id("play_frame"), _id("loop_frames")),
            [_assign("play_frame", _int(0))],
        ),
    ]


def build_ast():
    declarations = [
        _var(nb.i32(), "BUFFER_HZ", _int(250), const=True),
        _var(nb.i32(), "MAX_SAMPLES", _int(15000), const=True),
        _var(nb.f32(), "MAX_SECONDS", _float(60.0), const=True),
        _var(nb.f32(), "MOTION_EPSILON", _float(0.0001), const=True),
        _var(nb.f32(), "TRIM_TAIL_SECONDS", _float(0.010), const=True),
        _var(nb.i32(), "TRIM_TAIL_POINTS", _int(3), const=True),
        _var(nb.i32(), "point_count", _int(0)),
        _var(nb.i32(), "record_frames", _int(0)),
        _var(nb.i32(), "loop_frames", _int(0)),
        _var(nb.i32(), "play_frame", _int(0)),
        _var(nb.i32(), "last_motion_point_count", _int(0)),
        _var(nb.i32(), "last_motion_frame", _int(0)),
        _var(nb.i32(), "trim_point_count", _int(0)),
        _var(nb.i32(), "tail_frames", _int(0)),
        _var(nb.f32(), "capture_accumulator", _int(0)),
        _var(nb.f32(), "arm_value", _int(0)),
        _var(nb.f32(), "motion_value", _int(0)),
        _var(nb.f32(), "motion_delta", _int(0)),
        _var(nb.bool_t(), "is_armed", _bool(False)),
        _var(nb.bool_t(), "is_recording", _bool(False)),
        _var(nb.bool_t(), "is_playing", _bool(False)),
        _var(nb.bool_t(), "record_requested", _bool(False)),
        _var(nb.bool_t(), "clear_requested", _bool(False)),
        _var(nb.f32(), "position", _int(0)),
        _var(nb.f32(), "fraction", _int(0)),
        _var(nb.f32(), "value", _int(0)),
        _var(nb.f32(), "crossfade_frames", _int(0)),
        _var(nb.f32(), "crossfade_offset", _int(0)),
        _var(nb.f32(), "start_position", _int(0)),
        _var(nb.f32(), "start_fraction", _int(0)),
        _var(nb.f32(), "start_value", _int(0)),
        _var(nb.f32(), "crossfade_mix", _int(0)),
        _var(nb.i32(), "index0", _int(0)),
        _var(nb.i32(), "index1", _int(0)),
        _var(nb.i32(), "start_index0", _int(0)),
        _var(nb.i32(), "start_index1", _int(0)),
        # Keep all mutable scalars before the large array. Bitwig 6.1's JIT
        # crashes when generated scalar stores require offsets beyond 32 KiB.
        _var(
            nb.array_type(nb.f32(), _id("MAX_SAMPLES")),
            "buffer",
            nb.zero_init_value_expression(),
        ),
        nb.port_declaration(
            nb.input_audio_port_type(nb.f32()), "control", None, "", None, None
        ),
        nb.port_declaration(
            nb.input_event_port_type(nb.void_t()),
            "record",
            None,
            "",
            nb.block(_record_event_body()),
            None,
        ),
        nb.port_declaration(
            nb.input_event_port_type(nb.void_t()),
            "clear",
            None,
            "",
            nb.block(_clear_event_body()),
            None,
        ),
        nb.port_declaration(nb.output_audio_port_type(nb.f32()), "out", None, "", None, None),
        nb.port_declaration(
            nb.output_audio_port_type(nb.f32()), "recording", None, "", None, None
        ),
    ]

    process = [
        *_command_process_body(),
        _assign(
            "recording",
            nb.conditional_expression(
                nb.or_or_expression(_id("is_armed"), _id("is_recording")),
                _float(1.0),
                _float(0.0),
            ),
        ),
        _if(
            _id("is_armed"),
            _armed_process_body(),
            _if(
                _id("is_recording"),
                _recording_process_body(),
                _if(
                    _id("is_playing"),
                    _playback_process_body(),
                    [_assign("out", _id("control"))],
                ),
            ),
        ),
    ]
    declarations.append(nb.process_block_declaration(nb.block(process)))
    return nb.nitro_file([nb.component_declaration("gesture_loop", declarations)])


def build_panel_ast():
    """Pack the scalar display state into the drawing's two uniform vectors.

    A drawing input reads four lanes. Wiring a one-channel output to it crashed
    the 6.1.3 audio engine, so this separate component widens both signals,
    as the hybrid devices do. `gesture_loop_panel.nitro` mirrors it.
    """
    def lanes():
        return nb.output_audio_port_type(nb.vector_type(nb.f32(), _int(4)))

    def packed(name: str):
        return nb.vector_value_expression([_id(name), _float(0.0), _float(0.0), _float(0.0)])

    declarations = [
        nb.port_declaration(nb.input_audio_port_type(nb.f32()), "recording", None, "", None, None),
        nb.port_declaration(nb.input_audio_port_type(nb.f32()), "level", None, "", None, None),
        nb.port_declaration(lanes(), "ui_state", None, "", None, None),
        nb.port_declaration(lanes(), "ui_level", None, "", None, None),
        nb.process_block_declaration(nb.block([
            _assign("ui_state", packed("recording")),
            _assign("ui_level", packed("level")),
        ])),
    ]
    return nb.nitro_file([nb.component_declaration("gesture_loop_panel", declarations)])


# Readable mirror of each AST. The modulator preflight compiles these sources
# with the exact-version compiler and requires byte-identical output.
SOURCES = {
    "gesture_loop.nitro": build_ast,
    "gesture_loop_panel.nitro": build_panel_ast,
}
