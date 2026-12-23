"""This script contains classes to help import animations."""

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
import mathutils
from bisect import bisect_left
from pyffi.formats.nif import NifFormat

from io_scene_nif.modules import armature
from io_scene_nif.modules.animation import bspline
from io_scene_nif.utility import nif_utils
from io_scene_nif.utility.nif_logging import NifLog
from io_scene_nif.utility.nif_global import NifOp

### TODO [animation/util] interpolate() should perhaps be moved to utils?
def interpolate(x_out, x_in, y_in):
    """
    sample (x_in I y_in) at x coordinates x_out
    """
    y_out = []
    intervals = zip(x_in, x_in[1:], y_in, y_in[1:])
    slopes = [(y2 - y1)/(x2 - x1) for x1, x2, y1, y2 in intervals]
    #if we had just one input, slope will be 0 for constant extrapolation
    if not slopes: slopes = [0,]
    for x in x_out:
        i = bisect_left(x_in, x) - 1
        #clamp to valid range
        i = max(min(i, len(slopes)-1), 0)
        y_out.append(y_in[i] + slopes[i] * (x - x_in[i]) )
    return y_out

def is_valid_pose(values):
    """Interpolators use -FLT_MAX for pose values which are not set."""
    # nb. a scale correction may have been applied to -FLT_MAX
    return all(abs(value) < 1e30 for value in values)

