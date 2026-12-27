"""Import and export of kf files."""

import os
import shutil
import tempfile

import bpy
import mathutils
import nose.tools
from pyffi.formats.nif import NifFormat

from io_scene_nif import kf_export
from io_scene_nif.modules.animation import bspline
from io_scene_nif.utility.nif_logging import NifLog
from testframework.integration import Base

FLOAT_MAX = 3.4028234663852886e+38
FPS = 30


def test_bspline_line():
    """The curve through evenly spaced points on a line, apart from the ends, is the line"""
    points = [(float(i), -2.0 * i) for i in range(10)]
    nose.tools.assert_equal(bspline.evaluate(points, 0.0), points[0])
    for a, b in zip(bspline.evaluate(points, 1.0), points[-1]):
        nose.tools.assert_almost_equal(a, b)
    for a, b in zip(bspline.evaluate(points, 0.5), (4.5, -9.0)):
        nose.tools.assert_almost_equal(a, b)


def test_bspline_bezier():
    """With four control points the curve is a cubic bezier curve"""
    points = [(0.0, ), (1.0, ), (5.0, ), (2.0, )]
    t = 0.3
    expected = 3 * t * (1 - t) ** 2 * 1.0 + 3 * t ** 2 * (1 - t) * 5.0 + t ** 3 * 2.0
    nose.tools.assert_almost_equal(bspline.evaluate(points, t)[0], expected)


def test_suspect_sequence_name():
    for name, path, expected in (
            ("Idle", "/tmp/a.kf", True),
            ("Wave", "/tmp/a.kf", False),
            ("Forward", "C:\\Meshes\\_male\\IdleAnims\\a.kf", True),
            ("Forward", "/tmp/idleanims.kf", False),
            ("SpecialIdle_Wave", "/meshes/idleanims/a.kf", False),
            ("specialidle", "/meshes/idleanims/a.kf", False)):
        nose.tools.assert_equal(kf_export.is_suspect_sequence_name(name, path), expected)


