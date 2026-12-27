'''Blender Nif Plugin Main Export operators, function called through Export Menu'''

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

import bpy
from bpy_extras.io_utils import ExportHelper

from pyffi.formats.nif import NifFormat

from io_scene_nif import kf_export

from .nif_common_op import NifOperatorCommon

def _game_to_enum(game):
    symbols = ":,'\" +-*!?;./="
    table = str.maketrans(symbols, "_" * len(symbols))
    enum = game.upper().translate(table).replace("__", "_")
    return enum

class KfExportOperator(bpy.types.Operator, ExportHelper, NifOperatorCommon):
    """Operator for saving a kf file."""

    #: Name of function for calling the kf export operators.
    bl_idname = "export_scene.kf"

    #: How the kf export operators is labelled in the user interface.
    bl_label = "Export KF"

    #: Default file name extension.
    filename_ext = ".kf"

    #: File name filter for file select dialog.
    filter_glob = bpy.props.StringProperty(
        default="*.kf", options={'HIDDEN'})

    #: Number of blender units per nif unit.
    scale_correction_export = bpy.props.FloatProperty(
        name="Scale Correction Export",
        description="Changes size of animation from Blender default to nif default.",
        default=1.0,
        min=0.01, max=100.0, precision=2)

    #: For which game to export.
    game = bpy.props.EnumProperty(
        items=[
            (_game_to_enum(game), game, "Export for " + game)
            for game in ('Oblivion', 'Fallout 3', 'Civilization IV')],
        name="Game",
        description="For which game to export (use Fallout 3 for Fallout New Vegas).",
        default='FALLOUT_3')

    #: How the sequence repeats.
    cycle_type = bpy.props.EnumProperty(
        items=[
            ('AUTO', "Auto", "Loop if any curve has a Cycles modifier (as set on import), otherwise clamp."),
            ('LOOP', "Loop", "Repeat the animation."),
            ('CLAMP', "Clamp", "Play the animation once."),
            ],
        name="Cycle Type",
        description="How the animation repeats.",
        default='AUTO')

    #: Priority of bones without a priority.
    default_priority = bpy.props.IntProperty(
        name="Default Priority",
        description="Priority for animated bones whose Bone Priority (in the bone properties) is 0.",
        default=26, min=0, max=255)

    #: Warn about sequence names which do not suit a special idle.
    check_sequence_name = bpy.props.BoolProperty(
        name="Check Sequence Name",
        description="Warn if the action is named 'Idle', or is saved in an idleanims folder without a name that starts "
                    "with 'SpecialIdle_'. Turn off when replacing a locomotion idle such as mtidle.kf.",
        default=True)

    #: Warn about markers which seem to be missing.
    check_markers = bpy.props.BoolProperty(
        name="Check Markers",
        description="Warn if scene markers look like text keys (only pose markers of the action are exported), or if a "
                    "looping special idle has no StartLoop and EndLoop markers.",
        default=True)

    #: Map game enum to nif version.
    version = {
        _game_to_enum(game): versions[-1]
        for game, versions in NifFormat.games.items() if game != '?'
        }

    def execute(self, context):
        """Execute the export operators: first constructs a
        :class:`~io_scene_nif.kf_export.KfExport` instance and then
        calls its :meth:`~io_scene_nif.kf_export.KfExport.execute`
        method.
        """
        return kf_export.KfExport(self, context).execute()
