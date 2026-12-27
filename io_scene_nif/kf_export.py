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
import re

import bpy
from pyffi.formats.nif import NifFormat

from io_scene_nif.modules import armature
from io_scene_nif.modules.animation import sequence_export
from io_scene_nif.modules.scene import scene_export
from io_scene_nif.nif_common import NifCommon
from io_scene_nif.utility import nif_utils
from io_scene_nif.utility.nif_global import NifOp
from io_scene_nif.utility.nif_logging import NifLog


# games whose kf files have a NiControllerSequence with interpolators
GAMES = ('OBLIVION', 'FALLOUT_3', 'CIVILIZATION_IV')


# games which take the animation group from the name of the sequence
GROUP_NAME_GAMES = ('OBLIVION', 'FALLOUT_3')


# names (or their start) of scene markers which were probably meant as text keys
TEXT_KEY_MARKERS = re.compile(r"(start|end|startloop|endloop)$|(blend|sound):", re.IGNORECASE)


def is_special_idle_name(name):
    name = name.lower()
    return name == "specialidle" or name.startswith("specialidle_")


def is_suspect_sequence_name(name, filepath):
    """Check if a sequence seems to be a special idle without the name of one:
    it is named after the locomotion idle, or saved in the idleanims folder."""
    if is_special_idle_name(name):
        return False
    folders = re.split(r"[\\/]", filepath.lower())[:-1]
    return name.lower() == "idle" or "idleanims" in folders


def check_text_keys(n_seq, scene_markers, game):
    """Get a list of warnings about markers which seem to be missing.

    :param scene_markers: Names of the markers of the scene, which are not exported.
    """
    warnings = []
    text_keys = {line.strip().lower() for n_key in n_seq.text_keys.text_keys
                 for line in n_key.value.decode("latin-1").splitlines()}
    ignored = [name for name in scene_markers
               if TEXT_KEY_MARKERS.match(name.strip()) and name.strip().lower() not in text_keys]
    if ignored:
        warnings.append(
            "Scene markers are not exported: {0}. Select them in the Action Editor and use Marker > Make Markers Local "
            "(with Show Pose Markers off) to add them to the action.".format(", ".join(ignored)))

    if game in GROUP_NAME_GAMES and is_special_idle_name(n_seq.name.decode()):
        found = text_keys | {name.strip().lower() for name in ignored}
        missing = [name for name in ("StartLoop", "EndLoop") if name.lower() not in found]
        # without either it is fine if the animation is only played once
        if len(missing) == 1 or (missing and n_seq.cycle_type == NifFormat.CycleType.CYCLE_LOOP):
            warnings.append(
                "Looping special idle has no {0} pose marker, so the GECK will not let you set how often it "
                "loops.".format(" and no ".join(missing)))
    return warnings


def write_kf(filepath, game, version, scale_correction=1.0, check_sequence_name=True, check_markers=True, **kwargs):
    """Write the active action of the armature to a kf file. Further arguments
    are passed to :func:`sequence_export.export_sequence`.

    :param check_sequence_name: Warn if the name of the sequence does not look
        right for a special idle.
    :param check_markers: Warn if markers seem to be missing.

    :return: The root block.
    """
    b_armature = armature.get_armature()
    if not b_armature:
        raise nif_utils.NifError("No armature was found in scene, can not export KF animation!")

    # the axes used for bone correction depend on the armature in our scene
    armature.set_bone_orientation(b_armature.data.niftools_armature.axis_forward,
                                  b_armature.data.niftools_armature.axis_up)
    kf_root = sequence_export.export_sequence(b_armature, scale_correction, **kwargs)

    name = kf_root.name.decode()
    if check_sequence_name and game in GROUP_NAME_GAMES and is_suspect_sequence_name(name, filepath):
        NifLog.warn("Sequence is named '{0}'. If this is a special idle, rename the action to 'SpecialIdle_...' and "
                    "export again, or the character can fall through the ground.".format(name))
    if check_markers:
        scene_markers = [b_marker.name for b_marker in bpy.context.scene.timeline_markers]
        for warning in check_text_keys(kf_root, scene_markers, game):
            NifLog.warn(warning)

    data = NifFormat.Data(
        version=version,
        user_version=scene_export.user_version.get(game, 0),
        user_version_2=scene_export.user_version_2.get(game, 0))
    data.roots = [kf_root]
    NifLog.info("Writing {0}".format(filepath))
    with open(filepath, "wb") as stream:
        data.write(stream)
    return kf_root


class KfExport(NifCommon):
    """Exports the active action of the armature to a kf file."""

    def __init__(self, operator, context):
        NifCommon.__init__(self, operator)

    def execute(self):
        """Main export function."""
        props = NifOp.props
        write_kf(props.filepath, props.game, NifOp.op.version[props.game], props.scale_correction_export,
                 check_sequence_name=props.check_sequence_name, check_markers=props.check_markers,
                 cycle_type=props.cycle_type, default_priority=props.default_priority)
        return {'FINISHED'}
