# ***** BEGIN LICENSE BLOCK *****
#
# Copyright © 2005-2015, NIF File Format Library and Tools contributors.
# All rights reserved.
#
# Redistribution and use in source and binary forms, with or without
# modification, are permitted provided that the following conditions
# are met:
#
#    * Redistributions of source code must retain the above copyright
#      notice, this list of conditions and the following disclaimer.
#
#    * Redistributions in binary form must reproduce the above
#      copyright notice, this list of conditions and the following
#      disclaimer in the documentation and/or other materials provided
#      with the distribution.
#
#    * Neither the name of the NIF File Format Library and Tools
#      project nor the names of its contributors may be used to endorse
#      or promote products derived from this software without specific
#      prior written permission.
#
# THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS
# "AS IS" AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT
# LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS
# FOR A PARTICULAR PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL THE
# COPYRIGHT OWNER OR CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT,
# INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING,
# BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES;
# LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER
# CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT
# LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN
# ANY WAY OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE
# POSSIBILITY OF SUCH DAMAGE.
#
# ***** END LICENSE BLOCK *****
"""Export of an armature action as a sequence, the root block of a kf file."""

import re

import bpy
import mathutils
from pyffi.formats.nif import NifFormat

from io_scene_nif.modules import armature
from io_scene_nif.modules.animation.animation_export import FLOAT_MAX
from io_scene_nif.utility import nif_utils
from io_scene_nif.utility.nif_logging import NifLog

BONE_CURVE = re.compile(r'^pose\.bones\["((?:[^"\\]|\\.)*)"\]\.(\w+)$')

# number of curves and default values for each channel
CHANNELS = {
    "location": (0.0, 0.0, 0.0),
    "scale": (1.0, 1.0, 1.0),
    "rotation_quaternion": (1.0, 0.0, 0.0, 0.0),
    "rotation_euler": (0.0, 0.0, 0.0),
    "rotation_axis_angle": (0.0, 0.0, 1.0, 0.0)}

# values which differ less than this are the same
EPSILON = 1e-6


def get_bone_curves(b_action):
    """Get a dictionary bone name -> channel -> array index -> fcurve."""
    bone_curves = {}
    for fcurve in b_action.fcurves:
        match = BONE_CURVE.match(fcurve.data_path)
        if not match or match.group(2) not in CHANNELS or not fcurve.keyframe_points:
            continue
        bone_name = re.sub(r'\\(.)', r'\1', match.group(1))
        channels = bone_curves.setdefault(bone_name, {})
        channels.setdefault(match.group(2), {})[fcurve.array_index] = fcurve
    return bone_curves


def sample_channel(channel, fcurves):
    """Get a list of (frame, values) for the given channel of a bone. The nif
    keys are linear, so if the curves are not, a key is made for every frame."""
    frames = set()
    # eulers become quaternions, so linear euler curves are not linear in the nif
    is_linear = channel not in ("rotation_euler", "rotation_axis_angle")
    for fcurve in fcurves.values():
        frames.update(point.co[0] for point in fcurve.keyframe_points)
        # (the interpolation of the last key is not used)
        if any(point.interpolation != "LINEAR" for point in fcurve.keyframe_points[:-1]):
            is_linear = False
        if any(modifier.type != "CYCLES" for modifier in fcurve.modifiers):
            is_linear = False
    if not is_linear:
        frames.update(range(int(min(frames)) + 1, int(max(frames)) + 1))
    return [
        (frame, [fcurves[i].evaluate(frame) if i in fcurves else default
                 for i, default in enumerate(CHANNELS[channel])])
        for frame in sorted(frames)]


def is_constant(keys):
    """Check if all keys, a list of (frame, values), have the same values."""
    first = keys[0][1]
    return all(abs(a - b) < EPSILON for _, values in keys for a, b in zip(values, first))


def get_rotation_channel(b_pose_bone, channels):
    """Get the name of the channel which rotates the bone, None if it has none."""
    mode = b_pose_bone.rotation_mode
    if mode == "QUATERNION":
        active = "rotation_quaternion"
    elif mode == "AXIS_ANGLE":
        active = "rotation_axis_angle"
    else:
        active = "rotation_euler"
    if active in channels:
        return active
    # the rotation mode may have been changed for another action
    for channel in ("rotation_quaternion", "rotation_euler", "rotation_axis_angle"):
        if channel in channels:
            return channel
    return None


