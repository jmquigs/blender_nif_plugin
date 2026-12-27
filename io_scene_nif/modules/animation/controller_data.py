"""Carries controller animations, such as the Open and Close sequences of a Fallout 3
door, through Blender unchanged.

These animations are not converted to Blender animation. On import, a copy of the
nif without its geometry is stored as text in the top-level objects. On export, the
controllers of that copy are attached to the exported blocks with the same names.
"""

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

import base64
import io
import zlib

import pyffi.spells.nif
import pyffi.spells.nif.fix
from pyffi.formats.nif import NifFormat

from io_scene_nif.utility.nif_logging import NifLog

# start of the stored text; change this when the format of the data changes
HEADER = "NIFCTRL1:"

# set in the flags of controllers which are driven by a controller manager
FLAG_MANAGER_CONTROLLED = 0x20

# how far a node can be from its original position before we warn about it
MOVE_TOLERANCE = 0.01


def get_manager(n_root):
    """Get the controller manager of the root block, or None."""
    if isinstance(n_root, NifFormat.NiObjectNET):
        for n_ctrl in n_root.get_controllers():
            if isinstance(n_ctrl, NifFormat.NiControllerManager):
                return n_ctrl
    return None


def get_sequences(n_manager):
    return [n_seq for n_seq in n_manager.controller_sequences if n_seq]


def is_particle_system(n_block):
    return isinstance(n_block, NifFormat.NiParticles)


def walk_scene(n_root):
    """Yield (block, parent, index in the parent's children) for all nodes and
    shapes. Includes particle systems."""
    stack = [(n_root, None, 0)]
    while stack:
        n_block, n_parent, index = stack.pop()
        yield n_block, n_parent, index
        if isinstance(n_block, NifFormat.NiNode):
            children = [(n_child, n_block, i) for i, n_child in enumerate(n_block.children) if n_child]
            stack.extend(reversed(children))


def get_all_properties(n_block):
    """Get the properties of a node or shape, including those of Skyrim."""
    n_props = list(n_block.properties)
    if hasattr(n_block, "bs_properties"):
        n_props.extend(n_block.bs_properties)
    return [n_prop for n_prop in n_props if n_prop]


def iter_links(n_struct):
    """Yield all link attributes of a block."""
    for item in n_struct.get_detail_child_nodes():
        if isinstance(item, NifFormat.Ref):  # includes Ptr
            yield item
        elif hasattr(item, "get_detail_child_nodes"):
            for link in iter_links(item):
                yield link


def scale_tree(n_data, scale):
    if abs(scale - 1.0) > 1e-6:
        toaster = pyffi.spells.nif.NifToaster()
        toaster.scale = scale
        pyffi.spells.nif.fix.SpellScale(data=n_data, toaster=toaster).recurse()


# import
# ------

def pack(n_data, scale=1.0):
    """Get the text to store for a nif.

    :param n_data: The nif, as it was read from the file. This strips it, so do not
        use it for anything else.
    :param scale: The import scale.
    :return: The text, or an empty string if the nif has no controller manager.
    """
    if len(n_data.roots) != 1 or not get_manager(n_data.roots[0]):
        return ""
    for n_block, _, _ in list(walk_scene(n_data.roots[0])):
        if is_particle_system(n_block):
            # not imported into blender, so this is kept entirely
            continue
        n_block.collision_object = None
        n_block.extra_data = None
        n_block.num_extra_data_list = 0
        n_block.extra_data_list.update_size()
        if isinstance(n_block, NifFormat.NiGeometry):
            n_block.data = None
            n_block.skin_instance = None
        n_block.set_properties([n_prop for n_prop in n_block.properties if n_prop and n_prop.controller])
    scale_tree(n_data, scale)
    stream = io.BytesIO()
    n_data.write(stream)
    return HEADER + base64.b64encode(zlib.compress(stream.getvalue(), 9)).decode("ascii")


# export
# ------

def unpack(text):
    """Get the nif back from the stored text."""
    if not text.startswith(HEADER):
        raise ValueError("unknown format")
    n_data = NifFormat.Data()
    n_data.read(io.BytesIO(zlib.decompress(base64.b64decode(text[len(HEADER):]))))
    return n_data


