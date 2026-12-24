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


def is_suspect_sequence_name(name, filepath):
    """Check if a sequence seems to be a special idle without the name of one:
    it is named after the locomotion idle, or saved in the idleanims folder."""
    name = name.lower()
    if name == "specialidle" or name.startswith("specialidle_"):
        return False
    folders = re.split(r"[\\/]", filepath.lower())[:-1]
    return name == "idle" or "idleanims" in folders


def write_kf(filepath, game, version, scale_correction=1.0, check_sequence_name=True, **kwargs):
    """Write the active action of the armature to a kf file. Further arguments
    are passed to :func:`sequence_export.export_sequence`.

    :param check_sequence_name: Warn if the name of the sequence does not look
        right for a special idle.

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
                 check_sequence_name=props.check_sequence_name, cycle_type=props.cycle_type,
                 default_priority=props.default_priority)
        return {'FINISHED'}