class AnimationHelper():
    
    def __init__(self, parent):
        self.nif_import = parent
        self.object_animation = ObjectAnimation(parent)
        self.material_animation = MaterialAnimation(parent)
        self.armature_animation = ArmatureAnimation(parent)
        #set a dummy here, update via set_frames_per_second
        self.fps = 30
    
    def get_b_interp_from_n_interp(self, n_ipol):
        if n_ipol in (NifFormat.KeyType.LINEAR_KEY, NifFormat.KeyType.XYZ_ROTATION_KEY):
            return "LINEAR"
        elif n_ipol == NifFormat.KeyType.QUADRATIC_KEY:
            return "BEZIER"
        elif n_ipol == 0:
            # guessing, not documented in nif.xml
            return "CONSTANT"
        NifLog.warn("Unsupported interpolation mode ({0}) in nif, using quadratic/bezier.".format(n_ipol))
        return "BEZIER"
        
    def create_action(self, b_obj, action_name):
        """
        Create or retrieve action and set it as active on the object.
        """
        #could probably skip this test and create always
        if not b_obj.animation_data:
            b_obj.animation_data_create()
        if action_name in bpy.data.actions:
            b_action = bpy.data.actions[action_name]
        else:
            b_action = bpy.data.actions.new( action_name )
        #set as active action on object
        b_obj.animation_data.action = b_action
        return b_action
    
    def create_fcurves(self, action, dtype, drange, flags, bonename = None):
        """
        Create fcurves in action for desired conditions.
        """
        # armature pose bone animation
        if bonename:
            fcurves = [action.fcurves.new(data_path = 'pose.bones["'+bonename+'"].'+dtype, index = i, action_group = bonename) for i in drange]
        else:
            # Object animation (non-skeletal)
            # any() is intended here, as the fcurve should be lumped into the "LocRotScale" action_group if it is any of the given subtypes. It can never be all at once.
            # nb. "rotation" catches both rotation_euler and rotation_quaternion
            if any(subtype in dtype for subtype in ("rotation", "location", "scale")):
                action_group = "LocRotScale"
            # Non-transformaing animations (eg. visibility or material anims) use no action groups
            else:
                action_group = ""
            fcurves = [action.fcurves.new(data_path = dtype, index = i, action_group = action_group) for i in drange]
        self.set_extrapolation(flags, fcurves)
        return fcurves
    
    # TODO [animation]: Is there a better way to this than return a string,
    #                   since handling requires different code per type?
    def get_extend_from_flags(self, flags):
        if flags & 6 == 4: # 0b100
            return "CONST"
        elif flags & 6 == 0: # 0b000
            return "CYCLIC"

        NifLog.warn("Unsupported cycle mode in nif, using clamped.")
        return "CONST"
    
    def set_extrapolation(self, flags, fcurves):
        f_curve_extend_type = self.get_extend_from_flags(flags)
        if f_curve_extend_type == "CONST":
            for fcurve in fcurves:
                fcurve.extrapolation = 'CONSTANT'
        elif f_curve_extend_type == "CYCLIC":
            for fcurve in fcurves:
                fcurve.modifiers.new('CYCLES')
        else:
            for fcurve in fcurves:
                fcurve.extrapolation = 'CONSTANT'
    
    
    @staticmethod
    def get_controller_data(n_ctrl):
        """Return the key data of a controller: from its interpolator (newer
        versions, such as Fallout 3) or directly from the controller (older
        versions). For NiBoolData, NiFloatData and NiPosData the KeyGroup is
        returned. Returns None if there is no data."""
        n_data = None
        n_ipol = getattr(n_ctrl, 'interpolator', None)
        if n_ipol is not None:
            n_data = getattr(n_ipol, 'data', None)
        if n_data is None:
            n_data = getattr(n_ctrl, 'data', None)
        if isinstance(n_data, (NifFormat.NiBoolData, NifFormat.NiFloatData, NifFormat.NiPosData)):
            return n_data.data
        return n_data

    def add_key(self, fcurves, t, key, interp):
        """
        Add a key (len=n) to a set of fcurves (len=n) at the given frame. Set the key's interpolation to interp.
        """
        frame = round(t * self.fps)
        for fcurve, k in zip(fcurves, key):
            fcurve.keyframe_points.insert(frame, k).interpolation = interp
        
    # import animation groups
    def import_text_keys(self, niBlock):
        """Stores the text keys that define animation start and end in a text
        buffer, so that they can be re-exported. Since the text buffer is
        cleared on each import only the last import will be exported
        correctly."""
        
        if isinstance(niBlock, NifFormat.NiControllerSequence):
            txk = niBlock.text_keys
        else:
            txk = niBlock.find(block_type=NifFormat.NiTextKeyExtraData)
        if txk:
            # get animation text buffer, and clear it if it already exists
            name = "Anim"
            if name in bpy.data.texts:
                animtxt = bpy.data.texts["Anim"]
                animtxt.clear()
            else:
                animtxt = bpy.data.texts.new("Anim")

            for key in txk.text_keys:
                newkey = str(key.value).replace('\r\n', '/').rstrip('/')
                frame = round(key.time * self.fps)
                animtxt.write('%i/%s\n'%(frame, newkey))

            # set start and end frames
            bpy.context.scene.frame_start = 0
            bpy.context.scene.frame_end = frame

    def set_frames_per_second(self, roots):
        """Scan all blocks and set a reasonable number for FPS to this class and the scene."""
        # find all key times
        key_times = []
        for root in roots:
            for kfd in root.tree(block_type=NifFormat.NiKeyframeData):
                key_times.extend(key.time for key in kfd.translations.keys)
                key_times.extend(key.time for key in kfd.scales.keys)
                key_times.extend(key.time for key in kfd.quaternion_keys)
                key_times.extend(key.time for key in kfd.xyz_rotations[0].keys)
                key_times.extend(key.time for key in kfd.xyz_rotations[1].keys)
                key_times.extend(key.time for key in kfd.xyz_rotations[2].keys)
            # nb. B-splines have no key times, they are sampled at every frame
            if isinstance(root, NifFormat.NiControllerSequence):
                key_times.append(root.stop_time)
            for uvdata in root.tree(block_type=NifFormat.NiUVData):
                for uvgroup in uvdata.uv_groups:
                    key_times.extend(key.time for key in uvgroup.keys)
        fps = self.fps
        # not animated, return a reasonable default
        if not key_times:
            return
        # calculate FPS
        key_times = sorted(set(key_times))
        # (round, not int(x + 0.5), which is wrong for negative key times)
        lowest_diff = sum(abs(round(time * fps) - (time * fps))
                          for time in key_times)
        # for test_fps in range(1,120): #disabled, used for testing
        for test_fps in [20, 24, 25, 30, 35]:
            diff = sum(abs(round(time * test_fps) - (time * test_fps))
                       for time in key_times)
            # with few keys several values can fit, do not let rounding errors decide
            if diff < lowest_diff - 0.001 * len(key_times):
                lowest_diff = diff
                fps = test_fps
        NifLog.info("Animation estimated at %i frames per second." % fps)
        self.fps = fps
        bpy.context.scene.render.fps = fps
        bpy.context.scene.frame_set(0)