def get_rotation(channel, values, rotation_mode):
    """Convert values of a rotation channel to a quaternion."""
    if channel == "rotation_quaternion":
        return mathutils.Quaternion(values).normalized()
    elif channel == "rotation_axis_angle":
        return mathutils.Quaternion(values[1:], values[0])
    if rotation_mode in ("QUATERNION", "AXIS_ANGLE"):
        rotation_mode = "XYZ"
    return mathutils.Euler(values, rotation_mode).to_quaternion()


def get_bone_keys(b_pose_bone, channels, scale_correction):
    """Get the translation, rotation (w, x, y, z) and scale keys of a bone, in
    nif space, as lists of (frame, values)."""
    b_bone = b_pose_bone.bone
    _, bind_rot, bind_trans = nif_utils.decompose_srt(armature.get_bind_matrix(b_bone))
    bind_rot = bind_rot.to_4x4()

    translations = []
    if "location" in channels:
        for frame, values in sample_channel("location", channels["location"]):
            matrix = mathutils.Matrix.Translation(values)
            trans = armature.export_keymat(bind_rot, matrix, b_bone).to_translation() + bind_trans
            translations.append((frame, tuple(trans * scale_correction)))

    rotations = []
    rotation_channel = get_rotation_channel(b_pose_bone, channels)
    if rotation_channel:
        previous = None
        for frame, values in sample_channel(rotation_channel, channels[rotation_channel]):
            matrix = get_rotation(rotation_channel, values, b_pose_bone.rotation_mode).to_matrix().to_4x4()
            quat = armature.export_keymat(bind_rot, matrix, b_bone).to_quaternion()
            # take the shortest way from the previous key
            if previous and previous.dot(quat) < 0:
                quat.negate()
            previous = quat
            rotations.append((frame, tuple(quat)))

    scales = []
    if "scale" in channels:
        # nif scale is uniform
        scales = [(frame, values[:1]) for frame, values in sample_channel("scale", channels["scale"])]
    return translations, rotations, scales


def create_interpolator(translations, rotations, scales, start_frame, fps):
    """Create a transform interpolator. Channels which do not change are stored
    as its pose, the others as keys."""
    n_ipol = NifFormat.NiTransformInterpolator()
    n_trans = n_ipol.translation
    n_rot = n_ipol.rotation
    # not animated
    n_trans.x = n_trans.y = n_trans.z = -FLOAT_MAX
    n_rot.w = n_rot.x = n_rot.y = n_rot.z = -FLOAT_MAX
    n_ipol.scale = -FLOAT_MAX

    if translations and is_constant(translations):
        n_trans.x, n_trans.y, n_trans.z = translations[0][1]
        translations = []
    if rotations and is_constant(rotations):
        n_rot.w, n_rot.x, n_rot.y, n_rot.z = rotations[0][1]
        rotations = []
    if scales and is_constant(scales):
        n_ipol.scale = scales[0][1][0]
        scales = []
    if not (translations or rotations or scales):
        return n_ipol

    n_data = n_ipol.data = NifFormat.NiTransformData()
    if rotations:
        n_data.rotation_type = NifFormat.KeyType.LINEAR_KEY
        n_data.num_rotation_keys = len(rotations)
        n_data.quaternion_keys.update_size()
        for n_key, (frame, values) in zip(n_data.quaternion_keys, rotations):
            n_key.time = (frame - start_frame) / fps
            n_key.value.w, n_key.value.x, n_key.value.y, n_key.value.z = values
    for n_group, keys in ((n_data.translations, translations), (n_data.scales, scales)):
        if not keys:
            continue
        n_group.num_keys = len(keys)
        n_group.interpolation = NifFormat.KeyType.LINEAR_KEY
        n_group.keys.update_size()
        for n_key, (frame, values) in zip(n_group.keys, keys):
            n_key.time = (frame - start_frame) / fps
            if n_group is n_data.translations:
                n_key.value.x, n_key.value.y, n_key.value.z = values
            else:
                n_key.value = values[0]
    return n_ipol


