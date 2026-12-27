"""Animation sequences of a nif (such as Open and Close) which are kept for export."""

import os
import shutil
import tempfile

import bpy
import nose.tools
from pyffi.formats.nif import NifFormat

from io_scene_nif.utility.nif_logging import NifLog
from testframework.integration import Base

HAVOK_SCALE = 6.996


def create_shape(name, n_material):
    n_shape = NifFormat.NiTriShape()
    n_shape.name = name
    n_shape.flags = 14
    n_shape.add_property(n_material)
    n_data = NifFormat.NiTriShapeData()
    n_shape.data = n_data
    n_data.num_vertices = 3
    n_data.has_vertices = True
    n_data.vertices.update_size()
    for n_vert, co in zip(n_data.vertices, ((0, 0, 0), (10, 0, 0), (0, 0, 10))):
        n_vert.x, n_vert.y, n_vert.z = co
    n_data.has_normals = True
    n_data.normals.update_size()
    for n_normal in n_data.normals:
        n_normal.y = -1.0
    n_data.set_triangles([(0, 1, 2)])
    return n_shape


def create_material():
    n_material = NifFormat.NiMaterialProperty()
    n_material.alpha = 1.0
    n_material.glossiness = 10.0
    return n_material


def create_controller(n_type):
    n_ctrl = n_type()
    n_ctrl.flags = 108
    n_ctrl.frequency = 1.0
    return n_ctrl


def create_door():
    """A door which slides open, with a glow, collision of two boxes and steam.
    Door:0 and Frame:0 have different material blocks with the same content."""
    n_root = NifFormat.BSFadeNode()
    n_root.name = "TestDoor01"
    n_root.flags = 14
    n_bsx = NifFormat.BSXFlags()
    n_bsx.name = "BSX"
    n_bsx.integer_data = 11
    n_root.add_extra_data(n_bsx)

    n_frame = NifFormat.NiNode()
    n_frame.name = "Frame"
    n_frame.flags = 14
    n_root.add_child(n_frame)
    n_frame.add_child(create_shape("Frame:0", create_material()))

    n_nozzle = NifFormat.NiNode()
    n_nozzle.name = "Nozzle"
    n_nozzle.flags = 14

    n_steam = NifFormat.NiParticleSystem()
    n_steam.name = "Steam"
    n_frame.add_child(n_steam)
    n_psys_data = NifFormat.NiPSysData()
    n_steam.data = n_psys_data
    n_emitter = NifFormat.NiPSysBoxEmitter()
    n_emitter.name = "Emitter"
    n_emitter.target = n_steam
    n_emitter.emitter_object = n_nozzle
    n_steam.num_modifiers = 1
    n_steam.modifiers.update_size()
    n_steam.modifiers[0] = n_emitter

    n_frame.add_child(n_nozzle)
    n_door = NifFormat.NiNode()
    n_door.name = "Door"
    n_door.flags = 142
    n_door.translation.x = 5.0
    n_frame.add_child(n_door)
    n_door_shape = create_shape("Door:0", create_material())
    n_door.add_child(n_door_shape)

    # collision
    n_col = NifFormat.bhkCollisionObject()
    n_col.flags = 41
    n_door.collision_object = n_col
    n_col.target = n_door
    n_body = NifFormat.bhkRigidBody()
    n_col.body = n_body
    n_body.layer = n_body.layer_copy = 2
    n_body.motion_system = 6
    n_body.quality_type = 2
    n_body.mass = 0.0
    n_list = NifFormat.bhkListShape()
    n_body.shape = n_list
    for x in (1.0, 3.0):
        n_transform = NifFormat.bhkConvexTransformShape()
        n_transform.transform.set_identity()
        n_transform.transform.m_14 = x
        n_transform.transform.m_24 = 2.0
        n_box = NifFormat.bhkBoxShape()
        n_box.radius = 0.1
        n_box.dimensions.x = n_box.dimensions.y = n_box.dimensions.z = 0.5
        n_transform.shape = n_box
        n_list.add_shape(n_transform)

    # animation
    n_manager = create_controller(NifFormat.NiControllerManager)
    n_multi = create_controller(NifFormat.NiMultiTargetTransformController)
    n_root.add_controller(n_manager)
    n_root.add_controller(n_multi)
    n_multi.num_extra_targets = 1
    n_multi.extra_targets.update_size()
    n_multi.extra_targets[0] = n_door
    n_glow = create_controller(NifFormat.NiMaterialColorController)
    n_glow.interpolator = NifFormat.NiBlendPoint3Interpolator()
    n_door_shape.properties[0].add_controller(n_glow)

    n_palette = NifFormat.NiDefaultAVObjectPalette()
    n_manager.object_palette = n_palette
    n_blocks = [n_frame, n_steam, n_door, n_door_shape]
    n_palette.num_objs = len(n_blocks)
    n_palette.objs.update_size()
    for n_obj, n_block in zip(n_palette.objs, n_blocks):
        n_obj.name = n_block.name
        n_obj.av_object = n_block

    n_manager.num_controller_sequences = 2
    n_manager.controller_sequences.update_size()
    for i, (name, start, stop) in enumerate((("Open", 5.0, 25.0), ("Close", 25.0, 5.0))):
        n_seq = NifFormat.NiControllerSequence()
        n_manager.controller_sequences[i] = n_seq
        n_seq.name = name
        n_seq.manager = n_manager
        n_seq.target_name = n_root.name
        n_seq.stop_time = 1.0
        n_seq.text_keys = NifFormat.NiTextKeyExtraData()
        n_seq.text_keys.num_text_keys = 2
        n_seq.text_keys.text_keys.update_size()
        for time, (n_key, text) in enumerate(zip(n_seq.text_keys.text_keys, ("start", "end"))):
            n_key.time = time
            n_key.value = text

        n_link = n_seq.add_controlled_block()
        n_link.set_node_name("Door")
        n_link.set_controller_type("NiTransformController")
        n_link.controller = n_multi
        n_interp = NifFormat.NiTransformInterpolator()
        n_link.interpolator = n_interp
        n_interp.data = NifFormat.NiTransformData()
        n_keys = n_interp.data.translations
        n_keys.num_keys = 2
        n_keys.interpolation = 1
        n_keys.keys.update_size()
        for time, (n_key, x) in enumerate(zip(n_keys.keys, (start, stop))):
            n_key.time = time
            n_key.value.x = x

        n_link = n_seq.add_controlled_block()
        n_link.set_node_name("Door:0")
        n_link.set_property_type("NiMaterialProperty")
        n_link.set_controller_type("NiMaterialColorController")
        n_link.controller = n_glow
        n_link.interpolator = NifFormat.NiPoint3Interpolator()
    return n_root