class ObjectAnimation():
    
    def __init__(self, parent):
        self.nif_import = parent
     
    def import_object_vis_controller(self, n_node, b_obj ):
        """Import vis controller for blender object."""
        
        n_vis_ctrl = nif_utils.find_controller(n_node, NifFormat.NiVisController)
        if not n_vis_ctrl:
            return
        n_vis_data = self.nif_import.animationhelper.get_controller_data(n_vis_ctrl)
        if not n_vis_data:
            return
        NifLog.info("Importing vis controller")
        
        b_obj_action = self.nif_import.animationhelper.create_action( b_obj, b_obj.name + "-Anim")

        fcurves = self.nif_import.animationhelper.create_fcurves(b_obj_action, "hide", (0,), n_vis_ctrl.flags)
        for key in n_vis_data.keys:
            self.nif_import.animationhelper.add_key(fcurves, key.time, (key.value, ), "CONSTANT")

    def morph_mesh(self, b_mesh, baseverts, morphverts, v_map):
        """Transform a mesh to be in the shape given by morphverts."""
        # for each vertex calculate the key position from base
        # pos + delta offset
        # length check disabled
        # as sometimes, oddly, the morph has more vertices...
        # assert(len(baseverts) == len(morphverts) == len(v_map))
        for bv, mv, b_v_index in zip(baseverts, morphverts, v_map):
            # pyffi vector3
            v = bv + mv
            # if applytransform:
                # v *= transform
            b_mesh.vertices[b_v_index].co = v.as_tuple()
    
    def import_morph_controller(self, n_node, b_obj, v_map):
        """Import NiGeomMorpherController as shape keys for blender object."""
        
        morphCtrl = nif_utils.find_controller(n_node, NifFormat.NiGeomMorpherController)
        if morphCtrl:
            b_mesh = b_obj.data
            morphData = morphCtrl.data
            if morphData.num_morphs:
                b_obj_action = self.nif_import.animationhelper.create_action( b_obj, b_obj.name + "-Morphs")
                fps = bpy.context.scene.render.fps
                # get name for base key
                keyname = morphData.morphs[0].frame_name.decode()
                if not keyname:
                    keyname = 'Base'
                
                # insert base key at frame 1, using relative keys
                sk_basis = b_obj.shape_key_add(keyname)
                
                # get base vectors and import all morphs
                baseverts = morphData.morphs[0].vectors
                
                for idxMorph in range(1, morphData.num_morphs):
                    # get name for key
                    keyname = morphData.morphs[idxMorph].frame_name.decode()
                    if not keyname:
                        keyname = 'Key %i' % idxMorph
                    NifLog.info("Inserting key '{0}'".format(keyname))
                    # get vectors
                    morphverts = morphData.morphs[idxMorph].vectors
                    self.morph_mesh(b_mesh, baseverts, morphverts, v_map)
                    shape_key = b_obj.shape_key_add(keyname, from_mix=False)

                    # first find the keys
                    # older versions store keys in the morphData
                    morphdata = morphData.morphs[idxMorph]
                    # newer versions store keys in the controller
                    if not morphdata.keys:
                        try:
                            if morphCtrl.interpolators:
                                morphdata = morphCtrl.interpolators[idxMorph].data.data
                            elif morphCtrl.interpolator_weights:
                                morphdata = morphCtrl.interpolator_weights[idxMorph].interpolator.data.data
                        except:
                            NifLog.info("Unsupported interpolator '{0}'".format( type(morphCtrl.interpolator_weights[idxMorph].interpolator) ))
                            continue
                    # TODO [anim] can we create the fcurve manually - does not seem to work here?
                    # as b_obj.data.shape_keys.animation_data is read-only
                    
                    # FYI shape_key = b_mesh.shape_keys.key_blocks[-1]
                    # set keyframes
                    for key in morphdata.keys:
                        shape_key.value = key.value
                        shape_key.keyframe_insert(data_path="value", frame=round(key.time * fps))
                    
                    # fcurves = (b_obj.data.shape_keys.animation_data.action.fcurves[-1], )
                    # # set extrapolation to fcurves
                    # self.nif_import.animationhelper.set_extrapolation(morphCtrl.flags, fcurves)
                    # # get the interpolation mode
                    # interp = self.nif_import.animationhelper.get_b_interp_from_n_interp( morphdata.interpolation)
                    # # TODO [anim] set interpolation once low level access works
                        
    def import_egm_morphs(self, egmdata, b_obj, v_map, n_verts):
        """Import all EGM morphs as shape keys for blender object."""
        # XXX if there is an egm, the assumption is that there is only one
        # XXX mesh in the nif
        b_mesh = b_obj.data
        sym_morphs = [list(morph.get_relative_vertices())
                      for morph in egmdata.sym_morphs]
        asym_morphs = [list(morph.get_relative_vertices())
                      for morph in egmdata.asym_morphs]
        
        # insert base key at frame 1, using absolute keys
        sk_basis = b_obj.shape_key_add("Basis")
        b_mesh.shape_keys.use_relative = False

        morphs = ([(morph, "EGM SYM %i" % i)
                   for i, morph in enumerate(sym_morphs)]
                  + 
                  [(morph, "EGM ASYM %i" % i)
                   for i, morph in enumerate(asym_morphs)])

        for morphverts, keyname in morphs:
            #convert tuples into vector here so we can simply add in morph_mesh()
            morphvert_out = []
            for u in morphverts:
                v = NifFormat.Vector3()
                v.x, v.y, v.z = u
                morphvert_out.append(v)
            self.morph_mesh(b_mesh, n_verts, morphvert_out, v_map)
            shape_key = b_obj.shape_key_add(keyname, from_mix=False)

                