def is_compatible(n_data, version, user_version):
    """Check that the controllers of the nif can be used in a nif of another version."""
    def features(version, user_version):
        # string table in the header, skyrim properties
        return version >= 0x14010003, user_version >= 12
    return features(n_data.version, n_data.user_version) == features(version, user_version)


def attach(n_root, n_data, scale=1.0):
    """Attach the stored controllers to an exported nif.

    :param n_root: The root block of the exported nif, ready to be written.
    :param n_data: The result of :func:`unpack`.
    :param scale: The export scale.
    """
    scale_tree(n_data, scale)
    _Attacher(n_root, n_data.roots[0]).run()


class _Attacher:
    """Moves the controllers from the stored blocks (s_) to the exported ones (n_).

    Blocks are not hashable by value and can compare equal, so the dictionaries use
    the id as key. The stored tree stays alive while this object exists.
    """

    def __init__(self, n_root, s_root):
        self.n_root = n_root
        self.s_root = s_root
        self.s_manager = get_manager(s_root)
        # id of stored node, shape or property -> exported block (or None if missing)
        self.block_map = {}
        # names which the sequences can use
        self.names = set()
        # id of the controllers which made it to the exported nif
        self.kept_controllers = set()
        self.warned = set()

    def warn(self, message):
        if message not in self.warned:
            self.warned.add(message)
            NifLog.warn(message)

    def run(self):
        self.s_scene = list(walk_scene(self.s_root))
        self.map_scene()
        self.referenced = set(id(link.controller) for n_seq in get_sequences(self.s_manager)
                              for link in n_seq.controlled_blocks if link.controller)
        self.check_moved()

        particles = self.get_particles()
        # list of (exported block, controllers)
        attachments = self.get_attachments()

        # blocks which end up in the exported nif
        s_used = [s_block for s_block, _, _ in particles]
        for _, s_ctrls in attachments:
            s_used.extend(s_ctrls)
            self.kept_controllers.update(id(s_ctrl) for s_ctrl in s_ctrls)
        for s_block, _, _ in particles:
            self.kept_controllers.update(id(s_ctrl) for s_ctrl in s_block.get_controllers())
            self.names.add(s_block.name)

        # break the old controller chains first, they can lead to skipped controllers
        for _, s_ctrls in attachments:
            for s_ctrl in s_ctrls:
                s_ctrl.next_controller = None
        self.filter_sequences()
        self.filter_palette()
        self.relink(s_used)

        for n_block, s_ctrls in attachments:
            self.attach_controllers(n_block, s_ctrls)
        for s_block, n_parent, index in particles:
            n_children = [n_child for n_child in n_parent.children]
            n_children.insert(min(index, len(n_children)), s_block)
            n_parent.set_children(n_children)
        NifLog.info("Added the stored animation sequences: {0}".format(
            ", ".join(n_seq.name.decode() for n_seq in get_sequences(self.s_manager))))

    def map_scene(self):
        """Find the exported block of each stored node and shape, by name."""
        n_nodes = {}
        n_shapes = {}
        for n_block, _, _ in walk_scene(self.n_root):
            if n_block is not self.n_root:
                n_blocks = n_nodes if isinstance(n_block, NifFormat.NiNode) else n_shapes
                n_blocks.setdefault(n_block.name, n_block)
        for s_block, _, _ in self.s_scene:
            if s_block is self.s_root:
                n_block = self.n_root
                # the sequences and the NonAccum node refer to the name of the root
                if s_block.name not in n_nodes and n_block.name != s_block.name:
                    NifLog.info("Naming the root block '{0}', as in the imported nif, because its animations "
                                "use this name".format(s_block.name.decode()))
                    n_block.name = s_block.name
            elif is_particle_system(s_block):
                continue
            elif isinstance(s_block, NifFormat.NiNode):
                # a node with a single shape can be exported as just that shape
                n_block = n_nodes.get(s_block.name) or n_shapes.get(s_block.name)
            else:
                n_block = n_shapes.get(s_block.name)
            self.block_map[id(s_block)] = n_block
            if n_block:
                self.names.add(s_block.name)

    def check_moved(self):
        """Warn about nodes which jump back when their animation plays."""
        animated = set(link.get_node_name() for n_seq in get_sequences(self.s_manager)
                       for link in n_seq.controlled_blocks
                       if isinstance(link.interpolator, NifFormat.NiTransformInterpolator) and link.interpolator.data)
        for s_block, _, _ in self.s_scene:
            n_block = self.block_map.get(id(s_block))
            if n_block and s_block.name in animated:
                old = s_block.get_transform().as_list()
                new = n_block.get_transform().as_list()
                if any(abs(a - b) > MOVE_TOLERANCE for row_a, row_b in zip(old, new) for a, b in zip(row_a, row_b)):
                    self.warn("'{0}' was moved since import, but its stored animation still uses the original "
                              "position".format(s_block.name.decode()))

    def get_particles(self):
        """Get (particle system, exported parent, child index) of those that can be exported."""
        particles = []
        for s_block, s_parent, index in self.s_scene:
            if not is_particle_system(s_block):
                continue
            name = s_block.name.decode()
            n_parent = self.block_map.get(id(s_parent))
            if not isinstance(n_parent, NifFormat.NiNode):
                self.warn("Skipped particle system '{0}': its parent '{1}' is not exported".format(
                    name, s_parent.name.decode()))
                continue
            missing = set()
            for s_used in self.get_used_blocks([s_block]):
                for link in iter_links(s_used):
                    s_target = link.get_value()
                    if s_target is not None and self.block_map.get(id(s_target), s_target) is None:
                        missing.add(s_target.name.decode())
            if missing:
                self.warn("Skipped particle system '{0}': it needs {1}, which is not exported".format(
                    name, ", ".join("'{0}'".format(name) for name in sorted(missing))))
                continue
            particles.append((s_block, n_parent, index))
        return particles

    def is_wanted(self, s_ctrl):
        """Check for controllers which belong to the controller manager. Others are left to
        the regular animation import and export."""
        if isinstance(s_ctrl, NifFormat.NiGeomMorpherController):
            # its data only fits the vertices of the original shape
            self.warn("Skipped the stored vertex morph animation of '{0}': not supported".format(
                s_ctrl.target.name.decode() if s_ctrl.target else ""))
            return False
        return (s_ctrl is self.s_manager or id(s_ctrl) in self.referenced
                or bool(getattr(s_ctrl, "flags", 0) & FLAG_MANAGER_CONTROLLED))

    def get_attachments(self):
        """Get (exported block, controllers) for the nodes, shapes and their properties."""
        attachments = []
        # id of property -> (property, shapes which use it)
        s_props = {}
        s_prop_order = []
        particle_props = set()
        for s_block, _, _ in self.s_scene:
            if is_particle_system(s_block):
                particle_props.update(id(s_prop) for s_prop in get_all_properties(s_block))
                continue
            s_ctrls = [s_ctrl for s_ctrl in s_block.get_controllers() if self.is_wanted(s_ctrl)]
            if s_ctrls and self.block_map[id(s_block)]:
                attachments.append((self.block_map[id(s_block)], s_ctrls))
            for s_prop in get_all_properties(s_block):
                if id(s_prop) not in s_props:
                    s_props[id(s_prop)] = (s_prop, [])
                    s_prop_order.append(id(s_prop))
                s_props[id(s_prop)][1].append(s_block)
        for prop_id in s_prop_order:
            s_prop, s_users = s_props[prop_id]
            s_ctrls = [s_ctrl for s_ctrl in s_prop.get_controllers() if self.is_wanted(s_ctrl)]
            # a property which a particle system uses too stays with the particle system
            if s_ctrls and prop_id not in particle_props:
                n_prop = self.get_exported_property(s_prop, s_users, s_ctrls)
                self.block_map[prop_id] = n_prop
                if n_prop:
                    attachments.append((n_prop, s_ctrls))
        return attachments

    def get_exported_property(self, s_prop, s_users, s_ctrls):
        """Get the property of the exported shapes which replaces an animated one."""
        # the sequences name one of the shapes; the animation has to work for that one
        ctrl_ids = set(id(s_ctrl) for s_ctrl in s_ctrls)
        named = set(link.get_node_name() for n_seq in get_sequences(self.s_manager)
                    for link in n_seq.controlled_blocks if link.controller and id(link.controller) in ctrl_ids)
        s_users = sorted(s_users, key=lambda s_user: s_user.name not in named)
        n_users = [self.block_map[id(s_user)] for s_user in s_users if self.block_map[id(s_user)]]
        n_old = None
        for n_user in n_users:
            for n_prop in get_all_properties(n_user):
                if type(n_prop) is type(s_prop):
                    n_old = n_prop
                    break
            if n_old:
                break
        if not n_old:
            self.warn("Skipped the stored {0} animation of '{1}': the exported object has no such property".format(
                type(s_prop).__name__, s_users[0].name.decode()))
            return None
        # export merges identical properties, so other shapes can use this one now
        n_others = [n_block for n_block, _, _ in walk_scene(self.n_root)
                    if not any(n_block is n_user for n_user in n_users)
                    and any(n_prop is n_old for n_prop in get_all_properties(n_block))]
        if not n_others:
            return n_old
        n_new = type(n_old)().deepcopy(n_old)
        for n_user in n_users:
            for n_props in (n_user.properties, getattr(n_user, "bs_properties", ())):
                for i, n_prop in enumerate(n_props):
                    if n_prop is n_old:
                        n_props[i] = n_new
        return n_new

    def attach_controllers(self, n_block, s_ctrls):
        """Put the controllers before the existing ones, and replace those of the same type."""
        n_others = []
        for n_ctrl in n_block.get_controllers():
            if any(type(n_ctrl) is type(s_ctrl) for s_ctrl in s_ctrls):
                NifLog.info("Replacing the exported {0} of '{1}' by the stored one".format(
                    type(n_ctrl).__name__, n_block.name.decode()))
            else:
                n_others.append(n_ctrl)
        n_block.controller = None
        for n_ctrl in s_ctrls + n_others:
            n_ctrl.next_controller = None
            n_block.add_controller(n_ctrl)

    def filter_sequences(self):
        """Remove the animation of objects which are not exported."""
        for n_seq in get_sequences(self.s_manager):
            keep = []
            for i, link in enumerate(n_seq.controlled_blocks):
                name = link.get_node_name()
                if name not in self.names:
                    self.warn("Skipped the stored animation of '{0}': there is no exported object with this "
                              "name".format(name.decode()))
                elif link.controller and id(link.controller) not in self.kept_controllers:
                    self.warn("Skipped the stored {0} animation of '{1}'".format(
                        type(link.controller).__name__, name.decode()))
                else:
                    keep.append(i)
            self.keep_items(n_seq, "num_controlled_blocks", n_seq.controlled_blocks, keep)

    def filter_palette(self):
        palette = self.s_manager.object_palette
        if palette:
            keep = [i for i, n_obj in enumerate(palette.objs) if n_obj.name in self.names]
            self.keep_items(palette, "num_objs", palette.objs, keep)

    @staticmethod
    def keep_items(n_struct, count_name, array, keep):
        """Remove all items from an array of structs, except those with an index in keep."""
        # move the structs themselves: their deepcopy would write into the linked blocks
        for i_new, i_old in enumerate(keep):
            list.__setitem__(array, i_new, list.__getitem__(array, i_old))
        setattr(n_struct, count_name, len(keep))
        array.update_size()

    def get_used_blocks(self, s_blocks):
        """Get the stored blocks and everything below them, up to the nodes and shapes of the scene."""
        used = []
        seen = set()
        stack = list(s_blocks)
        while stack:
            s_block = stack.pop()
            if id(s_block) in seen or id(s_block) in self.block_map:
                continue
            seen.add(id(s_block))
            used.append(s_block)
            stack.extend(s_block.get_refs())
        return used

    def relink(self, s_blocks):
        """Point links to nodes, shapes and properties of the stored nif to the exported ones."""
        for s_block in self.get_used_blocks(s_blocks):
            for link in iter_links(s_block):
                s_target = link.get_value()
                if s_target is not None and id(s_target) in self.block_map:
                    link.set_value(self.block_map[id(s_target)])