class TestControllerData(Base):

    def setup(self):
        self.log_op = NifLog.op
        self.folder = tempfile.mkdtemp()
        self.path = os.path.join(self.folder, "door.nif")
        self.n_original = create_door()
        n_data = NifFormat.Data(version=0x14020007, user_version=11, user_version_2=34)
        n_data.roots = [self.n_original]
        with open(self.path, "wb") as stream:
            n_data.write(stream)

    def teardown(self):
        shutil.rmtree(self.folder)
        # the operator no longer exists when other tests log something
        NifLog.op = self.log_op
        Base.teardown(self)

    def load(self, **kwargs):
        bpy.ops.import_scene.nif(filepath=self.path, **kwargs)
        # the export has to work without it
        os.remove(self.path)

    def save(self, **kwargs):
        for b_obj in bpy.data.objects:
            b_obj.select = True
        path = os.path.join(self.folder, "export.nif")
        settings = dict(game='FALLOUT_3', animation='ALL_NIF')
        settings.update(kwargs)
        bpy.ops.export_scene.nif(filepath=path, **settings)
        n_data = NifFormat.Data()
        with open(path, "rb") as stream:
            n_data.read(stream)
        # the links up the tree do not keep the root alive
        self.n_data = n_data
        return n_data.roots[0]

    @staticmethod
    def find(n_root, name):
        n_blocks = [n_block for n_block in n_root.tree()
                    if isinstance(n_block, NifFormat.NiAVObject) and n_block.name == name]
        nose.tools.assert_equal(len(n_blocks), 1)
        return n_blocks[0]

    def check(self, n_root, scale=1.0):
        nose.tools.assert_equal(n_root.name, b"TestDoor01")
        n_door = self.find(n_root, b"Door")
        n_shape = self.find(n_root, b"Door:0")
        n_manager, n_multi = n_root.get_controllers()
        nose.tools.assert_is_instance(n_manager, NifFormat.NiControllerManager)
        nose.tools.assert_is(n_manager.target, n_root)
        nose.tools.assert_is(n_multi.target, n_root)
        nose.tools.assert_is(n_multi.extra_targets[0], n_door)
        nose.tools.assert_equal([(n_obj.name, n_obj.av_object) for n_obj in n_manager.object_palette.objs],
                                [(name, self.find(n_root, name)) for name in (b"Frame", b"Steam", b"Door", b"Door:0")])

        nose.tools.assert_equal([n_seq.name for n_seq in n_manager.controller_sequences], [b"Open", b"Close"])
        for n_seq, xs in zip(n_manager.controller_sequences, ((5.0, 25.0), (25.0, 5.0))):
            nose.tools.assert_is(n_seq.manager, n_manager)
            nose.tools.assert_equal(n_seq.target_name, b"TestDoor01")
            n_move, n_glow = n_seq.controlled_blocks
            nose.tools.assert_is(n_move.controller, n_multi)
            for n_key, x in zip(n_move.interpolator.data.translations.keys, xs):
                nose.tools.assert_almost_equal(n_key.value.x, x * scale, 4)
            nose.tools.assert_is(n_glow.controller, n_shape.properties[0].controller)
            nose.tools.assert_is(n_glow.controller.target, n_shape.properties[0])

        # the frame does not glow, although its material is the same
        nose.tools.assert_is_none(self.find(n_root, b"Frame:0").properties[0].controller)

        n_frame = self.find(n_root, b"Frame")
        nose.tools.assert_equal([n_child.name for n_child in n_frame.children], [b"Frame:0", b"Steam", b"Nozzle", b"Door"])
        nose.tools.assert_is(n_frame.children[1].modifiers[0].emitter_object, n_frame.children[2])

    def test_round_trip(self):
        self.load()
        self.check(self.save())

    def test_import_animation(self):
        """The import of regular animation does not lead to duplicate controllers"""
        self.load(animation=True)
        self.check(self.save())

    def test_blend_file(self):
        """The sequences are part of the blend file"""
        self.load()
        blend_path = os.path.join(self.folder, "door.blend")
        bpy.ops.wm.save_as_mainfile(filepath=blend_path)
        self.b_clear()
        bpy.ops.wm.open_mainfile(filepath=blend_path)
        self.check(self.save())

    def test_scale(self):
        self.load(scale_correction_import=0.1)
        self.check(self.save(scale_correction_export=10.0))

    def test_scale_export_only(self):
        self.load()
        self.check(self.save(scale_correction_export=2.0), scale=2.0)

    def test_geometry_only(self):
        self.load()
        nose.tools.assert_is_none(self.save(animation='GEOM_NIF').controller)

    def test_other_game(self):
        self.load()
        nose.tools.assert_is_none(self.save(game='OBLIVION').controller)

    def test_deleted_shape(self):
        """Animation of a deleted object is left out, the rest is kept"""
        self.load()
        bpy.data.objects.remove(bpy.data.objects["Door:0"], do_unlink=True)
        n_root = self.save()
        n_manager = n_root.controller
        for n_seq in n_manager.controller_sequences:
            nose.tools.assert_equal([n_link.get_node_name() for n_link in n_seq.controlled_blocks], [b"Door"])
        nose.tools.assert_equal([n_obj.name for n_obj in n_manager.object_palette.objs],
                                [b"Frame", b"Steam", b"Door"])

    def test_renamed_node(self):
        """The entries after a removed one keep their own links"""
        self.load()
        bpy.data.objects["Door"].name = "MyDoor"
        n_root = self.save()
        n_material = self.find(n_root, b"Door:0").properties[0]
        nose.tools.assert_is_none(n_root.controller.next_controller.extra_targets[0])
        for n_seq in n_root.controller.controller_sequences:
            n_link, = n_seq.controlled_blocks
            nose.tools.assert_equal(n_link.get_node_name(), b"Door:0")
            nose.tools.assert_is(n_link.controller, n_material.controller)
            nose.tools.assert_is_instance(n_link.interpolator, NifFormat.NiPoint3Interpolator)

    def test_deleted_emitter(self):
        """A particle system without the node that emits it is left out"""
        self.load()
        bpy.data.objects.remove(bpy.data.objects["Nozzle"], do_unlink=True)
        n_root = self.save()
        nose.tools.assert_false([n_block for n_block in n_root.tree()
                                 if isinstance(n_block, NifFormat.NiParticleSystem)])
        nose.tools.assert_is(n_root.controller.next_controller.extra_targets[0], self.find(n_root, b"Door"))

    def test_collision(self):
        """The collision stays on the door, as one body, in the same position"""
        self.load()
        nose.tools.assert_equal(sorted(b_obj.name for b_obj in bpy.data.objects["Door"].children),
                                ["Door:0", "box", "box.001"])
        n_root = self.save()
        n_door = self.find(n_root, b"Door")
        nose.tools.assert_equal(n_door.flags, 142)
        nose.tools.assert_equal(sum(isinstance(n_block, NifFormat.bhkRigidBody) for n_block in n_root.tree()), 1)
        # with a mass, the game can treat it as a movable object
        n_body = n_door.collision_object.body
        nose.tools.assert_equal((n_body.mass, n_body.inertia.m_11, n_body.center.x), (0.0, 0.0, 0.0))
        nose.tools.assert_equal(n_body.unknown_int_2, 1)
        nose.tools.assert_equal(list(n_body.unknown_3_ints), [0, 0, -0x80000000])
        nose.tools.assert_equal(n_body.unknown_int_6, 0)
        n_list = n_body.shape
        nose.tools.assert_is_instance(n_list, NifFormat.bhkListShape)
        nose.tools.assert_equal(len(n_list.sub_shapes), 2)
        for n_shape, x in zip(n_list.sub_shapes, (1.0, 3.0)):
            n_matrix = n_shape.transform
            for value, expected in ((n_matrix.m_14, x), (n_matrix.m_24, 2.0), (n_matrix.m_34, 0.0),
                                    (n_matrix.m_41, 0.0), (n_matrix.m_42, 0.0), (n_matrix.m_44, 1.0),
                                    (n_shape.shape.dimensions.x, 0.5)):
                nose.tools.assert_almost_equal(value, expected, 4)