class MaterialAnimation():
    
    def __init__(self, parent):
        self.nif_import = parent
    
    def import_material_controllers(self, b_material, n_geom):
        """Import material animation data for given geometry."""
        if not NifOp.props.animation:
            return
        n_material = nif_utils.find_property(n_geom, NifFormat.NiMaterialProperty)
        if n_material:
            self.import_material_alpha_controller(b_material, n_material)
            for b_channel, n_target_color in (("niftools.ambient_color", NifFormat.TargetColor.TC_AMBIENT), 
                                              ("diffuse_color", NifFormat.TargetColor.TC_DIFFUSE),
                                              ("specular_color", NifFormat.TargetColor.TC_SPECULAR),
                                              ("niftools.emissive_color", NifFormat.TargetColor.TC_SELF_ILLUM)):
                self.import_material_color_controller(b_material, n_material, b_channel, n_target_color)
            
        self.import_material_uv_controller(b_material, n_geom)
        n_texprop = nif_utils.find_property(n_geom, NifFormat.NiTexturingProperty)
        if n_texprop:
            self.import_texture_transform_controllers(b_material, n_texprop)
        
    def import_material_alpha_controller(self, b_material, n_material):
        # find alpha controller
        n_alphactrl = nif_utils.find_controller(n_material, NifFormat.NiAlphaController)
        if not n_alphactrl:
            return
        n_keygroup = self.nif_import.animationhelper.get_controller_data(n_alphactrl)
        if not n_keygroup:
            return
        NifLog.info("Importing alpha controller")
        
        b_mat_action = self.nif_import.animationhelper.create_action(b_material, b_material.name + "-MaterialAction")
        fcurves = self.nif_import.animationhelper.create_fcurves(b_mat_action, "alpha", (0,), n_alphactrl.flags)
        interp = self.nif_import.animationhelper.get_b_interp_from_n_interp(n_keygroup.interpolation)
        for key in n_keygroup.keys:
            self.nif_import.animationhelper.add_key(fcurves, key.time, (key.value, ), interp)

    def import_material_color_controller(self, b_material, n_material, b_channel, n_target_color):
        # find material color controller with matching target color
        for ctrl in n_material.get_controllers():
            if isinstance(ctrl, NifFormat.NiMaterialColorController):
                # pyffi's get_target_color mixes in the flags, which hold other
                # bits in newer versions, so read the field matching the version
                if self.nif_import.data.version >= 0x0A010000:
                    ctrl_target_color = ctrl.target_color
                else:
                    ctrl_target_color = (ctrl.flags >> 4) & 3
                if ctrl_target_color == n_target_color:
                    n_matcolor_ctrl = ctrl
                    break
        else:
            return
        n_keygroup = self.nif_import.animationhelper.get_controller_data(n_matcolor_ctrl)
        if not n_keygroup:
            return
        NifLog.info("Importing material color controller for target color {0} into blender channel {1}".format(n_target_color, b_channel))
        # import data as curves
        b_mat_action = self.nif_import.animationhelper.create_action(b_material, b_material.name + "-MaterialAction")
        
        fcurves = self.nif_import.animationhelper.create_fcurves(b_mat_action, b_channel, range(3), n_matcolor_ctrl.flags)
        interp = self.nif_import.animationhelper.get_b_interp_from_n_interp(n_keygroup.interpolation)
        for key in n_keygroup.keys:
            self.nif_import.animationhelper.add_key(fcurves, key.time, key.value.as_list(), interp)

    @staticmethod
    def get_base_texture_slot_index(b_material):
        """Index of the texture slot holding the base (diffuse) texture, or None."""
        for i, b_texslot in enumerate(b_material.texture_slots):
            if b_texslot and b_texslot.use_map_color_diffuse:
                return i
        return None

    def import_texture_transform_controllers(self, b_material, n_texprop):
        """Import NiTextureTransformControllers on a NiTexturingProperty as
        animation of the texture slot's offset and scale. The conversion is the
        one of TextureHelper.import_tex_desc_transform: blender offset x is nif
        translation u, blender offset y is minus nif translation v."""
        for n_ctrl in n_texprop.get_controllers():
            if not isinstance(n_ctrl, NifFormat.NiTextureTransformController):
                continue
            if n_ctrl.texture_slot != NifFormat.TexType.BASE_MAP:
                NifLog.warn("Texture transform controller on texture slot {0} is not supported, "
                            "only the base texture.".format(n_ctrl.texture_slot))
                continue
            operations = {
                NifFormat.TexTransform.TT_TRANSLATE_U: ("offset", 0, 1.0),
                NifFormat.TexTransform.TT_TRANSLATE_V: ("offset", 1, -1.0),
                NifFormat.TexTransform.TT_SCALE_U: ("scale", 0, 1.0),
                NifFormat.TexTransform.TT_SCALE_V: ("scale", 1, 1.0)}
            if n_ctrl.operation not in operations:
                NifLog.warn("Texture transform controller operation {0} is not supported.".format(n_ctrl.operation))
                continue
            data_path, array_index, sign = operations[n_ctrl.operation]
            slot_index = self.get_base_texture_slot_index(b_material)
            if slot_index is None:
                NifLog.warn("Material {0} has no base texture slot for its texture transform controller.".format(b_material.name))
                continue
            n_keygroup = self.nif_import.animationhelper.get_controller_data(n_ctrl)
            if not n_keygroup:
                continue
            NifLog.info("Importing texture transform controller ({0})".format(n_ctrl.operation))
            b_mat_action = self.nif_import.animationhelper.create_action(b_material, b_material.name + "-MaterialAction")
            fcurves = self.nif_import.animationhelper.create_fcurves(
                b_mat_action, "texture_slots[{0}].{1}".format(slot_index, data_path), (array_index,), n_ctrl.flags)
            interp = self.nif_import.animationhelper.get_b_interp_from_n_interp(n_keygroup.interpolation)
            for key in n_keygroup.keys:
                self.nif_import.animationhelper.add_key(fcurves, key.time, (sign * key.value, ), interp)

    def import_material_uv_controller(self, b_material, n_geom):
        """Import UV controller data."""
        # search for the block
        n_ctrl = nif_utils.find_controller(n_geom, NifFormat.NiUVController)
        if not(n_ctrl and n_ctrl.data):
            return
        NifLog.info("Importing UV controller")
        
        b_mat_action = self.nif_import.animationhelper.create_action(b_material, b_material.name + "-MaterialAction")
        
        dtypes = ("offset", 0), ("offset", 1), ("scale", 0), ("scale", 1)
        for n_uvgroup, (data_path, array_ind) in zip(n_ctrl.data.uv_groups, dtypes):
            if n_uvgroup.keys:
                interp = self.nif_import.animationhelper.get_b_interp_from_n_interp( n_uvgroup.interpolation )
                #in blender, UV offset is stored per texture slot
                #so we have to repeat the import for each used tex slot
                for i, texture_slot in enumerate(b_material.texture_slots):
                    if texture_slot:
                        fcurves = self.nif_import.animationhelper.create_fcurves(b_mat_action, "texture_slots["+str(i)+"]."+data_path, (array_ind,), n_ctrl.flags )
                        for key in n_uvgroup.keys:
                            if "offset" in data_path:
                                self.nif_import.animationhelper.add_key(fcurves, key.time, (-key.value, ), interp)
                            else:
                                self.nif_import.animationhelper.add_key(fcurves, key.time, (key.value, ), interp)
                            