def create_text_keys(b_action, start_frame, stop_frame, fps):
    """Create the text keys from the pose markers of the action. The game needs
    a start and an end key, so these are added if they are missing."""
    frames = {}
    names = set()
    for b_marker in b_action.pose_markers:
        frames.setdefault(b_marker.frame, []).append(b_marker.name)
        names.add(b_marker.name.strip().lower())
    if "start" not in names:
        frames.setdefault(start_frame, []).insert(0, "start")
    if "end" not in names:
        frames.setdefault(stop_frame, []).append("end")

    n_text_keys = NifFormat.NiTextKeyExtraData()
    n_text_keys.num_text_keys = len(frames)
    n_text_keys.text_keys.update_size()
    for n_key, (frame, lines) in zip(n_text_keys.text_keys, sorted(frames.items())):
        n_key.time = (frame - start_frame) / fps
        n_key.value = "\r\n".join(lines).encode("latin-1", "replace")
    return n_text_keys


def get_target_name(b_armature_obj):
    """Get the name of the node which accumulates the movement."""
    b_bones = b_armature_obj.data.bones
    for name in ("Bip01", "Bip02"):
        if name in b_bones:
            return name
    return armature.get_bone_name_for_nif(next(b_bone.name for b_bone in b_bones if not b_bone.parent))


def export_sequence(b_armature_obj, scale_correction=1.0, cycle_type="AUTO", default_priority=26):
    """Export the active action of the armature. Needs the bone orientation to
    be set (see :func:`io_scene_nif.modules.armature.set_bone_orientation`).

    :return: The NiControllerSequence block.
    """
    if not b_armature_obj:
        raise nif_utils.NifError("No armature was found in scene, can not export KF animation!")
    b_action = b_armature_obj.animation_data and b_armature_obj.animation_data.action
    bone_curves = get_bone_curves(b_action) if b_action else {}
    for bone_name in sorted(bone_curves):
        if bone_name not in b_armature_obj.pose.bones:
            NifLog.warn("Armature has no bone '{0}', skipped its animation.".format(bone_name))
            del bone_curves[bone_name]
    if not bone_curves:
        raise nif_utils.NifError("The active action of armature '{0}' does not animate any bones, "
                                 "can not export KF animation!".format(b_armature_obj.name))
    NifLog.info("Exporting action '{0}'".format(b_action.name))

    b_render = bpy.context.scene.render
    fps = b_render.fps / b_render.fps_base
    b_fcurves = [fcurve for channels in bone_curves.values()
                 for fcurves in channels.values() for fcurve in fcurves.values()]
    # the sequence starts at time 0, at whatever frame the action starts
    frames = [b_marker.frame for b_marker in b_action.pose_markers]
    for fcurve in b_fcurves:
        frames.extend(fcurve.range())
    start_frame = min(frames)
    stop_frame = max(frames)

    n_seq = NifFormat.NiControllerSequence()
    # remove the number which blender adds if there is another action with this name
    n_seq.name = re.sub(r"\.\d{3}$", "", b_action.name).encode()
    n_seq.unknown_int_1 = 1
    n_seq.weight = 1.0
    n_seq.frequency = 1.0
    n_seq.start_time = 0.0
    n_seq.stop_time = (stop_frame - start_frame) / fps
    n_seq.target_name = get_target_name(b_armature_obj).encode()
    n_seq.text_keys = create_text_keys(b_action, start_frame, stop_frame, fps)
    if cycle_type == "AUTO":
        is_loop = any(modifier.type == "CYCLES" for fcurve in b_fcurves for modifier in fcurve.modifiers)
    else:
        is_loop = cycle_type == "LOOP"
    n_seq.cycle_type = NifFormat.CycleType.CYCLE_LOOP if is_loop else NifFormat.CycleType.CYCLE_CLAMP
    # only written for the versions which use it
    n_seq.string_palette = NifFormat.NiStringPalette()

    # in the order of the armature
    for b_pose_bone in b_armature_obj.pose.bones:
        if b_pose_bone.name not in bone_curves:
            continue
        keys = get_bone_keys(b_pose_bone, bone_curves[b_pose_bone.name], scale_correction)
        n_link = n_seq.add_controlled_block()
        n_link.interpolator = create_interpolator(*keys, start_frame=start_frame, fps=fps)
        n_link.priority = b_pose_bone.bone.niftools_bone.bonepriority or default_priority
        n_link.string_palette = n_seq.string_palette
        n_link.set_node_name(armature.get_bone_name_for_nif(b_pose_bone.name).encode())
        n_link.set_controller_type(b"NiTransformController")
    return n_seq