class TestKf(Base):

    def setup(self):
        self.log_op = NifLog.op
        self.folder = tempfile.mkdtemp()
        self.path = os.path.join(self.folder, "test.kf")
        bpy.context.scene.render.fps = FPS
        b_data = bpy.data.armatures.new("Scene Root")
        self.b_obj = bpy.data.objects.new("Scene Root", b_data)
        bpy.context.scene.objects.link(self.b_obj)
        bpy.context.scene.objects.active = self.b_obj
        bpy.ops.object.mode_set(mode='EDIT')
        b_parent = None
        for i, name in enumerate(("Bip01", "Bip01 Arm.L", "Bip01 Hand.L")):
            b_bone = b_data.edit_bones.new(name)
            b_bone.head = (i, 2 * i, 0.5 * i)
            b_bone.tail = (i + 1, 2 * i + 2, 0.5 * i + 0.5)
            b_bone.roll = 0.3 * i
            b_bone.parent = b_parent
            b_parent = b_bone
        bpy.ops.object.mode_set(mode='OBJECT')

    def teardown(self):
        shutil.rmtree(self.folder)
        # the operator no longer exists when other tests log something
        NifLog.op = self.log_op
        Base.teardown(self)

    def animate(self, interpolation="LINEAR"):
        """Rotate and move the arm from frame 1 to 21."""
        self.b_obj.animation_data_create()
        b_action = self.b_obj.animation_data.action = bpy.data.actions.new("Wave")
        b_bone = self.b_obj.pose.bones["Bip01 Arm.L"]
        b_bone.bone.niftools_bone.bonepriority = 40
        for frame, angle in ((1, 0.0), (11, 1.0), (21, 0.5)):
            b_bone.rotation_quaternion = mathutils.Quaternion((0, 0, 1), angle)
            b_bone.keyframe_insert("rotation_quaternion", frame=frame)
            b_bone.location = (angle, 0, 2)
            b_bone.keyframe_insert("location", frame=frame)
        for b_fcurve in b_action.fcurves:
            for b_point in b_fcurve.keyframe_points:
                b_point.interpolation = interpolation
        b_action.pose_markers.new("Sound: Test").frame = 11
        return b_action

    def get_matrices(self, frames):
        matrices = []
        for frame in frames:
            bpy.context.scene.frame_set(frame)
            matrices.extend(b_bone.matrix.copy() for b_bone in self.b_obj.pose.bones)
        return matrices

    def read(self):
        data = NifFormat.Data()
        with open(self.path, "rb") as stream:
            data.read(stream)
        return data.roots[0]

    def write(self, n_seq):
        data = NifFormat.Data(version=0x14020007, user_version=11, user_version_2=34)
        data.roots = [n_seq]
        with open(self.path, "wb") as stream:
            data.write(stream)

    def check_same(self, matrices, others):
        nose.tools.assert_equal(len(matrices), len(others))
        for a, b in zip(matrices, others):
            for row_a, row_b in zip(a, b):
                for value_a, value_b in zip(row_a, row_b):
                    nose.tools.assert_almost_equal(value_a, value_b, places=3)

    def round_trip(self, game, interpolation):
        self.animate(interpolation)
        before = self.get_matrices(range(1, 22))
        bpy.ops.export_scene.kf(filepath=self.path, game=game)
        bpy.ops.import_scene.kf(filepath=self.path)
        # the sequence always starts at time 0
        self.check_same(before, self.get_matrices(range(0, 21)))

    def test_round_trip(self):
        for game in ('FALLOUT_3', 'OBLIVION', 'CIVILIZATION_IV'):
            for interpolation in ('LINEAR', 'BEZIER', 'CONSTANT'):
                yield self.round_trip, game, interpolation

    def test_export(self):
        self.animate()
        bpy.ops.export_scene.kf(filepath=self.path)
        n_seq = self.read()
        nose.tools.assert_equal(n_seq.name, b"Wave")
        nose.tools.assert_equal(n_seq.target_name, b"Bip01")
        nose.tools.assert_equal(n_seq.cycle_type, NifFormat.CycleType.CYCLE_CLAMP)
        nose.tools.assert_almost_equal(n_seq.stop_time, 20 / FPS, places=5)
        # start and end are required, so these are added
        nose.tools.assert_equal([key.value for key in n_seq.text_keys.text_keys], [b"start", b"Sound: Test", b"end"])
        # only the animated bone
        nose.tools.assert_equal(n_seq.num_controlled_blocks, 1)
        n_link = n_seq.controlled_blocks[0]
        nose.tools.assert_equal(n_link.node_name, b"Bip01 L Arm")
        nose.tools.assert_equal(n_link.controller_type, b"NiTransformController")
        nose.tools.assert_equal(n_link.priority, 40)
        n_data = n_link.interpolator.data
        nose.tools.assert_equal(n_data.num_rotation_keys, 3)
        nose.tools.assert_equal(n_data.translations.num_keys, 3)
        nose.tools.assert_almost_equal(n_data.quaternion_keys[1].time, 10 / FPS, places=5)
        # no scale
        nose.tools.assert_true(n_link.interpolator.scale < -1e38)

    def test_import_again_keeps_actions(self):
        b_action = self.animate()
        bpy.ops.export_scene.kf(filepath=self.path, cycle_type='LOOP')
        bpy.ops.import_scene.kf(filepath=self.path)
        b_new_action = self.b_obj.animation_data.action
        nose.tools.assert_not_equal(b_new_action, b_action)
        # cycle type and name survive another export
        bpy.ops.export_scene.kf(filepath=self.path)
        n_seq = self.read()
        nose.tools.assert_equal(n_seq.name, b"Wave")
        nose.tools.assert_equal(n_seq.cycle_type, NifFormat.CycleType.CYCLE_LOOP)

    def test_import_bspline(self):
        """Import a compressed curve, next to an unknown bone which is skipped"""
        n_seq = NifFormat.NiControllerSequence()
        n_seq.name = b"Spline"
        n_seq.stop_time = 1.0
        n_ipol = NifFormat.NiBSplineCompTransformInterpolator()
        n_ipol.stop_time = 1.0
        n_ipol.scale = -FLOAT_MAX
        n_ipol.rotation.w = n_ipol.rotation.x = n_ipol.rotation.y = n_ipol.rotation.z = -FLOAT_MAX
        n_ipol.rotation_offset = n_ipol.scale_offset = 65535
        n_ipol.basis_data = NifFormat.NiBSplineBasisData()
        n_ipol.basis_data.num_control_points = 4
        n_ipol.spline_data = NifFormat.NiBSplineData()
        n_ipol.translation_offset, n_ipol.translation_bias, n_ipol.translation_multiplier = \
            n_ipol.spline_data.append_comp_data([(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (5.0, 0.0, 0.0), (2.0, 0.0, 0.0)])
        for name in (b"Bip01", b"Not In Armature"):
            n_link = n_seq.add_controlled_block()
            n_link.interpolator = n_ipol
            n_link.set_node_name(name)
        self.write(n_seq)

        bpy.ops.import_scene.kf(filepath=self.path)
        b_action = self.b_obj.animation_data.action
        nose.tools.assert_equal({b_fcurve.data_path for b_fcurve in b_action.fcurves},
                                {'pose.bones["Bip01"].location'})
        nose.tools.assert_equal(len(b_action.fcurves[0].keyframe_points), FPS + 1)
        lengths = []
        for frame in (0, 15, 30):
            bpy.context.scene.frame_set(frame)
            lengths.append(self.b_obj.pose.bones["Bip01"].location - mathutils.Vector())
        nose.tools.assert_almost_equal((lengths[1] - lengths[0]).length, 2.5, places=2)
        nose.tools.assert_almost_equal((lengths[2] - lengths[0]).length, 2.0, places=2)

    def test_check_sequence_name(self):
        """The warning can be turned off, and does not stop the export"""
        self.animate().name = "Idle"
        warnings = []
        warn = NifLog.warn
        NifLog.warn = staticmethod(warnings.append)
        try:
            for game, check, count in (('FALLOUT_3', True, 1), ('OBLIVION', True, 1),
                                       ('FALLOUT_3', False, 0), ('CIVILIZATION_IV', True, 0)):
                del warnings[:]
                bpy.ops.export_scene.kf(filepath=self.path, game=game, check_sequence_name=check)
                nose.tools.assert_equal(len(warnings), count)
                nose.tools.assert_equal(self.read().name, b"Idle")
        finally:
            NifLog.warn = staticmethod(warn)

    def test_check_markers(self):
        """Scene markers and missing loop markers give a warning"""
        b_action = self.animate()
        b_scene = bpy.context.scene
        warnings = []
        warn = NifLog.warn
        NifLog.warn = staticmethod(warnings.append)

        def check(expected, **kwargs):
            del warnings[:]
            bpy.ops.export_scene.kf(filepath=self.path, **kwargs)
            nose.tools.assert_equal(len(warnings), len(expected), warnings)
            for warning, text in zip(warnings, expected):
                nose.tools.assert_in(text, warning)

        try:
            # not a special idle
            check([], cycle_type='LOOP')
            b_action.name = "SpecialIdle_Wave"
            check([], cycle_type='CLAMP')
            check(["no StartLoop and no EndLoop"], cycle_type='LOOP')
            check([], cycle_type='LOOP', game='CIVILIZATION_IV')
            check([], cycle_type='LOOP', check_markers=False)
            # on the scene only, next to an unrelated marker
            for name, frame in (("StartLoop", 2), ("EndLoop", 20), ("Camera", 5)):
                b_scene.timeline_markers.new(name, frame)
            check(["not exported: StartLoop, EndLoop."], cycle_type='LOOP')
            # in the action too
            b_action.pose_markers.new("StartLoop").frame = 2
            check(["not exported: EndLoop."], cycle_type='LOOP')
            b_scene.timeline_markers.clear()
            check(["no EndLoop"], cycle_type='CLAMP')
            b_action.pose_markers.new("EndLoop").frame = 20
            check([], cycle_type='LOOP')
        finally:
            NifLog.warn = staticmethod(warn)
            b_scene.timeline_markers.clear()

    def test_export_without_action(self):
        nose.tools.assert_raises(RuntimeError, bpy.ops.export_scene.kf, filepath=self.path)
        nose.tools.assert_false(os.path.exists(self.path))