class ArmatureAnimation():
    
    def __init__(self, parent):
        self.nif_import = parent
    
    def import_kf_standalone(self, kf_root, b_armature_obj, bind_data):
        """
        Import a kf animation as a new action. Needs a suitable armature in blender scene.
        """

        NifLog.info("Importing KF tree")

        # check that this is an Oblivion style kf file
        if not isinstance(kf_root, NifFormat.NiControllerSequence):
            raise nif_utils.NifError("non-Oblivion .kf import not supported")

        animationhelper = self.nif_import.animationhelper

        # always make a new action: different kf files can share a sequence name,
        # and an action which was imported before may have been edited
        b_action = bpy.data.actions.new(kf_root.name.decode() or "Sequence")
        # only one action can be active, so make sure that the others are saved too
        b_action.use_fake_user = True
        if not b_armature_obj.animation_data:
            b_armature_obj.animation_data_create()
        b_armature_obj.animation_data.action = b_action

        # bones which are not animated by this sequence should be in the rest
        # pose, not in the last pose of the previous action
        for b_pose_bone in b_armature_obj.pose.bones:
            b_pose_bone.matrix_basis = mathutils.Matrix()

        self.import_pose_markers(kf_root, b_action)

        # the cycle type is the same as in the flags of a controller
        flags = kf_root.cycle_type << 1
        # go over all controlled blocks
        for controlledblock in kf_root.controlled_blocks:
            # get bone name: older versions have a target name,
            # newer versions a node name (possibly via the string palette)
            n_name = controlledblock.target_name or controlledblock.get_node_name()
            bone_name = armature.get_bone_name_for_blender(n_name)
            if bone_name not in bind_data:
                NifLog.warn("Armature has no bone '{0}', skipped its animation.".format(bone_name))
                continue
            kfc = controlledblock.controller
            kfi = controlledblock.interpolator
            bind = bind_data[bone_name]
            if isinstance(kfi, (NifFormat.NiTransformInterpolator, NifFormat.NiBSplineTransformInterpolator)):
                self.import_transform(None, kfi, flags, b_armature_obj, bone_name, *bind, import_pose=True)
            elif isinstance(kfc, NifFormat.NiKeyframeController):
                self.import_keyframe_controller(kfc, b_armature_obj, bone_name, *bind)
            else:
                NifLog.warn("Unsupported animation on '{0}' ({1}), skipped.".format(
                    bone_name, controlledblock.get_controller_type().decode() or type(kfi or kfc).__name__))
                continue
            # import bone priority
            b_armature_obj.data.bones[bone_name].niftools_bone.bonepriority = controlledblock.priority

        # set start and end frames
        b_scene = bpy.context.scene
        b_scene.frame_start = round(kf_root.start_time * animationhelper.fps)
        b_scene.frame_end = max(round(kf_root.stop_time * animationhelper.fps), b_scene.frame_start)
        b_scene.frame_set(b_scene.frame_start)
        return b_action

    def import_pose_markers(self, kf_root, b_action):
        """Import the text keys of a sequence as pose markers of the action.
        A text key with several lines becomes several markers on one frame."""
        if not kf_root.text_keys:
            return
        for key in kf_root.text_keys.text_keys:
            frame = round(key.time * self.nif_import.animationhelper.fps)
            for line in key.value.decode("latin-1").splitlines():
                line = line.strip()
                if not line:
                    continue
                b_marker = b_action.pose_markers.new(line)
                b_marker.frame = frame
                if b_marker.name != line:
                    NifLog.warn("Text key '{0}' is too long for Blender, truncated to '{1}'.".format(line, b_marker.name))
    
    def import_keyframe_controller(self, kfc, b_obj, bone_name=None, niBone_bind_scale=None, niBone_bind_rot_inv=None, niBone_bind_trans=None):
        # old style: data directly on controller
        # new style: data via interpolator
        self.import_transform(kfc.data, kfc.interpolator, kfc.flags, b_obj, bone_name,
                              niBone_bind_scale, niBone_bind_rot_inv, niBone_bind_trans)

    def import_transform(self, kfd, kfi, flags, b_obj, bone_name=None, niBone_bind_scale=None, niBone_bind_rot_inv=None, niBone_bind_trans=None, import_pose=False):
        """Import keyframe data and/or a transform interpolator into the active
        action of b_obj. With import_pose, channels without keys get a single
        key with the pose of the interpolator, if it has any."""
        b_action = b_obj.animation_data.action
        
        if bone_name:
            b_obj = b_obj.pose.bones[bone_name]
        
        n_pose = kfi if import_pose else None
        translations = []
        scales = []
        rotations = []
        eulers = []
        interp_rot = interp_loc = interp_scale = "LINEAR"

        # B-spline curve import
        if isinstance(kfi, NifFormat.NiBSplineTransformInterpolator):
            # the control points are not on the curve, so sample it at every frame
            times = bspline.get_sample_times(kfi.start_time, kfi.stop_time, self.nif_import.animationhelper.fps)
            
            def sample(points):
                return bspline.sample(list(points), kfi.start_time, kfi.stop_time, times)
            for t, val in sample(kfi.get_translations()):
                vec = NifFormat.Vector3()
                vec.x, vec.y, vec.z = val
                translations.append((t, vec))
            scales = [(t, val[0]) for t, val in sample((scale, ) for scale in kfi.get_scales())]
            for t, val in sample(kfi.get_rotations()):
                quat = NifFormat.Quaternion()
                quat.w, quat.x, quat.y, quat.z = val
                rotations.append((t, quat))
            if rotations:
                b_obj.rotation_mode = "QUATERNION"
            kfi = None
        # next is a quick hack to make the new transform
        # interpolator work as if it is an old style keyframe data
        # block parented directly on the controller
        if isinstance(kfi, NifFormat.NiTransformInterpolator):
            kfd = kfi.data
            # for now, in this case, ignore interpolator
            kfi = None
        if isinstance(kfd, NifFormat.NiKeyframeData):
            interp_rot = self.nif_import.animationhelper.get_b_interp_from_n_interp(kfd.rotation_type)
            interp_loc = self.nif_import.animationhelper.get_b_interp_from_n_interp(kfd.translations.interpolation)
            interp_scale = self.nif_import.animationhelper.get_b_interp_from_n_interp(kfd.scales.interpolation)
            if kfd.rotation_type == 4:
                b_obj.rotation_mode = "XYZ"
                # uses xyz rotation
                if kfd.xyz_rotations[0].keys:
                    
                    #euler keys need not be sampled at the same time in KFs
                    #but we need complete key sets to do the space conversion
                    #so perform linear interpolation to import all keys properly
                    
                    #get all the keys' times
                    times_x = [key.time for key in kfd.xyz_rotations[0].keys]
                    times_y = [key.time for key in kfd.xyz_rotations[1].keys]
                    times_z = [key.time for key in kfd.xyz_rotations[2].keys]
                    #the unique time stamps we have to sample all curves at
                    times_all = sorted( set(times_x + times_y + times_z) )
                    #the actual resampling
                    x_r = interpolate(times_all, times_x, [key.value for key in kfd.xyz_rotations[0].keys])
                    y_r = interpolate(times_all, times_y, [key.value for key in kfd.xyz_rotations[1].keys])
                    z_r = interpolate(times_all, times_z, [key.value for key in kfd.xyz_rotations[2].keys])
                    eulers = zip(times_all, zip(x_r, y_r, z_r) )
            else:
                b_obj.rotation_mode = "QUATERNION"
                rotations = [(key.time, key.value) for key in kfd.quaternion_keys]
        
            if kfd.scales.keys:
                scales = [(key.time, key.value) for key in kfd.scales.keys]
                
            if kfd.translations.keys:
                translations = [(key.time, key.value) for key in kfd.translations.keys]
                
        # channels without keys: use the pose of the interpolator
        if n_pose:
            start = 0.0
            if not rotations and not eulers:
                n_rot = n_pose.rotation
                if is_valid_pose((n_rot.w, n_rot.x, n_rot.y, n_rot.z)):
                    b_obj.rotation_mode = "QUATERNION"
                    rotations = [(start, n_rot)]
            if not translations:
                n_trans = n_pose.translation
                if is_valid_pose((n_trans.x, n_trans.y, n_trans.z)):
                    translations = [(start, n_trans)]
            if not scales and is_valid_pose((n_pose.scale, )):
                scales = [(start, n_pose.scale)]

        if eulers:
            NifLog.debug('Rotation keys...(euler)')
            fcurves = self.nif_import.animationhelper.create_fcurves(b_action, "rotation_euler", range(3), flags, bone_name)
            for t, val in eulers:
                key = mathutils.Euler( val )
                if bone_name:
                    key = armature.import_keymat(niBone_bind_rot_inv, key.to_matrix().to_4x4() ).to_euler()
                self.nif_import.animationhelper.add_key(fcurves, t, key, interp_rot)
        elif rotations:
            NifLog.debug('Rotation keys...(quaternions)')
            fcurves = self.nif_import.animationhelper.create_fcurves(b_action, "rotation_quaternion", range(4), flags, bone_name)
            previous = None
            for t, val in rotations:
                key = mathutils.Quaternion([val.w, val.x, val.y, val.z])
                if bone_name:
                    key = armature.import_keymat(niBone_bind_rot_inv, key.to_matrix().to_4x4() ).to_quaternion()
                # q and -q are the same rotation, but blender interpolates the
                # components, so take the one which is closest to the previous key
                if previous and previous.dot(key) < 0:
                    key.negate()
                previous = key
                self.nif_import.animationhelper.add_key(fcurves, t, key, interp_rot)
        if translations:
            NifLog.debug('Translation keys...')
            fcurves = self.nif_import.animationhelper.create_fcurves(b_action, "location", range(3), flags, bone_name)
            for t, val in translations:
                key = mathutils.Vector([val.x, val.y, val.z])
                if bone_name:
                    key = armature.import_keymat(niBone_bind_rot_inv, mathutils.Matrix.Translation(key - niBone_bind_trans)).to_translation()
                self.nif_import.animationhelper.add_key(fcurves, t, key, interp_loc)
        if scales:
            NifLog.debug('Scale keys...')
            fcurves = self.nif_import.animationhelper.create_fcurves(b_action, "scale", range(3), flags, bone_name)
            for t, val in scales:
                key = (val, val, val)
                self.nif_import.animationhelper.add_key(fcurves, t, key, interp_scale)

    def import_object_animation(self, n_block, b_obj):
        """
        Loads an animation attached to a nif block (non-skeletal).
        Becomes the object level animation of the blender object.
        """
        NifLog.debug('Importing animation for object %s'.format(b_obj.name))
        
        kfc = nif_utils.find_controller(n_block, NifFormat.NiKeyframeController)
        if kfc:
            self.nif_import.animationhelper.create_action(b_obj, b_obj.name+"-Anim" )
            self.import_keyframe_controller(kfc, b_obj)
        
    def import_bone_animation(self, n_block, b_armature_obj, bone_name):
        """
        Loads an animation attached to a nif block (skeletal).
        Becomes the pose bone level animation of the blender object.
        """
        NifLog.debug('Importing animation for bone %s'.format(bone_name))
        
        kfc = nif_utils.find_controller(n_block, NifFormat.NiKeyframeController)
        if kfc:
            bone_bm = nif_utils.import_matrix(n_block) # base pose
            niBone_bind_scale, niBone_bind_rot, niBone_bind_trans = nif_utils.decompose_srt(bone_bm)
            niBone_bind_rot_inv = niBone_bind_rot.to_4x4().inverted()
            self.import_keyframe_controller(kfc, b_armature_obj, bone_name, niBone_bind_scale, niBone_bind_rot_inv, niBone_bind_trans)