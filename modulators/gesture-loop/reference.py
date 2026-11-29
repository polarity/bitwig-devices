"""Pure-Python behavioral reference for the Gesture Loop modulator."""

from __future__ import annotations

from dataclasses import dataclass, field
import math


@dataclass
class GestureLoopReference:
    sample_rate: int
    buffer_hz: int = 250
    max_seconds: float = 60.0
    motion_epsilon: float = 0.0001
    trim_tail_seconds: float = 0.010
    buffer: list[float] = field(default_factory=list)
    point_count: int = 0
    record_frames: int = 0
    loop_frames: int = 0
    play_frame: int = 0
    capture_accumulator: float = 0.0
    arm_value: float = 0.0
    motion_value: float = 0.0
    last_motion_point_count: int = 0
    last_motion_frame: int = 0
    is_armed: bool = False
    is_recording: bool = False
    is_playing: bool = False

    @property
    def max_samples(self) -> int:
        return int(self.buffer_hz * self.max_seconds)

    @property
    def recording_indicator(self) -> float:
        return 1.0 if self.is_armed or self.is_recording else 0.0

    def click_record(self, control: float) -> None:
        if self.is_armed:
            self.clear()
            return

        if self.is_recording:
            self._finish_recording()
            return

        self.buffer.clear()
        self.point_count = 0
        self.record_frames = 0
        self.loop_frames = 0
        self.play_frame = 0
        self.capture_accumulator = 0.0
        self.arm_value = float(control)
        self.motion_value = float(control)
        self.last_motion_point_count = 0
        self.last_motion_frame = 0
        self.is_armed = True
        self.is_recording = False
        self.is_playing = False

    def clear(self) -> None:
        self.buffer.clear()
        self.point_count = 0
        self.record_frames = 0
        self.loop_frames = 0
        self.play_frame = 0
        self.capture_accumulator = 0.0
        self.last_motion_point_count = 0
        self.last_motion_frame = 0
        self.is_armed = False
        self.is_recording = False
        self.is_playing = False

    def process(self, control: float) -> float:
        control = float(control)
        if self.is_armed:
            if abs(control - self.arm_value) >= self.motion_epsilon:
                self.buffer = [self.arm_value, control]
                self.point_count = 2
                self.record_frames = 1
                self.last_motion_frame = 1
                self.last_motion_point_count = 2
                self.motion_value = control
                self.capture_accumulator = 0.0
                self.is_armed = False
                self.is_recording = True
            return control

        if self.is_recording:
            output = control
            self.record_frames += 1
            self.capture_accumulator += self.buffer_hz
            if self.capture_accumulator >= self.sample_rate:
                self.capture_accumulator -= self.sample_rate
                if self.point_count < self.max_samples:
                    self.buffer.append(control)
                    self.point_count += 1
                    if abs(control - self.motion_value) >= self.motion_epsilon:
                        self.motion_value = control
                        self.last_motion_point_count = self.point_count
                        self.last_motion_frame = self.record_frames
            if self.record_frames >= int(self.max_seconds * self.sample_rate):
                self._finish_recording()
            return output

        if not self.is_playing:
            return control

        if self.point_count <= 1 or self.loop_frames <= 1:
            output = self.buffer[0]
        else:
            output = self._read_position(
                self.play_frame * (self.point_count - 1) / (self.loop_frames - 1)
            )
            crossfade_frames = min(0.010 * self.sample_rate, self.loop_frames * 0.5)
            crossfade_start = self.loop_frames - crossfade_frames
            if crossfade_frames > 0 and self.play_frame >= crossfade_start:
                offset = self.play_frame - crossfade_start
                start_value = self._read_position(
                    offset * (self.point_count - 1) / (self.loop_frames - 1)
                )
                mix = offset / crossfade_frames
                output += (start_value - output) * mix

        self.play_frame += 1
        if self.play_frame >= self.loop_frames:
            self.play_frame = 0
        return output

    def _finish_recording(self) -> None:
        tail_frames = int(self.trim_tail_seconds * self.sample_rate)
        self.loop_frames = min(
            self.record_frames, max(self.last_motion_frame + tail_frames, 1)
        )
        tail_points = math.ceil(self.trim_tail_seconds * self.buffer_hz)
        self.point_count = min(
            self.point_count, self.last_motion_point_count + tail_points
        )
        del self.buffer[self.point_count :]
        self.play_frame = 0
        self.is_armed = False
        self.is_recording = False
        self.is_playing = self.point_count > 0

    def _read_position(self, position: float) -> float:
        index0 = min(int(position), self.point_count - 1)
        index1 = min(index0 + 1, self.point_count - 1)
        fraction = position - index0
        return self.buffer[index0] + (self.buffer[index1] - self.buffer[index0]) * fraction
